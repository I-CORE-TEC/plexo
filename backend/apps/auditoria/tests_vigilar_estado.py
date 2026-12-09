"""Monitor de `/api/estado/` (#30): avisa al fallar, repite mientras siga y avisa al recuperarse."""
import json
from io import StringIO
from unittest.mock import patch

from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from apps.auditoria import latidos
from apps.auditoria.latidos import Latido, latir, registrar_fallo
from apps.auditoria.monitor import Monitor

HEALTH = "http://backend:8000/api/health/"


class Respuesta:
    def __init__(self, status=200):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Red:
    """Opener falso: registra cada pedido y responde según `health` / `webhook_falla`."""

    def __init__(self):
        self.health = 200  # código, o una excepción para simular caída
        self.webhook_falla = False
        self.pedidos = []

    def __call__(self, pedido, timeout):
        self.pedidos.append((pedido, timeout))
        if pedido.full_url == HEALTH:
            if isinstance(self.health, Exception):
                raise self.health
            return Respuesta(self.health)
        if self.webhook_falla:
            raise OSError("webhook caído")
        return Respuesta(200)

    def webhooks(self):
        return [(p, t) for p, t in self.pedidos if p.full_url != HEALTH]


class Reloj:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class VigilarEstadoTests(TestCase):
    def armar(self, **kw):
        self.red, self.reloj, self.salida = Red(), Reloj(), StringIO()
        kw.setdefault("repetir_min", 60)
        self.monitor = Monitor(HEALTH, reloj=self.reloj, abrir=self.red, salida=self.salida, **kw)
        return self.monitor

    def romper(self):
        """Deja `correr_tiempos` en «falló» (2 fallos seguidos) y el resto sin problemas."""
        registrar_fallo("correr_tiempos", "boom")
        registrar_fallo("correr_tiempos", "boom")

    def arreglar(self):
        latir("correr_tiempos")

    def test_sin_problemas_no_avisa_y_deja_su_latido(self):
        m = self.armar(correos=["a@x.org"], webhook="http://hook/x")
        self.assertEqual(m.pasada(), {})
        self.assertEqual(mail.outbox, [])
        self.assertEqual(self.red.webhooks(), [])
        self.assertEqual(Latido.objects.get(servicio="vigilar_estado").detalle, "ok")

    def test_su_latido_no_entra_en_el_estado_ni_se_alerta_a_si_mismo(self):
        self.armar().pasada()
        datos = latidos.estado()
        self.assertNotIn("vigilar_estado", datos["servicios"])
        self.assertNotIn("vigilar_estado", datos["atrasados"])

    def test_alerta_repite_y_recuperacion_con_reloj_falso(self):
        m = self.armar(correos=["a@x.org", "b@x.org"], repetir_min=60)
        self.romper()
        self.assertIn("correr_tiempos", m.pasada())
        self.assertEqual(len(mail.outbox), 1)  # transición a alerta
        self.reloj.t += 59 * 60
        m.pasada()
        self.assertEqual(len(mail.outbox), 1)  # todavía no toca repetir
        self.reloj.t += 60
        m.pasada()
        self.assertEqual(len(mail.outbox), 2)  # pasó la hora: repite
        self.assertIn("SIGUE", mail.outbox[1].subject)
        self.arreglar()
        self.assertEqual(m.pasada(), {})
        self.assertEqual(len(mail.outbox), 3)
        self.assertIn("RECUPERADO", mail.outbox[2].subject)
        m.pasada()
        self.assertEqual(len(mail.outbox), 3)  # ya recuperado: silencio
        # Una nueva falla vuelve a avisar sin esperar al reloj.
        self.romper()
        m.pasada()
        self.assertEqual(len(mail.outbox), 4)

    def test_un_problema_nuevo_avisa_aunque_no_haya_vencido_la_repeticion(self):
        m = self.armar(correos=["a@x.org"])
        self.romper()
        m.pasada()
        self.red.health = 503
        self.assertEqual(set(m.pasada()), {"correr_tiempos", "health"})
        self.assertEqual(len(mail.outbox), 2)

    def test_correo_con_destinatarios_y_asunto(self):
        m = self.armar(correos=["a@x.org", "b@x.org"])
        self.romper()
        m.pasada()
        self.assertEqual(mail.outbox[0].to, ["a@x.org", "b@x.org"])
        self.assertIn("ALERTA", mail.outbox[0].subject)
        self.assertIn("correr_tiempos", mail.outbox[0].body)

    def test_webhook_recibe_json_con_los_campos_pedidos(self):
        m = self.armar(webhook="http://hook.local/alerta")
        self.romper()
        m.pasada()
        (pedido, timeout), = self.red.webhooks()
        self.assertEqual(pedido.get_method(), "POST")
        self.assertEqual(timeout, 10)
        cuerpo = json.loads(pedido.data)
        self.assertEqual(set(cuerpo), {"estado", "atrasados", "detalle", "momento"})
        self.assertEqual(cuerpo["estado"], "alerta")
        self.assertEqual(cuerpo["atrasados"], ["correr_tiempos"])
        self.arreglar()
        m.pasada()
        self.assertEqual(json.loads(self.red.webhooks()[1][0].data)["estado"], "recuperado")

    def test_siempre_deja_una_linea_error_en_el_log(self):
        m = self.armar()  # sin canales: solo log
        self.romper()
        m.pasada()
        lineas = [l for l in self.salida.getvalue().splitlines() if " ERROR " in l]
        self.assertEqual(len(lineas), 1)
        self.assertIn("correr_tiempos", lineas[0])

    def test_un_canal_que_falla_no_tumba_al_monitor_ni_al_otro_canal(self):
        m = self.armar(correos=["a@x.org"], webhook="http://hook.local/alerta")
        self.red.webhook_falla = True
        self.romper()
        with patch("apps.auditoria.monitor.send_mail", side_effect=OSError("smtp caído")):
            m.pasada()  # no lanza
        log = self.salida.getvalue()
        self.assertIn("no se pudo enviar el correo", log)
        self.assertIn("no se pudo llamar al webhook", log)
        # El webhook se intentó pese a que el correo falló, y el monitor sigue vivo.
        self.assertEqual(len(self.red.webhooks()), 1)
        self.assertEqual(Latido.objects.get(servicio="vigilar_estado").detalle, "alerta")

    def test_health_caido_o_no_200_es_alerta(self):
        m = self.armar(correos=["a@x.org"])
        self.red.health = TimeoutError("timeout")
        self.assertEqual(list(m.pasada()), ["health"])
        self.assertEqual(self.red.pedidos[0][1], 10)  # timeout de 10 s
        self.red.health = 200
        self.assertEqual(m.pasada(), {})
        self.red.health = 502
        self.assertIn("502", m.pasada()["health"])

    def test_si_no_se_puede_evaluar_el_estado_es_una_alerta(self):
        def roto():
            raise RuntimeError("base caída")

        m = self.armar(evaluar_estado=roto)
        self.assertIn("base caída", m.pasada()["estado"])

    def test_esquema_no_http_se_rechaza(self):
        m = self.armar(webhook="file:///etc/passwd")
        self.romper()
        m.pasada()
        self.assertEqual(self.red.webhooks(), [])
        self.assertIn("debe ser http(s)", self.salida.getvalue())


class VigilarEstadoComandoTests(TestCase):
    def correr(self, *args, env=None):
        salida = StringIO()
        with patch.dict("os.environ", {"MONITOR_HEALTH_URL": HEALTH, **(env or {})}), \
                patch("apps.auditoria.monitor._abrir", Red()):
            call_command("vigilar_estado", "--una-vez", *args, stdout=salida)
        return salida.getvalue()

    def test_una_vez_sale_bien_si_todo_esta_en_orden(self):
        self.correr()
        self.assertTrue(Latido.objects.filter(servicio="vigilar_estado").exists())

    def test_una_vez_sale_con_error_si_hay_algo_mal(self):
        registrar_fallo("respaldar", "sin espacio")  # el respaldo alerta con un fallo
        with self.assertRaises(CommandError) as ctx:
            self.correr()
        self.assertIn("respaldar", str(ctx.exception))

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_correos_y_repeticion_se_leen_del_entorno(self):
        registrar_fallo("respaldar", "sin espacio")
        with self.assertRaises(CommandError):
            self.correr(env={"ALERTA_ESTADO_CORREOS": "uno@x.org, dos@x.org"})
        self.assertEqual(mail.outbox[0].to, ["uno@x.org", "dos@x.org"])

    def test_sin_canales_configurados_solo_loguea(self):
        registrar_fallo("respaldar", "sin espacio")
        with self.assertRaises(CommandError):
            self.correr(env={"ALERTA_ESTADO_CORREOS": "", "ALERTA_ESTADO_WEBHOOK": ""})
        self.assertEqual(mail.outbox, [])
