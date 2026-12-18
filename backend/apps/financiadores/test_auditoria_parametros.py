"""Parámetros de auditoría (#385): nomenclador, plazos, motivos, contratos capitados y zonas."""
from datetime import date, timedelta
from io import BytesIO
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from openpyxl import Workbook
from rest_framework.test import APITestCase

from apps.accounts.models import Usuario
from apps.instituciones.models import Institucion
from . import autorizaciones as a, auditoria_parametros as ap, models as m
from .test_autorizaciones import AutorizacionSetup


def planilla(filas, encabezados=("Código", "Descripción", "Capítulo", "Equivalente"), nombre="nomenclador.xlsx"):
    libro = Workbook()
    hoja = libro.active
    hoja.append(list(encabezados))
    for fila in filas:
        hoja.append(list(fila))
    salida = BytesIO()
    libro.save(salida)
    return SimpleUploadedFile(nombre, salida.getvalue(),
                              content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


class ParametrosBase(APITestCase):
    def setUp(self):
        self.org = m.Financiador.objects.create(nombre="Obra social ficticia", tipo="obra_social")
        self.usuarios = {}
        for rol in ("admin", "operador", "auditor"):
            u = Usuario.objects.create_user(f"{rol}-aud385@example.invalid", "x", nombre=rol.capitalize())
            m.MembresiaFinanciador.objects.create(financiador=self.org, usuario=u, rol=rol)
            self.usuarios[rol] = u
        self.base = f"/api/financiadores/{self.org.pk}/auditoria/"
        self.como("admin")
        self.hospital = Institucion.objects.create(nombre="Sanatorio Ejemplo")
        self.sin_convenio = Institucion.objects.create(nombre="Clínica sin convenio")
        m.Convenio.objects.create(financiador=self.org, institucion=self.hospital, estado="activo",
                                  propuesto_por="plataforma", creado_por=self.usuarios["admin"])
        self.rmn = m.PrestacionComun.objects.create(codigo="34.01.01", nombre="Resonancia magnética", categoria="Imágenes")
        self.eco = m.PrestacionComun.objects.create(codigo="ECO-INT", nombre="Ecografía", categoria="Imágenes")

    def como(self, rol):
        self.client.force_authenticate(self.usuarios[rol])

    def put(self, ruta, datos):
        return self.client.put(self.base + ruta, datos, format="json")


class ParametrosApiTests(ParametrosBase):
    def test_valores_iniciales_visibles_para_miembros_y_edicion_solo_admin(self):
        for rol, edita in (("admin", True), ("operador", False), ("auditor", False)):
            self.como(rol)
            r = self.client.get(self.base + "parametros/")
            self.assertEqual(r.status_code, 200, r.data)
            self.assertEqual(r.data["puede_editar"], edita)
        self.assertEqual((r.data["vigencia_indicacion_dias"], r.data["vigencia_autorizacion_dias"], r.data["plazo_posteriori_dias_habiles"]), (30, 30, 1))
        self.assertEqual(r.data["plazo_respuesta_areas"], {"administrativa": 2, "medica": 2, "odontologica": 2, "servicio_social": 2, "gerencia": 2})
        self.assertEqual(set(r.data["motivos"]), {"observacion", "rechazo", "derivacion_gerencia", "anulacion", "eleccion_prestador"})
        self.assertTrue(all(r.data["motivos"].values()))
        self.assertEqual([x["valor"] for x in r.data["areas"]], ["administrativa", "medica", "odontologica", "servicio_social", "gerencia"])
        self.assertEqual(r.data["zonas"], [])
        self.assertFalse(m.ParametrosAuditoria.objects.exists())
        self.assertEqual(self.put("parametros/", {"vigencia_autorizacion_dias": 45}).status_code, 403)

    def test_ajeno_no_lee_ni_escribe(self):
        self.client.force_authenticate(Usuario.objects.create_user("ajeno-aud385@example.invalid", "x"))
        self.assertIn(self.client.get(self.base + "parametros/").status_code, (403, 404))
        self.assertIn(self.put("parametros/", {"vigencia_autorizacion_dias": 45}).status_code, (403, 404))

    def test_admin_guarda_y_audita(self):
        motivos = ap.motivos_iniciales()
        motivos["rechazo"] = ["No cubierto por el plan", "Tope alcanzado"]
        r = self.put("parametros/", {"vigencia_autorizacion_dias": 45, "plazo_respuesta_areas": {"medica": 3}, "motivos": motivos, "zonas": ["Zona Norte", "Zona Sur"]})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["vigencia_autorizacion_dias"], 45)
        self.assertEqual(r.data["vigencia_indicacion_dias"], 30)
        self.assertEqual(r.data["plazo_respuesta_areas"]["medica"], 3)
        self.assertEqual(r.data["plazo_respuesta_areas"]["gerencia"], 2)
        self.assertEqual(r.data["motivos"]["rechazo"], ["No cubierto por el plan", "Tope alcanzado"])
        self.assertEqual(r.data["zonas"], ["Zona Norte", "Zona Sur"])
        self.assertTrue(m.EventoCobertura.objects.filter(accion="configurar_auditoria", financiador=self.org).exists())

    def test_validaciones(self):
        casos = [
            {"vigencia_autorizacion_dias": 0}, {"vigencia_indicacion_dias": 366}, {"plazo_posteriori_dias_habiles": 31},
            {"plazo_respuesta_areas": {"inexistente": 2}}, {"plazo_respuesta_areas": {"medica": -1}},
            {"motivos": {"rechazo": ["Igual", "igual"]}}, {"motivos": {"rechazo": ["  "]}}, {"motivos": {"otro": ["x"]}},
            {"motivos": {"rechazo": []}}, {"zonas": ["Norte", "norte"]}, {"zonas": [""]},
        ]
        for datos in casos:
            with self.subTest(datos=datos):
                self.assertEqual(self.put("parametros/", datos).status_code, 400)

    def test_no_se_quita_una_zona_en_uso(self):
        self.put("parametros/", {"zonas": ["Zona Norte", "Zona Sur"]})
        self.assertEqual(self.put("prestadores/", {"institucion": self.hospital.pk, "zona": "Zona Norte"}).status_code, 200)
        r = self.put("parametros/", {"zonas": ["Zona Sur"]})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Zona Norte", str(r.data))


class VigenciaAutorizacionTests(AutorizacionSetup, APITestCase):
    def aprobar_sin_vigencia(self, solicitud):
        datos = self.aprobacion()
        datos.pop("vigencia_desde")
        datos.pop("vigencia_hasta")
        return a.resolver(solicitud=solicitud, usuario=self.operador, **datos)

    def test_cambiar_la_vigencia_a_45_dias_afecta_solo_las_nuevas(self):
        emitida = self.aprobar_sin_vigencia(self.solicitud())
        inicio = timezone.localdate(emitida.creado)
        self.assertEqual((emitida.vigencia_desde, emitida.vigencia_hasta), (inicio, inicio + timedelta(days=30)))
        ap.guardar_parametros(self.financiador, self.operador, {"vigencia_autorizacion_dias": 45}, validar_permiso=False)
        manual = a.solicitar_manual(financiador_id=self.financiador.pk, afiliado=self.afiliado, institucion=self.institucion, comun=self.comun,
                                    usuario=self.operador, cantidad=3, justificacion="Orden para prestación futura", clave=uuid4())
        nueva = self.aprobar_sin_vigencia(manual)
        self.assertEqual(nueva.vigencia_hasta, timezone.localdate(nueva.creado) + timedelta(days=45))
        emitida.refresh_from_db()
        self.assertEqual(emitida.vigencia_hasta, inicio + timedelta(days=30))

    def test_la_vigencia_explicita_sigue_mandando(self):
        obj = a.resolver(solicitud=self.solicitud(), usuario=self.operador, **self.aprobacion(vigencia_hasta=self.hoy + timedelta(days=5)))
        self.assertEqual(obj.vigencia_hasta, self.hoy + timedelta(days=5))

    def test_vigencia_por_parametro_ya_vencida_pide_fechas(self):
        solicitud = self.solicitud()
        m.SolicitudAutorizacion.objects.filter(pk=solicitud.pk).update(creado=timezone.now() - timedelta(days=40))
        solicitud.refresh_from_db()
        with self.assertRaisesMessage(ValidationError, "ya venció"):
            self.aprobar_sin_vigencia(solicitud)
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, "pendiente")

    def test_el_detalle_sugiere_la_vigencia(self):
        solicitud = self.solicitud()
        self.client.force_authenticate(self.operador)
        r = self.client.get(f"{self.url}{solicitud.pk}/?financiador={self.financiador.pk}")
        self.assertEqual(r.status_code, 200, r.data)
        inicio = timezone.localdate(solicitud.creado)
        self.assertEqual(r.data["vigencia_sugerida"], {"desde": inicio, "hasta": inicio + timedelta(days=30), "dias": 30})

    def test_dias_habiles(self):
        viernes = date(2027, 1, 8)
        self.assertEqual(ap.sumar_dias_habiles(viernes, 1), date(2027, 1, 11))
        self.assertEqual(ap.sumar_dias_habiles(date(2027, 1, 9), 1), date(2027, 1, 11))
        self.assertEqual(ap.sumar_dias_habiles(viernes, 0), viernes)
        self.assertEqual(ap.sumar_dias_habiles(date(2027, 1, 4), 5), date(2027, 1, 11))


class ReglaDictamenTests(ParametrosBase):
    def setUp(self):
        super().setUp()
        self.plan = m.Plan.objects.create(financiador=self.org, codigo="BASE", nombre="Plan base")
        self.url = f"/api/financiadores/{self.org.pk}/reglas/"

    def regla(self, **datos):
        cuerpo = {"plan": self.plan.pk, "prestacion": self.rmn.pk, "porcentaje": "100", "periodo": "anio",
                  "vigente_desde": str(timezone.localdate()), "requiere_autorizacion": True}
        cuerpo.update(datos)
        return self.client.post(self.url, cuerpo, format="json")

    def test_marca_sin_dictamen_y_area(self):
        r = self.regla(area_dictamen="odontologica")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data["sin_dictamen"], r.data["area_dictamen"]), (False, "odontologica"))
        sin = self.regla(sin_dictamen=True)
        self.assertEqual(sin.status_code, 201, sin.data)
        self.assertEqual(ap.area_dictamen(m.ReglaCobertura.objects.get(pk=sin.data["id"])), "administrativa")
        self.assertEqual(ap.area_dictamen(m.ReglaCobertura.objects.get(pk=r.data["id"])), "odontologica")
        por_defecto = self.regla()
        self.assertEqual(por_defecto.data["area_dictamen"], "")
        self.assertEqual(ap.area_dictamen(m.ReglaCobertura.objects.get(pk=por_defecto.data["id"])), "medica")
        listado = self.client.get(self.url).data["results"]
        self.assertTrue(all({"sin_dictamen", "area_dictamen"} <= set(x) for x in listado))

    def test_combinaciones_invalidas(self):
        for datos in ({"requiere_autorizacion": False, "sin_dictamen": True}, {"requiere_autorizacion": False, "area_dictamen": "medica"},
                      {"sin_dictamen": True, "area_dictamen": "medica"}, {"area_dictamen": "gerencia"}):
            with self.subTest(datos=datos):
                self.assertEqual(self.regla(**datos).status_code, 400)

    def test_regla_sin_autorizacion_no_tiene_dictamen(self):
        r = self.regla(requiere_autorizacion=False)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIsNone(ap.area_dictamen(m.ReglaCobertura.objects.get(pk=r.data["id"])))


class ContratosCapitadosTests(ParametrosBase):
    def setUp(self):
        super().setUp()
        self.put("parametros/", {"zonas": ["Zona Norte", "Zona Sur"]})
        self.hoy = timezone.localdate()

    def crear(self, **datos):
        cuerpo = {"institucion": self.hospital.pk, "zona": "Zona Norte", "prestaciones": [self.rmn.pk],
                  "vigente_desde": str(self.hoy - timedelta(days=30)), "vigente_hasta": None, "observaciones": "Cápita de imágenes"}
        cuerpo.update(datos)
        return self.client.post(self.base + "contratos-capitados/", cuerpo, format="json")

    def test_alta_listado_y_vigencia(self):
        r = self.crear()
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data["institucion_nombre"], r.data["zona"], r.data["vigente"], r.data["activo"]), ("Sanatorio Ejemplo", "Zona Norte", True, True))
        self.assertEqual(r.data["prestaciones"], [{"id": self.rmn.pk, "codigo": "34.01.01", "nombre": "Resonancia magnética"}])
        self.como("auditor")
        self.assertEqual(len(self.client.get(self.base + "contratos-capitados/").data), 1)

    def test_un_contrato_vencido_no_cuenta(self):
        vencido = self.crear(vigente_desde=str(self.hoy - timedelta(days=400)), vigente_hasta=str(self.hoy - timedelta(days=1)))
        self.assertEqual(vencido.status_code, 201, vencido.data)
        self.assertFalse(vencido.data["vigente"])
        self.assertEqual(list(ap.contratos_capitados_vigentes(self.org, self.rmn, self.hoy)), [])
        vigente = self.crear(zona="Zona Sur")
        ids = [c.pk for c in ap.contratos_capitados_vigentes(self.org, self.rmn, self.hoy)]
        self.assertEqual(ids, [vigente.data["id"]])
        self.assertEqual(list(ap.contratos_capitados_vigentes(self.org, self.rmn, self.hoy, zona="Zona Norte")), [])
        self.assertEqual(list(ap.contratos_capitados_vigentes(self.org, self.eco, self.hoy)), [])
        # Evaluado a la fecha de la solicitud (#386): el vencido sí valía en su período.
        self.assertEqual([c.pk for c in ap.contratos_capitados_vigentes(self.org, self.rmn, self.hoy - timedelta(days=10), zona="Zona Norte")], [vencido.data["id"]])

    def test_inactivo_no_cuenta_y_edicion(self):
        r = self.crear()
        editado = self.client.patch(f"{self.base}contratos-capitados/{r.data['id']}/", {"activo": False, "prestaciones": [self.rmn.pk, self.eco.pk]}, format="json")
        self.assertEqual(editado.status_code, 200, editado.data)
        self.assertEqual((editado.data["activo"], editado.data["vigente"], len(editado.data["prestaciones"])), (False, False, 2))
        self.assertEqual(list(ap.contratos_capitados_vigentes(self.org, self.rmn, self.hoy)), [])

    def test_validaciones_y_permisos(self):
        for datos in ({"institucion": self.sin_convenio.pk}, {"zona": "Zona Oeste"}, {"prestaciones": []},
                      {"vigente_hasta": str(self.hoy - timedelta(days=60))}, {"prestaciones": [999999]}):
            with self.subTest(datos=datos):
                self.assertEqual(self.crear(**datos).status_code, 400)
        self.como("operador")
        self.assertEqual(self.crear().status_code, 403)
        otro = m.Financiador.objects.create(nombre="Otro", tipo="obra_social")
        ajeno = m.ContratoCapitado.objects.create(financiador=otro, institucion=self.hospital, zona="Z", vigente_desde=self.hoy, creado_por=self.usuarios["admin"])
        self.como("admin")
        self.assertEqual(self.client.patch(f"{self.base}contratos-capitados/{ajeno.pk}/", {"activo": False}, format="json").status_code, 404)


class ZonaPrestadorTests(ParametrosBase):
    def test_asignar_y_limpiar_zona(self):
        self.put("parametros/", {"zonas": ["Zona Norte"]})
        listado = self.client.get(self.base + "prestadores/")
        self.assertEqual(listado.status_code, 200)
        self.assertEqual(listado.data, [{"institucion": self.hospital.pk, "nombre": "Sanatorio Ejemplo", "zona": ""}])
        r = self.put("prestadores/", {"institucion": self.hospital.pk, "zona": "Zona Norte"})
        self.assertEqual((r.status_code, r.data["zona"]), (200, "Zona Norte"))
        self.assertEqual(ap.zona_prestador(self.org, self.hospital), "Zona Norte")
        self.assertEqual(self.put("prestadores/", {"institucion": self.hospital.pk, "zona": ""}).data["zona"], "")
        self.assertEqual(ap.zona_prestador(self.org, self.hospital), "")

    def test_rechazos(self):
        self.put("parametros/", {"zonas": ["Zona Norte"]})
        self.assertEqual(self.put("prestadores/", {"institucion": self.hospital.pk, "zona": "Zona Sur"}).status_code, 400)
        self.assertEqual(self.put("prestadores/", {"institucion": self.sin_convenio.pk, "zona": "Zona Norte"}).status_code, 400)
        self.como("operador")
        self.assertEqual(self.put("prestadores/", {"institucion": self.hospital.pk, "zona": "Zona Norte"}).status_code, 403)


class NomencladorTests(ParametrosBase):
    filas = [
        ("34.01.01", "Resonancia magnética de cerebro", "Imágenes", ""),    # ya cargado
        ("42.01.01", "Consulta médica", "Consultas", ""),                  # nueva
        ("18.01.01", "Ecografía abdominal", "Imágenes", "ECO-INT"),        # equivalencia
    ]

    def previsualizar(self, filas=None, **otros):
        return self.client.post(self.base + "nomenclador/previsualizar/", {"archivo": planilla(filas or self.filas, **otros)}, format="multipart")

    def importar(self, filas=None, version="2027-01"):
        return self.client.post(self.base + "nomenclador/importar/", {"archivo": planilla(filas or self.filas), "nombre": "Nomenclador Prestacional Nacional", "version": version}, format="multipart")

    def test_vista_previa_clasifica_sin_escribir(self):
        antes = m.PrestacionComun.objects.count()
        r = self.previsualizar()
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([f["resultado"] for f in r.data["filas"]], ["existente", "nueva", "equivalencia"])
        self.assertEqual(r.data["resumen"], {"nuevas": 1, "equivalencias": 1, "existentes": 1, "errores": 0})
        self.assertEqual(r.data["filas"][1]["fila"], 3)
        self.assertEqual(m.PrestacionComun.objects.count(), antes)
        self.assertFalse(m.EquivalenciaNomenclador.objects.exists())

    def test_importar_no_duplica_codigos_ya_cargados(self):
        r = self.importar()
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["resumen"], {"nuevas": 1, "equivalencias": 1, "existentes": 1, "errores": 0})
        self.assertEqual(m.PrestacionComun.objects.filter(codigo="34.01.01").count(), 1)
        self.assertEqual(m.PrestacionComun.objects.get(codigo="34.01.01").nombre, "Resonancia magnética")
        nueva = m.PrestacionComun.objects.get(codigo="42.01.01")
        self.assertEqual((nueva.nombre, nueva.categoria, nueva.importacion_nomenclador_id), ("Consulta médica", "Consultas", r.data["importacion"]["id"]))
        self.assertFalse(m.PrestacionComun.objects.filter(codigo="18.01.01").exists())
        self.assertEqual(m.EquivalenciaNomenclador.objects.get(codigo="18.01.01").comun, self.eco)
        self.assertEqual(ap.prestacion_por_codigo("18.01.01"), self.eco)
        self.assertEqual(ap.prestacion_por_codigo("42.01.01"), nueva)
        otra = self.importar(version="2027-02")
        self.assertEqual(otra.status_code, 201, otra.data)
        self.assertEqual(otra.data["resumen"], {"nuevas": 0, "equivalencias": 0, "existentes": 3, "errores": 0})
        self.assertEqual(m.PrestacionComun.objects.count(), 3)
        historial = self.client.get(self.base + "nomenclador/").data
        self.assertEqual([x["version"] for x in historial["importaciones"]], ["2027-02", "2027-01"])
        self.assertEqual(historial["total_catalogo"], 3)
        self.assertTrue(m.EventoCobertura.objects.filter(accion="importar_nomenclador", financiador=self.org).exists())

    def test_errores_de_fila_bloquean_la_importacion(self):
        filas = [("42.01.01", "Consulta", "", ""), ("42.01.01", "Repetida", "", ""), ("", "Sin código", "", ""),
                 ("43.01.01", "", "", ""), ("44.01.01", "Equivalente inexistente", "", "NO-EXISTE")]
        r = self.previsualizar(filas)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([f["resultado"] for f in r.data["filas"]], ["nueva", "error", "error", "error", "error"])
        self.assertEqual(r.data["resumen"]["errores"], 4)
        self.assertEqual(self.importar(filas).status_code, 400)
        self.assertFalse(m.PrestacionComun.objects.filter(codigo="42.01.01").exists())

    def test_encabezados_numeros_y_archivo(self):
        r = self.previsualizar([(420101, "Consulta numérica")], encabezados=("codigo", "descripcion"))
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["filas"][0]["codigo"], "420101")
        self.assertEqual(self.previsualizar([("1", "x")], encabezados=("Nombre", "Otra")).status_code, 400)
        texto = SimpleUploadedFile("nomenclador.csv", b"codigo,descripcion\n1,x\n", content_type="text/csv")
        self.assertEqual(self.client.post(self.base + "nomenclador/previsualizar/", {"archivo": texto}, format="multipart").status_code, 400)

    def test_permisos_y_version_obligatoria(self):
        self.assertEqual(self.importar(version="").status_code, 400)
        self.como("operador")
        self.assertEqual(self.importar().status_code, 403)
        self.assertEqual(self.previsualizar().status_code, 403)
        self.assertEqual(self.client.get(self.base + "nomenclador/").status_code, 200)
