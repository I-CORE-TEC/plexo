"""#272: el orden manual de la fila es UNO SOLO por área (cruza los nodos).

La pantalla «Filas» muestra todos los que esperan en el área, aunque estén en
nodos distintos. «Adelantar un lugar» manda la posición dentro de esa lista; si
el motor la interpretara dentro de la cola de UN nodo, el clic movería a otro o
no movería nada, y el aviso diría «se adelantó» igual.
"""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, BrokenBarrierError
from unittest import skipUnless
from unittest.mock import patch

from django.db import connection, connections
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient

from apps.accounts.models import Usuario
from apps.casos import motor
from apps.casos.models import Caso, EventoCaso, ItemFila
from apps.flujos.models import Conexion, Flujo, Nodo, VersionFlujo
from apps.instituciones.models import Area, Institucion
from apps.registros.models import Ciudadano

TITULO = "Cambió de lugar en la cola"


class _Escenario:
    """Un área con dos nodos de espera (A y B) en el mismo flujo."""

    def montar(self, sufijo=""):
        self.jefe = Usuario.objects.create_superuser(f"jefe{sufijo}@salud.local", "x", nombre="Jefe")
        self.inst = Institucion.objects.create(nombre=f"Hospital fila{sufijo}")
        self.area = Area.objects.create(institucion=self.inst, nombre="Guardia")
        flujo = Flujo.objects.create(institucion=self.inst, area=self.area, titulo="Guardia")
        self.ver = VersionFlujo.objects.create(flujo=flujo, numero=1, estado=VersionFlujo.Estado.PUBLICADA)
        self.ini = Nodo.objects.create(version=self.ver, tipo=Nodo.Tipo.INICIO, titulo="Inicio")
        self.a = Nodo.objects.create(
            version=self.ver, tipo=Nodo.Tipo.ATENCION, titulo="Triage", config={"con_fila": True}
        )
        self.b = Nodo.objects.create(
            version=self.ver, tipo=Nodo.Tipo.ATENCION, titulo="Consultorio", config={"con_fila": True}
        )
        Conexion.objects.create(version=self.ver, origen=self.ini, destino=self.a)

    def encolar(self, nombre, nodo):
        c = Ciudadano.objects.create(institucion=self.inst, nombre=nombre, apellido="T")
        caso = Caso.objects.create(
            institucion=self.inst, version=self.ver, ciudadano=c, nodo_actual=nodo, area_actual=self.area
        )
        return ItemFila.objects.create(caso=caso, nodo=nodo, orden=motor._proximo_orden(nodo))

    def entrelazar(self):
        """A1, B1, A2, B2 (por llegada)."""
        self.a1 = self.encolar("A1", self.a)
        self.b1 = self.encolar("B1", self.b)
        self.a2 = self.encolar("A2", self.a)
        self.b2 = self.encolar("B2", self.b)

    def area_en_orden(self):
        qs = ItemFila.objects.filter(
            nodo__version__flujo__area=self.area, atendido=False, box__isnull=True
        )
        return [i.caso.ciudadano.nombre for i in motor.cola_ordenada(qs)]

    def nodo_en_orden(self, nodo):
        qs = ItemFila.objects.filter(nodo=nodo, atendido=False, box__isnull=True)
        return [i.caso.ciudadano.nombre for i in motor.cola_ordenada(qs)]

    def eventos(self, item):
        return EventoCaso.objects.filter(caso=item.caso, titulo=TITULO).count()


class OrdenManualPorAreaTests(_Escenario, TestCase):
    def setUp(self):
        self.montar()
        self.entrelazar()

    def mover_api(self, item, posicion):
        cliente = APIClient()
        cliente.force_authenticate(self.jefe)
        return cliente.post(f"/api/items-fila/{item.id}/mover/", {"posicion": posicion}, format="json")

    def test_adelantar_cruza_nodos_y_usa_la_posicion_de_la_pantalla(self):
        self.assertEqual(self.area_en_orden(), ["A1", "B1", "A2", "B2"])
        r = self.mover_api(self.b2, 2)  # «adelantar un lugar» desde el índice 3
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data["movido"])
        self.assertEqual(self.area_en_orden(), ["A1", "B1", "B2", "A2"])
        self.assertEqual(self.eventos(self.b2), 1)

    def test_el_orden_de_cada_nodo_es_la_subsecuencia_del_orden_del_area(self):
        self.mover_api(self.b2, 0)
        self.assertEqual(self.area_en_orden(), ["B2", "A1", "B1", "A2"])
        self.assertEqual(self.nodo_en_orden(self.a), ["A1", "A2"])
        self.assertEqual(self.nodo_en_orden(self.b), ["B2", "B1"])

    def test_el_area_queda_numerada_0_a_n_sin_repetidos(self):
        self.mover_api(self.a2, 0)
        ordenes = sorted(
            ItemFila.objects.filter(nodo__version__flujo__area=self.area, atendido=False).values_list("orden", flat=True)
        )
        self.assertEqual(ordenes, [0, 1, 2, 3])

    def test_mover_a_la_misma_posicion_no_cambia_ni_registra(self):
        antes = dict(ItemFila.objects.values_list("id", "orden"))
        r = self.mover_api(self.b1, 1)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.data["movido"])
        self.assertEqual(dict(ItemFila.objects.values_list("id", "orden")), antes)
        self.assertEqual(self.eventos(self.b1), 0)

    def test_mover_el_primero_al_puesto_cero_es_un_no_op(self):
        r = self.mover_api(self.a1, 0)
        self.assertFalse(r.data["movido"])
        self.assertEqual(self.eventos(self.a1), 0)

    def test_los_urgentes_siguen_primero(self):
        urgente = self.encolar("U", self.b)
        ItemFila.objects.filter(pk=urgente.pk).update(urgente=True)
        self.mover_api(self.b2, 0)
        self.assertEqual(self.area_en_orden()[:2], ["U", "B2"])

    def test_el_que_llega_despues_de_un_movimiento_va_al_final_del_area(self):
        self.mover_api(self.a2, 0)  # A2, A1, B1, B2
        self.encolar("A3", self.a)
        self.assertEqual(self.area_en_orden(), ["A2", "A1", "B1", "B2", "A3"])
        self.encolar("B3", self.b)
        self.assertEqual(self.area_en_orden()[-2:], ["A3", "B3"])

    def test_el_que_reaparece_va_al_final_del_area(self):
        ItemFila.objects.filter(pk=self.a1.pk).update(ausente=True, atendido=True)
        motor.devolver_a_la_cola(Caso.objects.get(pk=self.a1.caso_id), autor=self.jefe)
        self.assertEqual(self.area_en_orden()[-1], "A1")

    def test_sin_area_se_mueve_dentro_del_nodo(self):
        Flujo.objects.filter(pk=self.ver.flujo_id).update(area=None)
        self.assertEqual(self.nodo_en_orden(self.b), ["B1", "B2"])
        item = motor.mover_en_fila(ItemFila.objects.get(pk=self.b2.pk), 0, autor=self.jefe)
        self.assertTrue(item.movido)
        self.assertEqual(self.nodo_en_orden(self.b), ["B2", "B1"])


@skipUnless(connection.vendor == "postgresql", "Requiere conexiones PostgreSQL reales")
class OrdenManualConcurrenteTests(_Escenario, TransactionTestCase):
    def setUp(self):
        self.montar("-pg")
        self.entrelazar()
        self.a3 = self.encolar("A3", self.a)

    def _en_hilo(self, fn):
        try:
            with connection.cursor() as c:
                c.execute("SET lock_timeout = '6s'")
                c.execute("SET statement_timeout = '9s'")
            return fn()
        finally:
            connections.close_all()

    def _ordenes_validos(self):
        ordenes = sorted(
            ItemFila.objects.filter(
                nodo__version__flujo__area=self.area, atendido=False, box__isnull=True
            ).values_list("orden", flat=True)
        )
        self.assertEqual(ordenes, list(range(len(ordenes))))

    def _mover(self, inicio, item_id, pos):
        def correr():
            cliente = APIClient()
            cliente.force_authenticate(self.jefe)
            inicio.wait()
            return cliente.post(f"/api/items-fila/{item_id}/mover/", {"posicion": pos}, format="json").status_code
        return self._en_hilo(correr)

    def test_dos_adelantar_simultaneos_dejan_una_permutacion_valida(self):
        inicio = Barrier(2, timeout=5)
        dentro = Barrier(2, timeout=2)
        original = motor._registrar

        def registrar_esperando(*args, **kwargs):
            ev = original(*args, **kwargs)
            try:
                dentro.wait()
            except BrokenBarrierError:
                pass
            return ev

        with patch.object(motor, "_registrar", registrar_esperando):
            with ThreadPoolExecutor(max_workers=2) as pool:
                x = pool.submit(self._mover, inicio, self.b2.id, 0)
                y = pool.submit(self._mover, inicio, self.a2.id, 0)
                codigos = [x.result(timeout=20), y.result(timeout=20)]
        self.assertEqual(codigos, [200, 200])
        self._ordenes_validos()
        self.assertEqual(len(self.area_en_orden()), 5)

    def test_un_adelantar_y_una_llegada_simultaneos_no_repiten_orden(self):
        inicio = Barrier(2, timeout=5)

        def llegar():
            def correr():
                c = Ciudadano.objects.create(institucion=self.inst, nombre="N", apellido="T")
                caso = Caso.objects.create(institucion=self.inst, version=self.ver, ciudadano=c)
                inicio.wait()
                motor.iniciar(caso, autor=self.jefe)
                return 200
            return self._en_hilo(correr)

        with ThreadPoolExecutor(max_workers=2) as pool:
            x = pool.submit(self._mover, inicio, self.a3.id, 0)
            y = pool.submit(llegar)
            self.assertEqual([x.result(timeout=20), y.result(timeout=20)], [200, 200])
        self._ordenes_validos()
        self.assertEqual(len(self.area_en_orden()), 6)


@skipUnless(connection.vendor == "postgresql", "Requiere conexiones PostgreSQL reales")
class AvanzarYAdelantarMismoCasoTests(_Escenario, TransactionTestCase):
    """Un «Adelantar» y un avance del MISMO caso a la vez no se bloquean entre sí.

    `avanzar` toma el caso y después la fila del área (al encolar en el nodo
    siguiente). Si «Adelantar» tomara el área antes que el caso, cada uno
    esperaría al otro: PostgreSQL corta uno con «deadlock detected».
    """

    def setUp(self):
        self.montar("-av")
        Nodo.objects.filter(pk__in=[self.a.pk, self.b.pk]).update(tipo=Nodo.Tipo.ESPERA_FILA, config={})
        Conexion.objects.create(version=self.ver, origen=self.a, destino=self.b)
        self.x = self.encolar("X", self.a)
        self.y = self.encolar("Y", self.a)

    def _en_hilo(self, fn):
        try:
            with connection.cursor() as c:
                c.execute("SET lock_timeout = '6s'")
            return fn()
        except Exception as e:  # el resultado del hilo es lo que se compara
            return f"{type(e).__name__}: {str(e)[:120]}"
        finally:
            connections.close_all()

    def test_avanzar_y_adelantar_el_mismo_caso_no_hacen_deadlock(self):
        mover_entro = __import__("threading").Event()
        registrar, proximo = motor._registrar, motor._proximo_orden

        def registrar_marcando(*args, **kwargs):
            mover_entro.set()  # «Adelantar» ya tiene sus candados de la fila
            return registrar(*args, **kwargs)

        def proximo_esperando(nodo):
            mover_entro.wait(3)  # el avance pide el área recién después
            return proximo(nodo)

        def avanzar():
            motor.avanzar(Caso.objects.get(pk=self.x.caso_id), {}, autor=self.jefe)
            return "ok"

        def mover():
            motor.mover_en_fila(ItemFila.objects.get(pk=self.x.pk), 1, autor=self.jefe)
            return "ok"

        with patch.object(motor, "_registrar", registrar_marcando), \
                patch.object(motor, "_proximo_orden", proximo_esperando):
            with ThreadPoolExecutor(max_workers=2) as pool:
                f1 = pool.submit(self._en_hilo, avanzar)
                f2 = pool.submit(self._en_hilo, mover)
                resultados = [f1.result(timeout=30), f2.result(timeout=30)]
        # Sin deadlock: el avance termina y «Adelantar» espera al caso. Para
        # entonces X ya salió de la cola de A, así que puede no encontrarlo.
        self.assertEqual(resultados[0], "ok")
        self.assertIn(resultados[1], ["ok", "ErrorMotor: El ítem no está en la cola."])
        ordenes = sorted(ItemFila.objects.filter(
            nodo__version__flujo__area=self.area, atendido=False, box__isnull=True,
        ).values_list("orden", flat=True))
        self.assertEqual(len(ordenes), len(set(ordenes)))
