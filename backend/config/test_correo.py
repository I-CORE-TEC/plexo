"""
Correo con Postmark por SMTP (#123): derivación de la configuración, cabecera
de flujo de mensajes y arranque seguro. Sin red: el socket SMTP se simula.
"""

import logging
from unittest import mock

from django.core.mail import EmailMessage
from django.test import SimpleTestCase, override_settings

from config import correo

TOKEN = "token-de-prueba-0000"


class DerivacionPostmarkTests(SimpleTestCase):
    def test_sin_proveedor_no_cambia_nada(self):
        self.assertIsNone(correo.derivar_postmark({}, entorno="produccion", debug=False))
        self.assertIsNone(correo.derivar_postmark({"EMAIL_PROVEEDOR": ""}, entorno="desarrollo", debug=True))

    def test_postmark_con_token_deriva_host_puerto_tls_y_credenciales(self):
        cfg = correo.derivar_postmark(
            {"EMAIL_PROVEEDOR": "Postmark", "POSTMARK_SERVER_TOKEN": TOKEN},
            entorno="produccion", debug=False,
        )
        self.assertEqual(cfg["EMAIL_BACKEND"], "config.correo.BackendPostmark")
        self.assertEqual(cfg["EMAIL_HOST"], "smtp.postmarkapp.com")
        self.assertEqual(cfg["EMAIL_PORT"], 587)
        self.assertTrue(cfg["EMAIL_USE_TLS"])
        self.assertFalse(cfg["EMAIL_USE_SSL"])
        self.assertEqual(cfg["EMAIL_HOST_USER"], TOKEN)
        self.assertEqual(cfg["EMAIL_HOST_PASSWORD"], TOKEN)
        self.assertEqual(cfg["POSTMARK_MESSAGE_STREAM"], "outbound")

    def test_flujo_de_mensajes_configurable(self):
        cfg = correo.derivar_postmark(
            {"EMAIL_PROVEEDOR": "postmark", "POSTMARK_SERVER_TOKEN": TOKEN, "POSTMARK_MESSAGE_STREAM": "transaccional"},
            entorno="produccion", debug=False,
        )
        self.assertEqual(cfg["POSTMARK_MESSAGE_STREAM"], "transaccional")

    def test_produccion_sin_token_no_arranca(self):
        with self.assertRaises(RuntimeError) as cm:
            correo.derivar_postmark({"EMAIL_PROVEEDOR": "postmark"}, entorno="produccion", debug=False)
        self.assertIn("POSTMARK_SERVER_TOKEN", str(cm.exception))

    def test_fuera_de_produccion_sin_token_cae_a_consola_con_aviso(self):
        with self.assertLogs("config.correo", level="WARNING") as logs:
            cfg = correo.derivar_postmark({"EMAIL_PROVEEDOR": "postmark", "POSTMARK_SERVER_TOKEN": "  "},
                                          entorno="desarrollo", debug=True)
        self.assertEqual(cfg["EMAIL_BACKEND"], "django.core.mail.backends.console.EmailBackend")
        self.assertIn("POSTMARK_SERVER_TOKEN", "\n".join(logs.output))

    def test_proveedor_desconocido_falla(self):
        with self.assertRaises(RuntimeError):
            correo.derivar_postmark({"EMAIL_PROVEEDOR": "otro"}, entorno="desarrollo", debug=True)

    def test_el_token_nunca_se_loguea(self):
        with self.assertNoLogs("config.correo", level="DEBUG"):
            correo.derivar_postmark({"EMAIL_PROVEEDOR": "postmark", "POSTMARK_SERVER_TOKEN": TOKEN},
                                    entorno="produccion", debug=False)


@override_settings(POSTMARK_MESSAGE_STREAM="outbound", DEFAULT_FROM_EMAIL="no-responder@correo.example.org")
class CabeceraDeFlujoTests(SimpleTestCase):
    def _enviar(self, **kwargs):
        backend = correo.BackendPostmark(host="smtp.postmarkapp.com", port=587, username=TOKEN, password=TOKEN,
                                         use_tls=True)
        with mock.patch("django.core.mail.backends.smtp.smtplib.SMTP") as smtp:
            backend.send_messages([EmailMessage("Hola", "Cuerpo", to=["a@example.org"], **kwargs)])
        conexion = smtp.return_value
        conexion.login.assert_called_once_with(TOKEN, TOKEN)
        return conexion.sendmail.call_args.args[2].decode("utf-8", "replace")

    def test_agrega_la_cabecera_del_flujo(self):
        self.assertIn("X-PM-Message-Stream: outbound", self._enviar())

    @override_settings(POSTMARK_MESSAGE_STREAM="transaccional")
    def test_usa_el_flujo_configurado(self):
        self.assertIn("X-PM-Message-Stream: transaccional", self._enviar())

    def test_respeta_una_cabecera_ya_puesta(self):
        crudo = self._enviar(headers={"X-PM-Message-Stream": "broadcast"})
        self.assertIn("X-PM-Message-Stream: broadcast", crudo)
        self.assertNotIn("X-PM-Message-Stream: outbound", crudo)
