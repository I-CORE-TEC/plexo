"""Turnos para el rol `reportes`: sin datos que identifiquen al paciente (#172).

Decisión del dueño (#172): «Restringir a datos sin identificar al paciente». Quien
en una institución sólo tiene el rol `reportes` lee los turnos de esa institución
para contar y medir (fecha, agenda, área, profesional, estado, modalidad), pero
no quién es el paciente: ni nombre, ni documento, ni el id del ciudadano o del
caso, ni los textos libres donde se escribe sobre la persona. Tampoco puede
buscar o filtrar por paciente, porque eso contesta «¿esta persona tiene turno?».

Los demás roles no cambian, y la restricción se evalúa contra la institución del
turno: quien es reportes en A y médico en B ve completos los turnos de B.
Datos sintéticos.
"""
from datetime import datetime, time, timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Membresia, Usuario
from apps.instituciones.models import Area, Institucion
from apps.registros.models import Ciudadano

from .models import Agenda, Disponibilidad, Turno
from .serializers import TurnoSerializer

IDENTIFICATORIOS = {
    "ciudadano": None, "paciente": None, "documento": None, "caso": None,
    "motivo": "", "motivo_registro": "", "observaciones": "", "enlace": "",
}
DNI_A = "30999111"
DNI_B = "30999222"


def _un_martes():
    d = timezone.localdate() + timedelta(days=7)
    return d + timedelta(days=(1 - d.weekday()) % 7)


def _filas(respuesta):
    datos = respuesta.json()
    return datos["results"] if isinstance(datos, dict) and "results" in datos else datos


class TurnosParaReportesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.martes = _un_martes()
        cls.inicio = timezone.make_aware(datetime.combine(cls.martes, time(9, 0)),
                                         timezone.get_current_timezone())
        cls.inst_a = Institucion.objects.create(nombre="Hospital A turnos sintético")
        cls.inst_b = Institucion.objects.create(nombre="Hospital B turnos sintético")
        cls.turno_a = cls._turno(cls.inst_a, "A", DNI_A)
        cls.turno_b = cls._turno(cls.inst_b, "B", DNI_B)

        cls.reportes_a = cls._usuario("reportes-a", (cls.inst_a, "reportes"))
        # Reportes en A y médico en B: la capacidad se mira en la institución del turno.
        cls.cruzado = cls._usuario("reportes-a-medico-b", (cls.inst_a, "reportes"), (cls.inst_b, "medico"))
        # Reportes y administrativo en la misma institución: con otro rol ahí, ve completo.
        cls.doble_a = cls._usuario("reportes-y-administrativo-a", (cls.inst_a, "reportes"),
                                   (cls.inst_a, "administrativo"))
        cls.otros_roles = {
            rol: cls._usuario(f"{rol}-a", (cls.inst_a, rol))
            for rol in ("admin", "medico", "administrativo", "enfermeria", "jefe_area",
                        "configurador", "auditor")
        }

    @classmethod
    def _turno(cls, inst, letra, dni):
        area = Area.objects.create(institucion=inst, nombre=f"Clínica {letra}")
        profesional = Usuario.objects.create_user(f"prof-{letra.lower()}@example.test", "x",
                                                  nombre=f"Profesional {letra}")
        agenda = Agenda.objects.create(institucion=inst, area=area, nombre=f"Consultorio {letra}",
                                       profesional=profesional, duracion_min=20)
        Disponibilidad.objects.create(agenda=agenda, dia_semana=1, desde=time(8, 0), hasta=time(10, 0))
        paciente = Ciudadano.objects.create(institucion=inst, nombre=f"Paciente{letra}",
                                            apellido=f"Sintético{letra}", documento=dni)
        return Turno.objects.create(agenda=agenda, ciudadano=paciente, inicio=cls.inicio,
                                    motivo=f"Control de {dni}", observaciones=f"Llamar a Paciente{letra}")

    @staticmethod
    def _usuario(nombre, *membresias):
        usuario = Usuario.objects.create_user(f"{nombre}@example.test", "x", nombre=nombre)
        for institucion, rol in membresias:
            Membresia.objects.create(usuario=usuario, institucion=institucion, rol=rol)
        return usuario

    def cliente(self, usuario):
        api = APIClient()
        api.force_authenticate(usuario)
        return api

    def assert_sin_identificar(self, fila):
        for campo, vacio in IDENTIFICATORIOS.items():
            self.assertEqual(fila[campo], vacio, campo)
        self.assertNotIn(DNI_A, str(fila))
        self.assertNotIn("PacienteA", str(fila))

    def assert_completo(self, fila, letra, dni):
        self.assertEqual(fila["documento"], dni)
        self.assertEqual(fila["paciente"], f"Paciente{letra} Sintético{letra}")
        self.assertIsNotNone(fila["ciudadano"])
        self.assertEqual(fila["motivo"], f"Control de {dni}")

    # --- Lista, detalle y exportación -------------------------------------------

    def test_reportes_ve_los_turnos_de_su_institucion_sin_identificar(self):
        filas = _filas(self.cliente(self.reportes_a).get("/api/turnos/"))
        self.assertEqual([f["id"] for f in filas], [self.turno_a.id])
        fila = filas[0]
        self.assert_sin_identificar(fila)
        # Lo que sirve para contar y medir sigue estando.
        self.assertEqual(fila["agenda_nombre"], "Consultorio A")
        self.assertEqual(fila["area_nombre"], "Clínica A")
        self.assertEqual(fila["estado"], Turno.Estado.RESERVADO)
        self.assertEqual(fila["duracion_min"], 20)
        self.assertIsNotNone(fila["inicio"])
        self.assertFalse(fila["identifica_paciente"])

    def test_detalle_para_reportes_tampoco_identifica(self):
        respuesta = self.cliente(self.reportes_a).get(f"/api/turnos/{self.turno_a.id}/")
        self.assertEqual(respuesta.status_code, 200)
        self.assert_sin_identificar(respuesta.json())

    def test_exportacion_csv_para_reportes_sale_sin_paciente_ni_documento(self):
        respuesta = self.cliente(self.reportes_a).get("/api/turnos/", {"formato": "csv"})
        self.assertEqual(respuesta.status_code, 200)
        contenido = b"".join(respuesta.streaming_content).decode("utf-8")
        self.assertIn("Consultorio A", contenido)
        for dato in (DNI_A, "PacienteA", "SintéticoA"):
            self.assertNotIn(dato, contenido)

    def test_reportes_no_busca_ni_filtra_por_paciente(self):
        api = self.cliente(self.reportes_a)
        for parametros in ({"search": DNI_A}, {"search": "PacienteA"},
                           {"ciudadano": self.turno_a.ciudadano_id}):
            with self.subTest(parametros=parametros):
                self.assertEqual(_filas(api.get("/api/turnos/", parametros)), [])
        # Sin filtro por paciente sigue viendo su turno.
        self.assertEqual(len(_filas(api.get("/api/turnos/", {"estado": "reservado"}))), 1)

    def test_grilla_de_agenda_para_reportes_no_nombra_al_paciente(self):
        api = self.cliente(self.reportes_a)
        agenda = self.turno_a.agenda_id
        dia = api.get(f"/api/agendas/{agenda}/dia/", {"fecha": self.martes.isoformat()})
        self.assertEqual(dia.status_code, 200)
        ocupados = [h for h in dia.json()["horarios"] if h["titulares"]]
        self.assertEqual(len(ocupados), 1)
        self.assertIsNone(ocupados[0]["paciente"])
        semana = api.get(f"/api/agendas/{agenda}/semana/", {"desde": self.martes.isoformat()})
        self.assertEqual(semana.status_code, 200)
        self.assertNotIn("PacienteA", str(semana.json()))

    # --- Otros roles y membresías cruzadas no cambian -----------------------------

    def test_los_demas_roles_siguen_viendo_al_paciente(self):
        for rol, usuario in self.otros_roles.items():
            with self.subTest(rol=rol):
                filas = _filas(self.cliente(usuario).get("/api/turnos/"))
                self.assertEqual([f["id"] for f in filas], [self.turno_a.id])
                self.assert_completo(filas[0], "A", DNI_A)
                self.assertTrue(filas[0]["identifica_paciente"])
                dia = self.cliente(usuario).get(f"/api/agendas/{self.turno_a.agenda_id}/dia/",
                                                {"fecha": self.martes.isoformat()})
                self.assertIn("PacienteA SintéticoA", [h["paciente"] for h in dia.json()["horarios"]])

    def test_cruzado_ve_b_completo_y_a_sin_identificar(self):
        api = self.cliente(self.cruzado)
        filas = {f["id"]: f for f in _filas(api.get("/api/turnos/"))}
        self.assertEqual(set(filas), {self.turno_a.id, self.turno_b.id})
        self.assert_sin_identificar(filas[self.turno_a.id])
        self.assert_completo(filas[self.turno_b.id], "B", DNI_B)
        # Buscar por paciente sólo encuentra en B, donde es médico.
        self.assertEqual([f["id"] for f in _filas(api.get("/api/turnos/", {"search": DNI_B}))],
                         [self.turno_b.id])
        self.assertEqual(_filas(api.get("/api/turnos/", {"search": DNI_A})), [])

    def test_reportes_con_otro_rol_en_la_misma_institucion_ve_completo(self):
        filas = _filas(self.cliente(self.doble_a).get("/api/turnos/"))
        self.assert_completo(filas[0], "A", DNI_A)

    def test_reportes_sigue_sin_ver_otra_institucion(self):
        api = self.cliente(self.reportes_a)
        self.assertEqual(api.get(f"/api/turnos/{self.turno_b.id}/").status_code, 404)
        self.assertEqual(_filas(api.get("/api/turnos/", {"search": DNI_B})), [])

    def test_serializar_con_el_pedido_sin_el_conjunto_tambien_oculta(self):
        # Otro llamador del serializer (p. ej. los turnos afectados de un bloqueo)
        # que sólo pase el pedido no destapa al paciente.
        pedido = type("Pedido", (), {"user": self.reportes_a})()
        datos = TurnoSerializer(self.turno_a, context={"request": pedido}).data
        self.assert_sin_identificar(datos)
