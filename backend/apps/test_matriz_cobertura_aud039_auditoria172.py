"""AUD-039: cobertura de las áreas que la matriz adversarial no tocaba (#172).

Tercera parte de `test_matriz_adversarial_aud039_auditoria172` (PATCH, altas y
acciones con un admin solo de A) y `test_matriz_roles_aud039_auditoria172` (PUT,
membresías cruzadas, roles). Acá van las áreas que el plan dejó abiertas
(`docs/plans/2026-10-19-matriz-permisos-172.md`):

- E: `estadias-cama` (lista, detalle y escrituras).
- T: `traslados`, el único recurso que ven dos instituciones, con actores de
  membresías cruzadas. La capacidad se evalúa contra el lado que manda en cada
  acción, no contra la unión de las membresías.
- U: `/api/usuarios/<id>/` con una persona compartida entre A y B, y sus
  membresías y legajo.
- O: `/api/mis-tareas/`, `/api/puestos/<id>/` y `/api/pantalla/<token>/`.
- S: `/api/estado/`.
- F: dominio financiero (gastos, conceptos, obligaciones, hechos de costo,
  prestaciones por concesión, financiadores y cobertura del hospital).
- P: portal del paciente `/api/mi/`: una cuenta de A contra el registro de un
  paciente de B.

Actores: `admin_a` (solo A), `admin_b`, `admin_c`, y los cruzados `admin en B +
reportes en A`, `admin en A + médico en B`, `admin en A + configurador en B`,
más `reportes` solo en A y un cliente sin sesión. Una celda pasa solo si el
código de estado es el esperado Y la base queda igual cuando el pedido se
rechaza (`_instantanea`). Datos sintéticos (example.test).

No quedó ninguna fuga entre instituciones: cada celda asierta el comportamiento
seguro y pasa. Donde el
comportamiento depende de una política de roles que decide el dueño, la prueba
documenta el comportamiento ACTUAL y lo dice con «Decisión del dueño pendiente».
Las decisiones del tramo 4b (P1 traslados y estadías sin paciente para
`reportes`, P2 padrón de personas solo para administradores, P3 legajo
compartido, P4 `/api/estado/`) ya están aplicadas y se asiertan como tales.

No se asierta nada sobre si el rol `reportes` ve turnos de pacientes: es otro
cambio, en curso.
"""
import json
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

from django.utils import timezone
from rest_framework.test import APIClient

from apps import test_matriz_roles_aud039_auditoria172 as roles
from apps.accounts.models import LegajoProfesional, Membresia, Usuario
from apps.agenda.models import Turno
from apps.auditoria.models import AccesoClinico
from apps.casos.models import ItemFila
from apps.finanzas.models import (
    ConcesionFinanciera, ConceptoGasto, Gasto, HechoAtencionCosteable, ObligacionFinanciera, Prestacion,
)
from apps.financiadores.models import Financiador
from apps.flujos.models import VersionFlujo
from apps.instituciones.models import EstadiaCama, Institucion
from apps.portal import tests as portal_tests
from apps.red.models import Traslado
from apps.registros.models import Ciudadano
from apps.test_matriz_adversarial_aud039_auditoria172 import _instantanea, _mundo

RECHAZO = (400, 403, 404)
VACIO = {"iniciar": [], "tareas": [], "filas": [], "esperando": []}


def _ids(respuesta):
    datos = respuesta.json()
    filas = datos["results"] if isinstance(datos, dict) and "results" in datos else datos
    return {fila["id"] for fila in filas}


def _texto(respuesta):
    return json.dumps(respuesta.json(), default=str, ensure_ascii=False)


def _marcas(sufijo):
    """Cadenas que `_mundo` pone en los objetos de una institución."""
    return [f"Paso {sufijo}", f"Flujo {sufijo}", f"Área {sufijo}", f"Box {sufijo}",
            f"Paciente {sufijo}", f"Hospital {sufijo}"]


def _snap(*objetos):
    return [_instantanea(o) for o in objetos]


class _Mundos(roles._Base):
    """A y B de la base más una C, y los actores de la cobertura."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.inst_c = Institucion.objects.create(nombre="Hospital C sintético")
        autor = Usuario.objects.get(email="autor-roles@example.test")
        cls.c = _mundo(cls.inst_c, "C", autor)
        u = cls._usuario
        cls.admin_c = u("admin-c-cob", (cls.inst_c, "admin"))
        cls.cruz_b_rep_a = u("cruz-adminb-repa-cob", (cls.inst_b, "admin"), (cls.inst_a, "reportes"))
        cls.cruz_a_med_b = u("cruz-admina-medb-cob", (cls.inst_a, "admin"), (cls.inst_b, "medico"))
        cls.cruz_a_conf_b = u("cruz-admina-confb-cob", (cls.inst_a, "admin"), (cls.inst_b, "configurador"))
        cls.reportes_a = u("reportes-a-cob", (cls.inst_a, "reportes"))
        cls.sin_membresia = u("sin-membresia-cob")

    def api_de(self, usuario):
        """`None` es el cliente sin sesión."""
        return APIClient() if usuario is None else self.cliente(usuario)


# E ---------------------------------------------------------------------------
class EstadiasCamaTests(_Mundos):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        ahora = timezone.now()
        cls.est_a = EstadiaCama.objects.create(cama=cls.a.cama, caso=cls.a.caso, desde=ahora)
        cls.est_b = EstadiaCama.objects.create(cama=cls.b.cama, caso=cls.b.caso, desde=ahora)
        cls.est_c = EstadiaCama.objects.create(cama=cls.c.cama, caso=cls.c.caso, desde=ahora)

    def test_e1_la_lista_trae_solo_las_instituciones_de_las_membresias(self):
        a, b = self.est_a.pk, self.est_b.pk
        celdas = [
            # (actor, estado esperado, ids esperados)
            ("admin_a", self.admin_a, 200, {a}),
            ("admin_b", self.admin_b, 200, {b}),
            ("admin_c", self.admin_c, 200, {self.est_c.pk}),
            ("admin A + médico B", self.cruz_a_med_b, 200, {a, b}),
            # Decisión del dueño (tramo 4b, P1): "Ocultar datos del paciente a
            # reportes, como en turnos". La lectura sigue abierta a cualquier
            # miembro de la institución, pero donde el rol es sólo `reportes` la
            # estadía sale sin caso (`identifica_paciente: false`; ver
            # test_reportes_sin_paciente_tramo4b). El límite entre instituciones
            # se cumple.
            ("admin B + reportes A (actual: ve A y B)", self.cruz_b_rep_a, 200, {a, b}),
            ("admin A + configurador B (actual: ve A y B)", self.cruz_a_conf_b, 200, {a, b}),
            ("reportes solo A (ve A sin paciente)", self.reportes_a, 200, {a}),
            ("sin membresía", self.sin_membresia, 200, set()),
            ("sin sesión", None, 401, None),
        ]
        for nombre, actor, estado, esperados in celdas:
            with self.subTest(actor=nombre):
                respuesta = self.api_de(actor).get("/api/estadias-cama/")
                self.assertEqual(respuesta.status_code, estado, respuesta.content[:300])
                if esperados is not None:
                    self.assertEqual(_ids(respuesta), esperados)

    def test_e2_el_detalle_de_otra_institucion_responde_404(self):
        celdas = [
            ("admin_a abre la de B", self.admin_a, self.est_b, (404,)),
            ("admin_a abre la de C", self.admin_a, self.est_c, (404,)),
            ("admin_b abre la de A", self.admin_b, self.est_a, (404,)),
            ("admin_c abre la de A", self.admin_c, self.est_a, (404,)),
            ("reportes A abre la de B", self.reportes_a, self.est_b, (404,)),
            ("sin membresía abre la de A", self.sin_membresia, self.est_a, (404,)),
            ("sin sesión abre la de A", None, self.est_a, (401,)),
            # Decisión del dueño (tramo 4b, P1, ver e1): el detalle de una
            # institución propia abre, sin identificar al paciente para `reportes`.
            ("admin B + reportes A abre la de A (actual: 200)", self.cruz_b_rep_a, self.est_a, (200,)),
            ("admin A + configurador B abre la de B (actual: 200)", self.cruz_a_conf_b, self.est_b, (200,)),
            ("reportes A abre la de A (200 sin caso)", self.reportes_a, self.est_a, (200,)),
        ]
        for nombre, actor, estadia, estados in celdas:
            with self.subTest(celda=nombre):
                respuesta = self.api_de(actor).get(f"/api/estadias-cama/{estadia.pk}/")
                self.assertIn(respuesta.status_code, estados, respuesta.content[:300])

    def test_e3_el_detalle_propio_se_abre_con_internacion(self):
        # Control: la matriz no es vacua, el admin de A abre la suya.
        respuesta = self.cliente(self.admin_a).get(f"/api/estadias-cama/{self.est_a.pk}/")
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        self.assertEqual(respuesta.json()["id"], self.est_a.pk)

    def test_e4_filtros_por_cama_o_caso_de_b_no_traen_filas_ajenas(self):
        # Nota: `filter_fields` del viewset no se aplica (no hay backend de filtro),
        # así que estos filtros se ignoran y la lista vuelve entera. No es una fuga:
        # lo que importa acá es que nunca aparezca una fila de B.
        api = self.cliente(self.admin_a)
        for filtro in (f"cama={self.b.cama.pk}", f"caso={self.b.caso.pk}", f"cama__subarea={self.b.subarea.pk}"):
            with self.subTest(filtro=filtro):
                respuesta = api.get(f"/api/estadias-cama/?{filtro}")
                self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
                self.assertEqual(_ids(respuesta), {self.est_a.pk})

    def test_e5_el_recurso_es_de_solo_lectura_y_ninguna_escritura_cambia_la_base(self):
        cantidad = EstadiaCama.objects.count()
        for nombre, actor in (("admin_a", self.admin_a), ("admin B + reportes A", self.cruz_b_rep_a)):
            api = self.cliente(actor)
            for estadia in (self.est_a, self.est_b):
                antes = _instantanea(estadia)
                url = f"/api/estadias-cama/{estadia.pk}/"
                for metodo, cuerpo in (("patch", {"motivo_egreso": "alta"}), ("put", {"motivo_egreso": "alta"}),
                                       ("delete", None)):
                    with self.subTest(actor=nombre, estadia=estadia.pk, metodo=metodo):
                        respuesta = (api.delete(url) if cuerpo is None
                                     else getattr(api, metodo)(url, cuerpo, format="json"))
                        self.assertIn(respuesta.status_code, (403, 404, 405), respuesta.content[:300])
                        self.assertEqual(_instantanea(estadia), antes)
            with self.subTest(actor=nombre, metodo="post lista"):
                respuesta = api.post("/api/estadias-cama/", {"cama": self.b.cama.pk, "caso": self.b.caso.pk,
                                                             "desde": timezone.now().isoformat()}, format="json")
                self.assertIn(respuesta.status_code, (403, 404, 405), respuesta.content[:300])
                self.assertEqual(EstadiaCama.objects.count(), cantidad)


# T ---------------------------------------------------------------------------
class TrasladosCruzadosTests(_Mundos):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        # A deriva a B; B deriva a C. Nadie más que sus dos lados lo ve.
        cls.t_ab = Traslado.objects.create(origen=cls.inst_a, destino=cls.inst_b, caso_origen=cls.a.caso,
                                           ciudadano=cls.a.ciudadano, detalle="Resumen A a B")
        cls.t_bc = Traslado.objects.create(origen=cls.inst_b, destino=cls.inst_c, caso_origen=cls.b.caso,
                                           ciudadano=cls.b.ciudadano, detalle="Resumen B a C")

    ACCIONES = [
        ("aceptar", {}), ("rechazar", {"motivo": "sin cama"}), ("cancelar", {"motivo": "x"}),
        ("en-camino", {"movil": "M-1"}), ("recibido", {}), ("no-llego", {"motivo": "x"}),
    ]

    def _estado(self, traslado):
        return _snap(traslado, traslado.caso_origen), Traslado.objects.count()

    def _celdas(self, celdas):
        for nombre, actor, traslado, acciones, estado in celdas:
            api = self.api_de(actor)
            for accion, cuerpo in self.ACCIONES:
                if acciones is not None and accion not in acciones:
                    continue
                with self.subTest(celda=f"{nombre}: {accion}"):
                    antes = self._estado(traslado)
                    respuesta = api.post(f"/api/traslados/{traslado.pk}/{accion}/", cuerpo, format="json")
                    self.assertEqual(respuesta.status_code, estado, respuesta.content[:300])
                    self.assertEqual(self._estado(traslado), antes)

    def test_t1_la_lista_muestra_los_traslados_de_los_lados_donde_el_rol_opera(self):
        ab, bc = self.t_ab.pk, self.t_bc.pk
        celdas = [
            ("admin_a", self.admin_a, 200, {ab}),
            ("admin_b", self.admin_b, 200, {ab, bc}),
            ("admin_c", self.admin_c, 200, {bc}),
            ("admin B + reportes A (opera en B: ve los dos)", self.cruz_b_rep_a, 200, {ab, bc}),
            ("admin A + médico B (opera en las dos)", self.cruz_a_med_b, 200, {ab, bc}),
            # Decisión del dueño (tramo 4b, P1): "Ocultar datos del paciente a
            # reportes, como en turnos". Cualquier miembro lista los traslados
            # donde una de sus instituciones es origen o destino; un reportes solo
            # en A ve A -> B sin paciente, documento, casos ni resumen
            # (test_reportes_sin_paciente_tramo4b). Los traslados de pares de
            # instituciones ajenos no aparecen.
            ("admin A + configurador B (actual: ve los dos)", self.cruz_a_conf_b, 200, {ab, bc}),
            ("reportes solo A (ve A -> B sin paciente)", self.reportes_a, 200, {ab}),
            ("sin membresía", self.sin_membresia, 200, set()),
            ("sin sesión", None, 401, None),
        ]
        for nombre, actor, estado, esperados in celdas:
            with self.subTest(actor=nombre):
                respuesta = self.api_de(actor).get("/api/traslados/")
                self.assertEqual(respuesta.status_code, estado, respuesta.content[:300])
                if esperados is not None:
                    self.assertEqual(_ids(respuesta), esperados)

    def test_t2_el_detalle_de_un_traslado_ajeno_responde_404(self):
        celdas = [
            ("admin_a abre B -> C", self.admin_a, self.t_bc, (404,)),
            ("admin_c abre A -> B", self.admin_c, self.t_ab, (404,)),
            ("reportes A abre B -> C", self.reportes_a, self.t_bc, (404,)),
            ("sin membresía abre A -> B", self.sin_membresia, self.t_ab, (404,)),
            ("sin sesión abre A -> B", None, self.t_ab, (401,)),
            # Decisión del dueño (tramo 4b, P1, ver t1): el detalle abre para
            # cualquier miembro de un lado; para `reportes`, sin identificar.
            ("reportes A abre A -> B (200 sin paciente)", self.reportes_a, self.t_ab, (200,)),
            ("admin A + configurador B abre B -> C (actual: 200)", self.cruz_a_conf_b, self.t_bc, (200,)),
        ]
        for nombre, actor, traslado, estados in celdas:
            with self.subTest(celda=nombre):
                respuesta = self.api_de(actor).get(f"/api/traslados/{traslado.pk}/")
                self.assertIn(respuesta.status_code, estados, respuesta.content[:300])

    def test_t3_el_lado_equivocado_responde_403_y_no_toca_nada(self):
        # Origen pide y cancela; destino responde. Quien está del otro lado, 403.
        lado_destino = ("aceptar", "rechazar", "recibido")
        lado_origen = ("cancelar", "en-camino")
        self._celdas([
            ("admin_a (origen) en A -> B", self.admin_a, self.t_ab, lado_destino, 403),
            ("admin_b (destino) en A -> B", self.admin_b, self.t_ab, lado_origen, 403),
            ("admin_c (destino) en B -> C", self.admin_c, self.t_bc, lado_origen, 403),
        ])

    def test_t4_traslados_de_otro_par_de_instituciones_responden_404_en_toda_accion(self):
        self._celdas([
            ("admin_a sobre B -> C", self.admin_a, self.t_bc, None, 404),
            ("admin_c sobre A -> B", self.admin_c, self.t_ab, None, 404),
            ("reportes A sobre B -> C", self.reportes_a, self.t_bc, None, 404),
        ])

    def test_t5_membresias_cruzadas_la_capacidad_se_evalua_en_el_lado_de_la_accion(self):
        self._celdas([
            # Admin en B + reportes en A sobre A -> B: B (destino) sí, A (origen) no.
            ("admin B + reportes A, lado origen", self.cruz_b_rep_a, self.t_ab, ("cancelar", "en-camino"), 403),
            # Decisión del dueño pendiente: `no-llego` toma primero el lado de origen
            # (A), donde este actor solo es reportes: 403 aunque en B (destino) sea
            # admin. Es el comportamiento actual, del lado seguro.
            ("admin B + reportes A, no-llego", self.cruz_b_rep_a, self.t_ab, ("no-llego",), 403),
            # Admin en A + configurador en B sobre A -> B: destino (B) sin capacidad.
            ("admin A + configurador B, lado destino", self.cruz_a_conf_b, self.t_ab, ("aceptar", "rechazar", "recibido"), 403),
            # Y sobre B -> C: origen es B (configurador) y destino C no es suyo.
            ("admin A + configurador B sobre B -> C", self.cruz_a_conf_b, self.t_bc, None, 403),
            ("reportes A sobre A -> B", self.reportes_a, self.t_ab, None, 403),
            ("sin sesión sobre A -> B", None, self.t_ab, None, 401),
        ])

    def test_t6_controles_el_lado_correcto_si_puede_operar(self):
        # Sin esto la matriz sería vacua: los 403 de arriba son por el lado, no
        # porque la acción esté rota.
        respuesta = self.cliente(self.admin_a).post(f"/api/traslados/{self.t_ab.pk}/cancelar/", {"motivo": "x"}, format="json")
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        self.t_ab.refresh_from_db()
        self.assertEqual(self.t_ab.estado, Traslado.Estado.CANCELADO)

    def test_t7_control_admin_en_destino_con_reportes_en_origen_responde(self):
        respuesta = self.cliente(self.cruz_b_rep_a).post(
            f"/api/traslados/{self.t_ab.pk}/rechazar/", {"motivo": "sin cama"}, format="json",
        )
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        self.t_ab.refresh_from_db()
        self.assertEqual(self.t_ab.estado, Traslado.Estado.RECHAZADO)

    def test_t8_solicitar_un_caso_ajeno_o_sin_capacidad_en_su_institucion_se_rechaza(self):
        celdas = [
            ("admin_a pide el caso de B", self.admin_a, self.b.caso, self.inst_c),
            ("admin_c pide el caso de B", self.admin_c, self.b.caso, self.inst_a),
            ("admin B + reportes A pide el caso de A", self.cruz_b_rep_a, self.a.caso, self.inst_b),
            ("admin A + configurador B pide el caso de B", self.cruz_a_conf_b, self.b.caso, self.inst_a),
            ("reportes A pide el caso de A", self.reportes_a, self.a.caso, self.inst_b),
            ("sin sesión", None, self.a.caso, self.inst_b),
        ]
        for nombre, actor, caso, destino in celdas:
            with self.subTest(celda=nombre):
                antes = (Traslado.objects.count(), _instantanea(caso))
                respuesta = self.api_de(actor).post("/api/traslados/solicitar/", {
                    "caso": caso.pk, "destino": destino.pk, "motivo": "complejidad", "detalle": "x",
                }, format="json")
                self.assertIn(respuesta.status_code, (401, 403), respuesta.content[:300])
                self.assertEqual((Traslado.objects.count(), _instantanea(caso)), antes)

    def test_t9_destinos_de_una_institucion_ajena_viene_vacio(self):
        respuesta = self.cliente(self.admin_a).get(f"/api/traslados/destinos/?institucion={self.inst_b.pk}")
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json(), {"destinos": []})

    def test_t10_alta_y_edicion_genericas_no_existen(self):
        api = self.cliente(self.admin_a)
        antes = _snap(self.t_ab)
        cuerpo = {"origen": self.inst_a.pk, "destino": self.inst_b.pk, "caso_origen": self.a.caso.pk}
        self.assertEqual(api.post("/api/traslados/", cuerpo, format="json").status_code, 405)
        self.assertEqual(api.patch(f"/api/traslados/{self.t_ab.pk}/", {"estado": "recibido"}, format="json").status_code, 405)
        self.assertEqual(api.delete(f"/api/traslados/{self.t_ab.pk}/").status_code, 405)
        self.assertEqual(_snap(self.t_ab), antes)


# U ---------------------------------------------------------------------------
class UsuariosCompartidosTests(_Mundos):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        u = cls._usuario
        cls.compartido = u("compartido-ab-cob", (cls.inst_a, "medico"), (cls.inst_b, "medico"))
        cls.solo_a = u("solo-a-cob", (cls.inst_a, "medico"))
        cls.solo_b = u("solo-b-cob", (cls.inst_b, "medico"))
        cls.mem_a = Membresia.objects.get(usuario=cls.compartido, institucion=cls.inst_a)
        cls.mem_b = Membresia.objects.get(usuario=cls.compartido, institucion=cls.inst_b)
        cls.legajo_compartido = LegajoProfesional.objects.create(usuario=cls.compartido, especialidad="Clínica",
                                                                 matricula="MP-1")
        cls.legajo_solo_b = LegajoProfesional.objects.create(usuario=cls.solo_b, especialidad="Pediatría",
                                                             matricula="MP-2")

    def _snapshot_compartido(self):
        return _snap(self.compartido, self.mem_a, self.mem_b, self.legajo_compartido)

    def test_u1_la_lista_de_un_admin_de_a_no_trae_personas_solo_de_b(self):
        api = self.cliente(self.admin_a)
        for url in ("/api/usuarios/", f"/api/usuarios/?institucion={self.inst_b.pk}",
                    "/api/usuarios/?search=solo-b-cob"):
            with self.subTest(url=url):
                respuesta = api.get(url)
                self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
                ids = _ids(respuesta)
                self.assertNotIn(self.solo_b.pk, ids)
                self.assertNotIn(self.admin_b.pk, ids)
                self.assertNotIn(self.b.usuario.pk, ids)
        propios = _ids(api.get("/api/usuarios/"))
        self.assertTrue({self.solo_a.pk, self.compartido.pk} <= propios)

    def test_u2_solo_los_administradores_ven_la_lista_completa(self):
        # Decisión del dueño (tramo 4b, P2): "Solo administradores ven la lista
        # completa". Quien no administra ninguna institución lista solo su propia
        # ficha; quien administra A y además es médico/reportes en B ve el padrón
        # de A (donde administra) y no el de B.
        for nombre, actor in (("médico solo B", self.solo_b), ("reportes solo A", self.reportes_a),
                              ("persona compartida (médico A y B)", self.compartido),
                              ("sin membresía", self.sin_membresia)):
            with self.subTest(actor=nombre):
                respuesta = self.cliente(actor).get("/api/usuarios/")
                self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
                self.assertEqual(_ids(respuesta), {actor.pk})
                filtrada = self.cliente(actor).get("/api/usuarios/", {"institucion": self.inst_a.pk})
                self.assertLessEqual(_ids(filtrada), {actor.pk})
        celdas = [
            ("admin A + médico B", self.cruz_a_med_b, self.admin_a),
            ("admin B + reportes A", self.cruz_b_rep_a, self.admin_b),
        ]
        for nombre, actor, admin_simple in celdas:
            with self.subTest(actor=nombre):
                ids = _ids(self.cliente(actor).get("/api/usuarios/"))
                esperado = _ids(self.cliente(admin_simple).get("/api/usuarios/"))
                self.assertEqual(ids - {actor.pk, admin_simple.pk}, esperado - {actor.pk, admin_simple.pk})
        # El que no administra tampoco abre la ficha de otro, pero sí la suya.
        api = self.cliente(self.solo_b)
        self.assertEqual(api.get(f"/api/usuarios/{self.compartido.pk}/").status_code, 404)
        self.assertEqual(api.get(f"/api/usuarios/{self.solo_b.pk}/").status_code, 200)
        self.assertEqual(api.get("/api/usuarios/me/").status_code, 200)

    def test_u3_editar_nombre_o_apellido_de_una_persona_compartida_responde_403(self):
        api = self.cliente(self.admin_a)
        antes = self._snapshot_compartido()
        for campo in ("nombre", "apellido"):
            with self.subTest(campo=campo):
                respuesta = api.patch(f"/api/usuarios/{self.compartido.pk}/", {campo: "Cambiado"}, format="json")
                self.assertEqual(respuesta.status_code, 403, respuesta.content[:300])
                self.assertEqual(self._snapshot_compartido(), antes)

    def test_u4_los_campos_de_identidad_y_acceso_se_rechazan_aun_en_personas_propias(self):
        api = self.cliente(self.admin_a)
        campos = {"email": "otro@example.test", "is_staff": True, "is_superuser": True,
                  "is_active": False, "password": "nueva-clave-2026"}
        for persona in (self.compartido, self.solo_a):
            for campo, valor in campos.items():
                with self.subTest(persona=persona.email, campo=campo):
                    antes = _instantanea(persona)
                    respuesta = api.patch(f"/api/usuarios/{persona.pk}/", {campo: valor}, format="json")
                    self.assertEqual(respuesta.status_code, 400, respuesta.content[:300])
                    self.assertEqual(_instantanea(persona), antes)

    def test_u5_put_y_delete_sobre_la_persona_compartida_no_cambian_nada(self):
        api = self.cliente(self.admin_a)
        antes = self._snapshot_compartido()
        cuerpo = {"email": self.compartido.email, "nombre": "Cambiado", "apellido": "Otro"}
        respuesta = api.put(f"/api/usuarios/{self.compartido.pk}/", cuerpo, format="json")
        self.assertIn(respuesta.status_code, (400, 403), respuesta.content[:300])
        respuesta = api.delete(f"/api/usuarios/{self.compartido.pk}/")
        self.assertEqual(respuesta.status_code, 403, respuesta.content[:300])
        self.assertEqual(self._snapshot_compartido(), antes)
        self.assertTrue(Usuario.objects.filter(pk=self.compartido.pk).exists())

    def test_u6_una_persona_solo_de_b_es_invisible_para_un_admin_de_a(self):
        api = self.cliente(self.admin_a)
        url = f"/api/usuarios/{self.solo_b.pk}/"
        antes = _snap(self.solo_b, self.legajo_solo_b)
        celdas = [
            ("get", url, None), ("patch", url, {"nombre": "X"}), ("put", url, {"email": self.solo_b.email, "nombre": "X"}),
            ("delete", url, None), ("post", f"{url}iniciar-recuperacion/", None), ("get", f"{url}legajo/", None),
        ]
        for metodo, destino, cuerpo in celdas:
            with self.subTest(celda=f"{metodo.upper()} {destino}"):
                respuesta = (getattr(api, metodo)(destino, cuerpo, format="json") if cuerpo
                             else getattr(api, metodo)(destino))
                self.assertEqual(respuesta.status_code, 404, respuesta.content[:300])
        self.assertEqual(_snap(self.solo_b, self.legajo_solo_b), antes)

    def test_u7_las_membresias_de_la_persona_compartida_en_b_no_se_tocan_desde_a(self):
        api = self.cliente(self.admin_a)
        antes = self._snapshot_compartido()
        url = f"/api/membresias/{self.mem_b.pk}/"
        celdas = [
            ("patch", url, {"rol": "admin"}), ("put", url, {"usuario": self.compartido.pk,
                                                            "institucion": self.inst_b.pk, "rol": "admin"}),
            ("delete", url, None),
        ]
        for metodo, destino, cuerpo in celdas:
            with self.subTest(celda=f"{metodo.upper()} membresía de B"):
                respuesta = getattr(api, metodo)(destino, cuerpo, format="json") if cuerpo else api.delete(destino)
                self.assertEqual(respuesta.status_code, 404, respuesta.content[:300])
        with self.subTest(celda="POST membresía admin en B"):
            cantidad = Membresia.objects.count()
            respuesta = api.post("/api/membresias/", {"usuario": self.compartido.pk, "institucion": self.inst_b.pk,
                                                      "rol": "admin"}, format="json")
            self.assertIn(respuesta.status_code, RECHAZO, respuesta.content[:300])
            self.assertEqual(Membresia.objects.count(), cantidad)
        self.assertEqual(self._snapshot_compartido(), antes)

    def test_u8_cambiar_el_rol_en_a_no_toca_la_membresia_en_b(self):
        # Control y límite: el admin de A sí gobierna la membresía de A, y solo esa.
        antes_b = _instantanea(self.mem_b)
        respuesta = self.cliente(self.admin_a).patch(
            f"/api/membresias/{self.mem_a.pk}/", {"rol": "enfermeria"}, format="json",
        )
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        self.mem_a.refresh_from_db()
        self.assertEqual(self.mem_a.rol, "enfermeria")
        self.assertEqual(_instantanea(self.mem_b), antes_b)

    def test_u9_legajo_de_una_persona_solo_de_b_responde_404_y_no_se_crea_uno_ajeno(self):
        api = self.cliente(self.admin_a)
        antes = _snap(self.legajo_solo_b)
        url = f"/api/legajos/{self.legajo_solo_b.pk}/"
        self.assertNotIn(self.legajo_solo_b.pk, _ids(api.get("/api/legajos/")))
        for metodo, cuerpo in (("get", None), ("patch", {"matricula": "X-9"}), ("delete", None)):
            with self.subTest(metodo=metodo):
                respuesta = api.patch(url, cuerpo, format="json") if metodo == "patch" else getattr(api, metodo)(url)
                self.assertEqual(respuesta.status_code, 404, respuesta.content[:300])
        self.assertEqual(_snap(self.legajo_solo_b), antes)

    def test_u10_legajo_de_la_persona_compartida_no_lo_edita_el_admin_de_una_sola(self):
        # Decisión del dueño (tramo 4b, P3): "Solo puede editarlo un superusuario o
        # ambas instituciones". El legajo (matrícula, especialidad) es global a la
        # persona: el admin de A solo no lo cambia si la persona también está en B.
        antes = _snap(self.legajo_compartido)
        url = f"/api/legajos/{self.legajo_compartido.pk}/"
        api = self.cliente(self.admin_a)
        for campo, valor in (("matricula", "MP-CAMBIADA"), ("especialidad", "Cardiología")):
            with self.subTest(campo=campo):
                respuesta = api.patch(url, {campo: valor}, format="json")
                self.assertEqual(respuesta.status_code, 403, respuesta.content[:300])
                self.assertIn("otra institución", respuesta.json()["detail"])
        self.assertEqual(api.delete(url).status_code, 403)
        self.assertEqual(_snap(self.legajo_compartido), antes)
        # Sigue pudiendo leerlo: es su personal.
        self.assertEqual(api.get(url).status_code, 200)

    def test_u10b_el_legajo_compartido_lo_editan_el_superusuario_o_quien_administra_ambas(self):
        superusuario = Usuario.objects.create_superuser("super-cob@example.test", "x")
        admin_ab = self._usuario("admin-ab-cob", (self.inst_a, "admin"), (self.inst_b, "admin"))
        url = f"/api/legajos/{self.legajo_compartido.pk}/"
        for nombre, actor, valor in (("superusuario", superusuario, "MP-SUPER"),
                                     ("admin de A y de B", admin_ab, "MP-AMBAS")):
            with self.subTest(actor=nombre):
                respuesta = self.cliente(actor).patch(url, {"matricula": valor}, format="json")
                self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
                self.legajo_compartido.refresh_from_db()
                self.assertEqual(self.legajo_compartido.matricula, valor)

    def test_u10c_el_legajo_de_una_persona_solo_de_a_lo_sigue_editando_el_admin_de_a(self):
        legajo = LegajoProfesional.objects.create(usuario=self.solo_a, especialidad="Clínica", matricula="MP-A")
        respuesta = self.cliente(self.admin_a).patch(f"/api/legajos/{legajo.pk}/", {"matricula": "MP-A2"},
                                                     format="json")
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        legajo.refresh_from_db()
        self.assertEqual(legajo.matricula, "MP-A2")

    def test_u10d_el_admin_de_una_sola_no_crea_el_legajo_de_una_persona_compartida(self):
        compartida = self._usuario("compartida-sin-legajo-cob", (self.inst_a, "medico"), (self.inst_b, "medico"))
        respuesta = self.cliente(self.admin_a).post(
            "/api/legajos/", {"usuario": compartida.pk, "especialidad": "Clínica", "matricula": "MP-9"}, format="json",
        )
        self.assertEqual(respuesta.status_code, 403, respuesta.content[:300])
        self.assertFalse(LegajoProfesional.objects.filter(usuario=compartida).exists())

    def test_u11_sin_sesion_o_sin_administracion_no_se_edita_a_nadie(self):
        antes = _snap(self.solo_a)
        for nombre, actor, estados in (("sin sesión", None, (401,)), ("reportes A", self.reportes_a, (403, 404)),
                                       ("médico A", self.solo_a, (403, 404))):
            with self.subTest(actor=nombre):
                respuesta = self.api_de(actor).patch(f"/api/usuarios/{self.solo_a.pk}/", {"nombre": "X"}, format="json")
                self.assertIn(respuesta.status_code, estados, respuesta.content[:300])
        self.assertEqual(_snap(self.solo_a), antes)


# O ---------------------------------------------------------------------------
class OperativosTests(_Mundos):
    """`/api/mis-tareas/`, `/api/puestos/<id>/` y `/api/pantalla/<token>/`."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        u = cls._usuario
        cls.op_a = u("op-a-cob", (cls.inst_a, "jefe_area"))
        cls.op_b_rep_a = u("op-b-repa-cob", (cls.inst_b, "jefe_area"), (cls.inst_a, "reportes"))
        ahora = timezone.now()
        for mundo, sufijo, operador in ((cls.a, "A", cls.op_a), (cls.b, "B", cls.op_b_rep_a)):
            # Paso publicado y con grupo, un operador de ese grupo y un llamado.
            mundo.version.estado = VersionFlujo.Estado.PUBLICADA
            mundo.version.save(update_fields=["estado"])
            mundo.nodo.grupos.add(mundo.grupo)
            mundo.grupo.miembros.add(operador)
            Membresia.objects.get(usuario=operador, institucion=mundo.institucion).areas.add(mundo.area)
            mundo.nodo.pantalla_token = f"tok-{sufijo.lower()}-synthetic-0123456789"
            mundo.nodo.save(update_fields=["pantalla_token"])
            mundo.llamado = ItemFila.objects.create(caso=mundo.caso, nodo=mundo.nodo, ticket=f"{sufijo}-001",
                                                    box=mundo.box, llamado_at=ahora - timedelta(minutes=5))
            mundo.llamado_viejo = ItemFila.objects.create(caso=mundo.caso, nodo=mundo.nodo, ticket=f"{sufijo}-OLD",
                                                          box=mundo.box, llamado_at=ahora - timedelta(hours=9))

    # mis-tareas -------------------------------------------------------------
    def test_o1_mis_tareas_se_evalua_contra_la_institucion_pedida(self):
        a, b = self.inst_a.pk, self.inst_b.pk
        celdas = [
            # (actor, institucion, ¿debe traer datos propios?, marcas ajenas que no pueden aparecer)
            ("operador A en A", self.op_a, a, True, _marcas("B")),
            ("operador A pide B", self.op_a, b, False, _marcas("A") + _marcas("B")),
            ("operador B + reportes A en B", self.op_b_rep_a, b, True, _marcas("A")),
            # Capacidad por institución: en A es reportes, sin `casos_operar`.
            ("operador B + reportes A pide A", self.op_b_rep_a, a, False, _marcas("A") + _marcas("B")),
            ("admin A pide B", self.admin_a, b, False, _marcas("B")),
            ("admin B pide A", self.admin_b, a, False, _marcas("A")),
            ("reportes A pide A", self.reportes_a, a, False, _marcas("A")),
            ("admin A + médico B pide B (sin grupos)", self.cruz_a_med_b, b, False, _marcas("B")),
        ]
        for nombre, actor, institucion, con_datos, ajenas in celdas:
            with self.subTest(celda=nombre):
                respuesta = self.cliente(actor).get(f"/api/mis-tareas/?institucion={institucion}")
                self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
                texto = _texto(respuesta)
                for marca in ajenas:
                    self.assertNotIn(marca, texto)
                if con_datos:
                    self.assertNotEqual({k: respuesta.json()[k] for k in VACIO}, VACIO)
                else:
                    self.assertEqual({k: respuesta.json()[k] for k in VACIO}, VACIO)

    def test_o2_mis_tareas_con_parametros_raros_o_sin_sesion(self):
        api = self.cliente(self.op_a)
        for crudo in ("x", "0", "999999", "-1", "1;2"):
            with self.subTest(institucion=crudo):
                respuesta = api.get(f"/api/mis-tareas/?institucion={crudo}")
                self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
                self.assertEqual({k: respuesta.json()[k] for k in VACIO}, VACIO)
        self.assertEqual(APIClient().get("/api/mis-tareas/").status_code, 401)

    # puestos ----------------------------------------------------------------
    def test_o3_un_puesto_de_otra_institucion_responde_403(self):
        celdas = [
            ("operador A abre su puesto", self.op_a, self.a.nodo, (200,), _marcas("B")),
            ("operador A abre el de B", self.op_a, self.b.nodo, (403,), None),
            ("admin A abre el de B", self.admin_a, self.b.nodo, (403,), None),
            ("admin B + reportes A abre el de A", self.op_b_rep_a, self.a.nodo, (403,), None),
            ("operador B + reportes A abre el de B", self.op_b_rep_a, self.b.nodo, (200,), _marcas("A")),
            ("reportes A abre el de A", self.reportes_a, self.a.nodo, (403,), None),
            ("sin sesión", None, self.a.nodo, (401,), None),
        ]
        for nombre, actor, nodo, estados, prohibidas in celdas:
            with self.subTest(celda=nombre):
                respuesta = self.api_de(actor).get(f"/api/puestos/{nodo.pk}/")
                self.assertIn(respuesta.status_code, estados, respuesta.content[:300])
                for marca in prohibidas or []:
                    self.assertNotIn(marca, _texto(respuesta))
        self.assertEqual(self.cliente(self.op_a).get("/api/puestos/99999999/").status_code, 404)

    # pantalla ---------------------------------------------------------------
    CLAVES_PANTALLA = {"nodo", "area_nombre", "flujo_titulo", "en_espera", "llamados"}
    CLAVES_LLAMADO = {"id", "persona", "ticket", "box", "urgente", "llamado_at", "veces"}

    def test_o4_el_token_de_a_muestra_solo_a_con_o_sin_sesion(self):
        for sesion, actor in (("sin sesión", None), ("admin de B con sesión", self.admin_b),
                              ("cruzado B + reportes A", self.cruz_b_rep_a)):
            with self.subTest(token="A", sesion=sesion):
                respuesta = self.api_de(actor).get(f"/api/pantalla/{self.a.nodo.pantalla_token}/")
                self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
                datos = respuesta.json()
                self.assertEqual(set(datos), self.CLAVES_PANTALLA)
                self.assertEqual(datos["nodo"]["id"], self.a.nodo.pk)
                self.assertEqual([l["ticket"] for l in datos["llamados"]], ["A-001"])
                for llamado in datos["llamados"]:
                    self.assertEqual(set(llamado), self.CLAVES_LLAMADO)
                texto = _texto(respuesta)
                for marca in _marcas("B"):
                    self.assertNotIn(marca, texto)
                self.assertNotIn("institucion", texto)

    def test_o5_el_token_de_b_muestra_solo_b(self):
        respuesta = APIClient().get(f"/api/pantalla/{self.b.nodo.pantalla_token}/")
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()["nodo"]["id"], self.b.nodo.pk)
        texto = _texto(respuesta)
        for marca in _marcas("A"):
            self.assertNotIn(marca, texto)

    def test_o6_un_token_malo_se_rechaza(self):
        valido = self.a.nodo.pantalla_token
        malos = ["no-existe", valido + "x", valido[:-1], valido.upper(), "x" * 200, "' OR '1'='1", "%20", "..", valido + "/",
                 f" {valido}"]
        for token in malos:
            with self.subTest(token=token[:40]):
                respuesta = APIClient().get(f"/api/pantalla/{token}/")
                self.assertEqual(respuesta.status_code, 404, respuesta.content[:300])
                if respuesta["Content-Type"].startswith("application/json"):
                    # Con una barra el pedido ni llega a la vista: 404 de ruteo.
                    self.assertEqual(set(respuesta.json()), {"detail"})

    def test_o7_la_pantalla_no_muestra_llamados_vencidos_ni_acepta_escrituras(self):
        cantidad = ItemFila.objects.count()
        antes = _snap(self.a.llamado, self.b.llamado)
        url = f"/api/pantalla/{self.a.nodo.pantalla_token}/"
        tickets = [l["ticket"] for l in APIClient().get(url).json()["llamados"]]
        self.assertNotIn("A-OLD", tickets)
        for metodo in ("post", "put", "patch", "delete"):
            with self.subTest(metodo=metodo):
                self.assertEqual(getattr(APIClient(), metodo)(url).status_code, 405)
        self.assertEqual(ItemFila.objects.count(), cantidad)
        self.assertEqual(_snap(self.a.llamado, self.b.llamado), antes)


# S ---------------------------------------------------------------------------
class EstadoTests(_Mundos):
    """`/api/estado/`: latidos de los procesos periódicos, no datos de instituciones."""

    def test_s1_sin_sesion_responde_401(self):
        self.assertEqual(APIClient().get("/api/estado/").status_code, 401)

    def test_s2_solo_administradores_y_operacion_leen_el_estado(self):
        # Decisión del dueño (tramo 4b, P4): "Limitarlo a administradores y
        # operación". Administradores: rol admin (`config_institucional`) en alguna
        # institución. Operación: superusuario o gobierno de plataforma. El resto
        # recibe 403 sin cuerpo de estado.
        superusuario = Usuario.objects.create_superuser("super-estado-cob@example.test", "x")
        plataforma = self._usuario("plataforma-estado-cob", (None, "plataforma"))
        claves = None
        for nombre, actor in (("admin A", self.admin_a), ("cruzado admin B + reportes A", self.cruz_b_rep_a),
                              ("superusuario", superusuario), ("plataforma", plataforma)):
            with self.subTest(actor=nombre):
                respuesta = self.cliente(actor).get("/api/estado/")
                self.assertIn(respuesta.status_code, (200, 503), respuesta.content[:300])
                datos = respuesta.json()
                self.assertEqual(set(datos), {"servicios", "atrasados"})
                for servicio, detalle in datos["servicios"].items():
                    self.assertLessEqual(set(detalle), {"estado", "hace_segundos", "detalle", "fallos_consecutivos",
                                                        "ultimo_fallo_hace_segundos"}, servicio)
                texto = _texto(respuesta)
                for sufijo in ("A", "B", "C"):
                    for marca in _marcas(sufijo):
                        self.assertNotIn(marca, texto)
                self.assertNotIn("example.test", texto)
                claves = claves or set(datos["servicios"])
                self.assertEqual(set(datos["servicios"]), claves)
        medico = self._usuario("medico-estado-cob", (self.inst_a, "medico"))
        configurador = self._usuario("conf-estado-cob", (self.inst_a, "configurador"))
        for nombre, actor in (("reportes A", self.reportes_a), ("sin membresía", self.sin_membresia),
                              ("médico A", medico), ("configurador A", configurador)):
            with self.subTest(actor=nombre):
                respuesta = self.cliente(actor).get("/api/estado/")
                self.assertEqual(respuesta.status_code, 403, respuesta.content[:300])
                self.assertNotIn("servicios", respuesta.json())

    def test_s3_no_acepta_escrituras(self):
        api = self.cliente(self.admin_a)
        for metodo in ("post", "put", "patch", "delete"):
            with self.subTest(metodo=metodo):
                self.assertEqual(getattr(api, metodo)("/api/estado/").status_code, 405)


# F ---------------------------------------------------------------------------
class FinanzasTests(_Mundos):
    PERIODO = date(2026, 10, 1)

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        autor = Usuario.objects.get(email="autor-roles@example.test")
        ahora = timezone.now()
        for mundo, sufijo in ((cls.a, "A"), (cls.b, "B")):
            inst = mundo.institucion
            mundo.concepto = ConceptoGasto.objects.create(institucion=inst, codigo=f"C-{sufijo}", nombre=f"Concepto {sufijo}")
            mundo.gasto = Gasto.objects.create(
                concepto=mundo.concepto, institucion=inst, importe=Decimal("100.00"), periodo_economico=cls.PERIODO,
                origen=Gasto.Origen.CENTRAL, estado=Gasto.Estado.APROBADO, aprobado_por=autor, aprobado_en=ahora,
            )
            mundo.obligacion = ObligacionFinanciera.objects.create(
                tipo="pagar", gasto=mundo.gasto, institucion=inst, importe_original=Decimal("100.00"),
                periodo_economico=cls.PERIODO, contraparte_nombre=f"Proveedor {sufijo}", clave=uuid4(),
                solicitud={"origen": "synthetic"},
            )
            mundo.hecho = HechoAtencionCosteable.objects.create(
                institucion=inst, evento_origen_id=7000 + ord(sufijo), caso=mundo.caso, caso_origen_id=mundo.caso.pk,
                nodo=mundo.nodo, nodo_origen_id=mundo.nodo.pk, ocurrida_en=ahora,
            )
            mundo.prestacion = Prestacion.objects.create(institucion=inst, codigo=f"P-{sufijo}", nombre=f"Prestación {sufijo}")
        # Concesión de componentes solo en B para quien además es reportes en A.
        cls.conc_b_rep_a = cls._usuario("conc-b-repa-cob", (cls.inst_b, "administrativo"), (cls.inst_a, "reportes"))
        ConcesionFinanciera.objects.create(
            membresia=Membresia.objects.get(usuario=cls.conc_b_rep_a, institucion=cls.inst_b),
            accion=ConcesionFinanciera.Accion.CONFIGURAR_COMPONENTES, todas_las_areas=True,
        )
        cls.financiador = Financiador.objects.create(nombre="Financiador sintético", tipo="otro")

    RECURSOS = [("gastos", "gasto"), ("obligaciones-financieras", "obligacion"),
                ("conceptos-gasto", "concepto"), ("hechos-costo", "hecho")]

    def test_f1_las_listas_financieras_no_traen_filas_de_la_otra_institucion(self):
        celdas = [
            ("admin_a", self.admin_a, "a"), ("admin_b", self.admin_b, "b"),
            ("admin B + reportes A", self.cruz_b_rep_a, "b"),
            ("admin A + médico B", self.cruz_a_med_b, "a"),
            ("admin A + configurador B", self.cruz_a_conf_b, "a"),
        ]
        for recurso, clave in self.RECURSOS:
            for nombre, actor, lado in celdas:
                with self.subTest(recurso=recurso, actor=nombre):
                    respuesta = self.cliente(actor).get(f"/api/{recurso}/")
                    self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
                    esperado = {getattr(getattr(self, lado), clave).pk}
                    self.assertEqual(_ids(respuesta), esperado)

    def test_f2_sin_alcance_financiero_la_lista_se_niega_o_viene_vacia(self):
        for recurso, clave in self.RECURSOS:
            for nombre, actor, estados in (("reportes A", self.reportes_a, (200, 403)),
                                           ("sin membresía", self.sin_membresia, (200, 403)),
                                           ("sin sesión", None, (401,))):
                with self.subTest(recurso=recurso, actor=nombre):
                    respuesta = self.api_de(actor).get(f"/api/{recurso}/")
                    self.assertIn(respuesta.status_code, estados, respuesta.content[:300])
                    if respuesta.status_code == 200:
                        self.assertEqual(_ids(respuesta), set())

    def test_f3_el_detalle_de_la_otra_institucion_responde_404_o_403(self):
        celdas = [("admin_a", self.admin_a, "b"), ("admin_b", self.admin_b, "a"),
                  ("admin B + reportes A abre A", self.cruz_b_rep_a, "a"),
                  ("admin A + médico B abre B", self.cruz_a_med_b, "b"),
                  ("admin A + configurador B abre B", self.cruz_a_conf_b, "b")]
        for recurso, clave in self.RECURSOS:
            for nombre, actor, lado in celdas:
                with self.subTest(recurso=recurso, actor=nombre):
                    objeto = getattr(getattr(self, lado), clave)
                    respuesta = self.cliente(actor).get(f"/api/{recurso}/{objeto.pk}/")
                    self.assertIn(respuesta.status_code, (403, 404), respuesta.content[:300])
            with self.subTest(recurso=recurso, actor="sin sesión"):
                self.assertEqual(APIClient().get(f"/api/{recurso}/{getattr(self.a, clave).pk}/").status_code, 401)

    def test_f4_escrituras_sobre_objetos_de_la_otra_institucion_no_cambian_la_base(self):
        celdas = [("admin_a", self.admin_a, "b"), ("admin B + reportes A", self.cruz_b_rep_a, "a"),
                  ("admin A + configurador B", self.cruz_a_conf_b, "b")]
        for recurso, clave in self.RECURSOS:
            for nombre, actor, lado in celdas:
                api = self.cliente(actor)
                objeto = getattr(getattr(self, lado), clave)
                url = f"/api/{recurso}/{objeto.pk}/"
                for metodo in ("patch", "put", "delete"):
                    with self.subTest(recurso=recurso, actor=nombre, metodo=metodo):
                        antes = _instantanea(objeto)
                        respuesta = getattr(api, metodo)(url, {"activo": False}, format="json") if metodo != "delete" \
                            else api.delete(url)
                        self.assertIn(respuesta.status_code, (403, 404, 405), respuesta.content[:300])
                        self.assertEqual(_instantanea(objeto), antes)

    def test_f5_acciones_de_gasto_y_obligacion_de_la_otra_institucion(self):
        gasto_b, obligacion_b = self.b.gasto, self.b.obligacion
        api = self.cliente(self.admin_a)
        antes = _snap(gasto_b, obligacion_b)
        celdas = [
            (f"/api/gastos/{gasto_b.pk}/aprobar/", {}), (f"/api/gastos/{gasto_b.pk}/rechazar/", {"motivo": "x"}),
            (f"/api/obligaciones-financieras/{obligacion_b.pk}/movimientos/", {"tipo": "pago", "importe": "1.00"}),
            (f"/api/obligaciones-financieras/{obligacion_b.pk}/reducir/", {"importe": "1.00", "motivo": "x"}),
            (f"/api/obligaciones-financieras/{obligacion_b.pk}/aprobar-ajuste/", {}),
            (f"/api/obligaciones-financieras/{obligacion_b.pk}/rechazar-ajuste/", {"motivo": "x"}),
        ]
        for url, cuerpo in celdas:
            with self.subTest(accion=url):
                respuesta = api.post(url, cuerpo, format="json")
                self.assertIn(respuesta.status_code, (403, 404), respuesta.content[:300])
        self.assertEqual(_snap(gasto_b, obligacion_b), antes)

    def test_f6_registrar_un_gasto_en_la_institucion_donde_no_se_tiene_rol_se_rechaza(self):
        celdas = [
            ("admin_a registra en B", self.admin_a, self.b),
            ("admin B + reportes A registra en A", self.cruz_b_rep_a, self.a),
            ("admin A + configurador B registra en B", self.cruz_a_conf_b, self.b),
            ("reportes A registra en A", self.reportes_a, self.a),
        ]
        for nombre, actor, mundo in celdas:
            with self.subTest(celda=nombre):
                cantidad = (Gasto.objects.count(), ConceptoGasto.objects.count(), ObligacionFinanciera.objects.count())
                respuesta = self.cliente(actor).post("/api/gastos/", {
                    "concepto": mundo.concepto.pk, "institucion": mundo.institucion.pk, "importe": "10.00",
                    "periodo_economico": "2026-10-01", "origen": "central",
                }, format="json")
                self.assertIn(respuesta.status_code, RECHAZO, respuesta.content[:300])
                self.assertEqual((Gasto.objects.count(), ConceptoGasto.objects.count(),
                                  ObligacionFinanciera.objects.count()), cantidad)

    def test_f7_alta_de_concepto_en_la_otra_institucion_se_rechaza(self):
        celdas = [("admin_a en B", self.admin_a, self.inst_b), ("admin B + reportes A en A", self.cruz_b_rep_a, self.inst_a),
                  ("admin A + configurador B en B", self.cruz_a_conf_b, self.inst_b)]
        for nombre, actor, institucion in celdas:
            with self.subTest(celda=nombre):
                cantidad = ConceptoGasto.objects.count()
                respuesta = self.cliente(actor).post("/api/conceptos-gasto/", {
                    "institucion": institucion.pk, "codigo": "NUEVO", "nombre": "Concepto nuevo",
                }, format="json")
                self.assertIn(respuesta.status_code, RECHAZO, respuesta.content[:300])
                self.assertEqual(ConceptoGasto.objects.count(), cantidad)

    def test_f8_prestaciones_por_concesion_se_acotan_a_la_institucion_concedida(self):
        api = self.cliente(self.conc_b_rep_a)
        respuesta = api.get("/api/prestaciones-costo/")
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        self.assertEqual(_ids(respuesta), {self.b.prestacion.pk})
        # La de A no se abre, no se edita y no se crea una nueva en A.
        antes = _instantanea(self.a.prestacion)
        self.assertEqual(api.get(f"/api/prestaciones-costo/{self.a.prestacion.pk}/").status_code, 404)
        respuesta = api.patch(f"/api/prestaciones-costo/{self.a.prestacion.pk}/", {"activo": False}, format="json")
        self.assertEqual(respuesta.status_code, 404, respuesta.content[:300])
        cantidad = Prestacion.objects.count()
        respuesta = api.post("/api/prestaciones-costo/", {"institucion": self.inst_a.pk, "codigo": "N", "nombre": "N"},
                             format="json")
        self.assertIn(respuesta.status_code, RECHAZO, respuesta.content[:300])
        self.assertEqual(Prestacion.objects.count(), cantidad)
        self.assertEqual(_instantanea(self.a.prestacion), antes)
        # Sin concesión (admin de institución) o sin sesión no se lee el catálogo.
        self.assertEqual(self.cliente(self.admin_a).get("/api/prestaciones-costo/").status_code, 403)
        self.assertEqual(APIClient().get("/api/prestaciones-costo/").status_code, 401)

    def test_f9_financiadores_sin_membresia_de_financiador_no_se_listan_ni_se_abren(self):
        for nombre, actor in (("admin_a", self.admin_a), ("admin B + reportes A", self.cruz_b_rep_a),
                              ("reportes A", self.reportes_a)):
            with self.subTest(actor=nombre):
                respuesta = self.cliente(actor).get("/api/financiadores/")
                self.assertIn(respuesta.status_code, (200, 403), respuesta.content[:300])
                if respuesta.status_code == 200:
                    self.assertNotIn(self.financiador.pk, _ids(respuesta))
                antes = _instantanea(self.financiador)
                url = f"/api/financiadores/{self.financiador.pk}/"
                self.assertIn(self.cliente(actor).get(url).status_code, (403, 404))
                respuesta = self.cliente(actor).patch(url, {"nombre": "Cambiado"}, format="json")
                self.assertIn(respuesta.status_code, (403, 404, 405), respuesta.content[:300])
                self.assertEqual(_instantanea(self.financiador), antes)
        self.assertEqual(APIClient().get("/api/financiadores/").status_code, 401)

    def test_f10_cobertura_del_hospital_de_la_otra_institucion_viene_vacia_o_se_niega(self):
        # Límite: no se arman reservas ni autorizaciones; la celda prueba que el
        # alcance (institución pedida contra el rol en ESA institución) no deja
        # pasar a quien no opera en ella. Las pruebas de dominio profundizan.
        celdas = [
            ("admin_a pide B", self.admin_a, self.inst_b),
            ("reportes A pide A", self.reportes_a, self.inst_a),
            ("admin B + reportes A pide A", self.cruz_b_rep_a, self.inst_a),
            ("admin A + configurador B pide B", self.cruz_a_conf_b, self.inst_b),
        ]
        for nombre, actor, institucion in celdas:
            for recurso in ("coberturas", "autorizaciones-cobertura"):
                with self.subTest(celda=nombre, recurso=recurso):
                    respuesta = self.cliente(actor).get(f"/api/{recurso}/?institucion={institucion.pk}")
                    self.assertIn(respuesta.status_code, (200, 403), respuesta.content[:300])
                    if respuesta.status_code == 200:
                        self.assertEqual(respuesta.json()["results"], [])
            with self.subTest(celda=nombre, recurso="coberturas/opciones"):
                respuesta = self.cliente(actor).get(f"/api/coberturas/opciones/?institucion={institucion.pk}")
                self.assertEqual(respuesta.status_code, 403, respuesta.content[:300])
        for recurso in ("coberturas", "autorizaciones-cobertura"):
            self.assertEqual(APIClient().get(f"/api/{recurso}/?institucion={self.inst_a.pk}").status_code, 401)


# P ---------------------------------------------------------------------------
class PortalContraRegistroAjenoTests(portal_tests.Base):
    """Una cuenta del portal con su paciente en A contra el paciente de B."""

    def setUp(self):
        super().setUp()
        self.inst_a = Institucion.objects.create(nombre="Hospital A sintético")
        self.inst_b = Institucion.objects.create(nombre="Hospital B sintético")
        autor = Usuario.objects.create_user("autor-portal-cob@example.test", "x", nombre="Autor")
        self.a = _mundo(self.inst_a, "A", autor)
        self.b = _mundo(self.inst_b, "B", autor)
        # Las cuentas son de dos pacientes distintos: sus documentos salen de `_mundo`.
        self.cuenta_p = self.validada("paciente-a-cob@correo.test", documento=self.a.ciudadano.documento)
        self.cuenta_q = self.validada("paciente-b-cob@correo.test", documento=self.b.ciudadano.documento)
        self.api_p = self.cliente(self.cuenta_p)
        self.api_q = self.cliente(self.cuenta_q)
        # Un homónimo en B con el documento de P y otra fecha de nacimiento: R1
        # lo descarta, porque es otra persona con el DNI mal tipeado.
        self.cuenta_p.fecha_nacimiento = date(1990, 5, 4)
        self.cuenta_p.save()
        self.a.ciudadano.fecha_nacimiento = date(1990, 5, 4)
        self.a.ciudadano.save()
        self.homonimo = Ciudadano.objects.create(
            institucion=self.inst_b, nombre="Homónimo", apellido="B", documento=self.a.ciudadano.documento,
            fecha_nacimiento=date(1970, 1, 1),
        )
        self.turno_homonimo = Turno.objects.create(
            agenda=self.b.agenda, ciudadano=self.homonimo, inicio=timezone.now() + timedelta(days=40), duracion_min=20,
        )
        self.llamado_q = ItemFila.objects.create(caso=self.b.caso, nodo=self.b.nodo, ticket="B-001", box=self.b.box,
                                                 llamado_at=timezone.now() - timedelta(minutes=2))

    def test_p1_los_turnos_de_una_cuenta_son_solo_los_de_su_paciente(self):
        for nombre, api, esperados, ajenos in (
            ("paciente de A", self.api_p, {self.a.turno.pk}, {self.b.turno.pk, self.turno_homonimo.pk}),
            ("paciente de B", self.api_q, {self.b.turno.pk}, {self.a.turno.pk, self.turno_homonimo.pk}),
        ):
            with self.subTest(cuenta=nombre):
                respuesta = api.get("/api/mi/turnos/")
                self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
                ids = {t["id"] for t in respuesta.json()["turnos"]}
                self.assertEqual(ids, esperados)
                self.assertFalse(ids & ajenos)

    def test_p2_confirmar_o_cancelar_el_turno_de_otro_paciente_responde_404_y_no_cambia_nada(self):
        celdas = [(self.api_p, self.b.turno), (self.api_p, self.turno_homonimo), (self.api_q, self.a.turno)]
        for api, turno in celdas:
            for accion in ("confirmar", "cancelar"):
                with self.subTest(turno=turno.pk, accion=accion):
                    antes = _instantanea(turno)
                    respuesta = api.post(f"/api/mi/turnos/{turno.pk}/{accion}/")
                    self.assertEqual(respuesta.status_code, 404, respuesta.content[:300])
                    self.assertEqual(respuesta.json()["codigo"], "no_encontrado")
                    self.assertEqual(_instantanea(turno), antes)

    def test_p3_control_confirmar_el_turno_propio_funciona(self):
        respuesta = self.api_p.post(f"/api/mi/turnos/{self.a.turno.pk}/confirmar/")
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        self.a.turno.refresh_from_db()
        self.assertEqual(self.a.turno.estado, Turno.Estado.CONFIRMADO)

    def test_p4_resultados_y_archivos_son_solo_del_paciente_de_la_cuenta(self):
        antes = AccesoClinico.objects.count()
        respuesta = self.api_p.get("/api/mi/resultados/")
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        self.assertEqual({e["id"] for e in respuesta.json()["resultados"]}, {self.a.estudio.pk})
        respuesta = self.api_q.get("/api/mi/resultados/")
        self.assertEqual({e["id"] for e in respuesta.json()["resultados"]}, {self.b.estudio.pk})
        for api, estudio in ((self.api_p, self.b.estudio), (self.api_q, self.a.estudio)):
            with self.subTest(estudio=estudio.pk):
                respuesta = api.get(f"/api/mi/resultados/{estudio.pk}/archivo/")
                self.assertEqual(respuesta.status_code, 404, respuesta.content[:300])
        self.assertEqual(AccesoClinico.objects.count(), antes)

    def test_p5_el_llamado_de_otro_paciente_no_se_muestra(self):
        respuesta = self.api_p.get("/api/mi/llamado/")
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json(), {"estado": "sin_fila"})
        respuesta = self.api_q.get("/api/mi/llamado/")
        self.assertEqual(respuesta.json()["estado"], "llamado")

    def test_p6_perfil_y_cobertura_no_traen_datos_del_otro_paciente(self):
        documento_ajeno = self.b.ciudadano.documento
        for ruta in ("perfil/", "cobertura/", "cuenta/"):
            with self.subTest(ruta=ruta):
                respuesta = self.api_p.get(f"/api/mi/{ruta}")
                self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
                texto = _texto(respuesta)
                self.assertNotIn(documento_ajeno, texto)
                self.assertNotIn(self.cuenta_q.email, texto)

    def test_p7_sin_sesion_o_sin_identidad_validada_no_hay_datos(self):
        for ruta in ("turnos/", "resultados/", "llamado/", "cobertura/", "perfil/", "cuenta/"):
            with self.subTest(ruta=ruta, caso="sin sesión"):
                self.assertEqual(APIClient().get(f"/api/mi/{ruta}").status_code, 401)
        sin_validar = self.cliente(self.cuenta("sin-validar-cob@correo.test"))
        for ruta in ("turnos/", "resultados/", "llamado/", "cobertura/", "perfil/"):
            with self.subTest(ruta=ruta, caso="sin identidad validada"):
                respuesta = sin_validar.get(f"/api/mi/{ruta}")
                self.assertEqual(respuesta.status_code, 403, respuesta.content[:300])
                self.assertEqual(respuesta.json()["codigo"], "identidad_sin_validar")

    def test_p8_una_sesion_institucional_no_abre_el_portal_y_el_token_del_portal_no_abre_la_api(self):
        admin = Usuario.objects.create_user("admin-portal-cob@example.test", "x", nombre="Admin")
        Membresia.objects.create(usuario=admin, institucion=self.inst_a, rol="admin")
        institucional = APIClient()
        institucional.force_authenticate(admin)
        for ruta in ("turnos/", "resultados/", "llamado/", "cobertura/", "perfil/"):
            with self.subTest(ruta=ruta, caso="institucional contra portal"):
                self.assertIn(institucional.get(f"/api/mi/{ruta}").status_code, (401, 403))
        rutas = ["/api/turnos/", "/api/estadias-cama/", "/api/traslados/", "/api/usuarios/", "/api/gastos/",
                 "/api/mis-tareas/", "/api/estado/", f"/api/puestos/{self.a.nodo.pk}/"]
        for ruta in rutas:
            with self.subTest(ruta=ruta, caso="portal contra institucional"):
                self.assertEqual(self.api_p.get(ruta).status_code, 401)
