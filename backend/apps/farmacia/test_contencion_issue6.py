"""#6: contención real por la API pública (entrega de pedidos y último stock).

Dos actores distintos, cada uno con su `APIClient` y su propia clave de
operación (la clave sólo vuelve idempotente al MISMO reintento; acá son dos
personas distintas). Deben quedar: un único efecto en filas y stock, una
respuesta 4xx manejable para el perdedor (nunca 500) y un único movimiento.
"""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, BrokenBarrierError
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.db import connection, connections
from django.test import TransactionTestCase
from rest_framework.test import APIClient

from apps.accounts.models import Usuario
from apps.instituciones.models import Institucion

from . import motor
from .models import Deposito, Insumo, LineaPedido, Movimiento, Pedido
from .views import PedidoViewSet


def _en_hilo(fn):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SET lock_timeout = '6s'")
            cursor.execute("SET statement_timeout = '9s'")
        return fn()
    finally:
        connections.close_all()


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


class _Escenario:
    def preparar(self):
        self.op1 = Usuario.objects.create_superuser("op1-farm6@example.test", "x")
        self.op2 = Usuario.objects.create_superuser("op2-farm6@example.test", "x")
        self.institucion = Institucion.objects.create(nombre="Farmacia contención sintética")
        self.central = Deposito.objects.create(institucion=self.institucion, nombre="Central", central=True)
        self.botiquin = Deposito.objects.create(institucion=self.institucion, nombre="Botiquín")
        self.insumo = Insumo.objects.create(
            institucion=self.institucion, nombre="Insumo contención", requiere_lote=False
        )

    def post(self, usuario, url, cuerpo):
        def correr():
            cliente = APIClient()
            cliente.force_authenticate(usuario)
            r = cliente.post(url, {**cuerpo, "clave": str(uuid4())}, format="json")
            return r.status_code, getattr(r, "data", None)
        return correr


@skipUnless(connection.vendor == "postgresql", "Requiere conexiones PostgreSQL reales")
class EntregaDobleContencionIssue6Tests(_Escenario, TransactionTestCase):
    def setUp(self):
        self.preparar()
        motor.ingresar(self.central, self.insumo, 100, autor=self.op1)
        self.pedido = Pedido.objects.create(origen=self.botiquin, destino=self.central, creado_por=self.op1)
        self.linea = LineaPedido.objects.create(pedido=self.pedido, insumo=self.insumo, pedido_cant=30)

    def test_doble_entrega_del_mismo_pedido_mueve_stock_una_sola_vez(self):
        # Los dos actores leen el pedido «pendiente» ANTES de que alguno
        # entregue: es la copia obsoleta que el motor tiene que descartar.
        original = PedidoViewSet.get_object
        leyeron = Barrier(2, timeout=5)

        def leer_juntos(vista):
            pedido = original(vista)
            leyeron.wait()
            return pedido

        url = f"/api/pedidos-stock/{self.pedido.pk}/entregar/"
        cuerpo = {"entregas": {str(self.linea.pk): 30}}
        with patch.object(PedidoViewSet, "get_object", leer_juntos):
            (c1, d1), (c2, d2) = _correr_dos(self.post(self.op1, url, cuerpo), self.post(self.op2, url, cuerpo))
        self.assertEqual(sorted([c1, c2]), [200, 400], (d1, d2))
        perdedor = d1 if c1 == 400 else d2
        self.assertIn("detail", perdedor)
        self.pedido.refresh_from_db(); self.linea.refresh_from_db()
        self.assertEqual(self.pedido.estado, Pedido.Estado.ENTREGADO)
        self.assertEqual(self.linea.entregado, 30)
        self.assertEqual(motor.disponible(self.central, self.insumo), 70)
        self.assertEqual(motor.disponible(self.botiquin, self.insumo), 30)
        transferencias = Movimiento.objects.filter(tipo=Movimiento.Tipo.TRANSFERENCIA)
        self.assertEqual(transferencias.count(), 1)
        self.assertEqual(transferencias.get().cantidad, 30)


@skipUnless(connection.vendor == "postgresql", "Requiere conexiones PostgreSQL reales")
class UltimoStockContencionIssue6Tests(_Escenario, TransactionTestCase):
    def setUp(self):
        self.preparar()
        motor.ingresar(self.central, self.insumo, 1, autor=self.op1)

    def test_dos_consumos_sobre_la_ultima_unidad_dejan_stock_cero_y_un_movimiento(self):
        # Los dos entran a su transacción antes de que alguno tome el candado
        # del depósito; si éste serializa, el segundo ve el stock ya agotado.
        original = motor._bloquear_depositos
        juntos = Barrier(2, timeout=2)

        def bloquear_juntos(*depositos):
            try:
                juntos.wait()
            except BrokenBarrierError:
                pass
            return original(*depositos)

        cuerpo = {"deposito": self.central.pk, "insumo": self.insumo.pk, "cantidad": 1}
        url = "/api/movimientos-stock/consumo/"
        with patch.object(motor, "_bloquear_depositos", bloquear_juntos):
            (c1, d1), (c2, d2) = _correr_dos(self.post(self.op1, url, cuerpo), self.post(self.op2, url, cuerpo))
        self.assertEqual(sorted([c1, c2]), [201, 400], (d1, d2))
        perdedor = d1 if c1 == 400 else d2
        self.assertIn("detail", perdedor)
        self.assertEqual(motor.disponible(self.central, self.insumo), 0)
        consumos = Movimiento.objects.filter(tipo=Movimiento.Tipo.CONSUMO)
        self.assertEqual(consumos.count(), 1)
        self.assertEqual(consumos.get().cantidad, 1)
