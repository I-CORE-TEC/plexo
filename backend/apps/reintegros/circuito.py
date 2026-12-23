"""Transiciones de un reintegro. Es el único lugar que cambia su estado."""
import hashlib
import json

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from apps.portal.models import CuentaPaciente

from . import archivos, avisos, documento, reglas
from .models import Area, AutorizacionReintegro, Estado, EvaluacionMedica, EventoReintegro, Reintegro
from .permisos import areas_accion, obtener

AREA_DE_ESTADO = {
    Estado.MESA: Area.MESA,
    Estado.ADMINISTRATIVA: Area.ADMINISTRATIVA,
    Estado.MEDICA: Area.MEDICA,
    Estado.GERENCIA: Area.GERENCIA,
    Estado.AUTORIZAR: Area.AUTORIZACION,
    Estado.LIQUIDACION: Area.LIQUIDACION,
}
PROPIAS = {
    Estado.MESA: ("pasar_auditoria",),
    Estado.ADMINISTRATIVA: ("guardar_fiscal", "aprobar", "derivar"),
    Estado.MEDICA: ("dictaminar",),
    Estado.GERENCIA: ("devolver",),
    Estado.AUTORIZAR: ("autorizar",),
    Estado.LIQUIDACION: ("cerrar_liquidacion",),
}
COMUNES = ("pedir_documentacion", "rechazar")
CAMPOS_FISCALES = ("cuit_emisor", "punto_venta", "numero_comprobante", "cae", "importe_fiscal", "cbu")


class Conflicto(APIException):
    status_code = 409
    default_code = "conflicto"


def acciones_de(reintegro, areas):
    """Acciones que las `areas` de una persona pueden hacer ahora."""
    area = AREA_DE_ESTADO.get(reintegro.estado)
    return [*PROPIAS[reintegro.estado], *COMUNES] if area in areas else []


def huella(datos):
    return hashlib.sha256(json.dumps(datos, sort_keys=True, default=str).encode()).hexdigest()


def huella_archivo(archivo):
    resumen = hashlib.sha256()
    for parte in archivo.chunks():
        resumen.update(parte)
    archivo.seek(0)
    return resumen.hexdigest()


def vigentes(adjuntos):
    """El último archivo de cada documento. Los «otros» conviven, salvo los ilegibles ya reemplazados."""
    ultimos, otros = {}, []
    for adjunto in adjuntos:
        if adjunto.clave == reglas.OTRO:
            otros.append(adjunto)
        else:
            ultimos[adjunto.clave] = adjunto
    return [*ultimos.values(), *_sin_reemplazados(otros)]


def _sin_reemplazados(otros):
    """Cada «otro» nuevo reemplaza a uno que ya estaba marcado ilegible cuando llegó."""
    quedan = []
    for nuevo in otros:
        ilegible = next((
            a for a in quedan
            if a.evento_id != nuevo.evento_id and a.legible is False and a.controlado_en < nuevo.evento.creado), None)
        if ilegible:
            quedan.remove(ilegible)
        quedan.append(nuevo)
    return quedan


def _repetido(reintegro, clave, firma):
    previo = reintegro.historial.filter(clave=clave).first()
    if previo and previo.huella != firma:
        raise Conflicto("Esta operación ya se usó con otros datos.")
    return previo is not None


def _mover(reintegro, destino, *, accion, clave, firma, area="", usuario=None, cuenta=None, motivo="", documentos=()):
    anterior = reintegro.estado
    reintegro.estado = destino
    reintegro.revision += 1
    reintegro.save()
    evento = EventoReintegro.objects.create(
        reintegro=reintegro, clave=clave, huella=firma, usuario=usuario, cuenta=cuenta, area=area, accion=accion,
        estado_anterior=anterior, estado_resultante=destino, motivo=motivo, documentos=list(documentos),
    )
    avisos.programar(evento)
    return evento


# --- Afiliado ---------------------------------------------------------------

def presentar(*, cuenta, afiliacion, clave_envio, datos, adjuntos):
    """`adjuntos`: lista de (clave, nombre del documento, archivo, validado)."""
    firma = huella([afiliacion.pk, datos, sorted((c, d, huella_archivo(a)) for c, d, a, _ in adjuntos)])
    with archivos.guardado() as guardar, transaction.atomic():
        # Serializa los envíos de la misma cuenta: el reintento encuentra el trámite.
        CuentaPaciente.objects.select_for_update().get(pk=cuenta.pk)
        previo = Reintegro.objects.filter(cuenta=cuenta, clave_envio=clave_envio).first()
        if previo:
            if previo.huella_envio != firma:
                raise Conflicto("Este envío ya se usó para otra solicitud.")
            return previo, False
        reintegro = Reintegro.objects.create(
            financiador_id=afiliacion.financiador_id, afiliado=afiliacion, cuenta=cuenta,
            clave_envio=clave_envio, huella_envio=firma,
            afiliado_nombre=afiliacion.nombre, afiliado_numero=afiliacion.numero,
            afiliado_documento=afiliacion.documento, plan_nombre=afiliacion.plan.nombre if afiliacion.plan_id else "",
            terminos_version=reglas.TERMINOS_VERSION, terminos_aceptados_en=timezone.now(), **datos,
        )
        evento = EventoReintegro.objects.create(
            reintegro=reintegro, clave=clave_envio, huella=firma, cuenta=cuenta, accion="presentar",
            estado_resultante=reintegro.estado,
        )
        for clave, nombre, archivo, validado in adjuntos:
            guardar(evento, clave, nombre, archivo, validado)
        return reintegro, True


def pedido_abierto(reintegro):
    if reintegro.estado != Estado.DOCUMENTACION:
        return None
    return reintegro.historial.filter(accion="pedir_documentacion").last()


def area_que_pidio(evento):
    """Área cuyo pedido contesta este envío; nada si es la presentación."""
    if evento.accion != "responder":
        return None
    return evento.reintegro.historial.filter(accion="pedir_documentacion", pk__lt=evento.pk).last().area


def responder(*, cuenta, reintegro_id, clave, comentario, adjuntos):
    firma = huella(["responder", comentario, sorted((c, d, huella_archivo(a)) for c, d, a, _ in adjuntos)])
    with archivos.guardado() as guardar, transaction.atomic():
        reintegro = obtener(
            Reintegro.objects.select_for_update(of=("self",)).filter(cuenta=cuenta), pk=reintegro_id)
        if _repetido(reintegro, clave, firma):
            return reintegro
        pedido = pedido_abierto(reintegro)
        if pedido is None:
            raise Conflicto("Este trámite no tiene un pedido de documentación abierto.")
        recibidos = {c for c, *_ in adjuntos}
        sobran = recibidos - set(pedido.documentos)
        if sobran:
            raise ValidationError({c: ["No pedimos este documento."] for c in sorted(sobran)})
        faltan = [c for c in pedido.documentos if c not in recibidos]
        if faltan:
            raise ValidationError({c: ["Adjuntá este documento."] for c in faltan})
        destino, reintegro.estado_retorno = reintegro.estado_retorno, ""
        if destino in (Estado.AUTORIZAR, Estado.LIQUIDACION) and recibidos & set(reglas.DOCUMENTOS_FISCALES):
            destino = Estado.ADMINISTRATIVA
        # Los datos cargados eran del documento anterior: nadie puede aprobar ni pagar con ellos.
        for documento in recibidos:
            for campo in reglas.DOCUMENTOS_FISCALES.get(documento, ()):
                setattr(reintegro, campo, None if campo == "importe_fiscal" else "")
        evento = _mover(reintegro, destino, accion="responder", clave=clave, firma=firma, cuenta=cuenta, motivo=comentario)
        for c, nombre, archivo, validado in adjuntos:
            guardar(evento, c, nombre, archivo, validado)
        return reintegro


# --- Obra social ------------------------------------------------------------

def controlar(*, usuario, reintegro_id, financiador_id, adjunto_id, legible, puede_ver):
    with transaction.atomic():
        reintegro = _bloquear(financiador_id, reintegro_id)
        if AREA_DE_ESTADO.get(reintegro.estado) not in areas_accion(usuario, financiador_id):
            raise PermissionDenied("El trámite no está en un área que tengas designada.")
        adjunto = obtener(reintegro.adjuntos, "No encontramos este archivo.", pk=adjunto_id)
        if not puede_ver(adjunto):
            raise PermissionDenied("Este documento puede tener información de salud. Tu área no la necesita.")
        adjunto.legible, adjunto.controlado_por, adjunto.controlado_en = legible, usuario, timezone.now()
        adjunto.save(update_fields=["legible", "controlado_por", "controlado_en"])
        return reintegro


def _bloquear(financiador_id, reintegro_id):
    return obtener(
        Reintegro.objects.select_for_update(of=("self",)).filter(financiador_id=financiador_id), pk=reintegro_id)


def ejecutar(*, usuario, financiador_id, reintegro_id, accion, revision, clave, datos):
    firma = huella([accion, usuario.pk, datos])
    with transaction.atomic():
        reintegro = _bloquear(financiador_id, reintegro_id)
        areas = areas_accion(usuario, financiador_id)
        if _repetido(reintegro, clave, firma):
            return reintegro
        area = AREA_DE_ESTADO.get(reintegro.estado)
        if not areas:
            raise PermissionDenied("Necesitás una designación con permiso para resolver reintegros.")
        if reintegro.revision != revision:
            raise Conflicto("Otra persona actualizó el trámite. Volvé a cargarlo antes de seguir.")
        if area is None:
            raise Conflicto("El trámite no admite cambios de la obra social en este estado.")
        if accion not in acciones_de(reintegro, areas):
            raise PermissionDenied("No podés hacer esta acción en el paso actual del trámite.")
        destino, extra = _APLICAR[accion](reintegro, usuario, datos)
        _mover(reintegro, destino, accion=accion, clave=clave, firma=firma, area=area, usuario=usuario, **extra)
        return reintegro


def _exigir_leidos(reintegro):
    sin_controlar = [a.documento for a in vigentes(reintegro.adjuntos.select_related("evento")) if a.legible is not True]
    if sin_controlar:
        raise ValidationError({"adjuntos": [f"Confirmá que se lean bien: {', '.join(sin_controlar)}."]})


def _pasar_auditoria(reintegro, usuario, datos):
    _exigir_leidos(reintegro)
    return Estado.ADMINISTRATIVA, {}


def _guardar_fiscal(reintegro, usuario, datos):
    for campo in CAMPOS_FISCALES:
        setattr(reintegro, campo, datos[campo])
    return reintegro.estado, {}


def _aprobar(reintegro, usuario, datos):
    faltan = {campo: ["Completá este dato para aprobar."] for campo in CAMPOS_FISCALES if not getattr(reintegro, campo)}
    if faltan:
        raise ValidationError(faltan)
    _exigir_leidos(reintegro)
    return Estado.AUTORIZAR, {}


def _dictaminar(reintegro, usuario, datos):
    EvaluacionMedica.objects.create(reintegro=reintegro, medico=usuario, **datos)
    return Estado.ADMINISTRATIVA, {}


def _autorizar(reintegro, usuario, datos):
    _exigir_leidos(reintegro)
    AutorizacionReintegro.objects.create(
        reintegro=reintegro, autorizado_por=usuario, datos=documento.datos_de(reintegro, usuario))
    return Estado.LIQUIDACION, {}


def _cerrar(reintegro, usuario, datos):
    _exigir_leidos(reintegro)
    if datos["importe_reconocido"] > reintegro.importe_fiscal:
        raise ValidationError({"importe_reconocido": ["No puede superar el importe de la factura."]})
    reintegro.importe_reconocido = datos["importe_reconocido"]
    reintegro.observacion_liquidacion = datos["observacion"]
    return Estado.TESORERIA, {}


def _pedir(reintegro, usuario, datos):
    reintegro.estado_retorno = reintegro.estado
    return Estado.DOCUMENTACION, {"motivo": datos["motivo"], "documentos": datos["documentos"]}


_APLICAR = {
    "pasar_auditoria": _pasar_auditoria,
    "guardar_fiscal": _guardar_fiscal,
    "aprobar": _aprobar,
    "derivar": lambda r, u, d: (Estado(d["destino"]), {"motivo": d["motivo"]}),
    "dictaminar": _dictaminar,
    "devolver": lambda r, u, d: (Estado.ADMINISTRATIVA, {"motivo": d["motivo"]}),
    "autorizar": _autorizar,
    "cerrar_liquidacion": _cerrar,
    "pedir_documentacion": _pedir,
    "rechazar": lambda r, u, d: (Estado.RECHAZADO, {"motivo": d["motivo"]}),
}
