"""Garantía de solo lectura y salidas del diagnóstico legacy (#172, AUD-035)."""
import json
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import TestCase, TransactionTestCase

from apps.auditoria import diagnostico_legacy as diag
from apps.auditoria import migraciones_rolling
from apps.instituciones.models import Institucion
from apps.registros.models import ArchivoClinico


def correr(*args):
    salida = StringIO()
    try:
        call_command("diagnosticar_datos_legacy", *args, stdout=salida)
    except CommandError as error:
        return salida.getvalue(), str(error)
    return salida.getvalue(), None


class SoloLecturaTests(TestCase):
    def test_el_guardia_rechaza_escrituras_y_deja_pasar_lecturas(self):
        with diag.solo_lectura():
            self.assertEqual(Institucion.objects.count(), 0)
            with self.assertRaises(diag.EscrituraProhibida):
                Institucion.objects.create(nombre="no debe existir")
            with self.assertRaises(diag.EscrituraProhibida):
                Institucion.objects.all().update(nombre="x")
        self.assertEqual(Institucion.objects.count(), 0)
        Institucion.objects.create(nombre="fuera del guardia se escribe normal")

    def test_json_trae_estructura_y_no_modifica(self):
        inst = Institucion.objects.create(nombre="Hospital sintético json")
        ArchivoClinico.objects.create(
            institucion=inst, ruta="clinica/9/x.pdf", nombre_original="x.pdf", content_type="application/pdf",
            tamano=1, sha256="0" * 64, proposito=ArchivoClinico.Proposito.ESTUDIO,
        )
        salida, error = correr("--json")
        datos = json.loads(salida)
        self.assertIsNotNone(error)
        self.assertFalse(datos["ok"])
        grupo = next(g for g in datos["grupos"] if g["clave"] == "archivos_sin_dueno")
        self.assertEqual((grupo["cantidad"], grupo["detalle"]), (1, {"estudio": 1}))
        self.assertEqual(ArchivoClinico.objects.count(), 1)

    def test_json_limpio_sale_ok_sin_error(self):
        salida, error = correr("--json")
        self.assertIsNone(error)
        self.assertEqual(json.loads(salida), {"ok": True, "grupos": [], "omitidos": []})

    def test_duplicados_de_una_restriccion_se_informan_con_claves_y_conteo(self):
        inst = Institucion.objects.create(nombre="Hospital sintético dup")
        for ruta in ("a", "b"):
            ArchivoClinico.objects.create(
                institucion=inst, ruta=ruta, nombre_original="a.pdf", content_type="application/pdf",
                tamano=1, sha256="1" * 64,
            )
        original = diag._restricciones

        def restricciones(modelo):
            if modelo is ArchivoClinico:
                return [("sha_por_institucion", ["institucion", "sha256"], None)]
            return original(modelo)

        with mock.patch.object(diag, "_restricciones", restricciones):
            grupos, revisadas = diag.duplicados_de_restricciones("default")
        self.assertGreater(revisadas, 0)
        self.assertEqual([(g.cantidad, g.ids) for g in grupos],
                         [(1, [f"institucion_id={inst.pk},sha256={'1' * 64} filas=2"])])

    def test_rolling_sin_pendientes_no_agrega_hallazgos(self):
        salida, error = correr("--rolling")
        self.assertIsNone(error)
        self.assertEqual(migraciones_rolling.pendientes_riesgosas(connection), [])

    def test_rolling_informa_migraciones_pendientes_no_aditivas(self):
        from apps.auditoria.migraciones_rolling import Hallazgo

        falso = [Hallazgo("demo", "0002_x", "RemoveField cosa.viejo")]
        with mock.patch.object(migraciones_rolling, "pendientes_riesgosas", return_value=falso):
            salida, error = correr("--rolling")
        self.assertIsNotNone(error)
        self.assertIn("demo.0002_x: RemoveField cosa.viejo", salida)


class SoloLecturaPostgresTests(TransactionTestCase):
    def test_en_postgresql_la_transaccion_es_read_only(self):
        if connection.vendor != "postgresql":
            self.skipTest("solo PostgreSQL")
        with diag.solo_lectura() as conexion:
            with conexion.cursor() as cursor:
                cursor.execute("SHOW transaction_read_only")
                self.assertEqual(cursor.fetchone()[0], "on")
        with connection.cursor() as cursor:
            cursor.execute("SHOW transaction_read_only")
            self.assertEqual(cursor.fetchone()[0], "off")
