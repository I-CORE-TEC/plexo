"""Transiciones y decisiones de auditoría de una solicitud SURGE."""

from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
import json

from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.forms import FileField
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.financiadores.auditoria_parametros import sumar_dias_habiles

from .avisos import EVENTOS_ESTADO, programar_aviso
from .configuracion import items_prestacion
from .forms import formulario_campos
from .models import CircuitoApelacionSurge, EventoSolicitudSurge, ParametrosSurge, SolicitudSurge
from .permisos import integrantes_auditoria_2, puede_auditar_surge_segunda_instancia
from .solicitudes import ConfiguracionIncompleta, ConflictoEnvio, archivos_privados, certificados_de, formatos_respuesta, validar_adjuntos_respuesta

E = SolicitudSurge.Estado
TRANSICIONES = {
    (E.PENDIENTE, "observar"): E.OBSERVADO,
    (E.PENDIENTE, "rechazar"): E.RECHAZADO,
    (E.PENDIENTE, "autorizar"): E.ACEPTADO,
    (E.PENDIENTE, "autorizar_parcial"): E.CONFIRMACION,
    (E.OBSERVADO, "reenviar"): E.PENDIENTE,
    (E.CONFIRMACION, "apelar"): E.APELACION,
    (E.RECHAZADO, "apelar"): E.APELACION,
    (E.APELACION, "autorizar"): E.ACEPTADO,
    (E.APELACION, "autorizar_parcial"): E.CONFIRMACION,
    (E.APELACION, "rechazar"): E.RECHAZADO,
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


ACCIONES_DECISION = ("autorizar", "autorizar_parcial", "rechazar")
ITEM_UNICO = "__prestacion__"


def _decision_anterior(solicitud):
    return solicitud.historial.filter(accion__in=ACCIONES_DECISION).last()


def opciones_apelacion(solicitud, decision=None):
    if solicitud.estado not in (E.CONFIRMACION, E.RECHAZADO):
        return []
    decision = decision or _decision_anterior(solicitud)
    parametros = ParametrosSurge.objects.first()
    if not decision or not parametros:
        return []
    vencimiento = solicitud.plazo_afiliado or (
        decision.creado_en + timedelta(days=parametros.dias_confirmar_o_apelar)
    )
    if timezone.now() > vencimiento:
        return []
    datos = decision.cantidades
    if "items" in datos:
        revisables = [item for item in datos["items"] if Decimal(item["autorizado"]) < Decimal(item["pedido"])]
    else:
        revisables = [{
            "clave": ITEM_UNICO, "nombre": solicitud.version.prestacion.nombre,
            "pedido": datos.get("pedido"), "autorizado": datos.get("autorizado"),
        }]
    intentos = solicitud.historial.filter(accion="apelar").values_list("cantidades", flat=True)
    usados = [evento.get("item_apelado") for evento in intentos]
    return [
        {**item, "intentos_restantes": restantes}
        for item in revisables
        if (restantes := parametros.apelaciones_por_item - usados.count(item["clave"])) > 0
    ]


def items_para_decidir(solicitud):
    items = items_pedidos(solicitud)
    if solicitud.estado != E.APELACION:
        return items
    apelacion = solicitud.historial.filter(accion="apelar").last()
    clave = apelacion.cantidades["item_apelado"] if apelacion else None
    return [item for item in items if item["clave"] == clave]


def _resultado_items(resultados):
    if all(Decimal(item["autorizado"]) == 0 for item in resultados):
        return "rechazar"
    if any(Decimal(item["autorizado"]) < Decimal(item["pedido"]) for item in resultados):
        return "autorizar_parcial"
    return "autorizar"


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
    return _resultado_items(resultados), {"items": resultados}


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


def vigencia_autorizacion(solicitud, hoy):
    """Año calendario y vencimiento de certificados disponibles, según #413."""
    fin = date(hoy.year, 12, 31)
    fin = min([fin, *(vencimiento for _, vencimiento in certificados_de(solicitud))])
    if fin < hoy:
        raise ValidationError({"detail": "Para autorizar, primero pedí la renovación del certificado vencido."})
    return hoy, fin


@transaction.atomic
def aplicar(*, alcance, id_solicitud, accion, motivo="", auditor=None, cuenta=None, cantidad=None, decisiones=None, item_apelado=None, campos_auditoria=None):
    solicitud = get_object_or_404(alcance.select_for_update(), pk=id_solicitud)
    pedidos = items_para_decidir(solicitud)
    if accion == "apelar":
        anterior_decision = _decision_anterior(solicitud)
        opcion = next(
            (item for item in opciones_apelacion(solicitud, anterior_decision) if item["clave"] == item_apelado), None
        )
        if opcion is None:
            raise ConflictoEnvio("Este ítem no tiene una apelación disponible.")
        cantidades = {"item_apelado": item_apelado, "nombre_item_apelado": opcion["nombre"]}
        financiador_id = solicitud.afiliado.financiador_id
        circuito = CircuitoApelacionSurge.objects.select_for_update().filter(financiador_id=financiador_id).first()
        # La segunda instancia revisa decisiones del auditor original desde una cuenta distinta.
        solicitud.apela_en_segunda_instancia = bool(
            circuito and circuito.segunda_instancia_activa
            and integrantes_auditoria_2(financiador_id).exclude(usuario_id=anterior_decision.auditor_id).exists()
        )
        solicitud.auditor_apelacion_id = anterior_decision.auditor_id
    elif accion in {"autorizar", "rechazar"} and pedidos:
        if accion == "rechazar":
            if not motivo:
                raise ValidationError({"motivo": "Ingresá el motivo del rechazo."})
            decisiones = {item["clave"]: {"cantidad": Decimal(0), "motivo": motivo} for item in pedidos}
        accion, cantidades = _decidir_items(pedidos, decisiones, cantidad)
        if solicitud.estado == E.APELACION:
            nueva = cantidades["items"][0]
            anterior_decision = _decision_anterior(solicitud)
            resultados = [
                nueva if item["clave"] == nueva["clave"] else item
                for item in anterior_decision.cantidades["items"]
            ]
            accion, cantidades = _resultado_items(resultados), {"items": resultados}
    elif decisiones:
        raise ValidationError({"decisiones": "Esta acción no admite decisiones por ítem."})
    else:
        accion, cantidades = _cantidad(solicitud, accion, cantidad)
    anterior = solicitud.estado
    destino = TRANSICIONES.get((anterior, accion))
    if destino is None:
        raise ConflictoEnvio("La acción no corresponde al estado actual de la solicitud.")
    if accion in {"observar", "rechazar", "autorizar_parcial", "reenviar", "reabrir", "apelar"} and not (motivo or cantidades.get("items")):
        raise ValidationError({"motivo": "Ingresá el motivo o mensaje de la acción."})

    ahora = timezone.localtime()
    vencimiento = solicitud.plazo_afiliado
    if accion in {"reenviar", "confirmar"} and vencimiento and ahora > vencimiento:
        raise ConflictoEnvio("El plazo para responder venció. Contactá con tu obra social.")
    if anterior == E.APELACION:
        if solicitud.apela_en_segunda_instancia:
            habilitado = (
                auditor is not None and auditor.pk != solicitud.auditor_apelacion_id
                and puede_auditar_surge_segunda_instancia(auditor, solicitud.afiliado.financiador_id)
            )
        else:
            habilitado = auditor is not None and auditor.pk == solicitud.auditor_apelacion_id
        if not habilitado:
            raise ConflictoEnvio("La apelación debe resolverla la instancia de auditoría asignada.")
    if destino in (E.ACEPTADO, E.CONFIRMACION):
        solicitud.autorizada_desde, solicitud.autorizada_hasta = vigencia_autorizacion(solicitud, ahora.date())
    elif destino in (E.PENDIENTE, E.RECHAZADO):
        solicitud.autorizada_desde = solicitud.autorizada_hasta = None
    solicitud.estado = destino
    if destino != E.APELACION:
        solicitud.auditor_apelacion = None
        solicitud.apela_en_segunda_instancia = False
    solicitud.plazo_afiliado = None
    if destino in (E.OBSERVADO, E.CONFIRMACION, E.RECHAZADO, E.PENDIENTE, E.APELACION):
        parametros = ParametrosSurge.objects.first()
        if parametros is None:
            raise ConfiguracionIncompleta()
        if destino in (E.PENDIENTE, E.APELACION):
            solicitud.plazo_auditoria = sumar_dias_habiles(ahora, parametros.dias_habiles_auditor)
        elif destino == E.OBSERVADO:
            solicitud.plazo_afiliado = ahora + timedelta(days=parametros.dias_responder_observacion)
        else:
            solicitud.plazo_afiliado = ahora + timedelta(days=parametros.dias_confirmar_o_apelar)

    solicitud.save(update_fields=["estado", "plazo_auditoria", "plazo_afiliado", "auditor_apelacion", "apela_en_segunda_instancia", "autorizada_desde", "autorizada_hasta"])
    if campos_auditoria:
        cantidades["campos_auditoria"] = campos_auditoria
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


def responder(*, cuenta, solicitud_id, accion, motivo="", adjuntos=(), item_apelado=None, certificados=None):
    if accion == "apelar" and not adjuntos:
        raise ValidationError({"adjuntos": "Adjuntá nueva documentación para apelar."})
    if adjuntos and accion not in {"reenviar", "apelar"}:
        raise ValidationError({"adjuntos": "Esta acción no admite adjuntos."})
    with archivos_privados() as guardar, transaction.atomic():
        solicitud = aplicar(
            alcance=SolicitudSurge.objects.filter(cuenta=cuenta), id_solicitud=solicitud_id,
            accion=accion, motivo=motivo, cuenta=cuenta, item_apelado=item_apelado,
        )
        if adjuntos:
            evento = solicitud.historial.latest("pk")
            for indice, (archivo, tipo, extension, tamano) in enumerate(adjuntos):
                certificado = (certificados or {}).get(indice)
                clave = certificado["clave"] if certificado else f"respuesta_{indice + 1}"
                guardar(
                    solicitud, clave, archivo, tipo, extension, tamano, evento=evento,
                    vencimiento=certificado["vencimiento"] if certificado else None,
                )
        return solicitud


@transaction.atomic
def registrar_sesiones_extra(*, alcance, id_solicitud, auditor, item, cantidad, motivo, clave):
    solicitud = get_object_or_404(alcance.select_for_update(), pk=id_solicitud)
    anterior = solicitud.historial.filter(accion="sesiones_extra", cantidades__clave=str(clave)).first()
    if anterior:
        if (anterior.auditor_id != auditor.pk or anterior.motivo != motivo
                or anterior.cantidades["item"] != item or anterior.cantidades["extra"] != cantidad):
            raise ConflictoEnvio("La clave ya se usó para otra carga de sesiones.")
        return solicitud
    disponibles = items_sesiones_extra(solicitud)
    seleccionado = next((fila for fila in disponibles if fila["clave"] == item), None)
    if seleccionado is None:
        raise ConflictoEnvio("El ítem no admite sesiones extra en el estado actual.")
    EventoSolicitudSurge.objects.create(
        solicitud=solicitud, auditor=auditor, accion="sesiones_extra", estado_anterior=solicitud.estado,
        estado_resultante=solicitud.estado, motivo=motivo,
        cantidades={"item": item, "nombre": seleccionado["nombre"], "extra": cantidad, "clave": str(clave)},
    )
    return solicitud


def items_sesiones_extra(solicitud):
    if solicitud.estado != E.ACEPTADO:
        return []
    decision = _decision_anterior(solicitud)
    if decision is None:
        return []
    configurados = {fila["clave"] for fila in items_prestacion(solicitud.version) if fila.get("tipo") == "sesion"}
    if "items" in decision.cantidades:
        return [
            fila for fila in decision.cantidades["items"]
            if fila["clave"] in configurados and Decimal(fila["autorizado"]) > 0
        ]
    if solicitud.version.categoria == solicitud.version.Categoria.TRATAMIENTO and decision.cantidades.get("autorizado"):
        return [{"clave": ITEM_UNICO, "nombre": solicitud.version.prestacion.nombre}]
    return []


def campos_del_auditor(solicitud):
    config = solicitud.requisitos or solicitud.version
    previas = {
        clave.removeprefix("campo_"): "" if valor is None else str(valor)
        for clave, valor in solicitud.respuestas.items() if clave.startswith("campo_")
    }
    formulario, _ = formulario_campos(config, responsable="auditor", respuestas_iniciales=previas)
    # La cantidad autorizada se registra por ítem en la decisión.
    formulario.fields.pop("campo_autorizado", None)
    return config, previas, formulario


def decidir_en_auditoria(*, alcance, solicitud_id, auditor, accion, respuestas=None, archivos=None, **datos):
    with archivos_privados() as guardar, transaction.atomic():
        solicitud = get_object_or_404(alcance.select_for_update(), pk=solicitud_id)
        valores, adjuntos = {}, []
        if accion == "autorizar":
            config, previas, _ = campos_del_auditor(solicitud)
            formulario, _ = formulario_campos(config, respuestas or {}, archivos, responsable="auditor", respuestas_iniciales=previas)
            formulario.fields.pop("campo_autorizado", None)
            claves_archivo = {clave for clave, campo in formulario.fields.items() if isinstance(campo, FileField)}
            if set(archivos or {}) - claves_archivo:
                raise ValidationError({"campos": "Hay adjuntos que no corresponden al formulario de Auditoría."})
            if not formulario.is_valid():
                raise ValidationError(formulario.errors.get_json_data())
            for clave, valor in formulario.cleaned_data.items():
                if archivos and clave in archivos:
                    adjuntos.append((clave, *validar_adjuntos_respuesta([archivos[clave]], formatos_respuesta(solicitud))[0]))
                elif valor not in ("", None):
                    valores[clave] = valor
        elif respuestas or archivos:
            raise ValidationError({"campos": "Los campos de Auditoría se completan al autorizar."})
        resultado = aplicar(
            alcance=alcance, id_solicitud=solicitud_id, accion=accion, auditor=auditor,
            campos_auditoria=json.loads(json.dumps(valores, cls=DjangoJSONEncoder)), **datos,
        )
        if adjuntos:
            evento = resultado.historial.latest("pk")
            for clave, archivo, tipo, extension, tamano in adjuntos:
                guardar(resultado, "auditoria_" + clave, archivo, tipo, extension, tamano, evento=evento)
        return resultado
