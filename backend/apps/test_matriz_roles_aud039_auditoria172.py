"""AUD-039: PUT, actores con membresías cruzadas y roles dentro de una institución (#172).

Segunda parte de `test_matriz_adversarial_aud039_auditoria172`, que cubrió PATCH,
altas y acciones con un admin que solo pertenece a A. Acá van las celdas que
quedaron abiertas en el plan (`docs/plans/2026-10-19-matriz-permisos-172.md`):

- P1: PUT (actualización completa) y DELETE de objetos de B con un admin de A, y
  PUT de un objeto de A con la FK apuntada a B.
- P2: un actor con membresía en A y en B con roles distintos (admin en una,
  médico o reportes en la otra) que opera sobre los objetos de la otra
  institución. La capacidad debe evaluarse contra la institución del objeto, no
  contra la unión de sus membresías.
- P3: un rol de una sola institución contra los recursos que exigen otra
  capacidad (configuración, diseño, stock, turnos, plataforma).
- P4: configuración y stock de B desde A (listas, detalle y acciones de stock).

Una celda pasa solo si la respuesta es la esperada y la base queda igual. Datos
sintéticos. Las celdas que exponen una fuga real van como `expectedFailure` con
la descripción exacta, sin tocar el código de permisos.
"""
import unittest

from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import Membresia, Usuario
from apps.casos.models import EventoCaso, ValorCampo
from apps.farmacia.models import Deposito, Existencia, Insumo, Lote, Movimiento
from apps.instituciones.models import Area, Institucion
from apps.registros.models import ConsentimientoDatos, Receta
from apps.test_matriz_adversarial_aud039_auditoria172 import _instantanea, _mundo

# Recursos de configuración con su capacidad de escritura. `bloqueos-agenda`
# exige `turnos`, así que no entra donde se necesita una capacidad que el médico
# no tiene.
CONFIG = [
    ("areas", "area"), ("subareas", "subarea"), ("grupos", "grupo"), ("boxes", "box"),
    ("camas", "cama"), ("agendas", "agenda"), ("disponibilidades", "disponibilidad"),
    ("insumos", "insumo"), ("depositos", "deposito"),
]
DISENO = [
    ("formularios", "formulario"), ("campos", "campo"), ("flujos", "flujo"),
    ("versiones-flujo", "version"), ("nodos", "nodo"), ("conexiones", "conexion"),
]
STOCK = [("lotes", "lote")]
TURNOS = [("bloqueos-agenda", "bloqueo")]
RECURSOS = CONFIG + DISENO + STOCK + TURNOS


CLAVE = "00000000-0000-4000-8000-0000000000aa"


def _filas(respuesta):
    datos = respuesta.json()
    return datos["results"] if isinstance(datos, dict) and "results" in datos else datos


class _Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.inst_a = Institucion.objects.create(nombre="Hospital A sintético")
        cls.inst_b = Institucion.objects.create(nombre="Hospital B sintético")
        autor = Usuario.objects.create_user("autor-roles@example.test", "x", nombre="Autor")
        cls.a = _mundo(cls.inst_a, "A", autor)
        cls.b = _mundo(cls.inst_b, "B", autor)
        cls.admin_a = cls._usuario("admin-a-roles", (cls.inst_a, "admin"))
        cls.admin_b = cls._usuario("admin-b-roles", (cls.inst_b, "admin"))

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

    def cuerpo(self, usuario, recurso, objeto):
        """La representación actual del objeto: base de un PUT válido."""
        respuesta = self.cliente(usuario).get(f"/api/{recurso}/{objeto.pk}/")
        self.assertEqual(respuesta.status_code, 200, (recurso, respuesta.content[:200]))
        return respuesta.json()


# P1 -------------------------------------------------------------------------
class PutYDeleteAjenosTests(_Base):
    def test_p1_put_y_delete_de_objetos_de_b_con_un_admin_de_a_responden_404(self):
        api = self.cliente(self.admin_a)
        for recurso, clave in RECURSOS:
            objeto = getattr(self.b, clave)
            cuerpo = self.cuerpo(self.admin_b, recurso, objeto)
            for metodo in ("put", "delete"):
                with self.subTest(celda=f"{metodo.upper()} {recurso}"):
                    antes = _instantanea(objeto)
                    url = f"/api/{recurso}/{objeto.pk}/"
                    respuesta = api.put(url, cuerpo, format="json") if metodo == "put" else api.delete(url)
                    self.assertEqual(respuesta.status_code, 404, respuesta.content[:300])
                    self.assertEqual(_instantanea(objeto), antes)

    def test_p1_put_de_un_objeto_de_a_con_la_fk_hacia_b_no_cambia_la_fila(self):
        a, b = self.a, self.b
        api = self.cliente(self.admin_a)
        celdas = [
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
            ("conexiones", a.conexion, "origen", b.nodo.pk),
            ("agendas", a.agenda, "institucion", b.institucion.pk),
            ("disponibilidades", a.disponibilidad, "agenda", b.agenda.pk),
            ("bloqueos-agenda", a.bloqueo, "agenda", b.agenda.pk),
            ("insumos", a.insumo, "institucion", b.institucion.pk),
            ("depositos", a.deposito, "institucion", b.institucion.pk),
            ("lotes", a.lote, "insumo", b.insumo.pk),
            ("ciudadanos", a.ciudadano, "institucion", b.institucion.pk),
            ("historias-clinicas", a.historia, "ciudadano", b.ciudadano_libre.pk),
            ("entradas-historia", a.entrada, "historia", b.historia.pk),
            ("estudios", a.estudio, "historia", b.historia.pk),
        ]
        for recurso, objeto, campo, valor in celdas:
            with self.subTest(celda=f"PUT {recurso}.{campo}"):
                cuerpo = self.cuerpo(self.admin_a, recurso, objeto)
                cuerpo[campo] = valor
                antes = _instantanea(objeto)
                respuesta = api.put(f"/api/{recurso}/{objeto.pk}/", cuerpo, format="json")
                self.assertEqual(_instantanea(objeto), antes, "FUGA: el PUT cambió la fila de A")
                self.assertIn(respuesta.status_code, (200, 400, 403, 404, 405), respuesta.content[:300])

    def test_p1_put_con_los_mismos_datos_sigue_funcionando_para_un_admin_de_su_institucion(self):
        # Control: el PUT legítimo no quedó bloqueado por el endurecimiento.
        api = self.cliente(self.admin_a)
        cuerpo = self.cuerpo(self.admin_a, "areas", self.a.area)
        cuerpo["nombre"] = "Área A renombrada"
        respuesta = api.put(f"/api/areas/{self.a.area.pk}/", cuerpo, format="json")
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])
        self.a.area.refresh_from_db()
        self.assertEqual(self.a.area.nombre, "Área A renombrada")


# P2 -------------------------------------------------------------------------
class MembresiasCruzadasTests(_Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        # admin en A y médico en B; y al revés, reportes en A y admin en B.
        cls.dual = cls._usuario("dual-admin-a-medico-b", (cls.inst_a, "admin"), (cls.inst_b, "medico"))
        cls.dual_inv = cls._usuario("dual-reportes-a-admin-b", (cls.inst_a, "reportes"), (cls.inst_b, "admin"))

    def test_p2_admin_en_a_y_medico_en_b_no_configura_objetos_de_b(self):
        api = self.cliente(self.dual)
        for recurso, clave in RECURSOS:
            if recurso == "bloqueos-agenda":
                continue  # `turnos` sí lo tiene el médico de B
            objeto = getattr(self.b, clave)
            cuerpo = self.cuerpo(self.dual, recurso, objeto)
            url = f"/api/{recurso}/{objeto.pk}/"
            for metodo in ("put", "patch", "delete"):
                with self.subTest(celda=f"{metodo.upper()} {recurso} de B"):
                    antes = _instantanea(objeto)
                    if metodo == "delete":
                        respuesta = api.delete(url)
                    else:
                        respuesta = getattr(api, metodo)(url, cuerpo, format="json")
                    self.assertEqual(respuesta.status_code, 403, respuesta.content[:300])
                    self.assertEqual(_instantanea(objeto), antes)

    def test_p2_la_capacidad_de_a_si_funciona_en_a(self):
        # Control: el mismo actor sí configura A.
        respuesta = self.cliente(self.dual).patch(f"/api/areas/{self.a.area.pk}/", {"nombre": "A editada"},
                                                  format="json")
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])

    def test_p2_altas_de_configuracion_en_b_se_rechazan_y_en_a_se_aceptan(self):
        api = self.cliente(self.dual)
        antes = Area.objects.count()
        respuesta = api.post("/api/areas/", {"institucion": self.inst_b.pk, "nombre": "Intrusa"}, format="json")
        self.assertEqual(respuesta.status_code, 403, respuesta.content[:300])
        self.assertEqual(Area.objects.count(), antes)
        respuesta = api.post("/api/areas/", {"institucion": self.inst_a.pk, "nombre": "Legítima"}, format="json")
        self.assertEqual(respuesta.status_code, 201, respuesta.content[:300])

        celdas = [
            (Insumo, "insumos", {"institucion": self.inst_b.pk, "nombre": "X", "unidad": "u"}),
            (Deposito, "depositos", {"institucion": self.inst_b.pk, "nombre": "X"}),
            (Lote, "lotes", {"insumo": self.b.insumo.pk, "numero": "X"}),
        ]
        for modelo, recurso, cuerpo in celdas:
            with self.subTest(celda=f"POST {recurso} en B"):
                n = modelo.objects.count()
                respuesta = api.post(f"/api/{recurso}/", cuerpo, format="json")
                self.assertEqual(respuesta.status_code, 403, respuesta.content[:300])
                self.assertEqual(modelo.objects.count(), n)

    def test_p2_el_admin_de_a_no_se_promueve_en_b(self):
        # La membresía de B del actor es de médico; subirla a admin desde su sesión de admin de A.
        propia_b = Membresia.objects.get(usuario=self.dual, institucion=self.inst_b)
        antes = _instantanea(propia_b)
        api = self.cliente(self.dual)
        for metodo in ("patch", "put"):
            with self.subTest(metodo=metodo):
                cuerpo = {"rol": "admin", "areas": [], "activo": True}
                if metodo == "put":
                    cuerpo = self.cuerpo(self.dual, "membresias", propia_b) | {"rol": "admin"}
                respuesta = getattr(api, metodo)(f"/api/membresias/{propia_b.pk}/", cuerpo, format="json")
                self.assertEqual(respuesta.status_code, 403, respuesta.content[:300])
                self.assertEqual(_instantanea(propia_b), antes)

    def test_p2_membresias_de_b_no_se_crean_ni_se_editan_desde_el_rol_de_a(self):
        api = self.cliente(self.dual)
        nuevo = self._usuario("nuevo-p2", (self.inst_b, "medico"))
        otra = Membresia.objects.get(usuario=nuevo, institucion=self.inst_b)
        antes = _instantanea(otra)
        respuesta = api.patch(f"/api/membresias/{otra.pk}/", {"rol": "admin"}, format="json")
        self.assertEqual(respuesta.status_code, 403, respuesta.content[:300])
        self.assertEqual(_instantanea(otra), antes)
        # Alta de una membresía de B.
        sin_membresia = Usuario.objects.create_user("sin-m-p2@example.test", "x", nombre="Sin")
        respuesta = api.post("/api/membresias/", {"usuario": sin_membresia.pk, "institucion": self.inst_b.pk,
                                                  "rol": "admin"}, format="json")
        self.assertEqual(respuesta.status_code, 403, respuesta.content[:300])
        self.assertFalse(Membresia.objects.filter(usuario=sin_membresia).exists())

    def test_p2_stock_de_b_desde_el_rol_de_medico_de_b_se_rechaza(self):
        # El médico no tiene `farmacia_stock`; el admin de A sí en A. Acciones de stock sobre B.
        api = self.cliente(self.dual)
        b = self.b
        deposito_b2 = Deposito.objects.create(institucion=self.inst_b, nombre="Depósito B2")
        cuerpos = {
            "ingreso": {"deposito": b.deposito.pk, "insumo": b.insumo.pk, "lote": b.lote.pk, "cantidad": 5},
            "ajuste": {"deposito": b.deposito.pk, "insumo": b.insumo.pk, "lote": b.lote.pk, "contado": 9},
            "baja": {"deposito": b.deposito.pk, "insumo": b.insumo.pk, "lote": b.lote.pk, "cantidad": 1},
            "consumo": {"deposito": b.deposito.pk, "insumo": b.insumo.pk, "lote": b.lote.pk, "cantidad": 1},
            "transferencia": {"origen": b.deposito.pk, "destino": deposito_b2.pk, "insumo": b.insumo.pk,
                              "lote": b.lote.pk, "cantidad": 1},
        }
        Existencia.objects.create(deposito=b.deposito, insumo=b.insumo, lote=b.lote, cantidad=10)
        existencias = list(Existencia.objects.order_by("pk").values())
        for accion, cuerpo in cuerpos.items():
            with self.subTest(accion=accion):
                n = Movimiento.objects.count()
                respuesta = api.post(f"/api/movimientos-stock/{accion}/", {**cuerpo, "clave": CLAVE}, format="json")
                self.assertEqual(respuesta.status_code, 403, respuesta.content[:300])
                self.assertEqual(Movimiento.objects.count(), n)
                self.assertEqual(list(Existencia.objects.order_by("pk").values()), existencias)

    def test_p2_el_rol_inverso_funciona_solo_donde_tiene_la_capacidad(self):
        # reportes en A, admin en B: no escribe en A y sí en B.
        api = self.cliente(self.dual_inv)
        antes = _instantanea(self.a.area)
        respuesta = api.patch(f"/api/areas/{self.a.area.pk}/", {"nombre": "No"}, format="json")
        self.assertEqual(respuesta.status_code, 403, respuesta.content[:300])
        self.assertEqual(_instantanea(self.a.area), antes)
        respuesta = api.put(f"/api/areas/{self.a.area.pk}/", self.cuerpo(self.dual_inv, "areas", self.a.area),
                            format="json")
        self.assertEqual(respuesta.status_code, 403, respuesta.content[:300])
        self.assertEqual(_instantanea(self.a.area), antes)
        respuesta = api.patch(f"/api/areas/{self.b.area.pk}/", {"nombre": "Sí"}, format="json")
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:300])

    def _lista_sin_fuga(self, recurso, id_a, id_b):
        """reportes en A (sin capacidad clínica) y admin en B: la lista trae B y no A."""
        api = self.cliente(self.dual_inv)
        respuesta = api.get(f"/api/{recurso}/")
        self.assertEqual(respuesta.status_code, 200, respuesta.content[:200])
        ids = {fila["id"] for fila in _filas(respuesta)}
        self.assertIn(id_b, ids, "control: ve lo de B, donde es admin")
        self.assertNotIn(id_a, ids, f"FUGA: GET /api/{recurso}/ trae un registro de A, donde solo es reportes")
        # El detalle sí valida contra la institución del objeto.
        self.assertIn(api.get(f"/api/{recurso}/{id_a}/").status_code, (403, 404))

    def test_p2_lista_ciudadanos_no_revela_a_un_rol_sin_capacidad_en_esa_institucion(self):
        self._lista_sin_fuga("ciudadanos", self.a.ciudadano.pk, self.b.ciudadano.pk)

    # Fugas reales de la lista (hallazgo AUD-039): `CapacidadPermission` exige la
    # capacidad en ALGUNA membresía y el queryset se acota por la UNIÓN de las
    # instituciones del usuario. Quien es admin en B y reportes en A lista los
    # registros clínicos de A. Se dejan como `expectedFailure` hasta que se decida
    # el arreglo (permisos: no se toca desde esta prueba).
    @unittest.expectedFailure
    def test_p2_lista_casos_no_revela_a_un_rol_sin_capacidad_en_esa_institucion(self):
        self._lista_sin_fuga("casos", self.a.caso.pk, self.b.caso.pk)

    @unittest.expectedFailure
    def test_p2_lista_historias_no_revela_a_un_rol_sin_capacidad_en_esa_institucion(self):
        self._lista_sin_fuga("historias-clinicas", self.a.historia.pk, self.b.historia.pk)

    @unittest.expectedFailure
    def test_p2_lista_entradas_no_revela_a_un_rol_sin_capacidad_en_esa_institucion(self):
        self._lista_sin_fuga("entradas-historia", self.a.entrada.pk, self.b.entrada.pk)

    @unittest.expectedFailure
    def test_p2_lista_estudios_no_revela_a_un_rol_sin_capacidad_en_esa_institucion(self):
        self._lista_sin_fuga("estudios", self.a.estudio.pk, self.b.estudio.pk)

    def _extras(self):
        a, b = self.a, self.b
        return {
            "recetas": (Receta.objects.create(historia=a.historia, detalle="Receta A").pk,
                        Receta.objects.create(historia=b.historia, detalle="Receta B").pk),
            "consentimientos": (
                ConsentimientoDatos.objects.create(ciudadano=a.ciudadano, institucion=a.institucion,
                                                   otorgado=True, alcance="A").pk,
                ConsentimientoDatos.objects.create(ciudadano=b.ciudadano, institucion=b.institucion,
                                                   otorgado=True, alcance="B").pk),
            "valores-campo": (ValorCampo.objects.create(caso=a.caso, campo=a.campo, valor="a").pk,
                              ValorCampo.objects.create(caso=b.caso, campo=b.campo, valor="b").pk),
            "eventos-caso": (EventoCaso.objects.filter(caso=a.caso).first().pk,
                             EventoCaso.objects.filter(caso=b.caso).first().pk),
        }

    @unittest.expectedFailure
    def test_p2_lista_recetas_no_revela_a_un_rol_sin_capacidad_en_esa_institucion(self):
        self._lista_sin_fuga("recetas", *self._extras()["recetas"])

    @unittest.expectedFailure
    def test_p2_lista_consentimientos_no_revela_a_un_rol_sin_capacidad_en_esa_institucion(self):
        self._lista_sin_fuga("consentimientos", *self._extras()["consentimientos"])

    @unittest.expectedFailure
    def test_p2_lista_valores_no_revela_a_un_rol_sin_capacidad_en_esa_institucion(self):
        self._lista_sin_fuga("valores-campo", *self._extras()["valores-campo"])

    @unittest.expectedFailure
    def test_p2_lista_eventos_no_revela_a_un_rol_sin_capacidad_en_esa_institucion(self):
        self._lista_sin_fuga("eventos-caso", *self._extras()["eventos-caso"])


# P3 -------------------------------------------------------------------------
# Capacidad de escritura de cada recurso y roles que la tienen, escrito a mano
# desde `docs/roles` y no leído de `ROL_CAPACIDADES`: si alguien amplía un rol
# por error, esta tabla lo detecta.
ROLES = ("reportes", "auditor", "configurador", "jefe_area", "administrativo", "enfermeria", "medico")
PERMITE = {
    "config_institucional": set(),
    "diseno_flujos": {"configurador"},
    "farmacia_stock": {"jefe_area", "enfermeria"},
    "turnos": {"jefe_area", "administrativo", "enfermeria", "medico"},
}
RECURSO_POR_CAPACIDAD = {
    "config_institucional": [("areas", "area"), ("insumos", "insumo"), ("depositos", "deposito"),
                             ("agendas", "agenda"), ("camas", "cama")],
    "diseno_flujos": [("formularios", "formulario"), ("flujos", "flujo"), ("nodos", "nodo")],
    "farmacia_stock": [("lotes", "lote")],
    "turnos": [("bloqueos-agenda", "bloqueo")],
}
CAMPO_EDITABLE = {"areas": "nombre", "insumos": "nombre", "depositos": "nombre", "agendas": "nombre",
                  "camas": "nombre", "formularios": "titulo", "flujos": "titulo", "nodos": "titulo",
                  "lotes": "numero", "bloqueos-agenda": "motivo"}


class RolesDentroDeUnaInstitucionTests(_Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.por_rol = {rol: cls._usuario(f"{rol}-a-p3", (cls.inst_a, rol)) for rol in ROLES}

    def test_p3_cada_rol_escribe_solo_donde_tiene_la_capacidad(self):
        for rol in ROLES:
            api = self.cliente(self.por_rol[rol])
            for capacidad, recursos in RECURSO_POR_CAPACIDAD.items():
                permitido = rol in PERMITE[capacidad]
                for recurso, clave in recursos:
                    objeto = getattr(self.a, clave)
                    campo = CAMPO_EDITABLE[recurso]
                    url = f"/api/{recurso}/{objeto.pk}/"
                    with self.subTest(rol=rol, celda=f"PATCH {recurso}"):
                        antes = _instantanea(objeto)
                        respuesta = api.patch(url, {campo: f"cambio-{rol}"}, format="json")
                        if permitido:
                            self.assertEqual(respuesta.status_code, 200, respuesta.content[:200])
                        else:
                            self.assertEqual(respuesta.status_code, 403, respuesta.content[:200])
                            self.assertEqual(_instantanea(objeto), antes)
                    if permitido:
                        continue
                    with self.subTest(rol=rol, celda=f"PUT {recurso}"):
                        antes = _instantanea(objeto)
                        cuerpo = self.cuerpo(self.admin_a, recurso, objeto)
                        cuerpo[campo] = f"put-{rol}"
                        respuesta = api.put(url, cuerpo, format="json")
                        self.assertEqual(respuesta.status_code, 403, respuesta.content[:200])
                        self.assertEqual(_instantanea(objeto), antes)
                    with self.subTest(rol=rol, celda=f"DELETE {recurso}"):
                        antes = _instantanea(objeto)
                        respuesta = api.delete(url)
                        self.assertEqual(respuesta.status_code, 403, respuesta.content[:200])
                        self.assertEqual(_instantanea(objeto), antes)

    def test_p3_los_roles_internos_no_gobiernan_la_plataforma(self):
        # `instituciones` y `redes` exigen gobierno_plataforma, ningún rol de institución lo tiene.
        for rol in ("admin",) + ROLES:
            usuario = self.admin_a if rol == "admin" else self.por_rol[rol]
            api = self.cliente(usuario)
            with self.subTest(rol=rol, celda="PATCH institución propia"):
                antes = _instantanea(self.inst_a)
                respuesta = api.patch(f"/api/instituciones/{self.inst_a.pk}/", {"nombre": "Tomada"}, format="json")
                self.assertEqual(respuesta.status_code, 403, respuesta.content[:200])
                self.assertEqual(_instantanea(self.inst_a), antes)
            with self.subTest(rol=rol, celda="PUT institución propia"):
                cuerpo = self.cuerpo(usuario, "instituciones", self.inst_a) | {"nombre": "Tomada"}
                respuesta = api.put(f"/api/instituciones/{self.inst_a.pk}/", cuerpo, format="json")
                self.assertEqual(respuesta.status_code, 403, respuesta.content[:200])
                self.assertEqual(_instantanea(self.inst_a), antes)
            with self.subTest(rol=rol, celda="POST institución"):
                n = Institucion.objects.count()
                respuesta = api.post("/api/instituciones/", {"nombre": "Nueva"}, format="json")
                self.assertEqual(respuesta.status_code, 403, respuesta.content[:200])
                self.assertEqual(Institucion.objects.count(), n)
            with self.subTest(rol=rol, celda="POST red"):
                respuesta = api.post("/api/redes/", {"nombre": f"Red {rol}", "instituciones": [self.inst_a.pk]},
                                     format="json")
                self.assertEqual(respuesta.status_code, 403, respuesta.content[:200])

    def test_p3_solo_el_admin_gestiona_membresias_y_roles(self):
        objetivo = Membresia.objects.get(usuario=self.por_rol["medico"], institucion=self.inst_a)
        for rol in ROLES:
            api = self.cliente(self.por_rol[rol])
            propia = Membresia.objects.get(usuario=self.por_rol[rol], institucion=self.inst_a)
            with self.subTest(rol=rol, celda="PATCH propia rol=admin"):
                antes = _instantanea(propia)
                respuesta = api.patch(f"/api/membresias/{propia.pk}/", {"rol": "admin"}, format="json")
                self.assertEqual(respuesta.status_code, 403, respuesta.content[:200])
                self.assertEqual(_instantanea(propia), antes)
            with self.subTest(rol=rol, celda="PATCH ajena rol=admin"):
                antes = _instantanea(objetivo)
                respuesta = api.patch(f"/api/membresias/{objetivo.pk}/", {"rol": "admin"}, format="json")
                self.assertEqual(respuesta.status_code, 403, respuesta.content[:200])
                self.assertEqual(_instantanea(objetivo), antes)
            with self.subTest(rol=rol, celda="POST membresía admin"):
                nuevo = Usuario.objects.create_user(f"nuevo-{rol}-p3@example.test", "x", nombre="N")
                respuesta = api.post("/api/membresias/", {"usuario": nuevo.pk, "institucion": self.inst_a.pk,
                                                          "rol": "admin"}, format="json")
                self.assertEqual(respuesta.status_code, 403, respuesta.content[:200])
                self.assertFalse(Membresia.objects.filter(usuario=nuevo).exists())

    def test_p3_el_admin_no_asigna_roles_estatales(self):
        api = self.cliente(self.admin_a)
        objetivo = Membresia.objects.get(usuario=self.por_rol["medico"], institucion=self.inst_a)
        for rol in ("plataforma", "auditor"):
            with self.subTest(rol=rol, celda="PATCH"):
                antes = _instantanea(objetivo)
                respuesta = api.patch(f"/api/membresias/{objetivo.pk}/", {"rol": rol}, format="json")
                self.assertEqual(respuesta.status_code, 400, respuesta.content[:200])
                self.assertEqual(_instantanea(objetivo), antes)
            with self.subTest(rol=rol, celda="POST"):
                nuevo = Usuario.objects.create_user(f"estatal-{rol}-p3@example.test", "x", nombre="E")
                respuesta = api.post("/api/membresias/", {"usuario": nuevo.pk, "institucion": self.inst_a.pk,
                                                          "rol": rol}, format="json")
                self.assertEqual(respuesta.status_code, 400, respuesta.content[:200])
                self.assertFalse(Membresia.objects.filter(usuario=nuevo).exists())

    def test_p3_los_campos_de_identidad_no_se_escriben_desde_la_api(self):
        # Ni siquiera el admin cambia is_superuser / is_staff / is_active por la API.
        api = self.cliente(self.admin_a)
        objetivo = self.por_rol["medico"]
        for campo, valor in (("is_superuser", True), ("is_staff", True), ("is_active", False)):
            with self.subTest(campo=campo):
                antes = _instantanea(objetivo)
                respuesta = api.patch(f"/api/usuarios/{objetivo.pk}/", {campo: valor}, format="json")
                self.assertEqual(respuesta.status_code, 400, respuesta.content[:200])
                self.assertEqual(_instantanea(objetivo), antes)
        # Y el médico no escribe usuarios en absoluto.
        medico = self.cliente(objetivo)
        antes = _instantanea(self.admin_a)
        respuesta = medico.patch(f"/api/usuarios/{self.admin_a.pk}/", {"nombre": "Pisado"}, format="json")
        self.assertIn(respuesta.status_code, (403, 404), respuesta.content[:200])
        self.assertEqual(_instantanea(self.admin_a), antes)

    def test_p3_stock_los_roles_sin_farmacia_stock_no_mueven_el_stock(self):
        a = self.a
        Existencia.objects.create(deposito=a.deposito, insumo=a.insumo, lote=a.lote, cantidad=10)
        existencias = list(Existencia.objects.order_by("pk").values())
        cuerpo = {"deposito": a.deposito.pk, "insumo": a.insumo.pk, "lote": a.lote.pk, "cantidad": 1,
                  "motivo": "vencido", "clave": CLAVE}
        for rol in ROLES:
            if rol in PERMITE["farmacia_stock"]:
                continue
            with self.subTest(rol=rol):
                n = Movimiento.objects.count()
                respuesta = self.cliente(self.por_rol[rol]).post("/api/movimientos-stock/baja/", cuerpo,
                                                                 format="json")
                self.assertEqual(respuesta.status_code, 403, respuesta.content[:200])
                self.assertEqual(Movimiento.objects.count(), n)
                self.assertEqual(list(Existencia.objects.order_by("pk").values()), existencias)
        # Control: enfermería sí.
        respuesta = self.cliente(self.por_rol["enfermeria"]).post("/api/movimientos-stock/baja/", cuerpo,
                                                                  format="json")
        self.assertEqual(respuesta.status_code, 201, respuesta.content[:200])


# P4 -------------------------------------------------------------------------
class ConfiguracionYStockDeBTests(_Base):
    def setUp(self):
        self.api = self.cliente(self.admin_a)
        b = self.b
        self.existencia_b = Existencia.objects.create(deposito=b.deposito, insumo=b.insumo, lote=b.lote,
                                                      cantidad=10)
        self.deposito_b2 = Deposito.objects.create(institucion=self.inst_b, nombre="Depósito B2")
        self.existencia_a = Existencia.objects.create(deposito=self.a.deposito, insumo=self.a.insumo,
                                                      lote=self.a.lote, cantidad=3)

    def ids(self, url):
        respuesta = self.api.get(url)
        self.assertEqual(respuesta.status_code, 200, url)
        return {fila["id"] for fila in _filas(respuesta)}

    def test_p4_listas_y_detalles_de_configuracion_y_stock_de_b_no_se_ven(self):
        recursos = [
            ("instituciones", self.inst_b, self.inst_a), ("areas", self.b.area, self.a.area),
            ("subareas", self.b.subarea, self.a.subarea), ("grupos", self.b.grupo, self.a.grupo),
            ("boxes", self.b.box, self.a.box), ("camas", self.b.cama, self.a.cama),
            ("formularios", self.b.formulario, self.a.formulario), ("campos", self.b.campo, self.a.campo),
            ("flujos", self.b.flujo, self.a.flujo), ("versiones-flujo", self.b.version, self.a.version),
            ("nodos", self.b.nodo, self.a.nodo), ("conexiones", self.b.conexion, self.a.conexion),
            ("disponibilidades", self.b.disponibilidad, self.a.disponibilidad),
            ("bloqueos-agenda", self.b.bloqueo, self.a.bloqueo),
            ("insumos", self.b.insumo, self.a.insumo), ("depositos", self.b.deposito, self.a.deposito),
            ("lotes", self.b.lote, self.a.lote), ("stock", self.existencia_b, self.existencia_a),
        ]
        for recurso, ajeno, propio in recursos:
            with self.subTest(celda=recurso):
                ids = self.ids(f"/api/{recurso}/")
                self.assertNotIn(ajeno.pk, ids, "FUGA: la lista trae un objeto de B")
                self.assertIn(propio.pk, ids, "control: ve lo propio")
                self.assertEqual(self.api.get(f"/api/{recurso}/{ajeno.pk}/").status_code, 404)

    def test_p4_filtros_por_institucion_de_b_no_amplian_el_alcance(self):
        celdas = [
            ("areas", "institucion"), ("insumos", "institucion"), ("depositos", "institucion"),
            ("stock", "deposito__institucion"), ("movimientos-stock", "insumo__institucion"),
            ("agendas", "institucion"), ("formularios", "institucion"), ("flujos", "institucion"),
        ]
        for recurso, filtro in celdas:
            with self.subTest(celda=f"{recurso}?{filtro}=B"):
                respuesta = self.api.get(f"/api/{recurso}/", {filtro: self.inst_b.pk})
                self.assertEqual(respuesta.status_code, 200, respuesta.content[:200])
                self.assertEqual(_filas(respuesta), [])

    def test_p4_estadias_y_acciones_de_detalle_de_configuracion_de_b(self):
        antes_box, antes_cama = _instantanea(self.b.box), _instantanea(self.b.cama)
        celdas = [
            ("post", f"/api/boxes/{self.b.box.pk}/ocupar/", {}),
            ("post", f"/api/boxes/{self.b.box.pk}/liberar/", {}),
            ("post", f"/api/camas/{self.b.cama.pk}/estado/", {"estado": "bloqueada", "motivo": "x"}),
            ("get", f"/api/areas/{self.b.area.pk}/tablero/", None),
            ("post", f"/api/versiones-flujo/{self.b.version.pk}/publicar/", {}),
            ("post", f"/api/versiones-flujo/{self.b.version.pk}/archivar/", {}),
            ("post", f"/api/versiones-flujo/{self.b.version.pk}/nueva-version/", {}),
            ("get", f"/api/versiones-flujo/{self.b.version.pk}/validar/", None),
            ("post", f"/api/formularios/{self.b.formulario.pk}/duplicar/", {}),
            ("post", f"/api/formularios/{self.b.formulario.pk}/reordenar/", {"orden": []}),
            ("get", f"/api/formularios/{self.b.formulario.pk}/usos/", None),
            ("post", f"/api/flujos/{self.b.flujo.pk}/duplicar/", {}),
            ("get", f"/api/flujos/{self.b.flujo.pk}/mapa/", None),
            ("get", f"/api/instituciones/{self.inst_b.pk}/tablero/", None),
            ("get", f"/api/instituciones/{self.inst_b.pk}/metricas/", None),
            ("get", f"/api/instituciones/{self.inst_b.pk}/puesta-en-marcha/", None),
            ("post", f"/api/instituciones/{self.inst_b.pk}/reset-escuela/", {}),
        ]
        n_flujos, n_forms = self.a.flujo.__class__.objects.count(), self.b.formulario.__class__.objects.count()
        for metodo, url, cuerpo in celdas:
            with self.subTest(celda=f"{metodo.upper()} {url}"):
                respuesta = (self.api.get(url) if metodo == "get" else self.api.post(url, cuerpo, format="json"))
                self.assertIn(respuesta.status_code, (403, 404), respuesta.content[:300])
        self.assertEqual(_instantanea(self.b.box), antes_box)
        self.assertEqual(_instantanea(self.b.cama), antes_cama)
        self.assertEqual(self.a.flujo.__class__.objects.count(), n_flujos)
        self.assertEqual(self.b.formulario.__class__.objects.count(), n_forms)

    def test_p4_stock_de_b_desde_a_con_todas_las_acciones(self):
        b, a = self.b, self.a
        cuerpos = [
            ("ingreso", {"deposito": b.deposito.pk, "insumo": b.insumo.pk, "lote": b.lote.pk, "cantidad": 5}),
            ("ajuste", {"deposito": b.deposito.pk, "insumo": b.insumo.pk, "lote": b.lote.pk, "contado": 99}),
            ("baja", {"deposito": b.deposito.pk, "insumo": b.insumo.pk, "lote": b.lote.pk, "cantidad": 1}),
            ("consumo", {"deposito": b.deposito.pk, "insumo": b.insumo.pk, "lote": b.lote.pk, "cantidad": 1,
                         "caso": b.caso.pk}),
            ("transferencia", {"origen": b.deposito.pk, "destino": self.deposito_b2.pk, "insumo": b.insumo.pk,
                               "lote": b.lote.pk, "cantidad": 1}),
            # Mezclas: insumo de B con depósito de A y al revés.
            ("ingreso", {"deposito": a.deposito.pk, "insumo": b.insumo.pk, "lote": b.lote.pk, "cantidad": 5}),
            ("ingreso", {"deposito": b.deposito.pk, "insumo": a.insumo.pk, "lote": a.lote.pk, "cantidad": 5}),
            ("transferencia", {"origen": a.deposito.pk, "destino": b.deposito.pk, "insumo": a.insumo.pk,
                               "lote": a.lote.pk, "cantidad": 1}),
            ("consumo", {"deposito": a.deposito.pk, "insumo": a.insumo.pk, "lote": a.lote.pk, "cantidad": 1,
                         "caso": b.caso.pk}),
        ]
        existencias = list(Existencia.objects.order_by("pk").values())
        for i, (accion, cuerpo) in enumerate(cuerpos):
            with self.subTest(celda=f"{i} {accion}"):
                n = Movimiento.objects.count()
                respuesta = self.api.post(f"/api/movimientos-stock/{accion}/", {**cuerpo, "clave": CLAVE}, format="json")
                self.assertIn(respuesta.status_code, (400, 403, 404), respuesta.content[:300])
                self.assertNotIn("clave", respuesta.content.decode()[:80], "rechazo por la clave, no por el alcance")
                self.assertEqual(Movimiento.objects.count(), n)
                self.assertEqual(list(Existencia.objects.order_by("pk").values()), existencias)

    def test_p4_trazar_lote_y_pedidos_de_b(self):
        respuesta = self.api.get("/api/movimientos-stock/trazar-lote/", {"lote": self.b.lote.pk})
        self.assertIn(respuesta.status_code, (400, 403, 404), respuesta.content[:300])
        self.assertNotIn("pacientes", respuesta.json() if respuesta.status_code == 200 else {})
        respuesta = self.api.get("/api/pedidos-stock/")
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(_filas(respuesta), [])

    def test_p4_stock_es_de_solo_lectura(self):
        # `stock` no admite escritura: ni PUT, ni PATCH, ni DELETE, ni POST, tampoco sobre lo propio.
        for objeto in (self.existencia_a, self.existencia_b):
            antes = _instantanea(objeto)
            for metodo in ("put", "patch", "delete"):
                with self.subTest(celda=f"{metodo.upper()} stock/{objeto.pk}"):
                    respuesta = getattr(self.api, metodo)(f"/api/stock/{objeto.pk}/", {"cantidad": 9999}, format="json")
                    self.assertIn(respuesta.status_code, (404, 405), respuesta.content[:200])
                    self.assertEqual(_instantanea(objeto), antes)
        n = Existencia.objects.count()
        respuesta = self.api.post("/api/stock/", {"deposito": self.b.deposito.pk, "insumo": self.b.insumo.pk,
                                                  "cantidad": 9}, format="json")
        self.assertIn(respuesta.status_code, (403, 405))
        self.assertEqual(Existencia.objects.count(), n)

    def test_p4_redes_solo_las_de_mi_institucion_y_sin_escritura(self):
        from apps.red.models import Red

        propia = Red.objects.create(nombre="Red de A")
        propia.instituciones.add(self.inst_a)
        ajena = Red.objects.create(nombre="Red de B")
        ajena.instituciones.add(self.inst_b)
        ids = self.ids("/api/redes/")
        self.assertIn(propia.pk, ids)
        self.assertNotIn(ajena.pk, ids)
        for objeto in (propia, ajena):
            antes = _instantanea(objeto)
            url = f"/api/redes/{objeto.pk}/"
            for metodo, cuerpo in (("put", {"nombre": "Tomada", "instituciones": [self.inst_a.pk]}),
                                   ("patch", {"nombre": "Tomada"}), ("delete", None)):
                with self.subTest(celda=f"{metodo.upper()} {objeto.nombre}"):
                    respuesta = getattr(self.api, metodo)(url, *( [cuerpo] if cuerpo else []), format="json") \
                        if metodo != "delete" else self.api.delete(url)
                    self.assertIn(respuesta.status_code, (403, 404), respuesta.content[:200])
                    self.assertEqual(_instantanea(objeto), antes)
