"""Avisos configurables de SURGE sin datos del trámite en el correo."""

import logging
import threading

from django.conf import settings
from django.core.mail import send_mail
from django.db import close_old_connections, transaction
from django.utils import timezone

from .models import AvisoSurge, EnvioAvisoSurge, SolicitudSurge

log = logging.getLogger(__name__)

EVENTOS_ESTADO = {
    SolicitudSurge.Estado.OBSERVADO: AvisoSurge.Evento.OBSERVADA,
    SolicitudSurge.Estado.CONFIRMACION: AvisoSurge.Evento.CONFIRMACION,
    SolicitudSurge.Estado.ACEPTADO: AvisoSurge.Evento.AUTORIZADA,
    SolicitudSurge.Estado.RECHAZADO: AvisoSurge.Evento.RECHAZADA,
}


def _enviar(envio_id, destinatario, asunto, cuerpo):
    resultado = EnvioAvisoSurge.Estado.ERROR
    try:
        entregados = send_mail(asunto, cuerpo, settings.DEFAULT_FROM_EMAIL, [destinatario], fail_silently=False)
        if entregados == 1:
            resultado = EnvioAvisoSurge.Estado.ENVIADO
    except Exception as error:
        log.error("SURGE: falló el envío de un aviso (%s).", type(error).__name__)
    EnvioAvisoSurge.objects.filter(pk=envio_id).update(estado=resultado, procesado_en=timezone.now())


def _en_segundo_plano(datos):
    close_old_connections()
    try:
        _enviar(*datos)
    finally:
        close_old_connections()


def programar_aviso(solicitud, evento, vencimiento=None):
    if evento is None or not solicitud.cuenta.email_verificado:
        return
    configuracion = AvisoSurge.objects.filter(evento=evento, activo=True).first()
    if configuracion is None:
        return

    estado = solicitud.get_estado_display()
    enlace = f"{settings.PORTAL_URL_BASE.rstrip('/')}/mi/surge/solicitudes/{solicitud.pk}"
    cuerpo = configuracion.plantilla.strip()
    if "{estado}" not in cuerpo:
        cuerpo = f"{cuerpo}\n\nEstado: {{estado}}"
    if "{enlace}" not in cuerpo:
        cuerpo = f"{cuerpo}\n\n{{enlace}}"
    cuerpo = cuerpo.replace("{estado}", estado).replace("{enlace}", enlace).strip()
    asunto = configuracion.asunto.replace("{estado}", estado)
    registro = EnvioAvisoSurge.objects.create(solicitud=solicitud, evento=evento, vencimiento=vencimiento)
    datos = registro.pk, solicitud.cuenta.email, asunto, cuerpo

    def despues_de_guardar():
        if settings.PORTAL_CORREO_EN_SEGUNDO_PLANO:
            threading.Thread(target=_en_segundo_plano, args=(datos,), daemon=True).start()
        else:
            _enviar(*datos)

    transaction.on_commit(despues_de_guardar, robust=True)
    return registro


def historial_avisos(solicitud):
    return [
        {
            "id": aviso.pk, "evento": aviso.get_evento_display(), "estado": aviso.get_estado_display(),
            "fecha": aviso.procesado_en or aviso.creado_en,
        }
        for aviso in solicitud.avisos.all()
    ]
