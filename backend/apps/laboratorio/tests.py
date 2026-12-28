"""Catálogo LOINC y resultados (#515); recepción HL7 v2 (#517). Datos sintéticos."""
import csv
import tempfile
from datetime import date, datetime, timezone as tz
from decimal import Decimal as D
from io import StringIO
from unittest import mock

from django.contrib.admin.sites import site
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.db import OperationalError, connection
from django.test import RequestFactory, SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from apps.accounts.models import LegajoProfesional, Membresia, Usuario
from apps.auditoria.models import AccesoClinico
from apps.instituciones.models import Institucion
from apps.registros.identidad import discrepancias
from apps.registros.models import Ciudadano, Estudio, HistoriaClinica

from . import hl7v2, recepcion
from .fabrica import mensaje, obx
from .models import (
    CodigoLoinc, EquivalenciaCodigo, HabilitacionPrestador, InformeLaboratorio, MensajeHL7,
    PrestadorLaboratorio, ResultadoLaboratorio,
)

R = ResultadoLaboratorio
M = MensajeHL7.Estado


class _Mundo(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("importar_loinc", stdout=StringIO())
        cls.a = Institucion.objects.create(nombre="Hospital A")
        cls.b = Institucion.objects.create(nombre="Hospital B")
        cls.medica = cls._usuario("medica", cls.a, Membresia.Rol.MEDICO, "MN 1234")
        cls.enfermera = cls._usuario("enfermera", cls.a, Membresia.Rol.ENFERMERIA)
        cls.reportes = cls._usuario("reportes", cls.a, Membresia.Rol.REPORTES)
        cls.medico_b = cls._usuario("medicob", cls.b, Membresia.Rol.MEDICO, "MN 9")
        cls.ana = Ciudadano.objects.create(institucion=cls.a, nombre="Ana", apellido="Prueba",
                                           documento="30.111.222", fecha_nacimiento=date(1980, 5, 1))
        cls.historia = HistoriaClinica.objects.create(ciudadano=cls.ana)
        cls.estudio = Estudio.objects.create(historia=cls.historia, tipo="Laboratorio", fecha=date(2026, 12, 1))
        cls.hb = CodigoLoinc.objects.get(codigo="718-7")
        cls.glu = CodigoLoinc.objects.get(codigo="2345-7")
        cls.lab = PrestadorLaboratorio(nombre="Laboratorio Demo")
        cls.credencial = cls.lab.nueva_credencial()
        cls.lab.save()
        HabilitacionPrestador.objects.create(prestador=cls.lab, institucion=cls.a, codigo_receptor="HOSP-A")

    @staticmethod
    def _usuario(nombre, institucion, rol, matricula=""):
        u = Usuario.objects.create_user(email=f"{nombre}@example.test", password="x", nombre=nombre.title())
        Membresia.objects.create(usuario=u, institucion=institucion, rol=rol)
        if matricula:
            LegajoProfesional.objects.update_or_create(usuario=u, defaults={"matricula": matricula})
        return Usuario.objects.get(pk=u.pk)

    def api(self, usuario):
        c = APIClient()
        c.force_authenticate(usuario)
        return c

    def cargar(self, usuario=None, **datos):
        cuerpo = {"estudio": self.estudio.pk, "loinc": self.hb.pk, "valor_numerico": "13.5", "unidad": "g/dL",
                  "rango_minimo": "12", "rango_maximo": "16", **datos}
        return self.api(usuario or self.medica).post("/api/resultados-laboratorio/", cuerpo, format="json")


class CatalogoTests(_Mundo):
    def test_importar_dos_veces_no_duplica(self):
        antes = CodigoLoinc.objects.count()
        salida = StringIO()
        call_command("importar_loinc", stdout=salida)
        self.assertEqual(CodigoLoinc.objects.count(), antes)
        self.assertIn(f"0 nuevos, 0 actualizados, {antes} sin cambios", salida.getvalue())

    def _archivo(self, filas):
        f = tempfile.NamedTemporaryFile("w", suffix=".csv", newline="", encoding="utf-8")
        self.addCleanup(f.close)
        w = csv.DictWriter(f, fieldnames=["LOINC_NUM", "LONG_COMMON_NAME", "STATUS", "SYSTEM"])
        w.writeheader()
        w.writerows(filas)
        f.flush()
        return f.name

    def test_una_version_nueva_discontinua_sin_borrar_lo_usado(self):
        self.cargar()
        ruta = self._archivo([{"LOINC_NUM": "718-7", "LONG_COMMON_NAME": "Hemoglobin", "STATUS": "DEPRECATED"},
                              {"LOINC_NUM": "99999-1", "LONG_COMMON_NAME": "Nuevo", "STATUS": "ACTIVE"}])
        call_command("importar_loinc", archivo=ruta, catalogo_version="2.84", stdout=StringIO())
        self.hb.refresh_from_db()
        self.assertEqual((self.hb.estado, self.hb.version), ("DEPRECATED", "2.84"))
        self.assertEqual(R.objects.get().loinc, self.hb)
        self.assertTrue(CodigoLoinc.objects.filter(codigo="2345-7").exists())
        self.assertEqual(self.cargar().status_code, 400)
        # Volver a cargar el subconjunto incluido no pisa el catálogo más nuevo.
        call_command("importar_loinc", stdout=StringIO())
        self.hb.refresh_from_db()
        self.assertEqual(self.hb.estado, "DEPRECATED")

    def test_archivo_invalido_o_sin_version(self):
        with self.assertRaises(CommandError):
            call_command("importar_loinc", archivo=self._archivo([]))
        with self.assertRaises(CommandError):
            call_command("importar_loinc", archivo="/no/existe.csv", catalogo_version="1")

    def test_nombres_oficiales_en_espanol(self):
        ruta = self._archivo([{"LOINC_NUM": "718-7", "LONG_COMMON_NAME": "Hemoglobina [Masa/volumen] en Sangre"}])
        call_command("importar_loinc", nombres_es=ruta, stdout=StringIO())
        self.assertEqual(CodigoLoinc.objects.get(codigo="718-7").nombre_es, "Hemoglobina [Masa/volumen] en Sangre")

    def test_busqueda_por_codigo_nombre_y_termino_sin_acentos(self):
        c = self.api(self.medica)
        for texto, esperado in (("718-7", "718-7"), ("hemoglobin blood", "718-7"), ("GLUCÉMIA", "2345-7")):
            with self.subTest(texto):
                r = c.get("/api/codigos-loinc/", {"search": texto}).json()
                self.assertIn(esperado, [x["codigo"] for x in r["results"]])
        # Se ve el nombre completo y la muestra.
        fila = c.get("/api/codigos-loinc/", {"search": "2345-7"}).json()["results"][0]
        self.assertEqual((fila["nombre"], fila["muestra"]), ("Glucose [Mass/volume] in Serum or Plasma", "Ser/Plas"))
        self.assertEqual(c.get("/api/codigos-loinc/", {"search": "zzz"}).json()["count"], 0)

    def test_permisos_y_solo_lectura(self):
        self.assertEqual(self.api(self.reportes).get("/api/codigos-loinc/").status_code, 403)
        self.assertEqual(self.api(self.medica).post("/api/codigos-loinc/", {}).status_code, 405)


class ResultadosTests(_Mundo):
    def test_varios_resultados_con_y_sin_codigo(self):
        self.assertEqual(self.cargar().status_code, 201)
        r = self.cargar(loinc=None, analisis="Aspecto", valor_numerico=None, valor_texto="Límpido", unidad="",
                        rango_minimo=None, rango_maximo=None)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertIsNone(r.json()["fuera_de_rango"])
        self.assertEqual(self.estudio.resultados.count(), 2)
        self.estudio.refresh_from_db()
        self.assertTrue(self.estudio.realizado)
        self.assertEqual(self.estudio.resultado, "")

    def test_validaciones(self):
        for cambio in ({"valor_numerico": None}, {"valor_texto": "además texto"}, {"rango_minimo": "20"},
                       {"loinc": None}, {"valor_numerico": None, "valor_texto": "x", "comparador": "<"},
                       {"fecha_muestra": "2099-01-01T10:00:00Z"}):
            with self.subTest(cambio):
                self.assertEqual(self.cargar(**cambio).status_code, 400)
        self.assertFalse(R.objects.exists())

    def test_quien_puede(self):
        self.assertEqual(self.cargar(self.reportes).status_code, 403)
        self.assertEqual(self.cargar(self.medico_b).status_code, 403)
        pk = self.cargar(self.enfermera).json()["id"]
        # Cargar no es confirmar: hace falta matrícula.
        self.assertEqual(self.api(self.enfermera).post(f"/api/resultados-laboratorio/{pk}/confirmar/").status_code, 400)
        r = self.api(self.medica).post(f"/api/resultados-laboratorio/{pk}/confirmar/")
        self.assertEqual((r.status_code, r.json()["estado"], r.json()["matricula"]), (200, "confirmado", "MN 1234"))
        for ruta in ("", f"{pk}/", f"{pk}/evolucion/"):
            self.assertIn(self.api(self.reportes).get(f"/api/resultados-laboratorio/{ruta}").status_code, (403, 404))
        self.assertEqual(self.api(self.medico_b).get("/api/resultados-laboratorio/").json()["count"], 0)
        self.assertEqual(self.api(self.medico_b).get(f"/api/resultados-laboratorio/{pk}/").status_code, 404)
        self.assertEqual(self.api(self.medico_b).post(f"/api/resultados-laboratorio/{pk}/corregir/").status_code, 404)

    def test_confirmado_no_se_edita_se_corrige_y_quedan_los_dos(self):
        c = self.api(self.medica)
        pk = self.cargar().json()["id"]
        url = f"/api/resultados-laboratorio/{pk}/"
        c.post(url + "confirmar/")
        for metodo in (c.patch, c.put, c.delete):
            self.assertEqual(metodo(url, {"valor_numerico": "1"}, format="json").status_code, 405)
        self.assertEqual(c.post(url + "anular/", {"motivo": "me equivoqué"}).status_code, 409)
        guardado = R.objects.get(pk=pk)
        guardado.valor_numerico = 1
        with self.assertRaises(ValidationError):
            guardado.save()
        with self.assertRaises(ValidationError):
            guardado.delete()
        nuevo = {"loinc": self.hb.pk, "valor_numerico": "11", "unidad": "g/dL", "motivo": "Error de transcripción"}
        r = c.post(url + "corregir/", nuevo, format="json")
        self.assertEqual((r.status_code, r.json()["corrige"], r.json()["vigente"]), (201, pk, True))
        viejo = c.get(url).json()
        self.assertEqual((viejo["valor_numerico"], viejo["vigente"], viejo["corregido_por"]),
                         ("13.500000", False, r.json()["id"]))
        self.assertEqual(c.post(url + "corregir/", nuevo, format="json").status_code, 409)

    def test_confirmar_varios_es_todo_o_nada(self):
        c, url = self.api(self.medica), "/api/resultados-laboratorio/confirmar-varios/"
        ids = [self.cargar().json()["id"] for _ in range(3)]
        ya = self.cargar().json()["id"]
        c.post(f"/api/resultados-laboratorio/{ya}/confirmar/")
        self.assertEqual(c.post(url, {"ids": [*ids, ya]}, format="json").status_code, 409)
        self.assertEqual(R.objects.filter(estado="confirmado").count(), 1)
        otro = Estudio.objects.create(historia=self.historia, tipo="Otro", fecha=date(2026, 12, 2))
        ajeno = self.cargar(estudio=otro.pk).json()["id"]
        for cuerpo in ({"ids": []}, {"ids": [*ids, ajeno]}, {}):
            self.assertEqual(c.post(url, cuerpo, format="json").status_code, 400, cuerpo)
        self.assertEqual(c.post(url, {"ids": [*ids, 999999]}, format="json").status_code, 404)
        self.assertEqual(self.api(self.enfermera).post(url, {"ids": ids}, format="json").status_code, 400)
        self.assertEqual(self.api(self.medico_b).post(url, {"ids": ids}, format="json").status_code, 404)
        r = c.post(url, {"ids": ids}, format="json")
        self.assertEqual((r.status_code, {(x["id"], x["estado"]) for x in r.json()}),
                         (200, {(i, "confirmado") for i in ids}))
        self.assertEqual(R.objects.filter(confirmado_por=self.medica, matricula="MN 1234").count(), 4)

    def test_por_confirmar_agrupa_por_estudio_y_pone_lo_critico_primero(self):
        c, url = self.api(self.medica), "/api/estudios-por-confirmar/"
        self.cargar()
        self.cargar(valor_numerico="20")
        otro = Estudio.objects.create(historia=self.historia, tipo="Ionograma", fecha=date(2026, 11, 2))
        self.cargar(estudio=otro.pk, valor_numerico="9")
        R.objects.filter(estudio=otro).update(bandera="LL")
        listo = Estudio.objects.create(historia=self.historia, tipo="Listo", fecha=date(2026, 11, 3))
        c.post(f"/api/resultados-laboratorio/{self.cargar(estudio=listo.pk).json()['id']}/confirmar/")
        AccesoClinico.objects.all().delete()
        r = c.get(url, {"institucion": self.a.pk}).json()
        self.assertEqual([(x["tipo"], x["sin_confirmar"], x["fuera_de_rango"], x["criticos"]) for x in r["results"]],
                         [("Ionograma", 1, 1, 1), ("Laboratorio", 2, 1, 0)])
        self.assertEqual((r["results"][0]["ciudadano"], r["results"][0]["paciente"]), (self.ana.pk, "Prueba, Ana"))
        self.assertEqual(AccesoClinico.objects.get().institucion, self.a)
        self.assertEqual(self.api(self.medico_b).get(url).json()["count"], 0)
        self.assertEqual(self.api(self.reportes).get(url).status_code, 403)
        self.assertEqual(c.post(url, {}).status_code, 405)

    def test_por_confirmar_sin_consultas_por_fila(self):
        def consultas():
            with CaptureQueriesContext(connection) as q:
                self.api(self.medica).get("/api/estudios-por-confirmar/")
            return len(q)
        self.cargar()
        base = consultas()
        for n in range(5):
            e = Estudio.objects.create(historia=self.historia, tipo=f"E{n}", fecha=date(2026, 11, 2))
            self.cargar(estudio=e.pk)
        self.assertEqual(consultas(), base)

    def test_critico_solo_si_lo_marco_el_laboratorio(self):
        self.assertEqual([R(bandera=b).critico for b in ("HH", "LL", "AA", "H", "", "N")],
                         [True, True, True, False, False, False])

    def test_el_analisis_toma_el_nombre_usual_del_codigo(self):
        self.assertEqual(self.cargar(loinc=self.glu.pk).json()["analisis"], "Glucemia")

    def test_anular_uno_sin_confirmar(self):
        c = self.api(self.medica)
        url = f"/api/resultados-laboratorio/{self.cargar().json()['id']}/"
        self.assertEqual(c.post(url + "anular/", {}).status_code, 400)
        r = c.post(url + "anular/", {"motivo": "Paciente equivocado"})
        self.assertEqual((r.json()["estado"], r.json()["vigente"]), ("anulado", False))
        self.assertEqual(c.post(url + "confirmar/").status_code, 409)

    def test_evolucion_no_mezcla_unidades_codigos_ni_corregidos(self):
        c = self.api(self.medica)
        pk = self.cargar(fecha_muestra="2026-11-01T10:00:00Z").json()["id"]
        otro = self.cargar(valor_numerico="12", fecha_muestra="2026-10-01T10:00:00Z").json()["id"]
        self.cargar(valor_numerico="130", unidad="g/L")
        self.cargar(loinc=self.glu.pk, valor_numerico="90")
        self.cargar(loinc=None, analisis="Hemoglobina")
        mal = self.cargar(valor_numerico="99").json()["id"]
        c.post(f"/api/resultados-laboratorio/{mal}/anular/", {"motivo": "Mal cargado"})
        serie = c.get(f"/api/resultados-laboratorio/{pk}/evolucion/").json()
        self.assertEqual([x["id"] for x in serie], [otro, pk])

    def test_lectura_por_paciente_queda_auditada_a_su_nombre(self):
        self.cargar()
        AccesoClinico.objects.all().delete()
        c = self.api(self.medica)
        self.assertEqual(c.get("/api/resultados-laboratorio/", {"ciudadano": self.ana.pk}).json()["count"], 1)
        acceso = AccesoClinico.objects.get()
        self.assertEqual((acceso.ciudadano, acceso.recurso, acceso.usuario),
                         (self.ana, "resultadolaboratorio", self.medica))
        self.assertEqual(c.get("/api/resultados-laboratorio/", {"ciudadano": "undefined"}).json()["count"], 0)

    def test_listado_sin_consultas_por_fila(self):
        c = self.api(self.medica)
        self.cargar()
        with self.assertNumQueries(self._consultas(c)):
            c.get("/api/resultados-laboratorio/")
        base = self._consultas(c)
        for _ in range(8):
            self.cargar()
        self.assertEqual(self._consultas(c), base)

    def _consultas(self, c):
        with CaptureQueriesContext(connection, ) as q:
            c.get("/api/resultados-laboratorio/")
        return len(q)


class RangoTests(SimpleTestCase):
    def test_fuera_de_rango(self):
        casos = [
            (dict(valor_numerico=D(11), rango_minimo=D(12), rango_maximo=D(16)), "bajo"),
            (dict(valor_numerico=D(17), rango_minimo=D(12), rango_maximo=D(16)), "alto"),
            (dict(valor_numerico=D(16), rango_minimo=D(12), rango_maximo=D(16)), ""),
            (dict(valor_numerico=D(5), rango_maximo=D(5), rango_texto="<5"), "alto"),
            (dict(valor_numerico=D(5), rango_maximo=D(5), rango_texto="<=5"), ""),
            (dict(valor_numerico=D(3), rango_minimo=D(3), rango_texto=">3"), "bajo"),
            (dict(valor_numerico=D(5), comparador="<", rango_minimo=D(3)), None),
            (dict(valor_numerico=D(3), comparador="<", rango_minimo=D(3)), "bajo"),
            (dict(valor_numerico=D(17), comparador=">", rango_maximo=D(16)), "alto"),
            (dict(valor_numerico=D(17)), None),
            (dict(valor_numerico=D(14), rango_minimo=D(12), rango_maximo=D(16), bandera="H"), "alto"),
            (dict(valor_texto="Reactivo", bandera="A"), "alterado"),
            (dict(valor_texto="No reactivo", bandera="N"), ""),
            (dict(valor_texto="Límpido"), None),
        ]
        for datos, esperado in casos:
            with self.subTest(datos):
                self.assertEqual(R(**datos).fuera_de_rango, esperado)


class LecturaHL7Tests(SimpleTestCase):
    def _linea(self, texto):
        return hl7v2.Mensaje(mensaje(lineas=[texto])).informes()[0]

    def test_una_cabecera_con_letras_como_separadores_es_ilegible(self):
        for cabecera in (b"MSH|basura", b"MSHabcdeaLAB", b"MSH|^~", b"MSH|^^^^|LAB", b"MSH|^~\\|&|LAB"):
            with self.assertRaises(hl7v2.MensajeInvalido) as error:
                hl7v2.Mensaje(cabecera)
            self.assertEqual(error.exception.motivo, "ilegible")

    def test_tipos_de_valor(self):
        casos = [
            (obx("13.5"), (D("13.5"), "", "")),
            # Coma decimal, como escriben muchos laboratorios. «1,234» no se adivina.
            (obx("13,5"), (D("13.5"), "", "")),
            (obx("0,845"), (D("0.845"), "", "")),
            (obx("1,234"), (None, "", "1,234")),
            (obx(">90"), (D(90), ">", "")),
            (obx("<=0,5"), (D("0.5"), "<=", "")),
            (obx("<^0,5", tipo="SN"), (D("0.5"), "<", "")),
            (obx("<^5", tipo="SN"), (D(5), "<", "")),
            (obx("=^5", tipo="SN"), (D(5), "", "")),
            (obx("^1^:^128", tipo="SN"), (None, "", "1 : 128")),
            (obx("260385009^Negativo^SCT", tipo="CWE"), (None, "", "Negativo")),
            (obx("uno\\.br\\dos \\T\\ tres", tipo="FT"), (None, "", "uno\ndos & tres")),
            (obx("a\\X00\\b", tipo="ST"), (None, "", "ab")),
            (obx("1" * 20), (None, "", "1" * 20)),
        ]
        for texto, esperado in casos:
            with self.subTest(texto):
                x = self._linea(texto).lineas[0]
                self.assertEqual((x.numerico, x.comparador, x.texto), esperado)

    def test_rangos(self):
        casos = {"12-16": (D(12), D(16)), "12.5 - 16": (D("12.5"), D(16)), "<5": (None, D(5)), ">=3": (D(3), None),
                 "Negativo": (None, None), "": (None, None), "16-12": (None, None), "-2-3": (D(-2), D(3)),
                 "0,50 - 0,90": (D("0.5"), D("0.9")), "1,234-5": (None, None),
                 # Punto de miles: «150.000 - 450.000» no es 150 a 450.
                 "150.000 - 450.000": (None, None), "<150.000": (None, None),
                 "0.500-1.200": (D("0.5"), D("1.2")), "7.350 - 7.45": (D("7.35"), D("7.45")), "< 0,5": (None, D("0.5"))}
        for texto, esperado in casos.items():
            with self.subTest(texto):
                self.assertEqual(hl7v2.rango_de(texto), esperado)

    def test_con_puntos_de_miles_no_se_marca_un_desvio_falso(self):
        x = self._linea(obx("250.000", rango="150.000-450.000", bandera="N")).lineas[0]
        self.assertEqual((x.numerico, x.texto, x.minimo, x.maximo, x.rango), (None, "250.000", None, None, "150.000-450.000"))
        self.assertIsNone(self._linea(obx("^250.000", tipo="SN", rango="150.000-450.000")).lineas[0].numerico)
        # Leucocitos: los dos límites comparten la forma, no el entero.
        self.assertIsNone(self._linea(obx("4.500", rango="4.000-10.000")).lineas[0].numerico)

    def test_tres_decimales_legitimos_siguen_siendo_numeros(self):
        for valor, rango, minimo, maximo in (
                ("7.400", "7.350-7.450", "7.35", "7.45"), ("1.040", "1.005-1.030", "1.005", "1.03"),
                ("1.015", "1.000 - 1.030", "1", "1.03"), ("1.015", "1.005-1.03", "1.005", "1.03")):
            x = self._linea(obx(valor, rango=rango)).lineas[0]
            self.assertEqual((x.numerico, x.minimo, x.maximo), (D(valor), D(minimo), D(maximo)), rango)

    def test_el_nombre_que_se_muestra_es_el_del_laboratorio(self):
        x = self._linea(obx("4", codigo="2823-3^Potassium^LN^K^Potasio^L")).lineas[0]
        self.assertEqual((x.analisis, x.loinc, x.codigo), ("Potasio", "2823-3", "K"))
        self.assertEqual(self._linea(obx("4", codigo="2823-3^Potassium^LN")).lineas[0].analisis, "Potassium")

    def test_lo_que_no_se_incorpora_queda_dicho(self):
        i = self._linea(obx("^application^pdf^Base64^JVBERi0=", tipo="ED"))
        self.assertEqual((i.lineas, i.omitidos), ([], ["línea 1: tipo de dato no admitido"]))
        self.assertEqual(self._linea(obx("", estado="X")).omitidos, ["línea 1: sin valor (estado X)"])

    def test_texto_partido_y_notas(self):
        m = mensaje(lineas=[obx("Primera", tipo="TX"), obx("Segunda", tipo="TX")], extra=["NTE|1||Muestra hemolizada"])
        lineas = hl7v2.Mensaje(m).informes()[0].lineas
        self.assertEqual([(x.texto, x.nota) for x in lineas], [("Primera\nSegunda", "Muestra hemolizada")])

    def test_acentos_en_latin1_y_codificacion_mentirosa(self):
        self.assertEqual(hl7v2.Mensaje(mensaje(apellido="Muñoz", codificacion="8859/1")).paciente().apellido, "Muñoz")
        for contenido in (mensaje(apellido="Muñoz", codificacion="8859/1").replace(b"8859/1", b"UTF-8"),
                          mensaje(codificacion="KLINGON")):
            with self.assertRaises(hl7v2.MensajeInvalido) as e:
                hl7v2.Mensaje(contenido)
            self.assertEqual(e.exception.motivo, "codificacion")

    def test_basura_nunca_explota(self):
        base = mensaje()
        for contenido in (b"", b"hola", b"MSH", b"MSH|", b"MSH|^~\\&", b"\x00\xff\xfe", b"PID|1", base[:40], b"MSH" * 50,
                          b"MSH|^~\\&|\rOBX|1\rOBR", b"MSH|||||||||||||||||||", b"MSH\r\r\r\r\r\r", base.replace(b"MSG1", b"M\x00G")):
            with self.subTest(contenido), self.assertRaises(hl7v2.MensajeInvalido):
                hl7v2.Mensaje(contenido).validar(admite_pruebas=True)

    def test_identidad(self):
        c = Ciudadano(nombre="Ana María", apellido="Muñoz Pérez", documento="30111222", fecha_nacimiento=date(1980, 5, 1))
        ok = dict(documento="30.111.222", apellido="MUNOZ", nombre="Ana", nacimiento=date(1980, 5, 1))
        self.assertEqual(discrepancias(c, **ok), [])
        self.assertEqual(discrepancias(c, **{**ok, "apellido": "Gómez"}), ["apellido"])
        self.assertEqual(discrepancias(c, **{**ok, "nacimiento": date(1981, 5, 1)}), ["nacimiento"])
        self.assertEqual(discrepancias(c, **{**ok, "documento": "30111223"}), ["documento"])
        self.assertEqual(discrepancias(c, **{**ok, "documento": "NN"}), ["sin_documento"])
        self.assertEqual(discrepancias(c, documento="30111222"), ["sin_respaldo"])


class RecepcionTests(_Mundo):
    def enviar(self, contenido, credencial=None):
        return self.client.generic(
            "POST", "/api/hl7v2/mensajes/", contenido, content_type="application/hl7-v2",
            HTTP_AUTHORIZATION=f"Bearer {credencial or self.credencial}")

    def ack(self, respuesta):
        return next(s for s in respuesta.content.decode().split("\r") if s.startswith("MSA")).split("|")[1:3]

    def procesar(self, *contenidos):
        for c in contenidos:
            r = self.enviar(c)
            self.assertEqual(r.status_code, 200, r.content)
            recepcion.procesar_pendientes()
        return MensajeHL7.objects.order_by("-id").first()

    # --- recibir ------------------------------------------------------------ #
    def test_flujo_completo(self):
        r = self.enviar(mensaje())
        self.assertEqual((r.status_code, self.ack(r)), (200, ["AA", "MSG1"]))
        # El ACK sale con el mensaje guardado y todavía sin procesar.
        self.assertEqual(MensajeHL7.objects.get().estado, M.RECIBIDO)
        self.assertFalse(R.objects.exists())
        call_command("procesar_integraciones", una_pasada=True)
        m = MensajeHL7.objects.get()
        self.assertEqual((m.estado, m.ciudadano, m.intentos), (M.PROCESADO, self.ana, 1))
        x = R.objects.get()
        self.assertEqual((x.valor_numerico, x.unidad, x.rango_texto, x.estado, x.origen, x.mensaje, x.autor),
                         (D("13.5"), "g/dL", "12-16", "preliminar", "hl7", m, None))
        self.assertEqual((x.estudio.tipo, x.estudio.historia, x.estudio.realizado), ("Hemograma", self.historia, True))
        dato = self.api(self.medica).get(f"/api/resultados-laboratorio/{x.pk}/").json()
        self.assertEqual((dato["procedencia"]["prestador"], dato["estado_display"]), ("Laboratorio Demo", "Sin confirmar"))

    def test_credencial(self):
        for cabecera in ({}, {"HTTP_AUTHORIZATION": "Bearer nada"}, {"HTTP_AUTHORIZATION": f"Basic {self.credencial}"}):
            r = self.client.generic("POST", "/api/hl7v2/mensajes/", mensaje(), **cabecera)
            self.assertEqual((r.status_code, r.content), (401, b""))
        PrestadorLaboratorio.objects.update(activo=False)
        self.assertEqual(self.enviar(mensaje()).status_code, 401)
        self.assertFalse(MensajeHL7.objects.exists())
        # La credencial de envío no abre nada más.
        self.assertEqual(self.client.get("/api/mensajes-hl7/", HTTP_AUTHORIZATION=f"Bearer {self.credencial}").status_code, 401)

    def test_rechazos_con_ack_de_error_y_registrados(self):
        base = mensaje()
        casos = [
            (b"hola", "ilegible", "AE"), (mensaje(tipo="ADT^A01"), "tipo_no_admitido", "AR"),
            (mensaje(control=""), "sin_identificador", "AE"),
            (mensaje(receptor="HOSP-B"), "institucion_no_habilitada", "AE"),
            (mensaje(receptor=""), "institucion_no_habilitada", "AE"),
            (mensaje(codificacion="KLINGON"), "codificacion", "AE"),
            (base + b"PID|2||1^^^^DNI\r", "varios_pacientes", "AE"),
            (base.replace(b"PID|", b"ZID|"), "sin_paciente", "AE"),
            (base.replace(b"OBR|", b"ZBR|"), "sin_informe", "AE"),
        ]
        for contenido, motivo, codigo in casos:
            with self.subTest(motivo):
                r = self.enviar(contenido)
                self.assertEqual((r.status_code, self.ack(r)[0]), (400, codigo), r.content)
                self.assertNotIn(b"30111222", r.content)
                m = MensajeHL7.objects.order_by("-id").first()
                self.assertEqual((m.estado, m.motivo, bytes(m.contenido)), (M.RECHAZADO, motivo, contenido))
        self.assertEqual(recepcion.procesar_pendientes(), 0)

    def test_mensaje_de_prueba_solo_fuera_de_produccion(self):
        with override_settings(ENTORNO="produccion"):
            r = self.enviar(mensaje(proceso="T"))
            self.assertEqual((r.status_code, self.ack(r)[0]), (400, "AR"))
        self.assertEqual(self.enviar(mensaje(proceso="T")).status_code, 200)

    @override_settings(HL7_MENSAJE_MAX_BYTES=100)
    def test_tamano(self):
        self.assertEqual(self.enviar(mensaje()).status_code, 413)

    def test_sin_guardar_no_hay_ack(self):
        self.client.raise_request_exception = False
        with mock.patch.object(MensajeHL7.objects, "create", side_effect=OperationalError("caída")):
            r = self.enviar(mensaje())
        self.assertEqual(r.status_code, 500)
        self.assertNotIn(b"MSA", r.content)

    def test_reenvio_identico_y_mismo_identificador_con_otro_contenido(self):
        self.procesar(mensaje())
        # Sólo cambia la hora del mensaje: es el mismo.
        r = self.enviar(mensaje(hora="20261201111111"))
        self.assertEqual((r.status_code, self.ack(r)), (200, ["AA", "MSG1"]))
        recepcion.procesar_pendientes()
        self.assertEqual((MensajeHL7.objects.count(), R.objects.count()), (1, 1))
        r = self.enviar(mensaje(lineas=[obx("9")]))
        self.assertEqual((r.status_code, self.ack(r)[0]), (400, "AE"))
        self.assertEqual(R.objects.count(), 1)
        # Un rechazado no ocupa el identificador: corregido, entra.
        self.assertEqual(self.enviar(mensaje("MSG9", tipo="ADT^A01")).status_code, 400)
        self.assertEqual(self.enviar(mensaje("MSG9")).status_code, 200)

    # --- identificar al paciente --------------------------------------------- #
    def test_ante_la_duda_va_a_la_bandeja_sin_cargar_nada(self):
        Ciudadano.objects.create(institucion=self.b, nombre="Beto", apellido="Otro", documento="40222333")
        casos = [
            (dict(documento="99999999"), "paciente_no_encontrado"), (dict(documento=""), "paciente_sin_documento"),
            (dict(tipo_doc="PASAPORTE"), "paciente_sin_documento"), (dict(apellido="Gómez"), "paciente_no_coincide"),
            (dict(nacimiento="19990101"), "paciente_no_coincide"),
            (dict(apellido="", nombre="", nacimiento=""), "paciente_no_coincide"),
            # Existe, pero en otra institución.
            (dict(documento="40222333", apellido="Otro", nombre="Beto", nacimiento=""), "paciente_no_encontrado"),
            (dict(informe=""), "informe_sin_numero"), (dict(lineas=[]), "sin_resultados"),
            (dict(lineas=[obx("1"), obx("2")]), "linea_repetida"),
        ]
        personas = Ciudadano.objects.count()
        for n, (cambio, motivo) in enumerate(casos):
            with self.subTest(motivo, **cambio):
                m = self.procesar(mensaje(f"D{n}", **cambio))
                self.assertEqual((m.estado, m.motivo), (M.REVISION, motivo))
        self.assertFalse(R.objects.exists())
        self.assertEqual(Estudio.objects.count(), 1)
        self.assertEqual(Ciudadano.objects.count(), personas)

    def test_dos_documentos_distintos_no_se_adivina(self):
        m = self.procesar(mensaje().replace(b"^DNI||", b"^DNI~30111223^^^RENAPER^DNI||"))
        self.assertEqual(m.motivo, "paciente_sin_documento")

    # --- códigos -------------------------------------------------------------- #
    def test_loinc_del_mensaje_equivalencia_aprobada_o_texto(self):
        eq = EquivalenciaCodigo.objects.create(prestador=self.lab, codigo="GLU", sistema="L", loinc=self.glu)
        self.procesar(mensaje(lineas=[
            obx(codigo="718-7^Hemoglobina^LN"), obx(codigo="GLU^Glucosa^L"), obx(codigo="00000-0^Inventado^LN")]))
        self.assertEqual(list(R.objects.values_list("analisis", "loinc__codigo")),
                         [("Hemoglobina", "718-7"), ("Glucosa", None), ("Inventado", None)])
        self.assertTrue(MensajeHL7.objects.get().eventos.filter(tipo="omitido", detalle__contains="LOINC").exists())
        # Sin aprobar no se usa; aprobada, sí.
        EquivalenciaCodigo.objects.filter(pk=eq.pk).update(aprobada_at=datetime.now(tz.utc), aprobada_por=self.medica)
        self.procesar(mensaje("MSG2", informe="INF-2", lineas=[obx(codigo="GLU^Glucosa^L")]))
        self.assertEqual(R.objects.order_by("-id").first().loinc, self.glu)

    # --- correcciones --------------------------------------------------------- #
    def test_correccion_conserva_los_dos(self):
        self.procesar(mensaje(), mensaje("MSG2", hora="20261202", lineas=[obx("11", estado="C")]))
        viejo, nuevo = R.objects.order_by("id")
        self.assertEqual((viejo.vigente, nuevo.vigente, nuevo.corrige, nuevo.estudio), (False, True, viejo, viejo.estudio))

    def test_el_mismo_resultado_en_otro_mensaje_no_duplica(self):
        self.procesar(mensaje(), mensaje("MSG2", hora="20261202"))
        self.assertEqual(R.objects.count(), 1)

    def test_final_reemplaza_al_provisorio(self):
        self.procesar(mensaje(estado_informe="P", lineas=[obx("10", estado="P")]))
        self.assertFalse(R.objects.get().estudio.realizado)
        self.procesar(mensaje("MSG2", hora="20261202", lineas=[obx("11")]))
        self.assertEqual([(x.valor_numerico, x.vigente) for x in R.objects.order_by("id")], [(10, False), (11, True)])
        self.assertTrue(R.objects.last().estudio.realizado)

    def test_valor_distinto_sin_marca_de_correccion(self):
        m = self.procesar(mensaje(), mensaje("MSG2", hora="20261202", lineas=[obx("11")]))
        self.assertEqual((m.estado, m.motivo, R.objects.count()), (M.REVISION, "valor_distinto", 1))
        c, url = self.api(self.medica), f"/api/mensajes-hl7/{m.pk}/reprocesar/"
        self.assertEqual(c.post(url, {"aceptar_cambios": True}, format="json").status_code, 400)
        r = c.post(url, {"aceptar_cambios": True, "motivo": "Confirmado por teléfono"}, format="json")
        self.assertEqual((r.json()["estado"], R.objects.count()), ("procesado", 2))

    def test_un_mensaje_viejo_no_pisa_al_nuevo(self):
        self.procesar(mensaje("MSG2", hora="20261202", lineas=[obx("11")]),
                      mensaje("MSG1", hora="20261201", lineas=[obx("13", estado="C"), obx("90", codigo="GLU^Glucosa^L")]))
        self.assertEqual([(x.analisis, x.valor_numerico) for x in R.objects.order_by("id")],
                         [("Hemoglobina", 11), ("Glucosa", 90)])

    def test_un_valor_igual_mas_nuevo_tambien_cuenta_para_el_orden(self):
        self.procesar(mensaje("A", hora="20261201100000", lineas=[obx("10")]),
                      mensaje("C", hora="20261201120000", lineas=[obx("10", estado="C")]),
                      mensaje("B", hora="20261201110000", lineas=[obx("12", estado="C")]))
        self.assertEqual([(x.valor_numerico, x.vigente) for x in R.objects.all()], [(10, True)])

    def test_un_mensaje_viejo_no_pisa_una_correccion_manual(self):
        self.procesar(mensaje("A", hora="20261201120000", lineas=[obx("10")]))
        self._corregir_a_mano("11")
        m = self.procesar(mensaje("B", hora="20261201110000", lineas=[obx("13", estado="C")]))
        self.assertEqual((m.estado, R.objects.get(corregido_por=None).valor_numerico), (M.PROCESADO, 11))

    def _corregir_a_mano(self, valor):
        pk = R.objects.get(corregido_por=None).pk
        r = self.api(self.medica).post(f"/api/resultados-laboratorio/{pk}/corregir/", {
            "analisis": "Hemoglobina", "valor_numerico": valor, "motivo": "Corrige a mano"}, format="json")
        self.assertEqual(r.status_code, 201)

    def test_correccion_del_laboratorio_sobre_una_manual_la_decide_una_persona(self):
        self.procesar(mensaje())
        self._corregir_a_mano("12")
        m = self.procesar(mensaje("MSG2", hora="20261202", lineas=[obx("11", estado="C")]))
        self.assertEqual((m.motivo, R.objects.count()), ("valor_distinto", 2))
        self.api(self.medica).post(f"/api/mensajes-hl7/{m.pk}/reprocesar/",
                                   {"aceptar_cambios": True, "motivo": "Vale el laboratorio"}, format="json")
        self.assertEqual([x.vigente for x in R.objects.order_by("id")], [False, False, True])

    def test_retiro_se_resuelve_anulando_y_reintentando(self):
        self.procesar(mensaje())
        m = self.procesar(mensaje("MSG2", hora="20261202", lineas=[obx("", estado="W")]))
        self.assertEqual(m.motivo, "retiro_de_resultado")
        c = self.api(self.medica)
        c.post(f"/api/resultados-laboratorio/{R.objects.get().pk}/anular/", {"motivo": "Retirado por el laboratorio"})
        self.assertEqual(c.post(f"/api/mensajes-hl7/{m.pk}/reprocesar/").json()["estado"], "procesado")

    def test_abrir_la_bandeja_queda_a_nombre_del_paciente_mostrado(self):
        m = self.procesar(mensaje(apellido="Otro"))
        AccesoClinico.objects.all().delete()
        self.assertEqual(self.api(self.medica).get(f"/api/mensajes-hl7/{m.pk}/").json()["candidato"]["id"], self.ana.pk)
        self.assertEqual(AccesoClinico.objects.get().ciudadano, self.ana)

    def test_listar_por_estudio_queda_a_nombre_del_paciente(self):
        self.procesar(mensaje())
        AccesoClinico.objects.all().delete()
        self.api(self.medica).get(f"/api/resultados-laboratorio/?estudio={R.objects.get().estudio_id}")
        self.assertEqual(AccesoClinico.objects.get().ciudadano, self.ana)

    def test_un_estudio_con_resultado_confirmado_no_cambia_de_fecha_ni_de_tipo(self):
        self.procesar(mensaje())
        r, c = R.objects.get(), self.api(self.medica)
        url = f"/api/estudios/{r.estudio_id}/"
        self.assertEqual(c.patch(url, {"fecha": "2026-11-30"}).status_code, 200)
        self.assertEqual(c.post(f"/api/resultados-laboratorio/{r.pk}/confirmar/").status_code, 200)
        self.assertEqual(c.patch(url, {"fecha": "2020-01-01"}).status_code, 409)
        self.assertEqual(c.patch(url, {"tipo": "Otro"}).status_code, 409)
        self.assertEqual(c.patch(url, {"realizado": True}).status_code, 200)

    def test_un_escape_desconocido_se_conserva_y_no_llega_al_log(self):
        with self.assertNoLogs("hl7", "DEBUG"):
            m = self.procesar(mensaje(apellido="Prueba\\XZZ\\"), mensaje(
                "M2", informe="INF-2", lineas=[obx("a\\.sp999999999\\b\\X4F\\\\S\\\\Q\\", tipo="ST")]))
        self.assertEqual(m.estado, M.PROCESADO)
        self.assertEqual(R.objects.last().valor_texto, "a\\.sp999999999\\bO^\\Q\\")

    def test_retiro_e_informe_de_otro_paciente(self):
        self.procesar(mensaje())
        m = self.procesar(mensaje("MSG2", hora="20261202", lineas=[obx("", estado="W")]))
        self.assertEqual(m.motivo, "retiro_de_resultado")
        Ciudadano.objects.create(institucion=self.a, nombre="Beto", apellido="Otro", documento="40222333")
        m = self.procesar(mensaje("MSG3", documento="40222333", apellido="Otro", nombre="Beto"))
        self.assertEqual((m.motivo, R.objects.count()), ("informe_de_otro_paciente", 1))

    def test_dos_paneles_con_el_mismo_numero_son_dos_estudios(self):
        extra = ["OBR|2||INF-1|HEPA^Hepatograma^L|||20261201||||||||||||||||||F", "OBX|1|NM|ALT^ALT^L||30|U/L|||||F"]
        self.procesar(mensaje(extra=extra))
        self.assertEqual(set(InformeLaboratorio.objects.values_list("estudio__tipo", flat=True)), {"Hemograma", "Hepatograma"})

    # --- fallos y bandeja ------------------------------------------------------ #
    def test_un_fallo_no_deja_nada_a_medias_ni_datos_en_el_log(self):
        self.enviar(mensaje())
        with mock.patch.object(recepcion, "_asentar", side_effect=ValueError("Prueba 30111222")), \
                self.assertLogs("apps.laboratorio.recepcion", "ERROR") as log:
            recepcion.procesar_pendientes()
        self.assertNotIn("30111222", "".join(log.output))
        m = MensajeHL7.objects.get()
        self.assertEqual((m.estado, Estudio.objects.count(), R.objects.count()), (M.ERROR, 1, 0))
        r = self.api(self.medica).post(f"/api/mensajes-hl7/{m.pk}/reprocesar/")
        self.assertEqual((r.json()["estado"], r.json()["intentos"]), ("procesado", 2))

    def test_un_mensaje_trabado_no_frena_a_los_demas(self):
        self.procesar(mensaje("M1", documento="1"), mensaje("M2"))
        self.assertEqual(R.objects.count(), 1)

    def test_bandeja(self):
        m = self.procesar(mensaje(apellido="Gómez"))
        c, url = self.api(self.medica), f"/api/mensajes-hl7/{m.pk}/"
        lista = c.get("/api/mensajes-hl7/", {"pendientes": 1})
        self.assertEqual(lista.json()["count"], 1)
        self.assertNotContains(lista, "30111222")
        AccesoClinico.objects.all().delete()
        detalle = c.get(url).json()
        self.assertEqual((detalle["paciente"]["apellido"], detalle["candidato"]["id"]), ("Gómez", self.ana.pk))
        self.assertIn("apellido", detalle["candidato"]["diferencias"][0])
        self.assertEqual(AccesoClinico.objects.get().recurso, "mensajehl7")
        for usuario in (self.reportes, self.medico_b):
            self.assertIn(self.api(usuario).get(url).status_code, (403, 404))
            self.assertIn(self.api(usuario).post(url + "asignar/", {"ciudadano": self.ana.pk, "motivo": "porque sí"}).status_code, (403, 404))
        otra = Ciudadano.objects.create(institucion=self.b, nombre="Ana", apellido="Prueba")
        self.assertEqual(c.post(url + "asignar/", {"ciudadano": otra.pk, "motivo": "de otra institución"}).status_code, 404)
        self.assertEqual(c.post(url + "asignar/", {"ciudadano": self.ana.pk}).status_code, 400)
        r = c.post(url + "asignar/", {"ciudadano": self.ana.pk, "motivo": "Cambió el apellido"})
        self.assertEqual((r.status_code, r.json()["estado"]), (200, "procesado"))
        self.assertEqual(R.objects.get().estudio.historia, self.historia)
        self.assertTrue(m.eventos.filter(tipo="asignado", usuario=self.medica, detalle="Cambió el apellido").exists())
        self.assertEqual(c.post(url + "descartar/", {"motivo": "ya resuelto"}).status_code, 409)

    def test_el_valor_distinto_se_compara_con_el_vigente(self):
        m = self.procesar(mensaje(), mensaje("M2", hora="20261202", lineas=[obx("11"), obx("90", codigo="GLU^Glucosa^L")]))
        lineas = self.api(self.medica).get(f"/api/mensajes-hl7/{m.pk}/").json()["informes"][0]["lineas"]
        self.assertEqual([(x["analisis"], x["actual"]) for x in lineas], [
            ("Hemoglobina", {"valor": "13.500000", "unidad": "g/dL", "estado": "Sin confirmar"}), ("Glucosa", None)])
        ajeno = self.procesar(mensaje("M3", documento="999"))
        linea = self.api(self.medica).get(f"/api/mensajes-hl7/{ajeno.pk}/").json()["informes"][0]["lineas"][0]
        self.assertIsNone(linea["actual"])

    def test_el_comentario_del_informe_llega_a_la_historia(self):
        self.procesar(mensaje(lineas=[]) + b"NTE|1||Muestra hemolizada\rOBX|1|" + obx().encode() + b"\r")
        r = self.api(self.medica).get("/api/resultados-laboratorio/").json()["results"][0]
        self.assertEqual(r["procedencia"]["nota_informe"], "Muestra hemolizada")

    def test_descartar(self):
        m = self.procesar(mensaje(documento="1"))
        r = self.api(self.medica).post(f"/api/mensajes-hl7/{m.pk}/descartar/", {"motivo": "No es de acá"})
        self.assertEqual((r.json()["estado"], MensajeHL7.objects.count()), ("descartado", 1))

    def test_no_se_crean_mensajes_por_la_api(self):
        self.assertEqual(self.api(self.medica).post("/api/mensajes-hl7/", {}).status_code, 405)


class AdminTests(_Mundo):
    def test_credencial_se_muestra_una_vez_y_se_guarda_su_huella(self):
        admin = site._registry[PrestadorLaboratorio]
        pedido = RequestFactory().post("/")
        pedido.user = Usuario.objects.create_superuser(email="root@example.test", password="x")
        prestador = PrestadorLaboratorio(nombre="Otro")
        with mock.patch.object(admin, "message_user") as aviso:
            admin.save_model(pedido, prestador, None, False)
        credencial = aviso.call_args.args[1].split(": ")[1].split(" ")[0]
        self.assertEqual(prestador.credencial_hash, PrestadorLaboratorio.huella(credencial))
        self.assertNotEqual(prestador.credencial_hash, credencial)

    def test_cambiar_una_equivalencia_pide_aprobarla_de_nuevo(self):
        admin = site._registry[EquivalenciaCodigo]
        eq = EquivalenciaCodigo.objects.create(prestador=self.lab, codigo="GLU", loinc=self.glu,
                                               aprobada_por=self.medica, aprobada_at=datetime.now(tz.utc))
        admin.save_model(mock.Mock(user=self.medica), eq, None, True)
        self.assertIsNone(eq.aprobada_at)


class ConcurrenciaTests(TransactionTestCase):
    """El mismo mensaje por dos conexiones a la vez entra una sola vez."""

    def test_reenvio_simultaneo(self):
        import threading

        from django.db import connection

        a = Institucion.objects.create(nombre="Hospital A")
        lab = PrestadorLaboratorio(nombre="Lab")
        lab.nueva_credencial()
        lab.save()
        HabilitacionPrestador.objects.create(prestador=lab, institucion=a, codigo_receptor="HOSP-A")
        Ciudadano.objects.create(institucion=a, nombre="Ana", apellido="Prueba", documento="30111222")
        barrera, salidas = threading.Barrier(4), []

        def enviar(contenido):
            try:
                barrera.wait(10)
                salidas.append(recepcion.recibir(lab, contenido)[0])
                recepcion.procesar_pendientes()
            finally:
                connection.close()

        # Dos veces el mismo mensaje y dos con el mismo informe.
        hilos = [threading.Thread(target=enviar, args=(m,)) for m in
                 (mensaje("M1"), mensaje("M1"), mensaje("M2"), mensaje("M3"))]
        [h.start() for h in hilos]
        [h.join(30) for h in hilos]
        recepcion.procesar_pendientes()
        self.assertEqual(salidas, [True] * 4)
        self.assertEqual((MensajeHL7.objects.count(), InformeLaboratorio.objects.count(), R.objects.count()), (3, 1, 1))
