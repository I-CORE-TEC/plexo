"""
Procesos periódicos (#30): una falla deja señal y un proceso colgado no frena a los demás.
"""
from contextlib import contextmanager
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.accounts.models import Membresia, Usuario
from apps.auditoria import latidos
from apps.auditoria.latidos import FalloPeriodico, Latido, latir, registrar_fallo
from apps.auditoria.periodicas import Planificador, reciclar_conexiones
from apps.casos.models import Notificacion
from apps.instituciones.models import Institucion


class FalloPeriodicoTests(APITestCase):
    def setUp(self):
        inst = Institucion.objects.create(nombre="Hospital Central")
        self.user = Usuario.objects.create_user("jefe@test.local", "x")
        Membresia.objects.create(usuario=self.user, institucion=inst, rol="admin", activo=True)
        self.client.force_authenticate(self.user)

    def test_dos_fallos_seguidos_ponen_el_servicio_en_falló_y_dan_503(self):
        latir("correr_tiempos")
        registrar_fallo("correr_tiempos", "Salió con código 1: boom")
        registrar_fallo("correr_tiempos", "Salió con código 1: boom")
        d = latidos.estado()
        self.assertEqual(d["servicios"]["correr_tiempos"]["estado"], "falló")
        self.assertEqual(d["servicios"]["correr_tiempos"]["fallos_consecutivos"], 2)
        self.assertIn("boom", d["servicios"]["correr_tiempos"]["detalle"])
        self.assertEqual(d["atrasados"].count("correr_tiempos"), 1)
        self.assertEqual(self.client.get("/api/estado/").status_code, 503)

    def test_un_solo_fallo_no_alerta_pero_se_cuenta(self):
        latir("correr_tiempos")
        registrar_fallo("correr_tiempos", "x")
        d = latidos.estado()
        s = d["servicios"]["correr_tiempos"]
        self.assertEqual(s["fallos_consecutivos"], 1)
        self.assertEqual(s["estado"], "al día")
        self.assertIn("ultimo_fallo_hace_segundos", s)
        self.assertNotIn("correr_tiempos", d["atrasados"])

    def test_el_respaldo_alerta_con_un_solo_fallo(self):
        latir("respaldar")
        registrar_fallo("respaldar", "sin espacio")
        d = latidos.estado()
        self.assertEqual(d["servicios"]["respaldar"]["estado"], "falló")
        self.assertIn("respaldar", d["atrasados"])

    def test_un_latido_posterior_borra_la_cuenta_y_vuelve_al_día(self):
        latir("correr_tiempos")
        registrar_fallo("correr_tiempos", "x")
        registrar_fallo("correr_tiempos", "x")
        latir("correr_tiempos")
        s = latidos.estado()["servicios"]["correr_tiempos"]
        self.assertEqual(s["estado"], "al día")
        self.assertEqual(s["fallos_consecutivos"], 0)
        self.assertEqual(FalloPeriodico.objects.get(servicio="correr_tiempos").consecutivos, 0)

    def test_fallo_y_atraso_juntos_aparecen_una_sola_vez(self):
        registrar_fallo("respaldar", "x")
        Latido.objects.create(servicio="respaldar")
        Latido.objects.filter(servicio="respaldar").update(momento="2000-01-01T00:00:00Z")
        self.assertEqual(latidos.estado()["atrasados"].count("respaldar"), 1)

    def test_registrar_fallo_nunca_explota(self):
        with patch("apps.auditoria.latidos.FalloPeriodico.objects.select_for_update",
                   side_effect=Exception("tabla bloqueada")), \
             patch("apps.auditoria.latidos.FalloPeriodico.objects.get_or_create",
                   side_effect=Exception("tabla bloqueada")):
            registrar_fallo("correr_tiempos", "x")  # no explota


class HijoFalso:
    """Un proceso hijo que termina cuando el reloj pasa de `fin` (o nunca)."""

    def __init__(self, reloj, fin=None, rc=0, stderr=""):
        self.reloj, self.fin, self.rc, self.stderr = reloj, fin, rc, stderr
        self.terminado = self.matado = False

    def poll(self):
        if self.terminado or self.matado:
            return -15
        if self.fin is not None and self.reloj.t >= self.fin:
            return self.rc
        return None

    def terminate(self):
        self.terminado = True

    def kill(self):
        self.matado = True

    def wait(self, timeout=None):
        return self.poll()

    def cola_stderr(self):
        return self.stderr


class RelojFalso:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def dormir(self, s):
        self.t += s


class PlanificadorTests(TestCase):
    def armar(self, hijos, tareas, intervalo=10, timeout=None):
        reloj = RelojFalso()
        lanzados = []

        def lanzar(nombre, argv):
            h = hijos[nombre](reloj)
            lanzados.append((nombre, reloj.t, h))
            return h

        p = Planificador(tareas, intervalo, timeout=timeout, lanzar=lanzar,
                         reloj=reloj, dormir=reloj.dormir, salida=StringIO())
        return p, reloj, lanzados

    def avanzar(self, p, reloj, segundos):
        for _ in range(segundos):
            p.tick()
            reloj.dormir(1)

    def test_una_tarea_colgada_no_frena_a_las_demas(self):
        p, reloj, lanzados = self.armar(
            {"correr_tiempos": lambda r: HijoFalso(r, fin=None),
             "revisar_boxes": lambda r: HijoFalso(r, fin=r.t + 1)},
            ["correr_tiempos", "revisar_boxes"], intervalo=10, timeout=1000)
        self.avanzar(p, reloj, 35)
        self.assertEqual(sum(1 for n, *_ in lanzados if n == "correr_tiempos"), 1)
        self.assertGreaterEqual(sum(1 for n, *_ in lanzados if n == "revisar_boxes"), 3)

    def test_la_tarea_colgada_se_corta_y_registra_fallo(self):
        p, reloj, lanzados = self.armar(
            {"correr_tiempos": lambda r: HijoFalso(r, fin=None)}, ["correr_tiempos"],
            intervalo=10, timeout=20)
        self.avanzar(p, reloj, 25)
        self.assertTrue(lanzados[0][2].terminado)
        f = FalloPeriodico.objects.get(servicio="correr_tiempos")
        self.assertIn("Superó 20 s", f.detalle)

    def test_termina_con_error_registra_el_codigo(self):
        p, reloj, _ = self.armar(
            {"recordar_turnos": lambda r: HijoFalso(r, fin=r.t + 1, rc=3, stderr="a\nTraceback boom\n")},
            ["recordar_turnos"], intervalo=100)
        self.avanzar(p, reloj, 4)
        f = FalloPeriodico.objects.get(servicio="recordar_turnos")
        self.assertIn("código 3", f.detalle)
        self.assertIn("boom", f.detalle)

    def test_nunca_hay_dos_instancias_de_la_misma_tarea(self):
        p, reloj, lanzados = self.armar(
            {"correr_tiempos": lambda r: HijoFalso(r, fin=r.t + 25)}, ["correr_tiempos"],
            intervalo=10, timeout=1000)
        self.avanzar(p, reloj, 24)
        self.assertEqual(len(lanzados), 1)
        self.avanzar(p, reloj, 4)  # terminó: arranca enseguida porque se pasó del intervalo
        self.assertEqual(len(lanzados), 2)

    def test_una_vez_falla_si_alguna_tarea_falla(self):
        reloj = RelojFalso()

        def lanzar(nombre, argv):
            return HijoFalso(reloj, fin=reloj.t + 1, rc=0 if nombre == "revisar_boxes" else 2)

        base = "apps.auditoria.management.commands.correr_periodicas"
        with patch(f"{base}.lanzar_subproceso", lanzar), \
             patch(f"{base}.RELOJ", reloj), patch(f"{base}.DORMIR", reloj.dormir):
            with self.assertRaises(CommandError):
                call_command("correr_periodicas", "revisar_boxes", "correr_tiempos",
                             "--intervalo", "10", "--una-vez", stdout=StringIO())
        self.assertTrue(FalloPeriodico.objects.filter(servicio="correr_tiempos").exists())
        self.assertFalse(FalloPeriodico.objects.filter(servicio="revisar_boxes").exists())

    def test_tarea_desconocida(self):
        with self.assertRaises(CommandError):
            call_command("correr_periodicas", "nada", "--intervalo", "10", "--una-vez")


class CandadoTests(TestCase):
    @contextmanager
    def _ocupado(self, *a, **k):
        yield False

    def test_sin_candado_no_avisa_ni_late(self):
        for cmd, modulo in (("recordar_turnos", "apps.agenda.management.commands.recordar_turnos"),
                            ("alertar_saturacion", "apps.red.management.commands.alertar_saturacion")):
            with patch(f"{modulo}.candado_exclusivo", self._ocupado):
                out = StringIO()
                call_command(cmd, stdout=out)
            self.assertIn("otra pasada", out.getvalue())
        self.assertEqual(Notificacion.objects.count(), 0)
        self.assertEqual(Latido.objects.count(), 0)


class ReciclarConexionesTests(TransactionTestCase):
    """`_fallo` no puede matar la transacción de quien lo llama (CI de #30)."""

    def test_fuera_de_una_transaccion_cierra_la_conexion(self):
        connection.ensure_connection()
        reciclar_conexiones()
        self.assertIsNone(connection.connection)
        self.assertTrue(Latido.objects.count() >= 0)  # reconecta sola

    def test_dentro_de_una_transaccion_no_la_toca(self):
        with transaction.atomic():
            Latido.objects.create(servicio="x")
            reciclar_conexiones()
            self.assertIsNotNone(connection.connection)
            self.assertTrue(Latido.objects.filter(servicio="x").exists())


class RepartosVigiladosTests(TestCase):
    def test_el_listener_de_repartos_esta_entre_los_esperados(self):
        self.assertEqual(latidos.ESPERADOS["repartos_eventos"], 10 * 60)

    def test_un_listener_callado_se_reporta_atrasado(self):
        latir("repartos_eventos")
        Latido.objects.filter(servicio="repartos_eventos").update(
            momento=timezone.now() - timedelta(minutes=11))
        datos = latidos.estado()
        self.assertEqual(datos["servicios"]["repartos_eventos"]["estado"], "atrasado")
        self.assertIn("repartos_eventos", datos["atrasados"])


class IntegracionesVigiladasTests(TestCase):
    def test_el_worker_de_integraciones_callado_se_reporta_atrasado(self):
        # #172 AUD-006: el worker que despacha los POST late en cada pasada.
        latir("integraciones")
        Latido.objects.filter(servicio="integraciones").update(
            momento=timezone.now() - timedelta(minutes=11))
        datos = latidos.estado()
        self.assertEqual(datos["servicios"]["integraciones"]["estado"], "atrasado")
        self.assertIn("integraciones", datos["atrasados"])
