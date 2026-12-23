"""Correo al afiliado. No incluye el motivo ni datos de salud: eso se lee en el portal."""
import contextvars
import logging
import threading
from contextlib import contextmanager

from django.conf import settings
from django.core.mail import send_mail
from django.db import close_old_connections, transaction
from django.utils import timezone

from .models import AvisoReintegro

log = logging.getLogger(__name__)
_silenciado = contextvars.ContextVar("avisos_reintegros_silenciados", default=False)
ASUNTOS = {
    "pedir_documentacion": "Necesitamos un documento para tu reintegro",
    "rechazar": "Hay una respuesta sobre tu reintegro",
    "autorizar": "Autorizamos tu reintegro",
}


@contextmanager
def silenciados():
    """Para cargas de demostración: sus casillas no existen."""
    marca = _silenciado.set(True)
    try:
        yield
    finally:
        _silenciado.reset(marca)


def _enviar(aviso_id, destinatario, asunto, cuerpo):
    envio = AvisoReintegro.Envio.ERROR
    try:
        if send_mail(asunto, cuerpo, settings.DEFAULT_FROM_EMAIL, [destinatario], fail_silently=False) == 1:
            envio = AvisoReintegro.Envio.ENVIADO
    except Exception as error:
        log.error("Reintegros: falló el envío de un aviso (%s).", type(error).__name__)
    AvisoReintegro.objects.filter(pk=aviso_id).update(envio=envio, procesado_en=timezone.now())


def _en_segundo_plano(datos):
    close_old_connections()
    try:
        _enviar(*datos)
    finally:
        close_old_connections()


def programar(evento):
    asunto = ASUNTOS.get(evento.accion)
    reintegro = evento.reintegro
    if asunto is None or _silenciado.get() or not reintegro.cuenta.email_verificado:
        return
    aviso = AvisoReintegro.objects.create(reintegro=reintegro, evento=evento)
    enlace = f"{settings.PORTAL_URL_BASE.rstrip('/')}/mi/reintegros/{reintegro.pk}"
    datos = aviso.pk, reintegro.cuenta.email, asunto, f"Hay una novedad en tu trámite {reintegro.numero}.\n\nEntrá a verla:\n{enlace}"

    def despues_de_guardar():
        if settings.PORTAL_CORREO_EN_SEGUNDO_PLANO:
            threading.Thread(target=_en_segundo_plano, args=(datos,), daemon=True).start()
        else:
            _enviar(*datos)

    transaction.on_commit(despues_de_guardar, robust=True)
