"""
Correo con Postmark por su interfaz SMTP (#123), sin dependencias nuevas.

Con `EMAIL_PROVEEDOR=postmark` y `POSTMARK_SERVER_TOKEN`, `settings.py` deriva
host, puerto, TLS y credenciales. Postmark usa el token del servidor como
usuario y contraseña (https://postmarkapp.com/developer/user-guide/send-email-with-smtp).
Sin proveedor, `derivar_postmark` devuelve None y el correo sigue como antes
(SMTP genérico por las variables EMAIL_*).

El token nunca se escribe en un log ni en un mensaje de error.
"""

import logging

from django.conf import settings
from django.core.mail.backends.smtp import EmailBackend as _EmailBackendSMTP

logger = logging.getLogger(__name__)

POSTMARK_HOST = "smtp.postmarkapp.com"
POSTMARK_PUERTO = 587  # STARTTLS; Postmark también acepta 25 y 2525.
FLUJO_POR_DEFECTO = "outbound"  # flujo transaccional por defecto de Postmark
CABECERA_FLUJO = "X-PM-Message-Stream"
_CONSOLA = "django.core.mail.backends.console.EmailBackend"


def derivar_postmark(entorno_vars, entorno: str, debug: bool):
    """Devuelve los ajustes de correo para Postmark, o None si no se pidió."""
    proveedor = (entorno_vars.get("EMAIL_PROVEEDOR") or "").strip().lower()
    if not proveedor:
        return None
    if proveedor != "postmark":
        raise RuntimeError(f"EMAIL_PROVEEDOR={proveedor!r} no es válido. Valores: postmark (o vacío para SMTP genérico).")
    token = (entorno_vars.get("POSTMARK_SERVER_TOKEN") or "").strip()
    flujo = (entorno_vars.get("POSTMARK_MESSAGE_STREAM") or "").strip() or FLUJO_POR_DEFECTO
    if not token:
        if entorno == "produccion":
            raise RuntimeError(
                "EMAIL_PROVEEDOR=postmark sin POSTMARK_SERVER_TOKEN: con ENTORNO=produccion "
                "no se arranca sin poder mandar correo. Cargá el token del Server de Postmark en el entorno."
            )
        logger.warning("EMAIL_PROVEEDOR=postmark sin POSTMARK_SERVER_TOKEN: el correo sale por la consola.")
        return {"EMAIL_BACKEND": _CONSOLA, "POSTMARK_MESSAGE_STREAM": flujo}
    return {
        "EMAIL_BACKEND": "config.correo.BackendPostmark",
        "EMAIL_HOST": POSTMARK_HOST,
        "EMAIL_PORT": POSTMARK_PUERTO,
        "EMAIL_HOST_USER": token,
        "EMAIL_HOST_PASSWORD": token,
        "EMAIL_USE_TLS": True,
        "EMAIL_USE_SSL": False,
        "POSTMARK_MESSAGE_STREAM": flujo,
    }


class BackendPostmark(_EmailBackendSMTP):
    """SMTP de Django que agrega la cabecera de flujo de mensajes de Postmark."""

    def _send(self, email_message):
        cabeceras = email_message.extra_headers
        if CABECERA_FLUJO.lower() not in {k.lower() for k in cabeceras}:
            cabeceras[CABECERA_FLUJO] = getattr(settings, "POSTMARK_MESSAGE_STREAM", "") or FLUJO_POR_DEFECTO
        return super()._send(email_message)
