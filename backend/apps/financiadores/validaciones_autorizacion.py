"""Validaciones de una solicitud de autorización a su fecha de solicitud (#386, R3–R8 y R23).

Advierten, no bloquean: seguir con una advertencia exige un motivo. La única
excepción es una prestación capitada sin rechazo conformado, que sólo avanza
por Gerencia (R7). El resultado nunca incluye contenido clínico, sólo presencia.
"""
from decimal import Decimal
from types import SimpleNamespace

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.utils import timezone

from . import cobertura, models as m
from .auditoria_parametros import contratos_capitados_vigentes, vence_indicacion
from .vigencias import _cortada_por_titular, derecho_padron, tiene_cobertura

OK, ADVERTENCIA, ERROR, INFO = "ok", "advertencia", "error", "info"
RECHAZO = "rechazo_conformado"
PORCENTAJE_ALERTA_TOPE = 80
TEXTOS_AFILIACION = {
    "finalizada": "Afiliación finalizada: sin cobertura a la fecha de solicitud",
    "futura": "La afiliación comienza después de la fecha de solicitud",
    "sin_cobertura": "Afiliación sin cobertura habilitada",
    "financiador_inactivo": "El financiador está inactivo",
}


def _fecha(valor):
    return valor.strftime("%d/%m/%Y")


def _pct(valor):
    valor = Decimal(valor).normalize()
    return f"{valor:f}"


def fecha_de_solicitud(solicitud):
    """D-a: la fecha del pedido cargado desde un ticket; si no, el día de creación."""
    if solicitud.pedido_id:
        return solicitud.pedido.fecha_solicitud
    return timezone.localdate(solicitud.creado)


def tiene_cobertura_sin_baja(afiliado, fecha):
    """`tiene_cobertura` sin la baja propia: las demás condiciones, en el mismo orden."""
    if not afiliado.cobertura_habilitada:
        return False, "sin_cobertura"
    if afiliado.desde > fecha:
        return False, "futura"
    if not afiliado.financiador.activo:
        return False, "financiador_inactivo"
    return True, "vigente"


def afiliacion_a_fecha(afiliado, fecha):
    """`(ok, codigo, en_tramite)` a `fecha`. D-b: un Futuro Afiliado «en trámite» tiene cobertura completa (R5).

    Reutiliza `tiene_cobertura` (incluye el fin de cobertura por motivo de baja, #321). Sólo
    `futura` y `sin_cobertura` se levantan por el trámite; una baja o un financiador inactivo no.
    """
    ok, codigo = tiene_cobertura(afiliado, fecha)
    if (not ok and codigo == "finalizada" and afiliado.fin_prestacional is None and afiliado.finalizado_en
            and timezone.localdate(afiliado.finalizado_en) > fecha and not _cortada_por_titular(afiliado, fecha)):
        # R3: sin fin de cobertura calculado, la baja corta desde su registro; antes, el afiliado estaba vigente.
        ok, codigo = tiene_cobertura_sin_baja(afiliado, fecha)
    en_tramite = afiliado.estado_tramite != "completo" and not afiliado.baja_efectiva
    if (not ok and en_tramite and codigo in ("futura", "sin_cobertura") and afiliado.financiador.activo
            and derecho_padron(afiliado, fecha) in ("administrativas", "futuras")):
        return True, codigo, en_tramite
    return ok, codigo, en_tramite


def _item(clave, nivel, texto):
    return {"clave": clave, "nivel": nivel, "texto": texto}


def _afiliacion(afiliado, fecha):
    ok, codigo, en_tramite = afiliacion_a_fecha(afiliado, fecha)
    if ok and en_tramite:
        return en_tramite, _item("afiliacion", INFO, "En trámite de afiliación: cobertura completa (R5)")
    if ok:
        texto = f"Afiliación vigente al {_fecha(fecha)}"
        if afiliado.finalizado_en and afiliado.fin_prestacional:
            texto += f" · baja con cobertura hasta el {_fecha(afiliado.fin_prestacional)}"
        return en_tramite, _item("afiliacion", OK, texto)
    return en_tramite, _item("afiliacion", ERROR, TEXTOS_AFILIACION.get(codigo, "Afiliación no vigente"))


def _plan(regla):
    if regla and regla.porcentaje > 0:
        return _item("plan", OK, f"El plan cubre la prestación (cobertura {_pct(regla.porcentaje)} %)")
    return _item("plan", ERROR, "El plan no cubre la prestación")


def _tope(solicitud, regla, fecha):
    if not regla or regla.cupo is None:
        return None
    inicio, fin = cobertura.periodo(fecha, regla.periodo)
    usadas = cobertura.cantidades_periodo(solicitud.afiliado, solicitud.comun, inicio, fin)
    cupo, pedidas = regla.cupo, solicitud.cantidad_solicitada
    nombre = "anual" if regla.periodo == "anio" else "mensual"
    texto = f"Tope {nombre}: {usadas} de {cupo} unidades usadas · disponibles {max(cupo - usadas, 0)}"
    excede = usadas + pedidas > cupo
    if excede:
        texto += f" · se piden {pedidas}"
    cerca = usadas * 100 >= cupo * PORCENTAJE_ALERTA_TOPE
    return _item("tope", ADVERTENCIA if excede or cerca else OK, texto)


def _coseguro(regla):
    if not regla or regla.porcentaje <= 0:
        return _item("coseguro", INFO, "Coseguro: sin dato (el plan no cubre la prestación)")
    coseguro = 100 - regla.porcentaje
    return _item("coseguro", INFO, "Coseguro: no corresponde" if coseguro <= 0 else f"Coseguro: {_pct(coseguro)} %")


def _requiere(regla):
    if not regla:
        return _item("requiere_autorizacion", INFO, "Sin regla de cobertura: no hay parámetro de autorización")
    if regla.requiere_autorizacion:
        return _item("requiere_autorizacion", OK, "Requiere autorización (parámetro del plan)")
    return _item("requiere_autorizacion", ADVERTENCIA, "No requiere autorización para el plan")


def _cud(afiliado, hoy):
    try:
        salud = afiliado.salud_padron
    except ObjectDoesNotExist:
        return None
    if not (salud.cud or salud.cud_numero or salud.cud_vencimiento):
        return None
    numero = f"CUD {salud.cud_numero}".strip()
    if not salud.cud_vencimiento:
        return _item("cud", INFO, f"{numero} · sin vencimiento informado")
    if salud.cud_vencimiento < hoy:
        return _item("cud", ADVERTENCIA, f"CUD vencido el {_fecha(salud.cud_vencimiento)}")
    return _item("cud", OK, f"{numero} · vence el {_fecha(salud.cud_vencimiento)}")


def _documentacion(solicitud, pedido, hoy):
    """Presencia y vigencia de la documentación; sin pedido (otros orígenes) no hay qué evaluar."""
    if not pedido:
        sin_pedido = "No aplica: la solicitud no se cargó desde un ticket"
        docs = [_item(c, INFO, sin_pedido) for c in ("indicacion", "medico", "diagnostico")]
        return docs, False
    tipos = {a.tipo for a in pedido.adjuntos.all()}
    if pedido.fecha_indicacion and "indicacion_medica" in tipos:
        vence = vence_indicacion(pedido.fecha_indicacion, solicitud.financiador)
        texto = f"Indicación médica emitida el {_fecha(pedido.fecha_indicacion)} · vence el {_fecha(vence)}"
        indicacion = _item("indicacion", ADVERTENCIA if vence < hoy else OK, texto + (" · vencida" if vence < hoy else ""))
    else:
        indicacion = _item("indicacion", ADVERTENCIA, "Falta la fecha de emisión o la indicación médica")
    if pedido.medico_solicitante and pedido.matricula:
        medico = _item("medico", OK, "Médico solicitante y matrícula informados")
    else:
        medico = _item("medico", ADVERTENCIA, "Falta el médico solicitante o la matrícula")
    if pedido.diagnostico_cie10:
        diagnostico = _item("diagnostico", OK, "Diagnóstico CIE-10 informado")
    else:
        diagnostico = _item("diagnostico", ADVERTENCIA, "Falta el diagnóstico (CIE-10)")
    docs = [indicacion, medico, diagnostico]
    return docs, RECHAZO in tipos


def evaluar(solicitud, hoy=None):
    """Contrato consumido por el panel de validaciones de la ficha (`datos["validaciones"]`)."""
    hoy = hoy or timezone.localdate()
    fecha = fecha_de_solicitud(solicitud)
    afiliado, comun = solicitud.afiliado, solicitud.comun
    pedido = solicitud.pedido if solicitud.pedido_id else None
    en_tramite, afiliacion = _afiliacion(afiliado, fecha)
    regla = cobertura.regla_aplicable(SimpleNamespace(afiliado=afiliado, plan_id=afiliado.plan_id), comun, fecha, timezone.now())
    contratos = list(contratos_capitados_vigentes(solicitud.financiador, comun, fecha))
    capitada = bool(contratos)
    documentacion, con_rechazo = _documentacion(solicitud, pedido, hoy)
    if capitada:
        if con_rechazo:
            capitacion = _item("capitacion", OK, "Capitada: rechazo conformado adjunto")
            documentacion.append(_item(RECHAZO, OK, "Rechazo conformado del prestador adjunto"))
        else:
            capitacion = _item("capitacion", ERROR, f"Capitada ({contratos[0].institucion.nombre}): falta el rechazo conformado; sólo Gerencia puede liberarla")
            documentacion.append(_item(RECHAZO, ERROR, "Falta el rechazo conformado del prestador capitado"))
    else:
        capitacion = _item("capitacion", OK, "No está en un contrato capitado")
    items = [afiliacion, _plan(regla), _tope(solicitud, regla, fecha), _coseguro(regla), _requiere(regla), capitacion, _cud(afiliado, hoy)]
    items = [i for i in items if i]
    liberada = solicitud.dictamenes.filter(area=m.EtapaAutorizacion.GERENCIA, decision="autorizar").exists()
    return {
        "fecha_solicitud": str(fecha), "en_tramite": en_tramite,
        "advertencias": sum(1 for i in (*items, *documentacion) if i["nivel"] in (ADVERTENCIA, ERROR)),
        "solo_gerencia": capitada and not con_rechazo and not liberada,
        "items": items, "documentacion": documentacion,
    }


def exigir_motivo(solicitud, motivo_advertencia):
    """S2: devuelve las claves con advertencia que se aceptan al avanzar; bloquea lo que corresponde.

    Se invoca al pasar a un área profesional o al aprobar en un solo paso.
    """
    validaciones = evaluar(solicitud)
    if validaciones["solo_gerencia"]:
        raise ValidationError("Prestación capitada sin rechazo conformado: sólo Gerencia puede liberarla (R7).")
    claves = [i["clave"] for i in (*validaciones["items"], *validaciones["documentacion"]) if i["nivel"] in (ADVERTENCIA, ERROR)]
    if claves and not (motivo_advertencia or "").strip():
        raise ValidationError("Indicá el motivo para seguir con advertencias.")
    return claves
