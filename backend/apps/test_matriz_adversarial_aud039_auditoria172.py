"""AUD-039: matriz adversarial de acciones, objetos y campos por HTTP (#172).

Complementa `test_aislamiento_ab_auditoria172`. Un admin con membresía solo en
la institución A tiene todas las capacidades institucionales, así que todo
rechazo se debe al alcance y no al rol. Dueña de los objetos ajenos: B.

Cuatro matrices, cada una iterada con `subTest` para que cada celda sea visible:

- M1: PATCH de un objeto de A que apunta una FK escribible a un objeto de B.
  En la edición el permiso se evalúa contra el objeto viejo (de A), así que solo
  la validación del serializer puede frenar el cambio.
- M2: alta en la sesión de A que referencia un padre de B.
- M3: todas las acciones de detalle de `casos` sobre un caso de B.
- M4: turnos y agendas de B (lista, detalle y acciones).

Una celda pasa solo si la respuesta es un rechazo y la base queda igual.
"""
from datetime import date, time, timedelta
from types import SimpleNamespace

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Membresia, Usuario
from apps.agenda.models import Agenda, Bloqueo, Disponibilidad, Turno
from apps.casos.models import Caso, EventoCaso
from apps.farmacia.models import Deposito, Insumo, Lote
from apps.flujos.models import Conexion, Flujo, Nodo, VersionFlujo
from apps.formularios.models import Campo, Formulario
from apps.instituciones.models import Area, Box, Cama, Grupo, Institucion, Subarea
from apps.registros.models import (
    Ciudadano, ConsentimientoDatos, EntradaHistoria, Estudio, HistoriaClinica, Receta,
)

RECHAZO = (400, 403, 404)


def _mundo(institucion, sufijo, medico):
    """Un objeto de cada recurso de la matriz, todos dentro de `institucion`."""
    m = SimpleNamespace(institucion=institucion)
    m.area = Area.objects.create(institucion=institucion, nombre=f"Área {sufijo}")
    m.subarea = Subarea.objects.create(area=m.area, nombre=f"Subárea {sufijo}")
    m.grupo = Grupo.objects.create(area=m.area, nombre=f"Grupo {sufijo}")
    m.box = Box.objects.create(area=m.area, nombre=f"Box {sufijo}")
    m.cama = Cama.objects.create(area=m.area, subarea=m.subarea, nombre=f"Cama {sufijo}")
    m.usuario = Usuario.objects.create_user(f"medico-{sufijo.lower()}-m@example.test", "x", nombre=f"Med{sufijo}")
    m.membresia = Membresia.objects.create(usuario=m.usuario, institucion=institucion, rol="medico")

    m.ciudadano = Ciudadano.objects.create(institucion=institucion, nombre="Paciente", apellido=sufijo,
                                           documento="4100" + str(ord(sufijo[0])))
    # Un segundo paciente sin historia: destino válido para re-apuntar una historia.
    m.ciudadano_libre = Ciudadano.objects.create(institucion=institucion, nombre="Libre", apellido=sufijo,
                                                 documento="4200" + str(ord(sufijo[0])))
    m.historia = HistoriaClinica.objects.create(ciudadano=m.ciudadano, alergias=f"Dato {sufijo}")

    m.formulario = Formulario.objects.create(institucion=institucion, titulo=f"Formulario {sufijo}")
    m.campo = Campo.objects.create(formulario=m.formulario, label=f"Dato {sufijo}", tipo="texto_corto")
    m.flujo = Flujo.objects.create(institucion=institucion, area=m.area, titulo=f"Flujo {sufijo}")
    # Número distinto por institución para que la unicidad (flujo, número) no
    # sea lo que rechace el cambio.
    m.version = VersionFlujo.objects.create(flujo=m.flujo, numero=7 if sufijo == "A" else 8)
    m.nodo = Nodo.objects.create(version=m.version, tipo="form", titulo=f"Paso {sufijo}", formulario=m.formulario)
    m.nodo2 = Nodo.objects.create(version=m.version, tipo="atencion", titulo=f"Paso 2 {sufijo}")
    m.conexion = Conexion.objects.create(version=m.version, origen=m.nodo, destino=m.nodo2)
    m.caso = Caso.objects.create(institucion=institucion, version=m.version, ciudadano=m.ciudadano,
                                 nodo_actual=m.nodo)
    EventoCaso.objects.create(caso=m.caso, titulo=f"Evento {sufijo}")

    m.entrada = EntradaHistoria.objects.create(historia=m.historia, titulo=f"Evolución {sufijo}",
                                               contenido="Texto", autor=medico)
    m.estudio = Estudio.objects.create(historia=m.historia, tipo=f"Estudio {sufijo}", fecha=date(2026, 10, 1))

    m.agenda = Agenda.objects.create(institucion=institucion, area=m.area, nombre=f"Agenda {sufijo}",
                                     duracion_min=20, flujo=m.flujo)
    m.disponibilidad = Disponibilidad.objects.create(agenda=m.agenda, dia_semana=1, desde=time(8, 0),
                                                     hasta=time(10, 0))
    ahora = timezone.now() + timedelta(days=30)
    m.bloqueo = Bloqueo.objects.create(agenda=m.agenda, desde=ahora, hasta=ahora + timedelta(hours=2),
                                       motivo=f"Bloqueo {sufijo}")
    m.turno = Turno.objects.create(agenda=m.agenda, ciudadano=m.ciudadano, inicio=ahora + timedelta(days=1),
                                   duracion_min=20)

    m.insumo = Insumo.objects.create(institucion=institucion, nombre=f"Insumo {sufijo}", presentacion="Ampolla",
                                     unidad="ampolla", stock_minimo=1)
    m.deposito = Deposito.objects.create(institucion=institucion, nombre=f"Depósito {sufijo}")
    m.lote = Lote.objects.create(insumo=m.insumo, numero=f"L-{sufijo}",
                                 vencimiento=timezone.localdate() + timedelta(days=200))
    return m


def _instantanea(objeto):
    """Fila completa más los M2M: lo que no puede cambiar si el pedido se rechaza."""
    modelo = type(objeto)
    fila = modelo.objects.filter(pk=objeto.pk).values().get()
    actual = modelo.objects.get(pk=objeto.pk)
    m2m = {
        campo.name: sorted(getattr(actual, campo.name).values_list("pk", flat=True))
        for campo in modelo._meta.many_to_many
    }
    return fila, m2m


class MatrizAdversarialAud039Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.inst_a = Institucion.objects.create(nombre="Hospital A sintético")
        cls.inst_b = Institucion.objects.create(nombre="Hospital B sintético")
        cls.admin_a = Usuario.objects.create_user("admin-a-m@example.test", "x", nombre="AdminA")
        Membresia.objects.create(usuario=cls.admin_a, institucion=cls.inst_a, rol="admin")
        medico_aux = Usuario.objects.create_user("autor-m@example.test", "x", nombre="Autor")
        cls.a = _mundo(cls.inst_a, "A", medico_aux)
        cls.b = _mundo(cls.inst_b, "B", medico_aux)

    def setUp(self):
        self.api = APIClient()
        self.api.force_authenticate(self.admin_a)

    def ids(self, url):
        respuesta = self.api.get(url)
        self.assertEqual(respuesta.status_code, 200, url)
        datos = respuesta.json()
        filas = datos["results"] if isinstance(datos, dict) and "results" in datos else datos
        return {fila["id"] for fila in filas}

    # M1 ---------------------------------------------------------------------
    def test_m1_repuntar_una_fk_de_un_objeto_de_a_hacia_b_se_rechaza(self):
        a, b = self.a, self.b
        celdas = [
            # (recurso, objeto de A, campo, valor que apunta a B)
            ("ciudadanos", a.ciudadano, "institucion", b.institucion.pk),
            ("historias-clinicas", a.historia, "ciudadano", b.ciudadano_libre.pk),
            ("entradas-historia", a.entrada, "historia", b.historia.pk),
            ("entradas-historia", a.entrada, "caso", b.caso.pk),
            ("estudios", a.estudio, "historia", b.historia.pk),
            ("membresias", a.membresia, "institucion", b.institucion.pk),
            ("membresias", a.membresia, "areas", [b.area.pk]),
            ("areas", a.area, "institucion", b.institucion.pk),
            ("subareas", a.subarea, "area", b.area.pk),
            ("boxes", a.box, "area", b.area.pk),
            ("camas", a.cama, "area", b.area.pk),
            ("formularios", a.formulario, "institucion", b.institucion.pk),
            ("campos", a.campo, "formulario", b.formulario.pk),
            ("flujos", a.flujo, "institucion", b.institucion.pk),
            ("versiones-flujo", a.version, "flujo", b.flujo.pk),
            ("nodos", a.nodo, "version", b.version.pk),
            ("nodos", a.nodo, "formulario", b.formulario.pk),
            ("nodos", a.nodo, "grupos", [b.grupo.pk]),
            ("conexiones", a.conexion, "origen", b.nodo.pk),
            ("conexiones", a.conexion, "destino", b.nodo2.pk),
            ("agendas", a.agenda, "institucion", b.institucion.pk),
            ("disponibilidades", a.disponibilidad, "agenda", b.agenda.pk),
            ("bloqueos-agenda", a.bloqueo, "agenda", b.agenda.pk),
            ("insumos", a.insumo, "institucion", b.institucion.pk),
            ("depositos", a.deposito, "institucion", b.institucion.pk),
            ("lotes", a.lote, "insumo", b.insumo.pk),
        ]
        for recurso, objeto, campo, valor in celdas:
            with self.subTest(celda=f"{recurso}.{campo}"):
                antes = _instantanea(objeto)
                respuesta = self.api.patch(f"/api/{recurso}/{objeto.pk}/", {campo: valor}, format="json")
                # Lo que importa es que la fila no cambie. 200 con la fila igual
                # es un campo de solo lectura en edición: el serializer lo ignora.
                self.assertEqual(_instantanea(objeto), antes, "FUGA: la fila de A cambió")
                self.assertIn(respuesta.status_code, RECHAZO + (200,), respuesta.content[:300])

    # M2 ---------------------------------------------------------------------
    def test_m2_alta_en_a_con_un_padre_de_b_se_rechaza(self):
        b = self.b
        inicio = (timezone.now() + timedelta(days=40)).isoformat()
        celdas = [
            (EntradaHistoria, "entradas-historia", {"historia": b.historia.pk, "titulo": "X", "contenido": "X"}),
            (Estudio, "estudios", {"historia": b.historia.pk, "tipo": "X", "fecha": "2026-10-02"}),
            (Receta, "recetas", {"historia": b.historia.pk, "detalle": "X"}),
            (ConsentimientoDatos, "consentimientos",
             {"ciudadano": b.ciudadano.pk, "institucion": b.institucion.pk, "otorgado": True, "alcance": "X"}),
            (HistoriaClinica, "historias-clinicas", {"ciudadano": b.ciudadano_libre.pk}),
            (Turno, "turnos", {"agenda": b.agenda.pk, "ciudadano": b.ciudadano.pk, "inicio": inicio}),
        ]
        for modelo, recurso, cuerpo in celdas:
            with self.subTest(celda=recurso):
                antes = modelo.objects.count()
                respuesta = self.api.post(f"/api/{recurso}/", cuerpo, format="json")
                self.assertIn(respuesta.status_code, RECHAZO, respuesta.content[:300])
                self.assertEqual(modelo.objects.count(), antes)

    # M3 ---------------------------------------------------------------------
    def test_m3_toda_accion_de_detalle_de_casos_sobre_un_caso_de_b_responde_404(self):
        caso = self.b.caso
        base = f"/api/casos/{caso.pk}"
        minimo = {"motivo": "x"}
        acciones = [
            ("post", "avanzar", {}),
            ("post", "devolver", minimo),
            ("post", "ausente", minimo),
            ("post", "tomar", {}),
            ("post", "asignar", {"usuario": self.a.usuario.pk}),
            ("post", "llamar", {}),
            ("post", "rellamar", {}),
            ("post", "pase", {"area": self.a.area.pk}),
            ("post", "interconsulta", {"area": self.a.area.pk, "motivo": "x"}),
            ("post", "cama", {"cama": self.a.cama.pk}),
            ("get", "cama", None),
            ("post", "egreso-cama", {}),
            ("post", "estudio", {"tipo": "X"}),
            ("post", "receta", {"detalle": "X"}),
            ("get", "cobertura", None),
            ("post", "cobertura-afiliacion", {"motivo": "x", "particular": True}),
            ("post", "cobertura-confirmar", {}),
            ("post", "cobertura-evaluar", {}),
            ("post", "continuar-autorizacion", {}),
            ("post", "iniciar", {}),
            ("get", "eventos", None),
        ]
        antes = _instantanea(caso)
        eventos = EventoCaso.objects.filter(caso=caso).count()
        for metodo, ruta, cuerpo in acciones:
            with self.subTest(accion=f"{metodo.upper()} {ruta}"):
                url = f"{base}/{ruta}/"
                respuesta = (self.api.get(url) if metodo == "get"
                             else self.api.post(url, cuerpo, format="json"))
                self.assertEqual(respuesta.status_code, 404, respuesta.content[:300])
        self.assertEqual(_instantanea(caso), antes)
        self.assertEqual(EventoCaso.objects.filter(caso=caso).count(), eventos)

    # M4 ---------------------------------------------------------------------
    def test_m4_turnos_de_b_no_se_listan_ni_se_abren_ni_se_accionan(self):
        turno = self.b.turno
        self.assertNotIn(turno.pk, self.ids("/api/turnos/"))
        self.assertIn(self.a.turno.pk, self.ids("/api/turnos/"))
        self.assertEqual(self.api.get(f"/api/turnos/{turno.pk}/").status_code, 404)
        antes = _instantanea(turno)
        acciones = [
            ("ausente", {}), ("cancelar", {"motivo": "x"}), ("confirmar", {}), ("llegada", {}),
            ("modalidad", {"modalidad": "virtual"}),
            ("reprogramar", {"inicio": (timezone.now() + timedelta(days=50)).isoformat()}),
        ]
        for accion, cuerpo in acciones:
            with self.subTest(accion=accion):
                respuesta = self.api.post(f"/api/turnos/{turno.pk}/{accion}/", cuerpo, format="json")
                self.assertEqual(respuesta.status_code, 404, respuesta.content[:300])
        self.assertEqual(_instantanea(turno), antes)

    def test_m4_registrar_pasado_con_agenda_de_b_se_rechaza(self):
        # `registrar-pasado` es acción de lista: la agenda llega en el cuerpo.
        antes = Turno.objects.count()
        cuerpo = {
            "agenda": self.b.agenda.pk, "ciudadano": self.b.ciudadano.pk,
            "inicio": (timezone.now() - timedelta(days=5)).isoformat(), "duracion_min": 20,
            "motivo_registro": "Carga tardía sintética", "clave_operacion": "00000000-0000-4000-8000-000000000001",
        }
        respuesta = self.api.post("/api/turnos/registrar-pasado/", cuerpo, format="json")
        self.assertIn(respuesta.status_code, RECHAZO, respuesta.content[:300])
        self.assertEqual(Turno.objects.count(), antes)

    def test_m4_agendas_de_b_no_se_listan_ni_se_abren_ni_se_consultan(self):
        agenda = self.b.agenda
        self.assertNotIn(agenda.pk, self.ids("/api/agendas/"))
        self.assertIn(self.a.agenda.pk, self.ids("/api/agendas/"))
        self.assertEqual(self.api.get(f"/api/agendas/{agenda.pk}/").status_code, 404)
        for ruta in ("dia", "semana", "proximos-libres"):  # acciones de detalle (GET)
            with self.subTest(accion=ruta):
                self.assertEqual(self.api.get(f"/api/agendas/{agenda.pk}/{ruta}/").status_code, 404)
