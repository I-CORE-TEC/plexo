"""Catálogos oficiales de OSTEL (zip ERIC): carga, comando y uso en la importación.

Los zips se arman en memoria con filas reales de los catálogos (códigos y
descripciones, sin datos personales). Cubre S4 (provincia/localidad), S6
(TAB_NOVE como catálogo) y S7 (se actualiza con datos).
"""
import zipfile
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import Usuario
from .diccionario import cargar_codigos, leer_catalogos_eric, leer_diccionario
from .equivalencias_ostel import catalogo as catalogo_de, localidad, provincia
from .models import CodigoFinanciador, Financiador, MembresiaFinanciador
from .ostel_synthetic import Lote, generar_xlsx, _persona

BOM = "\ufeff"
PARIENTE = ("CODPAR;DESCRI;GRUPO;VENCE;MOTIVO;TITULAR;PMI;ACTIVO;CODSSS;PAR;CODAFIP;MARCA;USADO",
            "CO1;CONYUGE;X;;;;T;T;01;01;1;;", "H01;HIJO / HIJA;X;21;06;;T;T;03;10;2;;",
            "AAA;TITULAR;X;;;T;T;T;00;00;;;")
TABLAS = ("TABLA;CODIGO;DESCRIP;VALOR;LOGICO;USADO;FILTRO;ACTIVO;CODSSS",
          "03;1;CI;0.00;;;;F;CI", "03;4;DU;0.00;;;;T;DU", "02;06;MAYOR DE EDAD;;T;;;T;")
PROVIN = ("CODPROV;DESCRI;CODSSS;CODJURI", "A;SALTA;10;19", "B;BUENOS AIRES;02;2", "I;NO IDENTIFICADA;99;")
LOCALIDA = ("CODPROV;CODLOCA;DESLOCA;CODPOS;CODSSS",
            "A;000001;PIEDEMONTE;4403;10711",
            "B;000933;GENERAL GUIDO;7118;01511",
            "B;001657;VECINO;7118;02834",   # mismo CODPOS que GENERAL GUIDO: ambiguo
            "B;000934;GENERAL HORNOS;1739;01512")
TAB_NOVE = ("CODMOV;DESCRIP;ACCION;TIPAC;INFORMA", "AA;DDJJ AAAAMM;ALTA por DDJJ SIPJ;ALTA;SI",
            'BF;"""S - G - A o H""+DD/MM/AAAA";BAJA FALLECIMIENTO;BAJA;')


# La persona sintética trae geografía propia: se anula para probar cada caso.
SIN_GEOGRAFIA = dict(SEXO="F", CODPROV=None, CODLOCA=None, CODPOS=None, DESLOCA=None)


def zip_eric(**cambios):
    """Zip ERIC mínimo; `cambios` reemplaza (o con None quita) un archivo por su clave: pariente, tablas..."""
    archivos = {"pariente": PARIENTE, "tablas": TABLAS, "provin": PROVIN, "localida": LOCALIDA, "tab_nove": TAB_NOVE}
    archivos.update(cambios)
    salida = BytesIO()
    with zipfile.ZipFile(salida, "w") as zf:
        for clave, lineas in archivos.items():
            if lineas is not None:
                zf.writestr(f"ERIC_{clave}.csv", (BOM + "\r\n".join(lineas) + "\r\n").encode("utf-8"))
        zf.writestr("ERIC_catalogos.pdf", b"%PDF-1.4 ficticio")
    return salida.getvalue()


class LectorEricTests(TestCase):
    def test_carga_las_cinco_tablas(self):
        codigos, omitidas = leer_catalogos_eric(zip_eric())
        self.assertEqual(omitidas, 0)
        por_tabla = {}
        for tabla, codigo in codigos:
            por_tabla.setdefault(tabla, set()).add(codigo)
        self.assertEqual(por_tabla, {
            "parentescos": {"CO1", "H01", "AAA"}, "tipos_documento": {"1", "4"}, "motivos_baja": {"06"},
            "provincias": {"A", "B", "I"},
            "localidades": {"A-000001", "B-000933", "B-001657", "B-000934"}, "novedades_sss": {"AA", "BF"}})

    def test_atributos_en_crudo_y_activo(self):
        codigos, _ = leer_catalogos_eric(zip_eric())
        self.assertEqual(codigos[("provincias", "B")], {
            "descripcion": "BUENOS AIRES", "activo": True, "atributos": {"CODSSS": "02", "CODJURI": "2"}})
        self.assertEqual(codigos[("provincias", "I")]["atributos"], {"CODSSS": "99", "CODJURI": ""})
        self.assertEqual(codigos[("localidades", "B-000933")], {
            "descripcion": "GENERAL GUIDO", "activo": True,
            "atributos": {"CODPROV": "B", "CODLOCA": "000933", "CODPOS": "7118", "CODSSS": "01511"}})
        self.assertFalse(codigos[("tipos_documento", "1")]["activo"])
        self.assertTrue(codigos[("tipos_documento", "4")]["activo"])
        self.assertEqual(codigos[("tipos_documento", "4")]["atributos"]["CODSSS"], "DU")
        self.assertEqual(codigos[("parentescos", "H01")]["atributos"]["CODAFIP"], "2")

    def test_tab_nove_con_comillas_escapadas(self):
        codigos, _ = leer_catalogos_eric(zip_eric())
        bf = codigos[("novedades_sss", "BF")]
        self.assertEqual(bf["descripcion"], '"S - G - A o H"+DD/MM/AAAA')
        self.assertEqual(bf["atributos"], {"ACCION": "BAJA FALLECIMIENTO", "TIPAC": "BAJA", "INFORMA": ""})

    def test_fin_de_linea_doble_y_nul_del_archivo_real(self):
        sucio = ("CODPROV;CODLOCA;DESLOCA;CODPOS;CODSSS", "B;000934;GENERAL HORNOS\x00\x00;1739;01512")
        salida = BytesIO()
        with zipfile.ZipFile(salida, "w") as zf:
            for nombre, lineas in (("pariente", PARIENTE), ("tablas", TABLAS), ("provin", PROVIN), ("tab_nove", TAB_NOVE)):
                zf.writestr(f"ERIC_{nombre}.csv", (BOM + "\r\n".join(lineas)).encode())
            zf.writestr("ERIC_localida.csv", (BOM + "\r\r\n".join(sucio) + "\r\r\n").encode())
        codigos, _ = leer_catalogos_eric(salida.getvalue())
        self.assertEqual(codigos[("localidades", "B-000934")]["descripcion"], "GENERAL HORNOS")

    def test_sin_columna_activo_es_activo(self):
        codigos, _ = leer_catalogos_eric(zip_eric(tab_nove=TAB_NOVE))
        self.assertTrue(codigos[("novedades_sss", "AA")]["activo"])

    def test_falta_un_archivo(self):
        with self.assertRaisesMessage(ValidationError, "Falta el archivo ERIC_provin.csv"):
            leer_catalogos_eric(zip_eric(provin=None))

    def test_falta_una_columna(self):
        with self.assertRaisesMessage(ValidationError, "ERIC_localida.csv no tiene las columnas CODPOS"):
            leer_catalogos_eric(zip_eric(localida=("CODPROV;CODLOCA;DESLOCA", "B;000934;GENERAL HORNOS")))

    def test_codigo_repetido(self):
        with self.assertRaisesMessage(ValidationError, "Código repetido en la tabla provincias: B"):
            leer_catalogos_eric(zip_eric(provin=PROVIN + ("B;BUENOS AIRES;02;2",)))

    def test_no_es_un_zip(self):
        with self.assertRaises(ValidationError):
            leer_catalogos_eric(b"no es un zip")

    def test_zip_demasiado_grande_descomprimido(self):
        from . import diccionario
        original = diccionario.MAX_BYTES_ZIP
        diccionario.MAX_BYTES_ZIP = 100
        try:
            with self.assertRaisesMessage(ValidationError, "demasiado grande"):
                leer_catalogos_eric(zip_eric())
        finally:
            diccionario.MAX_BYTES_ZIP = original

    def test_leer_diccionario_decide_por_el_contenido(self):
        from .test_codigos_financiador import diccionario as xlsx
        self.assertIn(("provincias", "B"), leer_diccionario(zip_eric())[0])
        self.assertIn(("parentescos", "AAA"), leer_diccionario(xlsx())[0])

    def test_recarga_idempotente(self):
        org = Financiador.objects.create(nombre="Catalogos ericos ficticia", tipo="obra_social")
        codigos, _ = leer_catalogos_eric(zip_eric())
        self.assertEqual(cargar_codigos(org, codigos)["creados"], len(codigos))
        segunda = cargar_codigos(org, leer_catalogos_eric(zip_eric())[0])
        self.assertEqual((segunda["creados"], segunda["actualizados"], segunda["sin_cambios"]), (0, 0, len(codigos)))

    def test_actualizar_una_localidad_es_recargar_datos(self):
        org = Financiador.objects.create(nombre="Catalogos recarga ficticia", tipo="obra_social")
        cargar_codigos(org, leer_catalogos_eric(zip_eric())[0])
        nuevo = zip_eric(localida=LOCALIDA + ("A;000002;PIEDRA DEL PORTILLO;4530;10712",))
        self.assertEqual(cargar_codigos(org, leer_catalogos_eric(nuevo)[0])["creados"], 1)
        self.assertEqual(localidad("A", "000002", "", catalogo_de(org, geografia=True))[0]["DESCRIPCION"], "PIEDRA DEL PORTILLO")


class ComandoEricTests(TestCase):
    def test_carga_un_zip_desde_un_archivo(self):
        org = Financiador.objects.create(nombre="Comando erico ficticia", tipo="obra_social")
        with TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "eric.zip"
            ruta.write_bytes(zip_eric())
            salida = StringIO()
            call_command("cargar_diccionario_ostel", str(ruta), "--financiador", str(org.pk), stdout=salida)
        self.assertIn("creados: 15", salida.getvalue())
        self.assertEqual(CodigoFinanciador.objects.filter(financiador=org, tabla="localidades").count(), 4)
        self.assertEqual(CodigoFinanciador.objects.get(financiador=org, tabla="novedades_sss", codigo="BF").atributos["TIPAC"], "BAJA")

    def test_zip_invalido_es_error_claro(self):
        org = Financiador.objects.create(nombre="Comando invalido ficticia", tipo="obra_social")
        with TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "eric.zip"
            ruta.write_bytes(zip_eric(provin=None))
            with self.assertRaisesMessage(CommandError, "Falta el archivo ERIC_provin.csv"):
                call_command("cargar_diccionario_ostel", str(ruta), "--financiador", str(org.pk))


class GeografiaCatalogoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.org = Financiador.objects.create(nombre="OSTEL geografia ficticia", tipo="obra_social")
        cls.sin = Financiador.objects.create(nombre="Sin geografia ficticia", tipo="mutual")
        cls.user = Usuario.objects.create_user("geo-ostel@example.invalid", nombre="Operador ficticio")
        for org in (cls.org, cls.sin):
            MembresiaFinanciador.objects.create(financiador=org, usuario=cls.user, rol="operador")
        cargar_codigos(cls.org, leer_catalogos_eric(zip_eric())[0])

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def ficha(self, financiador=None, **columnas):
        org = financiador or self.org
        contenido = generar_xlsx(Lote("entrada", (_persona(1, NUMERO="000001", **{**SIN_GEOGRAFIA, **columnas}),)))
        r = self.client.post(f"/api/financiadores/{org.pk}/previsualizar-ostel/", {
            "archivo": SimpleUploadedFile("ficticio.xlsx", contenido), "clave": str(uuid4()), "fuente": "base"},
            format="multipart")
        self.assertEqual(r.status_code, 200, r.data)
        fila = r.data["filas"][0]
        return fila["ficha"], fila["advertencias"], fila["advertidos"]

    def test_provincia_y_localidad_salen_del_catalogo(self):
        ficha, avisos, _ = self.ficha(CODPROV="B", CODLOCA="000933", DESLOCA="TEXTO DEL ARCHIVO", CODPOS=None)
        self.assertEqual((ficha["provincia"], ficha["localidad"], ficha["codigo_postal"]),
                         ("Buenos Aires", "GENERAL GUIDO", "7118"))
        self.assertEqual(avisos, [])

    def test_el_codpos_del_archivo_no_se_pisa(self):
        ficha, _, _ = self.ficha(CODPROV="B", CODLOCA="000933", CODPOS="1900")
        self.assertEqual((ficha["localidad"], ficha["codigo_postal"]), ("GENERAL GUIDO", "1900"))

    def test_codloca_sin_ceros_se_completa_a_seis(self):
        ficha, _, _ = self.ficha(CODPROV="B", CODLOCA="933")
        self.assertEqual(ficha["localidad"], "GENERAL GUIDO")

    def test_codloca_fuera_del_catalogo_advierte_y_no_toma_el_texto(self):
        ficha, avisos, campos = self.ficha(CODPROV="B", CODLOCA="999999", DESLOCA="LUGAR DEL ARCHIVO")
        self.assertNotIn("localidad", ficha)
        self.assertEqual(ficha["provincia"], "Buenos Aires")
        self.assertEqual(avisos, ["CODPROV+CODLOCA B-999999 no está en el catálogo de localidades de OSTEL; no se traduce la localidad."])
        self.assertEqual(campos, ["localidad"])

    def test_codloca_sin_codprov_advierte(self):
        ficha, avisos, _ = self.ficha(CODPROV=None, CODLOCA="000933", DESLOCA="LUGAR")
        self.assertNotIn("localidad", ficha)
        self.assertEqual(len(avisos), 1)
        self.assertIn("CODLOCA", avisos[0])

    def test_provincia_fuera_del_catalogo_advierte(self):
        ficha, avisos, campos = self.ficha(CODPROV="9")
        self.assertNotIn("provincia", ficha)
        self.assertEqual(avisos, ["CODPROV 9 no está en el catálogo de provincias de OSTEL; no se actualiza la provincia."])
        self.assertEqual(campos, ["provincia"])

    def test_provincia_no_identificada_advierte(self):
        ficha, avisos, _ = self.ficha(CODPROV="I")
        self.assertNotIn("provincia", ficha)
        self.assertEqual(len(avisos), 1)
        self.assertIn("no identificada", avisos[0])

    def test_sin_codloca_codprov_y_codpos_unicos_dan_la_localidad(self):
        ficha, avisos, _ = self.ficha(CODPROV="B", CODPOS="1739", DESLOCA=None)
        self.assertEqual((ficha["localidad"], ficha["codigo_postal"]), ("GENERAL HORNOS", "1739"))
        self.assertEqual(avisos, [])

    def test_sin_codloca_codpos_ambiguo_advierte_y_conserva_desloca(self):
        ficha, avisos, campos = self.ficha(CODPROV="B", CODPOS="7118", DESLOCA="TEXTO DEL ARCHIVO")
        self.assertEqual(ficha["localidad"], "TEXTO DEL ARCHIVO")
        self.assertEqual(campos, ["localidad"])
        self.assertIn("más de una localidad", avisos[0])

    def test_sin_codloca_codpos_desconocido_conserva_el_texto(self):
        ficha, avisos, _ = self.ficha(CODPROV="B", CODPOS="0001", DESLOCA="TEXTO DEL ARCHIVO")
        self.assertEqual(ficha["localidad"], "TEXTO DEL ARCHIVO")
        self.assertEqual(avisos, [])

    def test_codpos_solo_nunca_resuelve_localidad(self):
        ficha, avisos, _ = self.ficha(CODPROV=None, CODPOS="1739", DESLOCA="TEXTO DEL ARCHIVO")
        self.assertEqual(ficha["localidad"], "TEXTO DEL ARCHIVO")
        self.assertEqual(avisos, [])

    def test_el_codpos_de_otra_provincia_no_resuelve(self):
        ficha, _, _ = self.ficha(CODPROV="A", CODPOS="1739", DESLOCA="TEXTO DEL ARCHIVO")
        self.assertEqual(ficha["localidad"], "TEXTO DEL ARCHIVO")

    def test_financiador_sin_catalogo_geografico_conserva_el_comportamiento_previo(self):
        ficha, avisos, _ = self.ficha(self.sin, CODPROV="B", CODLOCA="999999", DESLOCA="LUGAR DEL ARCHIVO", CODPOS="0001")
        self.assertEqual((ficha["provincia"], ficha["localidad"], ficha["codigo_postal"]),
                         ("Buenos Aires", "LUGAR DEL ARCHIVO", "0001"))
        self.assertEqual(avisos, [])

    def test_helpers_del_catalogo(self):
        cat = catalogo_de(self.org, geografia=True)
        self.assertEqual(provincia("B", cat)["CODSSS"], "02")
        self.assertIsNone(provincia("Z", cat))
        self.assertEqual(localidad("B", "001657", "", cat)[0]["CODSSS"], "02834")
        fila, aviso = localidad("B", "999999", "", cat)
        self.assertIsNone(fila)
        self.assertIn("B-999999", aviso)
        self.assertEqual(localidad("B", "", "1739", cat)[0]["DESCRIPCION"], "GENERAL HORNOS")
        self.assertEqual(localidad("B", "", "7118", cat)[0], None)
