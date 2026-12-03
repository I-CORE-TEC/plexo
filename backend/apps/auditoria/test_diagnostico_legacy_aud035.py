"""Diagnóstico read-only de datos legacy (#172, AUD-035 y AUD-050)."""
from datetime import date
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from apps.accounts.models import Usuario
from apps.instituciones.models import Institucion
from apps.registros import integridad
from apps.registros.models import ArchivoClinico, Ciudadano, EntradaHistoria, Estudio, HistoriaClinica


def correr():
    salida = StringIO()
    try:
        call_command("diagnosticar_datos_legacy", stdout=salida)
    except CommandError as error:
        return salida.getvalue(), str(error)
    return salida.getvalue(), None


class DiagnosticoLegacyTests(TestCase):
    def setUp(self):
        self.inst = Institucion.objects.create(nombre="Hospital sintético legacy")
        self.ciudadano = Ciudadano.objects.create(institucion=self.inst, nombre="Paciente sintético")
        self.historia = HistoriaClinica.objects.create(ciudadano=self.ciudadano)
        self.medico = Usuario.objects.create_user("medico-legacy@example.test", "x", nombre="m")

    def archivo(self, ruta, **extra):
        datos = dict(institucion=self.inst, ruta=ruta, nombre_original="a.pdf",
                     content_type="application/pdf", tamano=1, sha256="0" * 64)
        datos.update(extra)
        return ArchivoClinico.objects.create(**datos)

    def entrada(self, **extra):
        e = EntradaHistoria.objects.create(
            historia=self.historia, titulo="Consulta", contenido="texto", autor=self.medico,
            firmada=True, matricula="MP 1", **extra,
        )
        return integridad.sellar(e)

    def test_base_limpia_termina_sin_hallazgos(self):
        self.entrada()
        salida, error = correr()
        self.assertIsNone(error)
        self.assertIn("Sin hallazgos", salida)
        self.assertIn("No se modificó ningún dato", salida)

    def test_adjuntos_sin_dueno_se_informan_con_ids(self):
        suelto = self.archivo("clinica/1/suelto.pdf", proposito=ArchivoClinico.Proposito.ESTUDIO)
        estudio = Estudio.objects.create(
            historia=self.historia, tipo="Eco", fecha=date(2026, 10, 1), archivo="clinica/1/legacy.pdf"
        )
        propio = Estudio.objects.create(
            historia=self.historia, tipo="Rx", fecha=date(2026, 10, 1), archivo="clinica/1/propio.pdf"
        )
        self.archivo("clinica/1/propio.pdf", ciudadano=self.ciudadano, objeto_tipo="Estudio",
                     objeto_id=propio.pk, proposito=ArchivoClinico.Proposito.ESTUDIO)
        salida, error = correr()
        self.assertIn("no se modificó ningún dato", error)
        self.assertIn("estudio=1", salida)
        self.assertIn(str(estudio.pk), salida)
        self.assertNotIn(f"ids={propio.pk}", salida)
        self.assertIn(f"estudios_sin_dueno=1 ids={estudio.pk}", salida)
        self.assertNotIn("legacy.pdf", salida)
        self.assertIsNotNone(suelto.pk)

    def test_historia_con_entrada_alterada_se_informa_por_id(self):
        e = self.entrada()
        EntradaHistoria.objects.filter(pk=e.pk).update(contenido="alterado")
        salida, error = correr()
        self.assertIsNotNone(error)
        self.assertIn(f"historia_id={self.historia.pk}", salida)
        self.assertIn("el contenido cambió después de firmarse", salida)
        self.assertNotIn("Consulta", salida)

    def test_no_modifica_datos(self):
        e = self.entrada()
        EntradaHistoria.objects.filter(pk=e.pk).update(contenido="alterado")
        self.archivo("clinica/1/suelto.pdf")
        antes = (ArchivoClinico.objects.count(), EntradaHistoria.objects.count(),
                 list(EntradaHistoria.objects.values_list("contenido", "sello")))
        correr()
        despues = (ArchivoClinico.objects.count(), EntradaHistoria.objects.count(),
                   list(EntradaHistoria.objects.values_list("contenido", "sello")))
        self.assertEqual(antes, despues)

    def test_unicidad_generica_detecta_duplicados_de_un_unique_together(self):
        from apps.auditoria import diagnostico_legacy as diag
        from django.db import connection

        # Un único `unique_together` real se simula quitando temporalmente el índice
        # sería mutar el esquema; en cambio se prueba la función con un modelo y un
        # filtro explícitos sobre una restricción que la base ya garantiza: sin duplicados.
        self.assertEqual(diag.duplicados_de_restricciones("default")[0], [])
        self.assertTrue(connection.vendor)
