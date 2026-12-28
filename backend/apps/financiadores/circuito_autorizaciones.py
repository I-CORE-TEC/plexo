"""Circuito entre áreas de una solicitud de autorización (#383, F2 y R9–R14).

Auditoría Administrativa es dueña de la solicitud: la deriva y la cierra. Las
áreas profesionales dictaminan y Gerencia resuelve lo que le derivan. La
aprobación (estado `aprobada`) ocurre sólo al cerrar. Cada paso usa la misma
revisión, clave de reintento y bloqueo que `autorizaciones.resolver`.

Medicamentos, prótesis y órtesis (#389, F5 y R18) van siempre a Auditoría Médica,
que al autorizar carga el pedido de compra con recupero y marca de Gerencia. Con la
marca pasan por Gerencia; el caso de compra se crea al cerrar.
"""
import json
from hashlib import sha256

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.simulacion.contexto import autor_real
from . import autorizaciones as a, compras, models as m, validaciones_autorizacion as v
from .etapas import AREAS_PROFESIONALES, entrar_etapa, motivos_rechazo
from .padron import RevisionObsoleta
from .permisos import requerir_actuar_area

E = m.EtapaAutorizacion
DESTINOS_DERIVAR = (E.ADMINISTRATIVA, *AREAS_PROFESIONALES, E.GERENCIA)
ORIGENES_DERIVAR = (E.INGRESADA, E.ADMINISTRATIVA, E.CIERRE)
DECISIONES_DICTAMEN = ("autorizar", "observar", "rechazar", "derivar_gerencia", "integracion")
# R9: medicamentos de alto costo, prótesis y órtesis siempre a Auditoría Médica.
DESTINOS_COMPRA = (E.ADMINISTRATIVA, E.MEDICA)
MENSAJE_SOLO_MEDICA = "Los medicamentos, prótesis y órtesis se derivan siempre a Auditoría Médica."


def es_compra(obj):
    return bool(obj.comun.tipo_producto_compra)


def dictamen_con_compra(obj, hasta=None):
    """Último «autorizar» de Auditoría Médica con su pedido de compra (anterior a `hasta`)."""
    qs = obj.dictamenes.filter(decision="autorizar", compra__isnull=False)
    if hasta is not None:
        qs = qs.filter(pk__lt=hasta.pk)
    return qs.order_by("-pk").first()


def _huella_compra(compra, archivos):
    """La clave de reintento se ata al pedido sin copiar datos clínicos en el evento."""
    canonica = json.dumps([compra, archivos], sort_keys=True, separators=(",", ":"), default=str)
    return sha256(canonica.encode()).hexdigest()


def derivo_a_gerencia(obj, usuario):
    """Separación de funciones (R12). En simulación la autoría queda a nombre del superusuario real."""
    return obj.derivo_gerencia_por_id is not None and obj.derivo_gerencia_por_id in {usuario.pk, autor_real(usuario).pk}


def _inicio(solicitud, usuario, area, accion, clave, peticion, revision):
    """Permiso, bloqueo, reintento exacto y revisión vigente, en ese orden."""
    requerir_actuar_area(usuario, solicitud.financiador_id, area)
    obj = a.bloquear_solicitud(solicitud)
    requerir_actuar_area(usuario, obj.financiador_id, area)
    previo = a._reintento(clave, usuario, accion, peticion, obj)
    if previo:
        return obj, previo
    if obj.revision != revision:
        raise RevisionObsoleta("La solicitud cambió. Actualizá la pantalla antes de continuar.")
    if obj.estado != "pendiente":
        raise ValidationError("Sólo se mueve una solicitud pendiente. Su historia se conserva.")
    return obj, None


def _motivo_rechazo(obj, texto, obligatorio=True):
    """El motivo se guarda como texto: un cambio posterior de la lista no altera el dictamen."""
    if not texto and not obligatorio:
        return ""
    if texto not in motivos_rechazo(obj.financiador_id):
        raise ValidationError("Elegí un motivo de rechazo de la lista.")
    return texto


def _fecha(valor):
    return str(valor) if valor else None


@transaction.atomic
def derivar(*, solicitud, usuario, revision, area, motivo, clave, motivo_advertencia=""):
    """Auditoría Administrativa pasa la solicitud a un área (R9) o la devuelve desde el cierre."""
    clave, motivo = a._clave(clave), a._texto(motivo, 255, "un motivo de derivación")
    peticion = {"revision": revision, "area": area, "motivo": motivo}
    motivo_advertencia = (motivo_advertencia or "").strip()
    if motivo_advertencia:
        peticion["motivo_advertencia"] = a._texto(motivo_advertencia, 255, "el motivo para seguir con advertencias")
    obj, previo = _inicio(solicitud, usuario, E.ADMINISTRATIVA, "derivar", clave, peticion, revision)
    if previo:
        return previo
    if obj.etapa not in ORIGENES_DERIVAR:
        raise ValidationError(f"La solicitud está en {obj.get_etapa_display()}: el área debe dictaminar antes.")
    if area not in DESTINOS_DERIVAR or area == obj.etapa:
        raise ValidationError("Elegí un área de destino distinta de la actual.")
    if es_compra(obj) and area not in DESTINOS_COMPRA:
        raise ValidationError(MENSAJE_SOLO_MEDICA)
    if area in AREAS_PROFESIONALES:
        # #386 (S2): las validaciones advierten; capitada sin rechazo conformado sólo avanza por Gerencia (R7).
        advertencias = v.exigir_motivo(obj, motivo_advertencia)
        if advertencias:
            peticion = {**peticion, "advertencias": advertencias}
    etapa_anterior = obj.etapa
    campos = entrar_etapa(obj, area)
    if area == E.GERENCIA:
        obj.derivo_gerencia_por = usuario
        campos.append("derivo_gerencia_por")
    obj.revision += 1
    obj.save(update_fields=[*campos, "revision", "actualizado"])
    a._evento(obj, usuario, clave, "derivar", obj.estado, motivo, peticion, etapa_anterior=etapa_anterior)
    return obj


@transaction.atomic
def dictaminar(*, solicitud, usuario, revision, decision, motivo, clave, cantidad_aprobada=None,
               vigencia_desde=None, vigencia_hasta=None, motivo_rechazo="", compra=None, carga_compra=None):
    """Dictamen del área profesional (R11). Nunca aprueba: autorizar deja la solicitud «En cierre».

    Para medicamentos, prótesis y órtesis, autorizar exige el pedido de compra (R18) y,
    con la marca de Gerencia, pasa por Gerencia antes del cierre (#389).
    """
    clave, motivo = a._clave(clave), a._texto(motivo, 255, "un motivo")
    area = solicitud.etapa
    if area not in AREAS_PROFESIONALES:
        # Un reintento exacto llega con la solicitud ya movida: el área es la del dictamen original.
        previo = m.EventoAutorizacion.objects.filter(clave=clave, accion="dictaminar", solicitud=solicitud).first()
        area = previo.etapa_anterior if previo else area
    if area not in AREAS_PROFESIONALES:
        raise ValidationError("Sólo dictamina el área profesional que tiene la solicitud.")
    peticion = {"revision": revision, "decision": decision, "motivo": motivo, "motivo_rechazo": motivo_rechazo or "",
                "cantidad_aprobada": cantidad_aprobada, "vigencia_desde": _fecha(vigencia_desde), "vigencia_hasta": _fecha(vigencia_hasta)}
    archivos = carga_compra.huella if carga_compra else {}
    if compra is not None or archivos:
        peticion["huella_compra"] = _huella_compra(compra, archivos)
    obj, previo = _inicio(solicitud, usuario, area, "dictaminar", clave, peticion, revision)
    if previo:
        return previo
    if obj.etapa != area:
        raise RevisionObsoleta("La solicitud cambió de área. Actualizá la pantalla.")
    a.validar_plazo_respuesta(obj)
    if decision not in DECISIONES_DICTAMEN:
        raise ValidationError("Elegí autorizar, observar, rechazar o derivar a Gerencia.")
    if decision == "integracion" and area != E.SERVICIO_SOCIAL:
        raise ValidationError("Sólo Servicio Social deriva a Integración.")
    if (compra is not None or archivos) and (decision != "autorizar" or not es_compra(obj)):
        raise ValidationError("El pedido de compra acompaña sólo a la autorización de un medicamento, prótesis u órtesis.")
    if decision == "derivar_gerencia" and es_compra(obj):
        raise ValidationError("Para medicamentos, prótesis y órtesis, autorizá con la marca de Gerencia.")
    pedido_compra = None
    if decision == "autorizar":
        a.validar_cantidad_vigencia(obj, cantidad_aprobada, vigencia_desde, vigencia_hasta)
        if es_compra(obj):
            if not isinstance(compra, dict):
                raise ValidationError("Completá los datos del pedido de compra e indicá si tiene recupero.")
            pedido, periodos = compras.validar_pedido(obj, usuario, compra, archivos, vigencia_desde, vigencia_hasta, cantidad_aprobada)
            pedido_compra = compras.pedido_para_dictamen(pedido, periodos, carga_compra)
    elif cantidad_aprobada is not None or vigencia_desde or vigencia_hasta:
        raise ValidationError("La cantidad y vigencia corresponden únicamente a autorizar.")
    if decision == "rechazar":
        motivo_rechazo = _motivo_rechazo(obj, motivo_rechazo)
    elif motivo_rechazo:
        raise ValidationError("El motivo de rechazo corresponde únicamente a rechazar.")
    m.DictamenAutorizacion.objects.create(
        solicitud=obj, area=area, decision=decision, cantidad=cantidad_aprobada if decision == "autorizar" else None,
        vigencia_desde=vigencia_desde if decision == "autorizar" else None,
        vigencia_hasta=vigencia_hasta if decision == "autorizar" else None,
        motivo_rechazo=motivo_rechazo, motivo=motivo, compra=pedido_compra, revision=obj.revision, usuario=usuario,
    )
    anterior, campos = obj.estado, ["revision", "actualizado"]
    if decision == "observar":
        obj.estado, obj.etapa_observo, obj.plazo_etapa = "observada", area, None
        campos += ["estado", "etapa_observo", "plazo_etapa"]
    elif decision == "derivar_gerencia" or (pedido_compra and pedido_compra["pedido"].get("requiere_gerencia")):
        campos += entrar_etapa(obj, E.GERENCIA)
        obj.derivo_gerencia_por = usuario
        campos.append("derivo_gerencia_por")
    else:
        campos += entrar_etapa(obj, E.CIERRE)
    obj.revision += 1
    obj.save(update_fields=campos)
    a._evento(obj, usuario, clave, "dictaminar", anterior, motivo, peticion, etapa_anterior=area)
    return obj


@transaction.atomic
def resolver_gerencia(*, solicitud, usuario, revision, decision, motivo, clave, cantidad_aprobada=None,
                      vigencia_desde=None, vigencia_hasta=None, motivo_rechazo=""):
    """Gerencia autoriza o rechaza con motivo (R12); vuelve a Administrativa para el cierre."""
    clave, motivo = a._clave(clave), a._texto(motivo, 255, "un motivo")
    peticion = {"revision": revision, "decision": decision, "motivo": motivo, "motivo_rechazo": motivo_rechazo or "",
                "cantidad_aprobada": cantidad_aprobada, "vigencia_desde": _fecha(vigencia_desde), "vigencia_hasta": _fecha(vigencia_hasta)}
    obj, previo = _inicio(solicitud, usuario, E.GERENCIA, "resolver_gerencia", clave, peticion, revision)
    if previo:
        return previo
    if obj.etapa != E.GERENCIA:
        raise ValidationError("La solicitud no está en Gerencia.")
    if derivo_a_gerencia(obj, usuario):
        raise PermissionDenied("Quien derivó la solicitud a Gerencia no puede resolverla como Gerencia.")
    a.validar_plazo_respuesta(obj)
    if decision not in ("autorizar", "rechazar"):
        raise ValidationError("Gerencia autoriza o rechaza.")
    if decision == "autorizar":
        a.validar_cantidad_vigencia(obj, cantidad_aprobada, vigencia_desde, vigencia_hasta)
        if es_compra(obj):
            medico = dictamen_con_compra(obj)
            if not medico:
                raise ValidationError("Falta el pedido de compra de Auditoría Médica. Devolvé la solicitud al área.")
            if (medico.cantidad, medico.vigencia_desde, medico.vigencia_hasta) != (cantidad_aprobada, vigencia_desde, vigencia_hasta):
                raise ValidationError("Gerencia aprueba la cantidad y vigencia de Auditoría Médica. Para cambiarlas, rechazá o devolvé al área.")
        if motivo_rechazo:
            raise ValidationError("El motivo de rechazo corresponde únicamente a rechazar.")
    elif cantidad_aprobada is not None or vigencia_desde or vigencia_hasta:
        raise ValidationError("La cantidad y vigencia corresponden únicamente a autorizar.")
    else:
        motivo_rechazo = _motivo_rechazo(obj, motivo_rechazo, obligatorio=False)
    autoriza = decision == "autorizar"
    m.DictamenAutorizacion.objects.create(
        solicitud=obj, area=E.GERENCIA, decision=decision, cantidad=cantidad_aprobada if autoriza else None,
        vigencia_desde=vigencia_desde if autoriza else None, vigencia_hasta=vigencia_hasta if autoriza else None,
        motivo_rechazo=motivo_rechazo, motivo=motivo, revision=obj.revision, usuario=usuario,
    )
    campos = entrar_etapa(obj, E.CIERRE)
    obj.revision += 1
    obj.save(update_fields=[*campos, "revision", "actualizado"])
    a._evento(obj, usuario, clave, "resolver_gerencia", obj.estado, motivo, peticion, etapa_anterior=E.GERENCIA)
    return obj


@transaction.atomic
def cerrar(*, solicitud, usuario, revision, motivo, clave, numero_externo=""):
    """Auditoría Administrativa cierra aplicando el último dictamen (R14)."""
    clave, motivo = a._clave(clave), a._texto(motivo, 255, "un motivo de cierre")
    if len(numero_externo) > 120:
        raise ValidationError("El número externo excede el límite permitido.")
    peticion = {"revision": revision, "motivo": motivo, "numero_externo": numero_externo.strip()}
    obj, previo = _inicio(solicitud, usuario, E.ADMINISTRATIVA, "cerrar", clave, peticion, revision)
    if previo:
        return previo
    if obj.etapa != E.CIERRE:
        raise ValidationError("Sólo se cierra una solicitud «En cierre».")
    dictamen = obj.dictamenes.exclude(decision__in=("observar", "derivar_gerencia")).order_by("-pk").first()
    if not dictamen:
        raise ValidationError("La solicitud no tiene un dictamen para cerrar.")
    compra = None
    if dictamen.decision == "autorizar" and es_compra(obj):
        medico = dictamen if dictamen.compra is not None else dictamen_con_compra(obj, hasta=dictamen)
        if not medico:
            raise ValidationError("Falta el pedido de compra de Auditoría Médica. Devolvé la solicitud al área.")
        compra = medico.compra
    if dictamen.decision == "autorizar":
        if not obj.institucion_id or not obj.convenio_id:
            # #384: la solicitud desde un ticket nace sin prestador; se elige antes de aprobar (#387).
            raise ValidationError("Elegí el prestador antes de aprobar la solicitud.")
        a.validar_plazo_respuesta(obj)
        if obj.origen == "manual" and dictamen.vigencia_desde < timezone.localdate():
            raise ValidationError("La vigencia dictaminada ya comenzó: la autorización manual sólo cubre prestaciones futuras. Devolvé la solicitud al área.")
        obj.estado = "aprobada"
        obj.cantidad_aprobada = dictamen.cantidad
        obj.vigencia_desde, obj.vigencia_hasta = dictamen.vigencia_desde, dictamen.vigencia_hasta
        obj.evidencia = f"Dictamen de {dictamen.get_area_display()}: {dictamen.motivo}"[:1000]
    elif dictamen.decision == "rechazar":
        obj.estado = "rechazada"
    else:
        obj.estado = "anulada"
    obj.cierre = m.CierreAutorizacion.DERIVADA_INTEGRACION if dictamen.decision == "integracion" else a.resultado_cierre(obj)
    obj.revision += 1
    obj.motivo_resolucion, obj.numero_externo = motivo, numero_externo.strip()
    obj.resuelto_por, obj.resuelto_en, obj.plazo_etapa = usuario, timezone.now(), None
    obj.save()
    a._evento(obj, usuario, clave, "cerrar", "pendiente", motivo, peticion, etapa_anterior=E.CIERRE)
    a.efectos_resolucion(obj, usuario)
    if compra is not None and obj.estado == "aprobada":
        # F5: Compras consigue el producto desde el caso «Por cotizar».
        compras.crear_casos_dictaminados(obj, usuario, compra)
    return obj
