"""Alertas informativas para Auditoría Médica."""

from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation

from django.db.models import Prefetch
from django.utils import timezone

from .configuracion import items_prestacion
from .estados import ACCIONES_DECISION, ITEM_UNICO
from .models import EventoSolicitudSurge, SolicitudSurge, VersionPrestacionSurge
from .solicitudes import certificados_de

TOPE = "tope_afiliado"
CANTIDAD = "cantidad_mayor"
REPEDIDO = "autorizacion_vigente"
PROFESIONAL = "profesional_duplicado"
DISCIPLINA = "disciplina_duplicada"
VENCIDO = "certificado_vencido"
VENCE_ANTES = "certificado_vence_antes"

ETIQUETAS = {
    TOPE: "Supera el tope por afiliado",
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
            "historial", queryset=EventoSolicitudSurge.objects.filter(accion__in=(*ACCIONES_DECISION, "sesiones_extra")),
            to_attr="movimientos_alerta",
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


def _ultima_decision(solicitud):
    return next((e for e in reversed(solicitud.movimientos_alerta) if e.accion in ACCIONES_DECISION), None)


def _autorizaciones(solicitud):
    decision = _ultima_decision(solicitud)
    datos = decision.cantidades if decision else {}
    if "items" in datos:
        return {item["clave"]: _decimal(item["autorizado"]) for item in datos["items"]}
    if "autorizado" in datos:
        return {ITEM_UNICO: _decimal(datos["autorizado"])}
    return {}


def _raices_tratamiento(afiliados):
    # También se atraviesan los expedientes reabiertos, sin contar sus cantidades.
    raices = {}
    if afiliados:
        enlaces = dict(SolicitudSurge.objects.filter(afiliado_id__in=afiliados).order_by().values_list(
            "pk", "expediente_anterior_id",
        ))
        for pk in enlaces:
            rama = set()
            while pk in enlaces and pk not in raices and pk not in rama:
                rama.add(pk)
                if not enlaces[pk]:
                    break
                pk = enlaces[pk]
            raiz = raices.get(pk, pk)
            for id_solicitud in rama:
                raices[id_solicitud] = raiz
    return raices


def _tope(solicitud, aceptadas, pedidos, hoy, raices):
    reglas = solicitud.version.reglas
    limite = reglas.get("tope_por_afiliado")
    if type(limite) is not int or limite < 1:
        return None
    periodos = VersionPrestacionSurge.PeriodoTope
    periodo = reglas.get("periodo_tope") or periodos.ANIO
    if periodo == periodos.MES:
        desde, etiqueta = hoy.replace(day=1), hoy.strftime("%m/%Y")
    elif periodo == periodos.ANIO:
        desde, etiqueta = hoy.replace(month=1, day=1), str(hoy.year)
    else:
        desde, etiqueta = date.min, f"Tratamiento SUR-{raices[solicitud.pk]}"

    usado = Decimal(0)
    for anterior in aceptadas:
        if anterior.version.prestacion_id != solicitud.version.prestacion_id:
            continue
        if periodo == periodos.TRATAMIENTO and raices[anterior.pk] != raices[solicitud.pk]:
            continue
        decision = _ultima_decision(anterior)
        if not decision:
            continue
        fecha = anterior.autorizada_desde or timezone.localdate(decision.creado_en)
        if desde <= fecha <= hoy:
            usado += sum(_autorizaciones(anterior).values())
        # Una nueva decisión después de reabrir reemplaza la autorización anterior.
        for evento in reversed(anterior.movimientos_alerta):
            if evento.pk == decision.pk:
                break
            if evento.accion == "sesiones_extra" and desde <= timezone.localdate(evento.creado_en) <= hoy:
                usado += _decimal(evento.cantidades.get("extra"))
    pedido = sum(cantidad for _, cantidad, _, _ in pedidos) if solicitud.estado in (
        SolicitudSurge.Estado.PENDIENTE, SolicitudSurge.Estado.APELACION,
    ) else 0
    return {
        "periodo": etiqueta, "limite": limite, "autorizado": str(usado), "pedido": str(pedido),
        "superado": usado + pedido > limite,
    }


def _revision(solicitud, aceptadas, hoy, raices):
    alertas = {}

    def agregar(codigo, detalle=None):
        alerta = {"codigo": codigo, "etiqueta": ETIQUETAS[codigo], "detalle": detalle or ETIQUETAS[codigo]}
        alertas.setdefault(codigo, alerta)

    inicio, fin = _periodo(solicitud)
    pedidos = _prestaciones_pedidas(solicitud)
    tope = _tope(solicitud, aceptadas, pedidos, hoy, raices)
    if tope and tope["superado"] and solicitud.estado in (
        SolicitudSurge.Estado.PENDIENTE, SolicitudSurge.Estado.APELACION, SolicitudSurge.Estado.ACEPTADO,
    ):
        agregar(TOPE, "Se supera el tope por afiliado. La alerta es informativa.")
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
        desde = anterior.autorizada_desde or desde
        hasta = anterior.autorizada_hasta or min([hasta, *(vencimiento for _, vencimiento in certificados_de(anterior))])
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
    for tipo, vencimiento in certificados_de(solicitud):
        if vencimiento < hoy:
            agregar(VENCIDO, f"{tipo} vencido el {vencimiento:%d/%m/%Y}.")
        elif vencimiento < fin:
            agregar(VENCE_ANTES, f"{tipo} vence el {vencimiento:%d/%m/%Y}, antes del fin del período.")
    return {"alertas": list(alertas.values()), "tope": tope}


def revision_por_solicitud(solicitudes):
    if len(solicitudes) == 0:
        return {}
    aceptadas = defaultdict(list)
    for anterior in precargar_alertas(SolicitudSurge.objects.filter(
        estado=SolicitudSurge.Estado.ACEPTADO,
        afiliado_id__in={solicitud.afiliado_id for solicitud in solicitudes},
    )):
        aceptadas[anterior.afiliado_id].append(anterior)
    hoy = timezone.localdate()
    raices = _raices_tratamiento({
        s.afiliado_id for s in solicitudes if s.version.reglas.get("periodo_tope") == "tratamiento"
    })
    return {
        solicitud.pk: _revision(solicitud, aceptadas[solicitud.afiliado_id], hoy, raices)
        for solicitud in solicitudes
    }
