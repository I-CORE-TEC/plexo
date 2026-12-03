"""Tablas internas TIPODOC/CODPAR (decisión interna en nombre de OSTEL); datos inventados."""
from django.test import SimpleTestCase

from . import equivalencias_ostel as eq


class TipoDocumentoTests(SimpleTestCase):
    def test_codigos_numericos_y_literales(self):
        for valor, esperado in (("1", "DNI"), ("2", "LE"), ("3", "LC"), ("4", "CI"), ("5", "PAS"),
                                (1.0, "DNI"), (2, "LE"), (" dni ", "DNI"), ("pas", "PAS"), ("OTRO", "OTRO")):
            self.assertEqual(eq.tipo_documento(valor), esperado, valor)

    def test_sin_equivalencia_devuelve_none(self):
        for valor in ("9", "TIPO-FICTICIO", "", None, 1.5, True):
            self.assertIsNone(eq.tipo_documento(valor), valor)

    def test_version_declarada(self):
        self.assertEqual(eq.VERSION_EQUIVALENCIAS, "2026-12-02-interna")


class ParentescoTests(SimpleTestCase):
    def test_titular_no_se_clasifica(self):
        for codigo in ("AAA", "00", " aaa "):
            self.assertTrue(eq.es_titular(codigo))
            self.assertEqual(eq.parentesco(codigo, "F"), "")
        self.assertFalse(eq.es_titular("CO"))

    def test_conyuge_y_conviviente(self):
        for codigo in ("CO", "XC", "CO1", "01", 1.0):
            self.assertEqual(eq.parentesco(codigo, "X"), "conyuge", codigo)
        for codigo in ("CC", "XQ", "CC2"):
            self.assertEqual(eq.parentesco(codigo, "X"), "conviviente", codigo)

    def test_hijos_se_resuelven_solo_por_sexo(self):
        for codigo in ("H01", "H15", "HJ", "ME", "IN", "MD", "XH", "XJ", "XI", "XM", "XD", "XD1", "02", "03", "04"):
            self.assertEqual(eq.parentesco(codigo, "F"), "hija", codigo)
            self.assertEqual(eq.parentesco(codigo, "M"), "hijo", codigo)
            self.assertEqual(eq.parentesco(codigo, "X"), "", codigo)
            self.assertEqual(eq.parentesco(codigo, ""), "", codigo)

    def test_otros_vinculos(self):
        for codigo in ("MG", "PA", "PP", "HE", "TI", "SO", "AB", "NI", "MF", "OT", "XG", "XE", "XP", "XN", "XO", "05"):
            self.assertEqual(eq.parentesco(codigo, "F"), "otro", codigo)

    def test_codigo_desconocido_o_vacio_queda_pendiente(self):
        for codigo in ("PAR-FICTICIO", "", None, "ZZ", "99", 1.5):
            self.assertEqual(eq.parentesco(codigo, "F"), "", codigo)
