"""#6: contención real por la API pública (camas y llamado desde un box).

Cada carrera arma dos hilos con un `APIClient` cada uno, los hace entrar a la
transacción a la vez (Barrier, sin dormir) y comprueba tres cosas: queda UN
solo efecto válido, el segundo actor recibe un 4xx manejable (nunca un 500) y
el rastro (eventos / estadías) tiene exactamente una entrada.
"""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, BrokenBarrierError
from unittest import expectedFailure, skipUnless
from unittest.mock import patch

from django.db import connection, connections
from django.test import TransactionTestCase
from rest_framework.test import APIClient

from apps.accounts.models import Usuario
from apps.flujos.models import Conexion, Flujo, Nodo, VersionFlujo
from apps.instituciones.models import Area, Box, Cama, EstadiaCama, Institucion, Subarea
from apps.registros.models import Ciudadano

from . import motor
from .models import Caso, EventoCaso, ItemFila


def _en_hilo(fn):
    """Corre `fn` en un hilo con timeouts de base y cierra sus conexiones."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SET lock_timeout = '6s'")
            cursor.execute("SET statement_timeout = '9s'")
        return fn()
    finally:
        connections.close_all()


def _entrar_juntos(modulo, nombre):
    """Parchea `modulo.nombre` para que dos hilos lleguen juntos a la llamada.

    La barrera va ANTES de la función original: los dos ya están dentro de su
    transacción y todavía ninguno tomó el candado. Si el candado serializa, el
    segundo hilo no llega a la barrera y ésta vence (se tolera): el primero
    continúa. Sin candado, ambos pasan juntos y el defecto se manifiesta.
    """
    original = getattr(modulo, nombre)
    barrera = Barrier(2, timeout=2)

    def esperando(*args, **kwargs):
        try:
            barrera.wait()
        except BrokenBarrierError:
            pass
        return original(*args, **kwargs)

    return patch.object(modulo, nombre, esperando)


def _correr_dos(a, b):
    inicio = Barrier(2, timeout=5)

    def envolver(fn):
        def correr():
            inicio.wait()
            return fn()
        return lambda: _en_hilo(correr)

    with ThreadPoolExecutor(max_workers=2) as pool:
        x = pool.submit(envolver(a))
        y = pool.submit(envolver(b))
        return x.result(timeout=20), y.result(timeout=20)


@skipUnless(connection.vendor == "postgresql", "Requiere conexiones PostgreSQL reales")
class CamasContencionIssue6Tests(TransactionTestCase):
    """Dos operadores internan en la misma cama, o al mismo caso en dos camas."""

    def setUp(self):
        self.op1 = Usuario.objects.create_superuser("op1-cama6@salud.local", "x", nombre="Op1")
        self.op2 = Usuario.objects.create_superuser("op2-cama6@salud.local", "x", nombre="Op2")
        self.inst = Institucion.objects.create(nombre="Hospital contención camas")
        self.area = Area.objects.create(institucion=self.inst, nombre="Internación")
        self.sala = Subarea.objects.create(area=self.area, nombre="Clínica médica")
        flujo = Flujo.objects.create(institucion=self.inst, area=self.area, titulo="Internación")
        self.ver = VersionFlujo.objects.create(flujo=flujo, numero=1)
        ini = Nodo.objects.create(version=self.ver, tipo=Nodo.Tipo.INICIO, titulo="Inicio")
        nodo_cama = Nodo.objects.create(
            version=self.ver, tipo=Nodo.Tipo.CAMA, titulo="Asignar cama",
            config={"sector": self.sala.id},
        )
        evol = Nodo.objects.create(version=self.ver, tipo=Nodo.Tipo.ATENCION, titulo="Evolución")
        Conexion.objects.create(version=self.ver, origen=ini, destino=nodo_cama)
        Conexion.objects.create(version=self.ver, origen=nodo_cama, destino=evol)
        self.c1 = Cama.objects.create(area=self.area, subarea=self.sala, nombre="101-A")
        self.c2 = Cama.objects.create(area=self.area, subarea=self.sala, nombre="101-B")

    def _caso(self, nombre):
        c = Ciudadano.objects.create(institucion=self.inst, nombre=nombre, apellido="T")
        caso = Caso.objects.create(institucion=self.inst, version=self.ver, ciudadano=c)
        motor.iniciar(caso, autor=self.op1)
        caso.refresh_from_db()
        return caso

    def _internar(self, usuario, caso, cama):
        def correr():
            cliente = APIClient()
            cliente.force_authenticate(usuario)
            r = cliente.post(f"/api/casos/{caso.id}/cama/", {"cama_id": cama.id}, format="json")
            return r.status_code, getattr(r, "data", None)
        return correr

    def _internados(self, caso=None):
        qs = EventoCaso.objects.filter(titulo__startswith="Internado en cama")
        return qs.filter(caso=caso).count() if caso else qs.count()

    def test_dos_operadores_por_una_cama_dejan_una_estadia_y_un_evento(self):
        a, b = self._caso("Ana"), self._caso("Beto")
        with _entrar_juntos(motor, "_bloquear_caso"):
            (c1, d1), (c2, d2) = _correr_dos(
                self._internar(self.op1, a, self.c1), self._internar(self.op2, b, self.c1)
            )
        self.assertEqual(sorted([c1, c2]), [200, 400], (d1, d2))
        perdedor = d1 if c1 == 400 else d2
        self.assertIn("no está libre", perdedor["detail"])
        self.c1.refresh_from_db()
        self.assertEqual(self.c1.estado, Cama.Estado.OCUPADA)
        abiertas = EstadiaCama.objects.filter(cama=self.c1, hasta__isnull=True)
        self.assertEqual(abiertas.count(), 1)
        self.assertEqual(self.c1.caso_id, abiertas.get().caso_id)
        self.assertEqual(EstadiaCama.objects.count(), 1)
        self.assertEqual(self._internados(), 1)

    def test_dos_camas_para_el_mismo_caso_dejan_una_sola_internacion(self):
        caso = self._caso("Ana")
        with _entrar_juntos(motor, "_bloquear_caso"):
            (c1, d1), (c2, d2) = _correr_dos(
                self._internar(self.op1, caso, self.c1), self._internar(self.op2, caso, self.c2)
            )
        self.assertEqual(sorted([c1, c2]), [200, 400], (d1, d2))
        perdedor = d1 if c1 == 400 else d2
        self.assertIn("ya está internado", perdedor["detail"])
        self.assertEqual(EstadiaCama.objects.filter(caso=caso, hasta__isnull=True).count(), 1)
        self.assertEqual(Cama.objects.filter(caso=caso, estado=Cama.Estado.OCUPADA).count(), 1)
        self.assertEqual(Cama.objects.filter(estado=Cama.Estado.LIBRE).count(), 1)
        self.assertEqual(self._internados(caso), 1)


@skipUnless(connection.vendor == "postgresql", "Requiere conexiones PostgreSQL reales")
class LlamadoBoxContencionIssue6Tests(TransactionTestCase):
    """Dos boxes llaman al mismo paciente, o al mismo box dos pacientes."""

    def setUp(self):
        self.op1 = Usuario.objects.create_superuser("op1-box6@salud.local", "x", nombre="Op1")
        self.op2 = Usuario.objects.create_superuser("op2-box6@salud.local", "x", nombre="Op2")
        self.inst = Institucion.objects.create(nombre="Hospital contención boxes")
        self.area = Area.objects.create(institucion=self.inst, nombre="Guardia")
        self.box1 = Box.objects.create(area=self.area, nombre="Box 1")
        self.box2 = Box.objects.create(area=self.area, nombre="Box 2")
        flujo = Flujo.objects.create(institucion=self.inst, area=self.area, titulo="Guardia")
        self.ver = VersionFlujo.objects.create(flujo=flujo, numero=1, estado=VersionFlujo.Estado.PUBLICADA)
        self.nodo = Nodo.objects.create(
            version=self.ver, tipo=Nodo.Tipo.ATENCION, titulo="Consultorio", config={"con_fila": True}
        )

    def _encolar(self, nombre):
        c = Ciudadano.objects.create(institucion=self.inst, nombre=nombre, apellido="T")
        caso = Caso.objects.create(
            institucion=self.inst, version=self.ver, ciudadano=c,
            nodo_actual=self.nodo, area_actual=self.area,
        )
        item = ItemFila.objects.create(caso=caso, nodo=self.nodo, orden=motor._proximo_orden(self.nodo))
        return caso, item

    def _llamar(self, usuario, caso, box):
        def correr():
            cliente = APIClient()
            cliente.force_authenticate(usuario)
            r = cliente.post(f"/api/casos/{caso.id}/llamar/", {"box_id": box.id}, format="json")
            return r.status_code, getattr(r, "data", None)
        return correr

    def _llamados(self, caso=None):
        qs = EventoCaso.objects.filter(titulo__startswith="Llamado")
        return qs.filter(caso=caso).count() if caso else qs.count()

    def test_dos_boxes_por_el_mismo_paciente_dejan_un_box_y_un_llamado(self):
        caso, item = self._encolar("Ana")
        with _entrar_juntos(motor, "llamar"):
            (c1, d1), (c2, d2) = _correr_dos(
                self._llamar(self.op1, caso, self.box1), self._llamar(self.op2, caso, self.box2)
            )
        self.assertEqual(sorted([c1, c2]), [200, 400], (d1, d2))
        perdedor = d1 if c1 == 400 else d2
        self.assertIn("Ya lo llamaron", perdedor["detail"])
        ganador = self.box1 if c1 == 200 else self.box2
        item.refresh_from_db()
        self.assertEqual(item.box_id, ganador.id)
        self.assertEqual(item.veces_llamado, 1)
        self.assertEqual(self._llamados(caso), 1)
        caso.refresh_from_db()
        self.assertEqual(caso.asignado_a_id, (self.op1 if c1 == 200 else self.op2).id)

    # DEFECTO REAL (#6), pendiente: `motor.llamar` valida «un consultorio, un
    # paciente» con un SELECT sin candado sobre `ItemFila(box=...)`. Dos llamados
    # de pacientes DISTINTOS al mismo box bloquean items distintos, ninguno ve el
    # box del otro todavía sin confirmar y los dos devuelven 200 (dos pacientes
    # adentro). El arreglo (bloquear la fila del Box antes del chequeo) toca
    # `casos/motor.py` y el orden de candados, fuera del alcance de este PR. Al
    # corregirlo, este test pasa y hay que quitar `expectedFailure`.
    @expectedFailure
    def test_dos_pacientes_en_el_mismo_box_dejan_uno_solo_adentro(self):
        a, item_a = self._encolar("Ana")
        b, item_b = self._encolar("Beto")
        with _entrar_juntos(motor, "llamar"):
            (c1, d1), (c2, d2) = _correr_dos(
                self._llamar(self.op1, a, self.box1), self._llamar(self.op2, b, self.box1)
            )
        self.assertEqual(sorted([c1, c2]), [200, 400], (d1, d2))
        perdedor = d1 if c1 == 400 else d2
        self.assertIn("está ocupado", perdedor["detail"])
        self.assertEqual(ItemFila.objects.filter(box=self.box1, atendido=False).count(), 1)
        self.assertEqual(self._llamados(), 1)
