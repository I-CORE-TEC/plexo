"""Pedidos de autorización que Mesa de Entradas carga desde un ticket (#384).

Un pedido agrupa una `SolicitudAutorizacion` por prestación. Las solicitudes
nacen sin prestador (`institucion` y `convenio` vacíos) y siguen el circuito
existente: observar, reenviar, anular y resolver. La aprobación exige elegir
antes el prestador (#387).
"""
import logging
import re
from hashlib import sha256
import json
from types import SimpleNamespace
from uuid import uuid4, uuid5

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.response import Response

from apps.common import _sha256_archivo, _tipo_archivo, _validar_archivo_clinico
from . import models as m
from .autorizaciones import _clave, _evento, _reintento, _texto, efectos_solicitud
from .cobertura import regla_aplicable
from .permisos import puede_cargar_manual, puede_consultar_prescripciones, puede_resolver_autorizaciones
from .prescripciones_autorizacion import TIPOS as TIPOS_ARCHIVO, almacenamiento
from .validaciones_autorizacion import afiliacion_a_fecha

log = logging.getLogger(__name__)
CIE10 = re.compile(r"^[A-Z][0-9]{2}(\.?[0-9A-Z]{1,4})?$")
MAX_PRESTACIONES = 20
MAX_ADJUNTOS = 10


def puede_operar_ticket(usuario, ticket):
    """Mesa de Entradas o quien opera el área del ticket, con carga en el financiador.

    El superusuario y plataforma no cargan pedidos: igual que la solicitud manual,
    hace falta una membresía operativa real del financiador.
    """
    from apps.ticketera.models import Ticket
    from apps.ticketera.permisos import alcance_de_ticket

    if not ticket.financiador_id or not puede_cargar_manual(usuario, ticket.financiador_id):
        return False
    alcance = alcance_de_ticket(usuario, ticket)
    return bool(alcance and ticket.estado != Ticket.Estado.SOLUCIONADO
                and (alcance.carga_por_terceros or alcance.opera_area(ticket.area_id)))


def requerir_operar_ticket(usuario, ticket):
    from apps.ticketera.models import Ticket

    if ticket.estado == Ticket.Estado.SOLUCIONADO and puede_cargar_manual(usuario, ticket.financiador_id):
        raise ValidationError("El ticket está solucionado: abrí uno nuevo para un pedido de autorización.")
    if not puede_operar_ticket(usuario, ticket):
        raise PermissionDenied("Sólo Mesa de Entradas o el área del ticket cargan pedidos de autorización en un ticket abierto.")


def puede_descargar_adjunto(usuario, adjunto, financiador_id):
    """Indicación médica y documentación son clínicas: sólo Auditoría Médica.

    El oficio de amparo es administrativo: también quien resuelve autorizaciones
    o quien opera el ticket. #383 amplía la lectura clínica a otras áreas.
    """
    if puede_consultar_prescripciones(usuario, financiador_id):
        return True
    if adjunto.tipo in m.AdjuntoPedidoAutorizacion.CLINICOS:
        return False
    return puede_resolver_autorizaciones(usuario, financiador_id) or puede_operar_ticket(usuario, adjunto.pedido.ticket)


def _archivo(archivo):
    if _tipo_archivo(archivo) not in TIPOS_ARCHIVO:
        raise ValidationError("Los adjuntos deben ser PDF o imágenes JPEG, PNG o WebP.")
    validacion = _validar_archivo_clinico(archivo, archivo.name)
    if isinstance(validacion, Response):
        raise ValidationError(str(validacion.data["detail"]))
    tipo, extension, tamano = validacion
    return {"content_type": tipo, "extension": extension, "tamano": tamano, "sha256": _sha256_archivo(archivo),
            "nombre": (archivo.name or "adjunto")[-255:]}


def _preparar_adjuntos(adjuntos):
    tipos = dict(m.AdjuntoPedidoAutorizacion.TIPOS)
    if len(adjuntos) > MAX_ADJUNTOS:
        raise ValidationError(f"Adjuntá hasta {MAX_ADJUNTOS} documentos por vez.")
    preparados = []
    for tipo, archivo in adjuntos:
        if tipo not in tipos:
            raise ValidationError("Tipo de adjunto inválido.")
        preparados.append((tipo, archivo, _archivo(archivo)))
    return preparados


class _Guardados:
    """Archivos escritos en el almacenamiento privado; se borran si la transacción falla."""

    def __init__(self):
        self.rutas = []

    def guardar(self, pedido, usuario, preparados):
        storage = almacenamiento()
        for tipo, archivo, datos in preparados:
            ruta = storage.save(f"pedidos/{uuid4().hex}{datos['extension']}", archivo)
            self.rutas.append(ruta)
            m.AdjuntoPedidoAutorizacion.objects.create(pedido=pedido, tipo=tipo, ruta=ruta, creado_por=usuario, **datos)

    def limpiar(self):
        storage = almacenamiento()
        for ruta in self.rutas:
            try:
                storage.delete(ruta)
            except Exception:
                log.error("No se pudo limpiar un adjunto de un pedido de autorización fallido.")


def _prestaciones(prestaciones, afiliado):
    if not isinstance(prestaciones, list) or not 1 <= len(prestaciones) <= MAX_PRESTACIONES:
        raise ValidationError(f"Indicá entre 1 y {MAX_PRESTACIONES} prestaciones.")
    vistas, resultado = set(), []
    hoy, ahora = timezone.localdate(), timezone.now()
    for item in prestaciones:
        comun, cantidad = item.get("comun"), item.get("cantidad")
        if not isinstance(cantidad, int) or isinstance(cantidad, bool) or not 1 <= cantidad <= 100000:
            raise ValidationError("Cada prestación necesita una cantidad entre 1 y 100.000.")
        if comun.pk in vistas:
            raise ValidationError(f"La prestación {comun.codigo} está repetida en el pedido.")
        vistas.add(comun.pk)
        if not comun.activo:
            raise ValidationError(f"La prestación {comun.codigo} no está activa.")
        regla = regla_aplicable(SimpleNamespace(afiliado=afiliado, plan_id=afiliado.plan_id), comun, hoy, ahora)
        if not regla or not regla.requiere_autorizacion:
            raise ValidationError(f"La prestación {comun.codigo} · {comun.nombre} no requiere autorización para el plan del afiliado: no se abre solicitud.")
        resultado.append((comun, cantidad))
    return resultado


def _clave_hija(clave, indice):
    return uuid5(clave, f"prestacion:{indice}")


@transaction.atomic
def solicitar_desde_ticket(*, ticket, afiliado, usuario, tipo_pedido, fecha_solicitud, medico_solicitante, matricula,
                           prestaciones, clave, justificacion="", diagnostico_cie10="", prestador_propuesto=None,
                           prestador_propuesto_texto="", alerta="ninguna", amparo_limite=None, adjuntos=(), fecha_indicacion=None):
    """Crea el pedido y una solicitud pendiente por prestación, sin prestador.

    `prestaciones`: lista de `{"comun": PrestacionComun, "cantidad": int}`.
    `adjuntos`: lista de `(tipo, archivo)`. Reintentar con la misma clave y los
    mismos datos devuelve el pedido ya creado.
    """
    from apps.ticketera.models import Ticket

    ticket = Ticket.objects.select_for_update().get(pk=ticket.pk)
    requerir_operar_ticket(usuario, ticket)
    clave = _clave(clave)
    if tipo_pedido not in dict(m.PedidoAutorizacion.TIPOS):
        raise ValidationError("Elegí un tipo de pedido válido.")
    if alerta not in dict(m.PedidoAutorizacion.ALERTAS):
        raise ValidationError("Elegí una alerta válida.")
    medico_solicitante = _texto(medico_solicitante, 160, "el médico solicitante")
    matricula = _texto(matricula, 40, "la matrícula del médico")
    diagnostico_cie10 = (diagnostico_cie10 or "").strip().upper()
    if diagnostico_cie10 and not CIE10.match(diagnostico_cie10):
        raise ValidationError("El diagnóstico debe ser un código CIE-10 (por ejemplo, M54.5).")
    prestador_propuesto_texto = (prestador_propuesto_texto or "").strip()
    if len(prestador_propuesto_texto) > 160:
        raise ValidationError("El prestador propuesto admite hasta 160 caracteres.")
    if not fecha_solicitud or fecha_solicitud > timezone.localdate():
        raise ValidationError("La fecha de solicitud no puede ser futura.")
    if fecha_indicacion and fecha_indicacion > timezone.localdate():
        raise ValidationError("La fecha de la indicación no puede ser futura.")
    if fecha_indicacion and fecha_indicacion > fecha_solicitud:
        raise ValidationError("La fecha de la indicación no puede ser posterior a la fecha de solicitud.")
    justificacion = (justificacion or "").strip() or f"Pedido cargado desde el ticket {ticket.codigo}"
    justificacion = _texto(justificacion, 1000, "una observación del pedido")
    preparados = _preparar_adjuntos(list(adjuntos))
    oficios = sum(1 for tipo, _, _ in preparados if tipo == "oficio_amparo")
    if alerta == "amparo" and (not amparo_limite or not oficios):
        raise ValidationError("El amparo requiere fecha límite y oficio adjunto.")
    if alerta != "amparo" and (amparo_limite or oficios):
        raise ValidationError("La fecha límite y el oficio corresponden sólo a un amparo.")
    peticion = {
        "ticket": ticket.pk, "afiliado": afiliado.pk, "tipo": tipo_pedido, "fecha_solicitud": str(fecha_solicitud),
        # Como en `resolver`, el evento administrativo no copia datos clínicos: sólo su huella.
        "huella_clinica": sha256(json.dumps([medico_solicitante, matricula, diagnostico_cie10]).encode()).hexdigest(),
        "prestador_propuesto": getattr(prestador_propuesto, "pk", None), "prestador_texto": prestador_propuesto_texto,
        "alerta": alerta, "amparo_limite": str(amparo_limite) if amparo_limite else None,
        "fecha_indicacion": str(fecha_indicacion) if fecha_indicacion else None, "justificacion": justificacion,
        "prestaciones": [[getattr(p.get("comun"), "pk", None), p.get("cantidad")] for p in prestaciones],
        # La huella vincula la clave a los archivos sin copiar su contenido al evento.
        "adjuntos": sha256(json.dumps(sorted([t, d["sha256"]] for t, _, d in preparados)).encode()).hexdigest(),
    }
    previo = _reintento(_clave_hija(clave, 0), usuario, "solicitar_ticket", peticion)
    if previo:
        return previo.pedido
    afiliado = m.Afiliado.objects.select_for_update().get(pk=afiliado.pk)
    # #386: la vigencia se evalúa a la fecha de solicitud (fin de cobertura por baja, #321; trámite, R5).
    if afiliado.financiador_id != ticket.financiador_id or not afiliacion_a_fecha(afiliado, fecha_solicitud)[0]:
        raise ValidationError("La afiliación no está vigente en este financiador.")
    items = _prestaciones(prestaciones, afiliado)
    abiertas = m.SolicitudAutorizacion.objects.filter(
        origen="ticket", afiliado=afiliado, comun__in=[c for c, _ in items], estado__in=m.SolicitudAutorizacion.ABIERTAS,
    ).select_related("comun").first()
    if abiertas:
        raise ValidationError(f"Ya hay una solicitud abierta de {abiertas.comun.codigo} para este afiliado.")
    guardados = _Guardados()
    try:
        with transaction.atomic():
            pedido = m.PedidoAutorizacion.objects.create(
                financiador_id=ticket.financiador_id, ticket=ticket, afiliado=afiliado, tipo=tipo_pedido,
                fecha_solicitud=fecha_solicitud, medico_solicitante=medico_solicitante, matricula=matricula,
                diagnostico_cie10=diagnostico_cie10, prestador_propuesto=prestador_propuesto,
                prestador_propuesto_texto=prestador_propuesto_texto, alerta=alerta, amparo_limite=amparo_limite,
                fecha_indicacion=fecha_indicacion, creado_por=usuario,
            )
            guardados.guardar(pedido, usuario, preparados)
            for indice, (comun, cantidad) in enumerate(items):
                obj = m.SolicitudAutorizacion.objects.create(
                    origen="ticket", pedido=pedido, financiador_id=ticket.financiador_id, afiliado=afiliado,
                    comun=comun, cantidad_solicitada=cantidad, justificacion=justificacion,
                    urgente=alerta != "ninguna", amparo_limite=amparo_limite, creado_por=usuario,
                )
                _evento(obj, usuario, _clave_hija(clave, indice), "solicitar_ticket", "", justificacion, peticion)
                efectos_solicitud(obj, usuario)
    except IntegrityError as error:
        guardados.limpiar()
        # Carga simultánea: la restricción parcial deja una sola solicitud abierta por prestación.
        raise ValidationError("Ya hay una solicitud abierta de esa prestación para este afiliado.") from error
    except Exception:
        guardados.limpiar()
        raise
    return pedido


@transaction.atomic
def agregar_adjuntos(*, solicitud, usuario, adjuntos):
    """Mesa de Entradas completa la documentación de un pedido abierto."""
    # PostgreSQL no admite FOR UPDATE sobre el lado nullable de un join: se bloquea
    # sólo la solicitud y el pedido se lee aparte.
    obj = m.SolicitudAutorizacion.objects.select_for_update().get(pk=solicitud.pk)
    if obj.origen != "ticket":
        raise ValidationError("Sólo los pedidos cargados desde un ticket reciben adjuntos por esta vía.")
    requerir_operar_ticket(usuario, obj.pedido.ticket)
    if obj.estado not in obj.ABIERTAS:
        raise ValidationError("Sólo se completa la documentación de una solicitud pendiente u observada.")
    preparados = _preparar_adjuntos(list(adjuntos))
    if not preparados:
        raise ValidationError("Adjuntá al menos un documento.")
    if any(tipo == "oficio_amparo" for tipo, _, _ in preparados) and obj.pedido.alerta != "amparo":
        raise ValidationError("El oficio corresponde sólo a un amparo.")
    guardados = _Guardados()
    try:
        with transaction.atomic():
            guardados.guardar(obj.pedido, usuario, preparados)
    except Exception:
        guardados.limpiar()
        raise
    from .services import auditar
    auditar(usuario, "autorizacion_adjuntar", obj.pk, financiador=obj.financiador, motivo="Documentación agregada al pedido")
    return obj.pedido
