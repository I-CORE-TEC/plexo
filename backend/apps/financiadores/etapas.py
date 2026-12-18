"""Etapas del circuito de autorizaciones (#383): plazo por área y textos de bandeja."""
from datetime import timedelta

from django.utils import timezone

from . import models as m

E = m.EtapaAutorizacion
AREAS_PROFESIONALES = (E.MEDICA, E.ODONTOLOGICA, E.SERVICIO_SOCIAL)
# Las etapas que se cuentan como «área» con plazo propio. Cierre la mueve Administrativa.
AREAS_CON_PLAZO = (E.INGRESADA, E.ADMINISTRATIVA, *AREAS_PROFESIONALES, E.GERENCIA, E.CIERRE)

# Lista inicial; OSTEL la confirma (P6 «Motivos»). Texto administrativo, sin datos clínicos.
MOTIVOS_RECHAZO = [
    ("sin_cobertura", "Sin cobertura a la fecha de la solicitud"),
    ("plan_no_cubre", "El plan no cubre la prestación"),
    ("tope_superado", "Tope del período superado"),
    ("documentacion_insuficiente", "Documentación insuficiente"),
    ("no_pertinente", "No pertinente según auditoría"),
    ("capitada", "Incluida en un contrato capitado"),
    ("otro", "Otro (detallado en el motivo)"),
]


def sumar_dias_habiles(desde, dias):
    """Suma días hábiles de lunes a viernes. Los feriados todavía no se modelan."""
    actual = desde
    restantes = dias
    while restantes > 0:
        actual += timedelta(days=1)
        if actual.weekday() < 5:
            restantes -= 1
    return actual


def dias_area(financiador_id, area):
    fila = m.PlazoAreaAutorizacion.objects.filter(financiador_id=financiador_id, area=area).values_list("dias_habiles", flat=True).first()
    return m.PlazoAreaAutorizacion.DIAS_INICIALES if fila is None else fila


def entrar_etapa(obj, etapa, ahora=None):
    """Mueve la solicitud a un área y reinicia su plazo de respuesta (D12)."""
    ahora = ahora or timezone.now()
    obj.etapa, obj.etapa_desde = etapa, ahora
    obj.plazo_etapa = sumar_dias_habiles(timezone.localtime(ahora), dias_area(obj.financiador_id, etapa))
    return ["etapa", "etapa_desde", "plazo_etapa"]


def situacion(obj):
    """Texto de la bandeja: dónde está mientras está abierta, cómo terminó si no."""
    if obj.estado == "aprobada":
        return "Autorizada parcial" if obj.autorizada_parcial else "Autorizada"
    if obj.cierre == m.CierreAutorizacion.DERIVADA_INTEGRACION:
        return "Derivada a Integración"
    if obj.estado == "observada":
        return f"Observada por {m.EtapaAutorizacion(obj.etapa_observo or obj.etapa).label}"
    if obj.estado != "pendiente":
        return obj.get_estado_display()
    if obj.etapa == E.CIERRE:
        return "En cierre"
    if obj.etapa == E.INGRESADA:
        return "Ingresada"
    if obj.etapa in AREAS_PROFESIONALES:
        return f"En auditoría profesional · {m.EtapaAutorizacion(obj.etapa).label}"
    return f"En {m.EtapaAutorizacion(obj.etapa).label}" if obj.etapa == E.GERENCIA else "En auditoría administrativa"


def alerta(obj, hoy=None):
    hoy = hoy or timezone.localdate()
    if obj.amparo_limite:
        dias = (obj.amparo_limite - hoy).days
        cuando = "vence hoy" if dias == 0 else (f"vencido hace {-dias} día{'s' if dias != -1 else ''}" if dias < 0 else f"vence en {dias} día{'s' if dias != 1 else ''}")
        return f"Amparo · {cuando}"
    return "Urgente" if obj.urgente else ""


def plazo_texto(obj, ahora=None):
    if obj.estado != "pendiente" or not obj.plazo_etapa:
        return "Espera al afiliado o al prestador" if obj.estado == "observada" else ""
    ahora = ahora or timezone.now()
    dias = (timezone.localdate(obj.plazo_etapa) - timezone.localdate(ahora)).days
    if obj.plazo_etapa <= ahora:
        return "Plazo vencido hoy" if dias == 0 else f"Plazo vencido hace {-dias} día{'s' if dias != -1 else ''}"
    return "Vence hoy" if dias == 0 else ("Vence mañana" if dias == 1 else f"Vence en {dias} días")
