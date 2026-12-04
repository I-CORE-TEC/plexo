"""#13 (tramo 4b): el texto libre «obra social» del padrón se elimina.

Decisión del dueño: "Borrarlos después de revisar" + "Borrarlos directamente,
ya que no hay datos reales aun cargados". No se convierte ni queda como
histórico: el campo `Ciudadano.obra_social` y sus datos se borran, y nada lo
lee ni lo escribe (API, CSV, FHIR, traslados, diagnóstico legado). La cobertura
se consulta en el padrón del financiador y se elige en cada caso.
"""
from django.core.exceptions import FieldDoesNotExist
from django.core.management import get_commands
from django.db import connection
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import Membresia
from apps.fhir.recursos import patient as patient_fhir
from apps.registros.models import Ciudadano

from .test_cobertura import CoberturaSetup


class ObraSocialEliminadaTests(CoberturaSetup, TestCase):
    def setUp(self):
        super().setUp()
        Membresia.objects.create(usuario=self.usuario, institucion=self.institucion, rol="administrativo")
        self.client = APIClient()
        self.client.force_authenticate(self.usuario)

    def test_el_modelo_y_la_tabla_ya_no_tienen_el_campo(self):
        with self.assertRaises(FieldDoesNotExist):
            Ciudadano._meta.get_field("obra_social")
        with connection.cursor() as cursor:
            columnas = {c.name for c in connection.introspection.get_table_description(
                cursor, Ciudadano._meta.db_table)}
        self.assertNotIn("obra_social", columnas)

    def test_la_api_no_lo_devuelve_ni_lo_guarda(self):
        datos = self.client.get(f"/api/ciudadanos/{self.paciente.pk}/", {"institucion": self.institucion.pk}).data
        self.assertNotIn("obra_social", datos)
        self.assertNotIn("declaracion_legada", datos["cobertura_administrativa"])
        alta = self.client.post("/api/ciudadanos/", {"institucion": self.institucion.pk, "nombre": "NN",
                                                    "obra_social": "inventada"}, format="json")
        self.assertEqual(alta.status_code, 201, alta.data)
        self.assertNotIn("obra_social", alta.data)
        edicion = self.client.patch(f"/api/ciudadanos/{self.paciente.pk}/", {"obra_social": "otra"}, format="json")
        self.assertEqual(edicion.status_code, 200, edicion.data)
        self.assertNotIn("obra_social", edicion.data)

    def test_el_csv_del_padron_no_tiene_la_columna(self):
        respuesta = self.client.get("/api/ciudadanos/", {"formato": "csv", "institucion": self.institucion.pk})
        self.assertEqual(respuesta.status_code, 200)
        encabezado = b"".join(respuesta.streaming_content).decode("utf-8").splitlines()[0]
        self.assertNotIn("Cobertura declarada", encabezado)

    def test_fhir_no_emite_la_extension_de_obra_social(self):
        recurso = patient_fhir(self.paciente)
        self.assertNotIn("obra-social", str(recurso.get("extension", "")))

    def test_el_diagnostico_del_texto_legado_ya_no_existe(self):
        self.assertNotIn("diagnosticar_coberturas_legacy", get_commands())
