"""Alertas informativas para Auditoría Médica."""

from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation

from django.db.models import Prefetch
from django.utils import timezone

from .configuracion import items_prestacion
from .estados import ACCIONES_DECISION, ITEM_UNICO
from .models import EventoSolicitudSurge, SolicitudSurge

CANTIDAD = "cantidad_mayor"
REPEDIDO = "autorizacion_vigente"
PROFESIONAL = "profesional_duplicado"
DISCIPLINA = "disciplina_duplicada"
VENCIDO = "certificado_vencido"
VENCE_ANTES = "certificado_vence_antes"

ETIQUETAS = {
    CANTIDAD: "Cantidad pedida mayor que la autorizada",
    REPEDIDO: "Ya existe una autorización para el período",
    PROFESIONAL: "Profesional repetido",
    DISCIPLINA: "Disciplina repetida",
    VENCIDO: "Certificado vencido",
    VENCE_ANTES: "Certificado vence antes de finalizar el período",
}


def precargar_alertas(solicitudes):
    return solicitudes.select_related("version", "requisitos").prefetch_related(
        "adjuntos", "adjuntos_reutilizados",
        Prefetch(
            "historial", queryset=EventoSolicitudSurge.objects.filter(accion__in=ACCIONES_DECISION),
            to_attr="decisiones_alerta",
        ),
    )


def _fecha(valor, defecto):
    try:
        return date.fromisoformat(valor) if isinstance(valor, str) else defecto
    except ValueError:
        return defecto


def _periodo(solicitud):
    anio = timezone.localtime(solicitud.creada_en).year
    return (
        _fecha(solicitud.respuestas.get("campo_vigente_desde"), date(anio, 1, 1)),
        _fecha(solicitud.respuestas.get("campo_vigente_hasta"), date(anio, 12, 31)),
    )


def _valor(valor):
    return " ".join(str(valor or "").casefold().split())


def _decimal(valor):
    try:
        numero = Decimal(str(valor))
        return numero if numero.is_finite() else Decimal(0)
    except InvalidOperation:
        return Decimal(0)


def _prestaciones_pedidas(solicitud):
    datos = solicitud.respuestas
    pedidos = []
    for item in items_prestacion(solicitud.version):
        clave = item["clave"]
        cantidad = datos.get("item_" + clave)
        if cantidad not in ("", None):
            pedidos.append((
                clave, _decimal(cantidad), _valor(datos.get("profesional_" + clave)),
                _valor(item.get("disciplina")),
            ))
    if pedidos:
        return pedidos
    return [(ITEM_UNICO, _decimal(datos.get("campo_pedido")), _valor(datos.get("campo_profesional")), _valor(datos.get("campo_disciplina")))]


def _autorizaciones(solicitud):
    decision = solicitud.decisiones_alerta[-1] if solicitud.decisiones_alerta else None
    datos = decision.cantidades if decision else {}
    if "items" in datos:
        return {item["clave"]: _decimal(item["autorizado"]) for item in datos["items"]}
    if "autorizado" in datos:
        return {ITEM_UNICO: _decimal(datos["autorizado"])}
    return {}


def _certificados(solicitud):
    configuracion = solicitud.requisitos or solicitud.version
    por_clave = {"documento_" + documento["clave"]: documento for documento in configuracion.documentos}
    adjuntos = {adjunto.clave: adjunto for adjunto in solicitud.adjuntos_reutilizados.all()}
    adjuntos.update({adjunto.clave: adjunto for adjunto in solicitud.adjuntos.all()})
    for clave, adjunto in adjuntos.items():
        tipo = por_clave.get(clave, {}).get("tipo_certificado") or clave.removeprefix("documento_")
        if _valor(tipo) in {"rnp", "cud"} and adjunto.vencimiento:
            yield str(tipo).upper(), adjunto.vencimiento


def _alertas(solicitud, aceptadas, hoy):
    alertas = {}

    def agregar(codigo, detalle=None):
        alerta = {"codigo": codigo, "etiqueta": ETIQUETAS[codigo], "detalle": detalle or ETIQUETAS[codigo]}
        alertas.setdefault(codigo, alerta)

    inicio, fin = _periodo(solicitud)
    pedidos = _prestaciones_pedidas(solicitud)
    propias = _autorizaciones(solicitud)
    if any(clave in propias and cantidad > propias[clave] for clave, cantidad, _, _ in pedidos):
        agregar(CANTIDAD)
    profesionales = Counter(profesional for _, _, profesional, _ in pedidos if profesional)
    disciplinas = Counter(disciplina for _, _, _, disciplina in pedidos if disciplina)
    if any(total > 1 for total in profesionales.values()):
        agregar(PROFESIONAL)
    if any(total > 1 for total in disciplinas.values()):
        agregar(DISCIPLINA)
    for anterior in aceptadas:
        if anterior.pk == solicitud.pk:
            continue
        desde, hasta = _periodo(anterior)
        hasta = min([hasta, *(vencimiento for _, vencimiento in _certificados(anterior))])
        if hasta < hoy or hasta < inicio or fin < desde:
            continue
        if anterior.version.prestacion_id == solicitud.version.prestacion_id:
            # Una aceptación posterior no convierte el pedido anterior en un re-pedido.
            if (anterior.creada_en, anterior.pk) < (solicitud.creada_en, solicitud.pk):
                agregar(REPEDIDO)
                previas = _autorizaciones(anterior)
                if any(clave in previas and cantidad > previas[clave] for clave, cantidad, _, _ in pedidos):
                    agregar(CANTIDAD)
            continue
        aprobadas = _autorizaciones(anterior)
        otras = [
            (profesional, disciplina) for clave, _, profesional, disciplina in _prestaciones_pedidas(anterior)
            if not aprobadas or aprobadas.get(clave, 0) > 0
        ]
        if any(profesional in profesionales for profesional, _ in otras):
            agregar(PROFESIONAL)
        if any(disciplina in disciplinas for _, disciplina in otras):
            agregar(DISCIPLINA)
    for tipo, vencimiento in _certificados(solicitud):
        if vencimiento < hoy:
            agregar(VENCIDO, f"{tipo} vencido el {vencimiento:%d/%m/%Y}.")
        elif vencimiento < fin:
            agregar(VENCE_ANTES, f"{tipo} vence el {vencimiento:%d/%m/%Y}, antes del fin del período.")
    return list(alertas.values())


def alertas_por_solicitud(solicitudes):
    if len(solicitudes) == 0:
        return {}
    aceptadas = defaultdict(list)
    for anterior in precargar_alertas(SolicitudSurge.objects.filter(
        estado=SolicitudSurge.Estado.ACEPTADO,
        afiliado_id__in={solicitud.afiliado_id for solicitud in solicitudes},
    )):
        aceptadas[anterior.afiliado_id].append(anterior)
    hoy = timezone.localdate()
    return {
        solicitud.pk: _alertas(solicitud, aceptadas[solicitud.afiliado_id], hoy)
        for solicitud in solicitudes
    }
