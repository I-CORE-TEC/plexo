"""Transiciones y decisiones de auditoría de una solicitud SURGE."""

from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.financiadores.auditoria_parametros import sumar_dias_habiles

from .avisos import EVENTOS_ESTADO, programar_aviso
from .configuracion import items_prestacion
from .models import EventoSolicitudSurge, ParametrosSurge, SolicitudSurge
from .solicitudes import ConfiguracionIncompleta, ConflictoEnvio, archivos_privados

E = SolicitudSurge.Estado
TRANSICIONES = {
    (E.PENDIENTE, "observar"): E.OBSERVADO,
    (E.PENDIENTE, "rechazar"): E.RECHAZADO,
    (E.PENDIENTE, "autorizar"): E.ACEPTADO,
    (E.PENDIENTE, "autorizar_parcial"): E.CONFIRMACION,
    (E.OBSERVADO, "reenviar"): E.PENDIENTE,
    (E.CONFIRMACION, "confirmar"): E.ACEPTADO,
    (E.ACEPTADO, "reabrir"): E.PENDIENTE,
}


def cantidad_pedida(solicitud):
    valor = solicitud.respuestas.get("campo_pedido")
    if valor in ("", None):
        return None
    return Decimal(str(valor))


def items_pedidos(solicitud):
    resultado = []
    for item in items_prestacion(solicitud.version):
        clave = item["clave"]
        pedido = solicitud.respuestas.get("item_" + clave)
        if pedido not in ("", None):
            resultado.append({"clave": clave, "nombre": item.get("nombre") or clave, "pedido": str(pedido)})
    return resultado


def _decidir_items(pedidos, decisiones, cantidad):
    if cantidad is not None or set(decisiones or {}) != {item["clave"] for item in pedidos}:
        raise ValidationError({"decisiones": "Registrá una decisión para cada ítem pedido."})
    resultados = []
    for item in pedidos:
        decision = decisiones[item["clave"]]
        pedido = Decimal(item["pedido"])
        autorizado = decision["cantidad"]
        motivo = decision.get("motivo", "")
        if autorizado > pedido:
            raise ValidationError({"decisiones": f"{item['nombre']}: la cantidad supera lo pedido."})
        if autorizado < pedido and not motivo:
            raise ValidationError({"decisiones": f"{item['nombre']}: ingresá el motivo de la reducción o el rechazo."})
        resultados.append({**item, "autorizado": str(autorizado), "motivo": motivo})
    if all(Decimal(item["autorizado"]) == 0 for item in resultados):
        return "rechazar", {"items": resultados}
    parcial = any(Decimal(item["autorizado"]) < Decimal(item["pedido"]) for item in resultados)
    return ("autorizar_parcial" if parcial else "autorizar"), {"items": resultados}


def _cantidad(solicitud, accion, cantidad):
    if accion != "autorizar":
        if cantidad is not None:
            raise ValidationError({"cantidad": "La cantidad se indica al autorizar."})
        return accion, {}
    pedido = cantidad_pedida(solicitud)
    if pedido is None:
        if cantidad is not None:
            raise ValidationError({"cantidad": "La solicitud no tiene una cantidad pedida."})
        return accion, {}
    try:
        autorizado = Decimal(str(cantidad))
        if not autorizado.is_finite() or not 0 < autorizado <= pedido:
            raise InvalidOperation
    except InvalidOperation as error:
        raise ValidationError({"cantidad": "Ingresá una cantidad mayor a cero y hasta lo pedido."}) from error
    return ("autorizar_parcial" if autorizado < pedido else accion), {
        "pedido": str(pedido), "autorizado": str(autorizado),
    }


@transaction.atomic
def aplicar(*, alcance, id_solicitud, accion, motivo="", auditor=None, cuenta=None, cantidad=None, decisiones=None):
    solicitud = get_object_or_404(alcance.select_for_update(), pk=id_solicitud)
    pedidos = items_pedidos(solicitud)
    if accion in {"autorizar", "rechazar"} and pedidos:
        if accion == "rechazar":
            if not motivo:
                raise ValidationError({"motivo": "Ingresá el motivo del rechazo."})
            decisiones = {item["clave"]: {"cantidad": Decimal(0), "motivo": motivo} for item in pedidos}
        accion, cantidades = _decidir_items(pedidos, decisiones, cantidad)
    elif decisiones:
        raise ValidationError({"decisiones": "Esta acción no admite decisiones por ítem."})
    else:
        accion, cantidades = _cantidad(solicitud, accion, cantidad)
    anterior = solicitud.estado
    destino = TRANSICIONES.get((anterior, accion))
    if destino is None:
        raise ConflictoEnvio("La acción no corresponde al estado actual de la solicitud.")
    if accion in {"observar", "rechazar", "autorizar_parcial", "reenviar", "reabrir"} and not (motivo or cantidades.get("items")):
        raise ValidationError({"motivo": "Ingresá el motivo o mensaje de la acción."})

    ahora = timezone.localtime()
    vencimiento = solicitud.plazo_afiliado
    if accion in {"reenviar", "confirmar"} and vencimiento and ahora > vencimiento:
        raise ConflictoEnvio("El plazo para responder venció. Contactá con tu obra social.")
    solicitud.estado = destino
    solicitud.plazo_afiliado = None
    if destino in (E.OBSERVADO, E.CONFIRMACION, E.PENDIENTE):
        parametros = ParametrosSurge.objects.first()
        if parametros is None:
            raise ConfiguracionIncompleta()
        if destino == E.PENDIENTE:
            solicitud.plazo_auditoria = sumar_dias_habiles(ahora, parametros.dias_habiles_auditor)
        elif destino == E.OBSERVADO:
            solicitud.plazo_afiliado = ahora + timedelta(days=parametros.dias_responder_observacion)
        else:
            solicitud.plazo_afiliado = ahora + timedelta(days=parametros.dias_confirmar_o_apelar)

    solicitud.save(update_fields=["estado", "plazo_auditoria", "plazo_afiliado"])
    EventoSolicitudSurge.objects.create(
        solicitud=solicitud, auditor=auditor, cuenta=cuenta, accion=accion,
        estado_anterior=anterior, estado_resultante=destino, motivo=motivo, cantidades=cantidades,
    )
    programar_aviso(solicitud, EVENTOS_ESTADO.get(destino))
    return solicitud


def historial(solicitud):
    return [
        {
            "id": evento.pk,
            "accion": evento.accion,
            "actor": "Auditoría médica" if evento.auditor_id else "Afiliado",
            "estado": evento.get_estado_resultante_display(),
            "motivo": evento.motivo,
            "cantidades": evento.cantidades,
            "fecha": evento.creado_en,
            "adjuntos": [{"id": archivo.pk, "nombre": archivo.nombre} for archivo in evento.adjuntos.all()],
        }
        for evento in solicitud.historial.all()
    ]


def responder(*, cuenta, solicitud_id, accion, motivo="", adjuntos=()):
    if adjuntos and accion != "reenviar":
        raise ValidationError({"adjuntos": "Esta acción no admite adjuntos."})
    with archivos_privados() as guardar, transaction.atomic():
        solicitud = aplicar(
            alcance=SolicitudSurge.objects.filter(cuenta=cuenta), id_solicitud=solicitud_id,
            accion=accion, motivo=motivo, cuenta=cuenta,
        )
        if adjuntos:
            evento = solicitud.historial.latest("pk")
            for indice, (archivo, tipo, extension, tamano) in enumerate(adjuntos, start=1):
                guardar(solicitud, f"respuesta_{indice}", archivo, tipo, extension, tamano, evento=evento)
        return solicitud
