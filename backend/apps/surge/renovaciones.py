"""Seguimiento local de empadronamientos ya registrados en Recuperos SURGE."""

from django.db import transaction
from django.utils import timezone

from apps.financiadores.models import EmpadronamientoSurge
from apps.financiadores.recupero_surge import sumar_meses

from .avisos import programar_aviso
from .models import AvisoSurge, EnvioAvisoSurge, SolicitudSurge, VersionPrestacionSurge


def vencimiento_empadronamiento(solicitud):
    registro = solicitud.empadronamiento
    if registro is None or registro.estado != EmpadronamientoSurge.Estado.ACEPTADO:
        return None
    meses = solicitud.version.meses_empadronamiento
    if not meses:
        return None
    comienzo = max(registro.estado_fecha, registro.ultimo_legajo_medico or registro.estado_fecha)
    return sumar_meses(comienzo, meses)


def vencimientos_pendientes():
    ids = SolicitudSurge.objects.filter(
        estado=SolicitudSurge.Estado.ACEPTADO,
        version__tipo=VersionPrestacionSurge.Tipo.CRONICA,
        empadronamiento__estado=EmpadronamientoSurge.Estado.ACEPTADO,
    ).values_list("pk", flat=True)
    hoy = timezone.localdate()
    cantidad = 0
    for pk in ids.iterator():
        with transaction.atomic():
            solicitud = SolicitudSurge.objects.select_for_update().get(pk=pk)
            if solicitud.estado != SolicitudSurge.Estado.ACEPTADO:
                continue
            registro = EmpadronamientoSurge.objects.select_for_update().filter(pk=solicitud.empadronamiento_id).first()
            if registro is None:
                continue
            solicitud.empadronamiento = registro
            vence = vencimiento_empadronamiento(solicitud)
            evento = AvisoSurge.Evento.VENCIMIENTO
            if (vence and vence <= hoy and not EnvioAvisoSurge.objects.filter(
                evento=evento, vencimiento=vence, solicitud__empadronamiento=registro, solicitud__cuenta=solicitud.cuenta,
            ).exists()):
                cantidad += bool(programar_aviso(solicitud, evento, vencimiento=vence))
    return cantidad
