"""#32: tomar un caso es atómico y no reemplaza a quien ya lo tiene.

«Tomar» es para casos sin asignar. Cambiar de dueño un caso ya asignado es
reasignar, y eso es exclusivo del jefe del área (`asignar`). Antes, la API
directa dejaba que cualquier integrante del grupo pisara al asignado, y dos
tomas simultáneas dejaban dos eventos «Caso tomado» y ganaba el último.
"""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, BrokenBarrierError
from unittest import skipUnless
from unittest.mock import patch

from django.db import connection, connections
from django.test import TransactionTestCase
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import Membresia, Usuario
from apps.casos import motor
from apps.casos.models import Caso, EventoCaso
from apps.flujos.models import Flujo, Nodo, VersionFlujo
from apps.instituciones.models import Area, Institucion
from apps.registros.models import Ciudadano


def _escenario(prefijo=""):
    inst = Institucion.objects.create(nombre=f"Hospital toma{prefijo}", tipo="Hospital")
    area = Area.objects.create(institucion=inst, nombre="Guardia")
    flujo = Flujo.objects.create(institucion=inst, area=area, titulo="F")
    ver = VersionFlujo.objects.create(flujo=flujo, numero=1, estado=VersionFlujo.Estado.PUBLICADA)
    nodo = Nodo.objects.create(version=ver, tipo=Nodo.Tipo.ATENCION, titulo="Atención")

    def miembro(email, rol):
        u = Usuario.objects.create_user(email=f"{prefijo}{email}", password="x", nombre=email.split("@")[0])
        m = Membresia.objects.create(usuario=u, institucion=inst, rol=rol)
        m.areas.add(area)
        return u

    R = Membresia.Rol
    usuarios = {
        "jefe": miembro("jefe@toma.local", R.JEFE_AREA),
        "adm": miembro("adm@toma.local", R.ADMINISTRATIVO),
        "med": miembro("med@toma.local", R.MEDICO),
    }
    ciudadano = Ciudadano.objects.create(institucion=inst, nombre="P", documento="32")
    caso = Caso.objects.create(institucion=inst, version=ver, ciudadano=ciudadano,
                               nodo_actual=nodo, area_actual=area)
    return caso, usuarios


def _tomados(caso):
    return EventoCaso.objects.filter(caso=caso, titulo="Caso tomado").count()


class TomaDirectaTests(APITestCase):
    def setUp(self):
        self.caso, u = _escenario()
        self.jefe, self.adm, self.med = u["jefe"], u["adm"], u["med"]

    def tomar(self, usuario):
        self.client.force_authenticate(usuario)
        return self.client.post(f"/api/casos/{self.caso.id}/tomar/")

    def test_tomar_un_caso_libre_lo_asigna_y_registra_un_evento(self):
        r = self.tomar(self.adm)
        self.assertEqual(r.status_code, 200)
        self.caso.refresh_from_db()
        self.assertEqual(self.caso.asignado_a_id, self.adm.id)
        self.assertEqual(_tomados(self.caso), 1)

    def test_otro_operador_no_puede_tomar_un_caso_asignado(self):
        self.assertEqual(self.tomar(self.adm).status_code, 200)

        r = self.tomar(self.med)

        self.assertEqual(r.status_code, 409)
        self.assertIn("ya está asignado", r.data["detail"])
        self.assertIn("jefe del área", r.data["detail"])
        self.caso.refresh_from_db()
        self.assertEqual(self.caso.asignado_a_id, self.adm.id)
        self.assertEqual(_tomados(self.caso), 1)

    def test_el_jefe_tampoco_reasigna_por_tomar(self):
        """Reasignar tiene su propio camino y su propio evento; tomar no lo es."""
        self.tomar(self.adm)
        self.assertEqual(self.tomar(self.jefe).status_code, 409)
        self.caso.refresh_from_db()
        self.assertEqual(self.caso.asignado_a_id, self.adm.id)

    def test_volver_a_tomar_el_propio_caso_es_idempotente(self):
        self.tomar(self.adm)
        r = self.tomar(self.adm)
        self.assertEqual(r.status_code, 200)
        self.caso.refresh_from_db()
        self.assertEqual(self.caso.asignado_a_id, self.adm.id)
        self.assertEqual(_tomados(self.caso), 1)

    def test_asignar_sigue_siendo_el_camino_para_reasignar(self):
        self.tomar(self.adm)
        self.client.force_authenticate(self.jefe)
        r = self.client.post(f"/api/casos/{self.caso.id}/asignar/", {"usuario_id": self.med.id})
        self.assertEqual(r.status_code, 200)
        self.caso.refresh_from_db()
        self.assertEqual(self.caso.asignado_a_id, self.med.id)
        self.assertEqual(EventoCaso.objects.filter(caso=self.caso, titulo="Reasignado").count(), 1)
        # Y el anterior dueño no lo recupera tomando.
        self.assertEqual(self.tomar(self.adm).status_code, 409)


@skipUnless(connection.vendor == "postgresql", "Requiere dos conexiones PostgreSQL")
class TomaConcurrenteTests(TransactionTestCase):
    """Dos operadores tocan «Tomar» sobre el mismo caso a la vez."""

    def setUp(self):
        self.caso, u = _escenario("pg-")
        self.adm, self.med = u["adm"], u["med"]

    def test_dos_tomas_simultaneas_dejan_un_solo_dueno_y_un_evento(self):
        inicio = Barrier(2, timeout=5)
        # Dentro de la transacción, el primero que asigna espera al otro. Si la
        # toma bloquea la fila del caso, el segundo no llega nunca: la barrera
        # vence y el primero confirma. Sin bloqueo, ambos llegan y ambos asignan.
        adentro = Barrier(2, timeout=2)
        original = motor._registrar

        def registrar_esperando(*args, **kwargs):
            evento = original(*args, **kwargs)
            try:
                adentro.wait()
            except BrokenBarrierError:
                pass
            return evento

        def tomar(usuario):
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SET lock_timeout = '6s'")
                    cursor.execute("SET statement_timeout = '9s'")
                cliente = APIClient()
                cliente.force_authenticate(usuario)
                inicio.wait()
                return cliente.post(f"/api/casos/{self.caso.id}/tomar/").status_code
            finally:
                connections.close_all()

        with patch.object(motor, "_registrar", registrar_esperando):
            with ThreadPoolExecutor(max_workers=2) as pool:
                a = pool.submit(tomar, self.adm)
                b = pool.submit(tomar, self.med)
                codigos = sorted([a.result(timeout=20), b.result(timeout=20)])

        self.assertEqual(codigos, [200, 409])
        self.caso.refresh_from_db()
        self.assertIn(self.caso.asignado_a_id, {self.adm.id, self.med.id})
        self.assertEqual(_tomados(self.caso), 1)
        evento = EventoCaso.objects.get(caso=self.caso, titulo="Caso tomado")
        self.assertEqual(evento.autor_id, self.caso.asignado_a_id)
