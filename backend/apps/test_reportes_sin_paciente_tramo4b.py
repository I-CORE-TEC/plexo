"""AUD-039 P1 (tramo 4b): traslados, camas y estadías sin datos del paciente
para quien sólo tiene el rol `reportes`.

Decisión del dueño: "Ocultar datos del paciente a reportes, como en turnos"
(#294). Las filas se siguen viendo —el reporte cuenta traslados y ocupación—,
pero sin identificar a la persona: `identifica_paciente: false`, los campos de
identidad en blanco, y buscar por paciente no devuelve nada. Se mira
institución por institución: quien tiene otro rol en la institución (o en el
otro lado de un traslado) ve completo, igual que en turnos.
"""
from django.utils import timezone

from apps.instituciones.models import Cama, EstadiaCama
from apps.red.models import Traslado
from apps.test_matriz_cobertura_aud039_auditoria172 import _Mundos, _ids, _texto


def _filas(respuesta):
    datos = respuesta.json()
    return datos["results"] if isinstance(datos, dict) and "results" in datos else datos


class TrasladosSinPacienteTests(_Mundos):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.t_ab = Traslado.objects.create(
            origen=cls.inst_a, destino=cls.inst_b, caso_origen=cls.a.caso,
            ciudadano=cls.a.ciudadano, detalle="Resumen clínico de Paciente A",
            respuesta="Lo recibimos, avisen a la familia de Paciente A",
        )

    def test_reportes_lista_el_traslado_sin_identificar_al_paciente(self):
        respuesta = self.cliente(self.reportes_a).get("/api/traslados/")
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        self.assertEqual(_ids(respuesta), {self.t_ab.pk})
        fila = _filas(respuesta)[0]
        self.assertIs(fila["identifica_paciente"], False)
        for campo in ("ciudadano", "ciudadano_destino", "paciente", "documento", "caso_origen", "caso_destino"):
            self.assertIsNone(fila[campo], campo)
        self.assertEqual(fila["detalle"], "")
        self.assertEqual(fila["respuesta"], "")
        # Lo que no identifica sigue: el reporte cuenta traslados por estado y lado.
        self.assertEqual(fila["origen"], self.inst_a.pk)
        self.assertEqual(fila["estado"], self.t_ab.estado)
        texto = _texto(respuesta)
        self.assertNotIn("Paciente A", texto)
        self.assertNotIn(self.a.ciudadano.documento, texto)

    def test_el_detalle_para_reportes_tampoco_identifica(self):
        respuesta = self.cliente(self.reportes_a).get(f"/api/traslados/{self.t_ab.pk}/")
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        self.assertIs(respuesta.json()["identifica_paciente"], False)
        self.assertNotIn("Paciente A", _texto(respuesta))

    def test_buscar_por_paciente_no_devuelve_nada_a_reportes(self):
        api = self.cliente(self.reportes_a)
        for consulta in ("Paciente", self.a.ciudadano.documento):
            with self.subTest(consulta=consulta):
                respuesta = api.get("/api/traslados/", {"search": consulta})
                self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
                self.assertEqual(_ids(respuesta), set())

    def test_quien_opera_en_algun_lado_ve_completo(self):
        celdas = [
            ("admin_a (origen)", self.admin_a),
            ("admin_b (destino)", self.admin_b),
            # Reportes en A pero admin en B (destino): opera en un lado del traslado.
            ("admin B + reportes A", self.cruz_b_rep_a),
            ("admin A + configurador B", self.cruz_a_conf_b),
        ]
        for nombre, actor in celdas:
            with self.subTest(actor=nombre):
                respuesta = self.cliente(actor).get(f"/api/traslados/{self.t_ab.pk}/")
                self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
                datos = respuesta.json()
                self.assertIs(datos["identifica_paciente"], True)
                self.assertEqual(datos["ciudadano"], self.a.ciudadano.pk)
                self.assertEqual(datos["detalle"], "Resumen clínico de Paciente A")
                busqueda = self.cliente(actor).get("/api/traslados/", {"search": self.a.ciudadano.documento})
                self.assertEqual(_ids(busqueda), {self.t_ab.pk})


class CamasYEstadiasSinPacienteTests(_Mundos):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        ahora = timezone.now()
        for m in (cls.a, cls.b):
            Cama.objects.filter(pk=m.cama.pk).update(estado=Cama.Estado.OCUPADA, caso=m.caso, desde=ahora)
        cls.est_a = EstadiaCama.objects.create(cama=cls.a.cama, caso=cls.a.caso, desde=ahora)
        cls.est_b = EstadiaCama.objects.create(cama=cls.b.cama, caso=cls.b.caso, desde=ahora)

    def test_reportes_ve_la_ocupacion_sin_paciente(self):
        respuesta = self.cliente(self.reportes_a).get("/api/camas/")
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        fila = next(f for f in _filas(respuesta) if f["id"] == self.a.cama.pk)
        self.assertEqual(fila["estado"], Cama.Estado.OCUPADA)
        self.assertIs(fila["identifica_paciente"], False)
        for campo in ("paciente", "caso", "caso_id"):
            self.assertIsNone(fila[campo], campo)
        self.assertNotIn("Paciente A", _texto(respuesta))

    def test_el_csv_de_camas_para_reportes_no_trae_al_paciente(self):
        respuesta = self.cliente(self.reportes_a).get("/api/camas/", {"formato": "csv"})
        self.assertEqual(respuesta.status_code, 200)
        contenido = b"".join(respuesta.streaming_content).decode("utf-8")
        self.assertIn("Cama A", contenido)
        self.assertNotIn("Paciente A", contenido)

    def test_reportes_lista_estadias_sin_caso(self):
        respuesta = self.cliente(self.reportes_a).get("/api/estadias-cama/")
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        self.assertEqual(_ids(respuesta), {self.est_a.pk})
        fila = _filas(respuesta)[0]
        self.assertIs(fila["identifica_paciente"], False)
        self.assertIsNone(fila["caso"])
        self.assertEqual(fila["cama"], self.a.cama.pk)

    def test_membresia_cruzada_oculta_solo_donde_es_reportes(self):
        respuesta = self.cliente(self.cruz_b_rep_a).get("/api/estadias-cama/")
        filas = {f["id"]: f for f in _filas(respuesta)}
        self.assertIsNone(filas[self.est_a.pk]["caso"])
        self.assertEqual(filas[self.est_b.pk]["caso"], self.b.caso.pk)
        camas = {f["id"]: f for f in _filas(self.cliente(self.cruz_b_rep_a).get("/api/camas/"))}
        self.assertIsNone(camas[self.a.cama.pk]["paciente"])
        self.assertEqual(camas[self.b.cama.pk]["caso"], self.b.caso.pk)

    def test_el_admin_sigue_viendo_completo(self):
        camas = {f["id"]: f for f in _filas(self.cliente(self.admin_a).get("/api/camas/"))}
        self.assertIs(camas[self.a.cama.pk]["identifica_paciente"], True)
        self.assertEqual(camas[self.a.cama.pk]["caso"], self.a.caso.pk)
        self.assertIn("Paciente", camas[self.a.cama.pk]["paciente"])
        estadias = _filas(self.cliente(self.admin_a).get("/api/estadias-cama/"))
        self.assertEqual(estadias[0]["caso"], self.a.caso.pk)
