"""Cupos de acciones caras por cuenta (#172, AUD-010).

Un alcance por tipo de acción: exportación (CSV y XLSX), importación de
padrón y búsqueda FHIR. Reloj controlado y cache compartido limpio; datos
sintéticos.
"""
from unittest.mock import patch

from django.core.cache import caches
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.accounts.models import Membresia, Usuario
from apps.financiadores import models as m
from apps.instituciones.models import Institucion

INICIO = 1_800_000_000.0
TASAS = {"exportacion": "2/hour", "importacion": "2/hour", "fhir_busqueda": "2/minute"}


@override_settings(ACCIONES_THROTTLE_RATES=TASAS)
class LimitesAccionesTests(APITestCase):
    def setUp(self):
        self.reloj = self.enterContext(patch("apps.limites_acciones._reloj", return_value=INICIO))
        caches["portal"].clear()
        self.addCleanup(caches["portal"].clear)
        self.org = m.Financiador.objects.create(nombre="Organización ficticia", tipo="mutual")
        self.admin = Usuario.objects.create_user("cupo-admin@example.test", "clave-test")
        m.MembresiaFinanciador.objects.create(financiador=self.org, usuario=self.admin, rol="admin")
        self.otro = Usuario.objects.create_user("cupo-otro@example.test", "clave-test")
        m.MembresiaFinanciador.objects.create(financiador=self.org, usuario=self.otro, rol="admin")
        self.inst = Institucion.objects.create(nombre="Hospital ficticio")
        self.medico = Usuario.objects.create_user("cupo-medico@example.test", "clave-test")
        Membresia.objects.create(usuario=self.medico, institucion=self.inst, rol="medico", activo=True)
        self.padron = f"/api/financiadores/{self.org.pk}/padron/exportar/"

    def como(self, usuario):
        self.client.force_authenticate(usuario)

    def assert_limitado(self, respuesta):
        self.assertEqual(respuesta.status_code, 429)
        self.assertTrue(int(respuesta["Retry-After"]) > 0)
        self.assertIn("Alcanzaste el máximo", respuesta.json()["detail"] if "detail" in respuesta.json()
                      else respuesta.json()["issue"][0]["diagnostics"])

    def test_exportacion_xlsx_agota_el_cupo_de_la_cuenta_y_no_el_de_otra(self):
        self.como(self.admin)
        for _ in range(2):
            self.assertEqual(self.client.get(self.padron).status_code, 200)
        limitado = self.client.get(self.padron)
        self.assert_limitado(limitado)
        self.assertIn("Volvé a intentar en", limitado.json()["detail"])
        # El cupo es por persona: la misma IP (NAT de un hospital) no comparte.
        self.como(self.otro)
        self.assertEqual(self.client.get(self.padron).status_code, 200)

    def test_la_ventana_vencida_vuelve_a_permitir(self):
        self.como(self.admin)
        for _ in range(2):
            self.client.get(self.padron)
        self.assert_limitado(self.client.get(self.padron))
        self.reloj.return_value = INICIO + 3601
        self.assertEqual(self.client.get(self.padron).status_code, 200)

    def test_exportacion_csv_comparte_alcance_y_el_listado_no_consume(self):
        self.como(self.medico)
        for _ in range(3):
            self.assertEqual(self.client.get("/api/casos/").status_code, 200)
        for _ in range(2):
            self.assertEqual(self.client.get("/api/casos/?formato=csv").status_code, 200)
        self.assert_limitado(self.client.get("/api/casos/?formato=csv"))
        # El listado JSON de la misma pantalla sigue disponible.
        self.assertEqual(self.client.get("/api/casos/").status_code, 200)

    def test_importacion_se_limita_antes_de_leer_el_archivo(self):
        self.como(self.admin)
        url = f"/api/financiadores/{self.org.pk}/importaciones/"
        for _ in range(2):
            self.assertEqual(self.client.post(url, {}, format="multipart").status_code, 400)
        self.assert_limitado(self.client.post(url, {}, format="multipart"))
        # Consultar el historial de importaciones no consume cupo.
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_busqueda_fhir_responde_operation_outcome(self):
        self.como(self.medico)
        for _ in range(2):
            self.assertEqual(self.client.get("/fhir/Organization").status_code, 200)
        limitado = self.client.get("/fhir/Organization")
        self.assert_limitado(limitado)
        cuerpo = limitado.json()
        self.assertEqual(cuerpo["resourceType"], "OperationOutcome")
        self.assertEqual(cuerpo["issue"][0]["code"], "throttled")
        # La lectura puntual no es búsqueda y no queda bloqueada.
        self.assertEqual(self.client.get(f"/fhir/Organization/{self.inst.pk}").status_code, 200)

    def test_si_el_cache_falla_la_accion_sigue(self):
        self.como(self.admin)
        with patch("apps.limites_acciones.LimiteAccion.allow_request", side_effect=RuntimeError("cache caído")), \
                self.assertLogs("apps.limites_acciones", level="ERROR"):
            for _ in range(3):
                self.assertEqual(self.client.get(self.padron).status_code, 200)

    def test_exportar_padron_de_ciudadanos_se_limita_por_cuenta(self):
        self.como(self.medico)
        for _ in range(2):
            # Falla la validación (400), pero el intento ya ocupó un lugar del cupo.
            self.assertEqual(self.client.post("/api/ciudadanos/exportar/", {}, format="json").status_code, 400)
        self.assert_limitado(self.client.post("/api/ciudadanos/exportar/", {}, format="json"))
        self.como(self.admin)
        self.assertEqual(self.client.post("/api/ciudadanos/exportar/", {}, format="json").status_code, 400)

    def test_busquedas_fhir_de_paciente_y_encuentro_comparten_el_cupo(self):
        self.como(self.medico)
        self.assertEqual(self.client.get("/fhir/Patient", {"identifier": "1"}).status_code, 200)
        self.assertEqual(self.client.get("/fhir/Encounter").status_code, 200)
        self.assert_limitado(self.client.get("/fhir/Patient", {"identifier": "1"}))
        self.assert_limitado(self.client.get("/fhir/Encounter"))
        self.reloj.return_value = INICIO + 61
        self.assertEqual(self.client.get("/fhir/Encounter").status_code, 200)

    def test_sin_autenticar_no_se_cuenta_y_sigue_rechazado(self):
        for _ in range(4):
            self.assertIn(self.client.get("/fhir/Organization").status_code, (401, 403))
        self.como(self.medico)
        self.assertEqual(self.client.get("/fhir/Organization").status_code, 200)
