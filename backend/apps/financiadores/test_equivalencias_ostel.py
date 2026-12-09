"""Equivalencias TIPODOC/CODPAR leídas del catálogo de OSTEL (códigos reales, sin datos personales)."""
from django.test import SimpleTestCase, TestCase

from . import equivalencias_ostel as eq
from .diccionario import cargar_codigos, leer_diccionario_ostel
from .models import CodigoFinanciador, Financiador
from .test_codigos_financiador import diccionario

# (CODPAR, DESCRI, GRUPO, VENCE, MOTIVO, TITULAR, PMI, ACTIVO, CODSSS, QUIEN, FECMOD, PAR, CODAFIP, MARCA, USADO)
_PARIENTES = (
    ("AAA", "TITULAR", None, None, None, True, None, True, "00", None, None, None, None, None, None),
    ("CO1", "CONYUGE", None, None, None, None, None, True, "01", None, None, None, 1, None, None),
    ("CC1", "CONCUBINA / O", None, None, None, None, None, True, "02", None, None, None, 1, None, None),
    ("XQ1", "ADJUNTO CONCUBINA 1", None, 0, None, None, None, True, "02", None, None, None, 1, None, None),
    ("H01", "HIJO / HIJA", None, 21, None, None, None, True, "03", None, None, None, 2, None, None),
    ("ME1", "MAYOR QUE ESTUDIA", None, 26, None, None, None, True, "04", None, None, None, 2, None, None),
    ("HJ1", "HIJASTRO / A", None, 21, None, None, None, True, "05", None, None, None, 2, None, None),
    ("MD1", "MAYOR 25 DISC.", None, None, None, None, None, False, "09", None, None, None, 2, None, None),
    ("MG1", "MENOR EN GUARDA", None, 21, None, None, None, True, "07", None, None, None, 9, None, None),
    ("PA1", "PADRE / MADRE", None, None, None, None, None, True, "08", None, None, None, 3, None, None),
    ("XI1", "ADJUNTO INCAPACITADO", None, 0, None, None, None, False, None, None, None, None, 2, None, None),
    ("HE2", "HERMANO / HERMANA", None, None, None, None, None, False, None, None, None, None, 7, None, None),
    ("PP1", "PADRES POLITICOS", None, None, None, None, None, False, None, None, None, None, 3, None, None),
)
# (TABLA, CODIGO, DESCRIP, VALOR, LOGICO, USADO, FILTRO, ACTIVO, CODSSS): TABLAS 03 = TIPODOC.
_TIPOS = (
    ("03", "1", "CI", None, None, None, None, False, "CI"),
    ("03", "2", "LE", None, None, None, None, True, "LE"),
    ("03", "3", "LC", None, None, None, None, True, "LC"),
    ("03", "4", "DU", None, None, None, None, True, "DU"),
    ("03", "5", "PA", None, None, None, None, True, "PA"),
    ("03", "0", "ET (EN TRAMITE)", None, None, None, None, True, "ET"),
    ("03", "6", "CM (CERT. MIGRATORIO)", None, None, None, None, True, "CM"),
)


def cargar_catalogo_ostel(financiador, parientes=_PARIENTES, tipos=_TIPOS):
    """Carga el diccionario por el mismo camino que `cargar_diccionario_ostel`."""
    codigos, _ = leer_diccionario_ostel(diccionario(parentescos=list(parientes), catalogo=list(tipos)))
    cargar_codigos(financiador, codigos)


class CatalogoOstelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.org = Financiador.objects.create(nombre="OSTEL ficticia", tipo="obra_social")
        cls.sin_diccionario = Financiador.objects.create(nombre="Sin diccionario ficticia", tipo="mutual")
        cargar_catalogo_ostel(cls.org)
        cls.cat = eq.catalogo(cls.org)
        cls.vacio = eq.catalogo(cls.sin_diccionario)

    def test_catalogo_se_arma_con_pocas_consultas(self):
        with self.assertNumQueries(1):
            eq.catalogo(self.org)

    def test_geografia_solo_se_carga_cuando_se_pide(self):
        CodigoFinanciador.objects.create(financiador=self.org, tabla="localidades", codigo="B-000001",
                                         descripcion="LOCALIDAD FICTICIA", atributos={"CODPROV": "B"})
        self.assertNotIn("localidades", eq.catalogo(self.org))
        self.assertIn("B-000001", eq.catalogo(self.org, geografia=True)["localidades"])

    def test_catalogo_es_por_financiador(self):
        self.assertIsNone(eq.tipo_documento("4", self.vacio))
        self.assertEqual(eq.parentesco("CO1", "M", self.vacio), "")

    def test_codigos_de_tipodoc_segun_el_catalogo(self):
        for valor, esperado in (("4", "DU"), ("1", "CI"), ("5", "PAS"), ("0", "ET"), ("6", "CM"),
                                ("2", "LE"), ("3", "LC"), (4.0, "DU"), (0, "ET"), (" 6 ", "CM")):
            self.assertEqual(eq.tipo_documento(valor, self.cat), esperado, valor)

    def test_literales_del_modelo_siguen_aceptados(self):
        for valor, esperado in (("DNI", "DNI"), (" pas ", "PAS"), ("OTRO", "OTRO"), ("DU", "DU")):
            self.assertEqual(eq.tipo_documento(valor, self.cat), esperado, valor)

    def test_tipodoc_sin_equivalencia(self):
        for valor in ("9", "TIPO-FICTICIO", "", None, 1.5, True):
            self.assertIsNone(eq.tipo_documento(valor, self.cat), valor)

    def test_sin_catalogo_el_numerico_no_se_homologa_pero_el_literal_si(self):
        for valor in ("1", "4", 4.0, "0"):
            self.assertIsNone(eq.tipo_documento(valor, self.vacio), valor)
            self.assertIsNone(eq.tipo_documento(valor, None), valor)
        self.assertEqual(eq.tipo_documento("DNI", self.vacio), "DNI")
        self.assertEqual(eq.tipo_documento("pas", None), "PAS")

    def test_titular_solo_la_fila_con_codsss_00(self):
        self.assertTrue(eq.es_titular("AAA", self.cat))
        self.assertTrue(eq.es_titular(" aaa ", self.cat))
        for codigo in ("CO1", "00", "", None, "ZZZ"):
            self.assertFalse(eq.es_titular(codigo, self.cat), codigo)
        self.assertEqual(eq.parentesco("AAA", "F", self.cat), "")

    def test_conyuge_y_conviviente(self):
        self.assertEqual(eq.parentesco("CO1", "X", self.cat), "conyuge")
        for codigo in ("CC1", "XQ1"):
            self.assertEqual(eq.parentesco(codigo, "X", self.cat), "conviviente", codigo)

    def test_hijos_por_codsss_y_solo_con_sexo(self):
        for codigo in ("H01", "ME1", "HJ1", "MD1", "XI1"):  # XI1 sin CODSSS: sale de CODAFIP 2
            self.assertEqual(eq.parentesco(codigo, "F", self.cat), "hija", codigo)
            self.assertEqual(eq.parentesco(codigo, "M", self.cat), "hijo", codigo)
            self.assertEqual(eq.parentesco(codigo, "X", self.cat), "", codigo)
            self.assertEqual(eq.parentesco(codigo, "", self.cat), "", codigo)

    def test_otros_vinculos_por_codsss_o_codafip(self):
        for codigo in ("MG1", "PA1", "HE2", "PP1"):  # HE2 y PP1 sin CODSSS: CODAFIP 7 y 3
            self.assertEqual(eq.parentesco(codigo, "F", self.cat), "otro", codigo)

    def test_codpar_fuera_del_catalogo_queda_pendiente(self):
        for codigo in ("CO", "H99", "PAR-FICTICIO", "", None, 1.5, "01", "XD"):
            self.assertEqual(eq.parentesco(codigo, "F", self.cat), "", codigo)

    def test_la_clase_no_depende_del_prefijo_del_codigo(self):
        # Mismo prefijo que un código de hijo, pero el catálogo lo declara cónyuge.
        propio = _PARIENTES + (("H77", "CATALOGO ACTUALIZADO", None, None, None, None, None, True, "01",
                                None, None, None, 1, None, None),)
        otra = Financiador.objects.create(nombre="Catalogo propio ficticia", tipo="obra_social")
        cargar_catalogo_ostel(otra, parientes=propio)
        self.assertEqual(eq.parentesco("H77", "F", eq.catalogo(otra)), "conyuge")

    def test_actualizar_el_catalogo_cambia_la_equivalencia_sin_tocar_codigo(self):
        otra = Financiador.objects.create(nombre="Catalogo recargado ficticia", tipo="obra_social")
        cargar_catalogo_ostel(otra, tipos=_TIPOS[:3])
        self.assertIsNone(eq.tipo_documento("4", eq.catalogo(otra)))
        cargar_catalogo_ostel(otra)
        self.assertEqual(eq.tipo_documento("4", eq.catalogo(otra)), "DU")

    def test_version_declarada(self):
        self.assertEqual(eq.VERSION_EQUIVALENCIAS, "2026-12-09-catalogo-ostel")


class CodigoNormalizadoTests(SimpleTestCase):
    def test_codigo_excel_y_tipos_raros(self):
        self.assertEqual(eq._codigo(4.0), "4")
        self.assertEqual(eq._codigo(" ab1 "), "AB1")
        for valor in (True, 1.5, [], {}, b"x"):
            self.assertEqual(eq._codigo(valor), "", valor)
