"""Cupo de exportación en el CSV de seguimiento y el de actividad (#172, AUD-010).

Reloj controlado y cache compartido limpio; datos sintéticos.
"""
from unittest.mock import patch

from django.core.cache import caches
from django.test import override_settings
from rest_framework.test import APITestCase

from .test_seguimiento import SeguimientoSetup
from .test_vigencias import VigenciasApiSetup

INICIO = 1_800_000_000.0
TASAS = {"exportacion": "2/hour", "importacion": "2/hour", "fhir_busqueda": "2/minute"}


class CupoMixin:
    def preparar_cupo(self):
        self.reloj = self.enterContext(patch("apps.limites_acciones._reloj", return_value=INICIO))
        caches["portal"].clear()
        self.addCleanup(caches["portal"].clear)

    def assert_limitado(self, respuesta):
        self.assertEqual(respuesta.status_code, 429)
        self.assertGreater(int(respuesta["Retry-After"]), 0)
        self.assertIn("Alcanzaste el máximo", respuesta.json()["detail"])


@override_settings(ACCIONES_THROTTLE_RATES=TASAS)
class CupoSeguimientoCsvTests(CupoMixin, SeguimientoSetup, APITestCase):
    def setUp(self):
        super().setUp()
        self.preparar_cupo()

    def csv(self):
        return self.client.get(self.url, {"institucion": self.institucion.pk, "formato": "csv"})

    def test_csv_de_seguimiento_se_limita_y_el_json_no_consume(self):
        for _ in range(2):
            self.assertEqual(self.csv().status_code, 200)
        self.assert_limitado(self.csv())
        # La consulta en pantalla sigue disponible con el cupo agotado.
        self.assertEqual(self.client.get(self.url, {"institucion": self.institucion.pk}).status_code, 200)
        self.reloj.return_value = INICIO + 3601
        self.assertEqual(self.csv().status_code, 200)


@override_settings(ACCIONES_THROTTLE_RATES=TASAS)
class CupoActividadCsvTests(CupoMixin, VigenciasApiSetup, APITestCase):
    def setUp(self):
        super().setUp()
        self.preparar_cupo()

    def test_csv_de_actividad_se_limita_y_la_consulta_json_no_consume(self):
        url = self.base + "actividad/"
        for _ in range(2):
            self.assertEqual(self.client.get(url, {"formato": "csv"}).status_code, 200)
        self.assert_limitado(self.client.get(url, {"formato": "csv"}))
        self.assertEqual(self.client.get(url).status_code, 200)
