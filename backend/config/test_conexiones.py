"""
Presupuesto de conexiones y límites de tiempo de la base (#172, AUD-020).

Cubre tres cosas: que el entorno se traduzca en las OPTIONS esperadas de
`DATABASES`, que `gunicorn.conf.py` fije los límites sólo para los workers web
y que PostgreSQL de verdad corte lo que pasa de esos límites sin tocar a los
procesos que no los piden (migraciones, comandos de gestión, respaldos).
"""

import os
import runpy
import time
from pathlib import Path
from unittest import SkipTest, mock

from django.core.exceptions import ImproperlyConfigured
from django.db.backends.postgresql.base import DatabaseWrapper
from django.db import InternalError, OperationalError, connection, transaction
from django.test import SimpleTestCase, TestCase

from config.conexiones import aplicar_a_postgres, opciones_de_sesion

BACKEND_DIR = Path(__file__).resolve().parent.parent
GUNICORN_CONF = BACKEND_DIR / "gunicorn.conf.py"
POSTGRES = "django.db.backends.postgresql"


def _base():
    return {"ENGINE": POSTGRES, "NAME": "salud", "OPTIONS": {}}


class OpcionesDesdeElEntornoTests(SimpleTestCase):
    def test_sin_variables_conserva_el_comportamiento_de_siempre(self):
        base = aplicar_a_postgres(_base(), {})
        self.assertEqual(base["CONN_MAX_AGE"], 600)
        self.assertIs(base["CONN_HEALTH_CHECKS"], True)
        self.assertNotIn("options", base["OPTIONS"])

    def test_los_tres_limites_salen_como_parametros_de_sesion(self):
        entorno = {
            "DB_STATEMENT_TIMEOUT_MS": "30000",
            "DB_LOCK_TIMEOUT_MS": "5000",
            "DB_IDLE_IN_TRANSACTION_TIMEOUT_MS": "60000",
        }
        base = aplicar_a_postgres(_base(), entorno)
        self.assertEqual(
            base["OPTIONS"]["options"],
            "-c statement_timeout=30000 -c lock_timeout=5000 -c idle_in_transaction_session_timeout=60000",
        )

    def test_cero_o_vacio_apaga_el_limite(self):
        self.assertEqual(opciones_de_sesion({"DB_STATEMENT_TIMEOUT_MS": "0", "DB_LOCK_TIMEOUT_MS": " "}), "")

    def test_conn_max_age_se_toma_del_entorno(self):
        self.assertEqual(aplicar_a_postgres(_base(), {"DB_CONN_MAX_AGE": "0"})["CONN_MAX_AGE"], 0)
        self.assertEqual(aplicar_a_postgres(_base(), {"DB_CONN_MAX_AGE": "45"})["CONN_MAX_AGE"], 45)

    def test_se_suma_a_las_options_de_la_url_sin_pisarlas(self):
        base = {"ENGINE": POSTGRES, "OPTIONS": {"options": "-c search_path=otro", "sslmode": "require"}}
        aplicar_a_postgres(base, {"DB_STATEMENT_TIMEOUT_MS": "1000"})
        self.assertEqual(base["OPTIONS"]["options"], "-c search_path=otro -c statement_timeout=1000")
        self.assertEqual(base["OPTIONS"]["sslmode"], "require")

    def test_otro_motor_no_recibe_options_de_libpq(self):
        base = {"ENGINE": "django.db.backends.sqlite3", "NAME": "x"}
        aplicar_a_postgres(base, {"DB_STATEMENT_TIMEOUT_MS": "1000"})
        self.assertNotIn("OPTIONS", base)

    def test_valor_invalido_falla_al_arrancar_con_el_nombre_de_la_variable(self):
        for crudo in ("abc", "-5", "1.5"):
            with self.subTest(crudo=crudo):
                with self.assertRaisesRegex(ImproperlyConfigured, "DB_STATEMENT_TIMEOUT_MS"):
                    aplicar_a_postgres(_base(), {"DB_STATEMENT_TIMEOUT_MS": crudo})
        with self.assertRaisesRegex(ImproperlyConfigured, "DB_CONN_MAX_AGE"):
            aplicar_a_postgres(_base(), {"DB_CONN_MAX_AGE": "x"})


def _cargar_gunicorn_conf(**entorno):
    """Ejecuta gunicorn.conf.py con `entorno` y devuelve (config, environ resultante)."""
    limpio = {k: v for k, v in os.environ.items() if not k.startswith(("GUNICORN_", "DB_", "WEB_DB_"))}
    limpio.update(entorno)
    with mock.patch.dict(os.environ, limpio, clear=True):
        config = runpy.run_path(str(GUNICORN_CONF))
        return config, dict(os.environ)


class GunicornConfTests(SimpleTestCase):
    def test_defaults_son_los_de_siempre(self):
        config, entorno = _cargar_gunicorn_conf()
        self.assertEqual(config["workers"], 3)
        self.assertEqual(config["timeout"], 30)
        self.assertEqual(config["worker_class"], "sync")
        # El límite de la base de la web acompaña al timeout del worker.
        self.assertEqual(entorno["DB_STATEMENT_TIMEOUT_MS"], "30000")
        self.assertEqual(entorno["DB_IDLE_IN_TRANSACTION_TIMEOUT_MS"], "30000")
        # lock_timeout no tiene valor por defecto.
        self.assertNotIn("DB_LOCK_TIMEOUT_MS", entorno)

    def test_workers_y_timeout_salen_del_entorno(self):
        config, entorno = _cargar_gunicorn_conf(GUNICORN_WORKERS="5", GUNICORN_TIMEOUT="45")
        self.assertEqual((config["workers"], config["timeout"]), (5, 45))
        self.assertEqual(entorno["DB_STATEMENT_TIMEOUT_MS"], "45000")

    def test_precedencia_web_sobre_servicio_sobre_derivado(self):
        _, entorno = _cargar_gunicorn_conf(DB_STATEMENT_TIMEOUT_MS="9000")
        self.assertEqual(entorno["DB_STATEMENT_TIMEOUT_MS"], "9000")
        _, entorno = _cargar_gunicorn_conf(DB_STATEMENT_TIMEOUT_MS="9000", WEB_DB_STATEMENT_TIMEOUT_MS="7000")
        self.assertEqual(entorno["DB_STATEMENT_TIMEOUT_MS"], "7000")
        # 0 explícito para la web apaga el límite.
        _, entorno = _cargar_gunicorn_conf(WEB_DB_STATEMENT_TIMEOUT_MS="0")
        self.assertEqual(entorno["DB_STATEMENT_TIMEOUT_MS"], "0")

    def test_valores_invalidos_abortan_el_arranque(self):
        for nombre, valor in (("GUNICORN_WORKERS", "0"), ("GUNICORN_TIMEOUT", "x"), ("GUNICORN_WORKERS", "-1")):
            with self.subTest(nombre=nombre, valor=valor):
                with self.assertRaisesRegex(SystemExit, nombre):
                    _cargar_gunicorn_conf(**{nombre: valor})

    def test_el_dockerfile_deja_que_gunicorn_lea_su_config(self):
        dockerfile_path = BACKEND_DIR / "Dockerfile"
        if not dockerfile_path.exists():
            raise SkipTest("el Dockerfile no está dentro de la imagen")
        dockerfile = dockerfile_path.read_text(encoding="utf-8")
        cmd = next(linea for linea in dockerfile.splitlines() if linea.startswith("CMD "))
        self.assertIn('"gunicorn"', cmd)
        self.assertIn('"config.wsgi:application"', cmd)
        # Un `--workers`/`--timeout` en el CMD le ganaría a gunicorn.conf.py.
        self.assertNotIn("--workers", cmd)
        self.assertNotIn("--timeout", cmd)
        self.assertIn("WORKDIR /app", dockerfile)  # gunicorn busca ./gunicorn.conf.py


def _conexion_con(options):
    """Conexión nueva (no la del test) con los parámetros de sesión pedidos."""
    opciones = dict(connection.settings_dict.get("OPTIONS") or {})
    if options:
        opciones["options"] = options
    ajustes = {**connection.settings_dict, "OPTIONS": opciones}
    return DatabaseWrapper(ajustes, alias="limites_aud020")


class LimitesEnPostgresTests(TestCase):
    """Contra PostgreSQL real: el límite corta, y sin límite no corta nada."""

    @classmethod
    def setUpClass(cls):
        if connection.vendor != "postgresql":
            raise SkipTest("requiere PostgreSQL")
        super().setUpClass()

    def test_statement_timeout_corta_una_consulta_larga_como_en_un_pedido_web(self):
        extra = _conexion_con(opciones_de_sesion({"DB_STATEMENT_TIMEOUT_MS": "300"}))
        try:
            with extra.cursor() as cur:
                cur.execute("SHOW statement_timeout")
                self.assertEqual(cur.fetchone()[0], "300ms")
                inicio = time.monotonic()
                with self.assertRaises(OperationalError):
                    cur.execute("SELECT pg_sleep(5)")
                self.assertLess(time.monotonic() - inicio, 3)
        finally:
            extra.close()

    def test_lock_timeout_queda_fijado_en_la_sesion(self):
        extra = _conexion_con(opciones_de_sesion({"DB_LOCK_TIMEOUT_MS": "200"}))
        try:
            with extra.cursor() as cur:
                cur.execute("SHOW lock_timeout")
                self.assertEqual(cur.fetchone()[0], "200ms")
        finally:
            extra.close()

    def test_idle_in_transaction_cierra_la_sesion_quieta(self):
        extra = _conexion_con(opciones_de_sesion({"DB_IDLE_IN_TRANSACTION_TIMEOUT_MS": "300"}))
        try:
            extra.set_autocommit(False)
            with extra.cursor() as cur:
                cur.execute("SELECT 1")
            time.sleep(1)
            with self.assertRaises((OperationalError, InternalError)):
                with extra.cursor() as cur:
                    cur.execute("SELECT 1")
        finally:
            extra.close()

    def test_sin_variables_un_comando_largo_no_se_corta(self):
        # Equivale a `migrate`, `procesar_costos` o `respaldar`: no piden límites.
        sin = _conexion_con(opciones_de_sesion({}))
        try:
            with sin.cursor() as cur:
                cur.execute("SHOW statement_timeout")
                self.assertEqual(cur.fetchone()[0], "0")
                cur.execute("SELECT pg_sleep(0.6)")
        finally:
            sin.close()

    def test_la_transaccion_quieta_sin_limite_sobrevive(self):
        # El caso de `manage.py respaldar`: sostiene un snapshot mientras corre pg_dump.
        sin = _conexion_con(opciones_de_sesion({}))
        try:
            sin.set_autocommit(False)
            with sin.cursor() as cur:
                cur.execute("SELECT 1")
            time.sleep(0.8)
            with sin.cursor() as cur:
                cur.execute("SELECT 2")
                self.assertEqual(cur.fetchone()[0], 2)
        finally:
            sin.rollback()
            sin.close()

    def test_la_conexion_normal_de_los_tests_sigue_funcionando(self):
        with transaction.atomic(), connection.cursor() as cur:
            cur.execute("SELECT 1")
            self.assertEqual(cur.fetchone()[0], 1)
