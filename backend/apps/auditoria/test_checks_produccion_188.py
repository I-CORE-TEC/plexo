"""Checks de despliegue propios (#188): sólo con --deploy y sólo en producción."""
import importlib
import os
from unittest.mock import patch

from django.core.checks import run_checks
from django.test import SimpleTestCase, override_settings

from apps.auditoria.checks import checks_de_produccion

REAL = dict(ALLOWED_HOSTS=["plexo.example.org"], CORS_ALLOWED_ORIGINS=["https://plexo.example.org"])
LOCAL = dict(ALLOWED_HOSTS=["localhost", "127.0.0.1"], CORS_ALLOWED_ORIGINS=["http://localhost:5173"])


class ChecksDeProduccionTests(SimpleTestCase):
    def _correr(self, entorno="produccion", respaldo="", **cfg):
        base = dict(REAL)
        base.update(cfg)
        with override_settings(ENTORNO=entorno, **base), patch.dict(os.environ, {"RESPALDO_CONTINUO": respaldo}):
            return {m.id for m in checks_de_produccion(None)}

    def test_sin_respaldo_avisa_w001(self):
        self.assertIn("plexo.W001", self._correr())

    def test_con_respaldo_no_avisa_w001(self):
        self.assertNotIn("plexo.W001", self._correr(respaldo="1"))

    def test_fuera_de_produccion_no_emite_nada(self):
        for entorno in ("demo", "desarrollo"):
            self.assertEqual(self._correr(entorno=entorno, **LOCAL), set())

    def test_hosts_locales_avisan_w002(self):
        self.assertIn("plexo.W002", self._correr(ALLOWED_HOSTS=["localhost", "BACKEND", "[::1]"]))

    def test_host_real_no_avisa_w002(self):
        self.assertNotIn("plexo.W002", self._correr(ALLOWED_HOSTS=["localhost", "plexo.example.org"]))

    def test_cors_local_o_vacio_avisa_w003(self):
        self.assertIn("plexo.W003", self._correr(CORS_ALLOWED_ORIGINS=["http://localhost:5173"]))
        self.assertIn("plexo.W003", self._correr(CORS_ALLOWED_ORIGINS=[]))

    def test_cors_real_no_avisa_w003(self):
        self.assertNotIn("plexo.W003", self._correr())

    def test_imagenes_con_valores_de_fabrica_avisan_w004(self):
        real = dict(IMAGENES_PACS_URL="http://orthanc:8042/dicom-web", IMAGENES_VISOR_URL="https://visor.example.org",
                    IMAGENES_PACS_CLAVE="otra", IMAGENES_INSTITUCION_ID=3)
        self.assertNotIn("plexo.W004", self._correr(**real))
        for cambio in (dict(IMAGENES_VISOR_URL="http://localhost:8090"), dict(IMAGENES_PACS_CLAVE="plexo-local"),
                       dict(IMAGENES_INSTITUCION_ID=0)):
            self.assertIn("plexo.W004", self._correr(**{**real, **cambio}), cambio)
        self.assertNotIn("plexo.W004", self._correr(IMAGENES_PACS_URL="", IMAGENES_INSTITUCION_ID=0))

    def test_configuracion_completa_no_avisa(self):
        self.assertEqual(self._correr(respaldo="1"), set())


class CompuertaDeDespliegueTests(SimpleTestCase):
    def _run(self, deploy, **cfg):
        with override_settings(ENTORNO="produccion", **LOCAL, **cfg), patch.dict(os.environ, {"RESPALDO_CONTINUO": ""}):
            return run_checks(include_deployment_checks=deploy)

    def test_deploy_incluye_los_avisos(self):
        ids = {m.id for m in self._run(True)}
        self.assertTrue({"plexo.W001", "plexo.W002", "plexo.W003"} <= ids)

    def test_sin_deploy_no_hay_ids_plexo(self):
        """El arranque no cambia: los checks no corren fuera de --deploy."""
        self.assertFalse([m for m in self._run(False) if m.id.startswith("plexo.")])

    def test_silenciado_queda_marcado_como_tal(self):
        msgs = self._run(True, SILENCED_SYSTEM_CHECKS=["plexo.W001"])
        w001 = [m for m in msgs if m.id == "plexo.W001"]
        self.assertTrue(w001)
        with override_settings(SILENCED_SYSTEM_CHECKS=["plexo.W001"]):
            self.assertTrue(all(m.is_silenced() for m in w001))
        with override_settings(SILENCED_SYSTEM_CHECKS=[]):
            self.assertFalse(any(m.is_silenced() for m in w001))


class SettingsSilenciadosTests(SimpleTestCase):
    def _cargar(self, valor):
        with patch.dict(os.environ, {"DJANGO_DEBUG": "true"}, clear=False):
            if valor is None:
                os.environ.pop("DJANGO_CHECKS_SILENCIADOS", None)
            else:
                os.environ["DJANGO_CHECKS_SILENCIADOS"] = valor
            return list(importlib.reload(importlib.import_module("config.settings")).SILENCED_SYSTEM_CHECKS)

    def test_parsea_lista_separada_por_comas(self):
        try:
            self.assertEqual(self._cargar(" plexo.W001, ,plexo.W002 "), ["plexo.W001", "plexo.W002"])
            self.assertEqual(self._cargar(None), [])
        finally:
            importlib.reload(importlib.import_module("config.settings"))
