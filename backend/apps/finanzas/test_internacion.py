from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase

from .internacion import Intervalo, a_horas, calcular_horas, limites_mes

BA = ZoneInfo("America/Argentina/Buenos_Aires")


def f(dia, hora=0, minuto=0, mes=7):
    return datetime(2026, mes, dia, hora, minuto, tzinfo=BA)


class CalculoHorasTests(SimpleTestCase):
    """La base temporal es una función pura de los intervalos de estadía."""

    def setUp(self):
        self.julio = limites_mes(f(1).date())
        self.ahora = f(1, mes=9)

    def calcular(self, estadias, **kw):
        return calcular_horas(estadias, *self.julio, ahora=kw.pop("ahora", self.ahora), **kw)

    def test_4_h_en_a_y_8_h_en_b_son_12_h_sin_minimos_por_sector(self):
        r = self.calcular([
            Intervalo("A", 1, f(10, 8), f(10, 12)),
            Intervalo("B", 1, f(10, 12), f(10, 20)),
        ])
        self.assertEqual({k: a_horas(v) for k, v in r.por_clave.items()}, {"A": Decimal("4.00"), "B": Decimal("8.00")})
        self.assertEqual(a_horas(r.por_caso[1]), Decimal("12.00"))
        self.assertEqual(a_horas(sum(r.por_clave.values())), a_horas(r.por_caso[1]))

    def test_estadia_que_cruza_fin_de_mes_se_reparte_exacto(self):
        estadia = Intervalo("A", 1, f(31, 22), f(2, 3, mes=8))
        julio = self.calcular([estadia])
        agosto = calcular_horas([estadia], *limites_mes(f(1, mes=8).date()), ahora=self.ahora)
        self.assertEqual(a_horas(julio.por_clave["A"]), Decimal("2.00"))
        self.assertEqual(a_horas(agosto.por_clave["A"]), Decimal("27.00"))

    def test_estadia_abierta_cuenta_hasta_el_corte_y_se_marca(self):
        r = self.calcular([Intervalo("A", 1, f(30, 12), None)], ahora=f(31, 12))
        self.assertEqual(a_horas(r.por_clave["A"]), Decimal("24.00"))
        self.assertEqual(r.abiertas, {"A": 1})

    def test_estadia_abierta_se_corta_al_fin_del_mes_pedido(self):
        r = self.calcular([Intervalo("A", 1, f(31, 12), None)])
        self.assertEqual(a_horas(r.por_clave["A"]), Decimal("12.00"))

    def test_cerrar_despues_no_recuenta_meses_ya_informados(self):
        abierta = Intervalo("A", 1, f(30, 12), None)
        cerrada = Intervalo("A", 1, f(30, 12), f(5, 12, mes=8))
        antes = self.calcular([abierta], ahora=f(10, mes=8))
        despues = self.calcular([cerrada], ahora=f(20, mes=8))
        self.assertEqual(antes.por_clave, despues.por_clave)
        self.assertEqual(a_horas(despues.por_clave["A"]), Decimal("36.00"))
        self.assertEqual(despues.abiertas, {})

    def test_intervalos_solapados_del_mismo_caso_se_unen(self):
        r = self.calcular([
            Intervalo("A", 1, f(10, 8), f(10, 12)),
            Intervalo("A", 1, f(10, 10), f(10, 14)),
            Intervalo("B", 1, f(10, 13), f(10, 15)),
        ])
        self.assertEqual(a_horas(r.por_caso[1]), Decimal("7.00"))
        self.assertEqual(a_horas(sum(r.por_clave.values())), Decimal("7.00"))

    def test_casos_distintos_se_suman_entre_si(self):
        r = self.calcular([Intervalo("A", 1, f(10, 8), f(10, 12)), Intervalo("A", 2, f(10, 8), f(10, 12))])
        self.assertEqual(a_horas(r.por_clave["A"]), Decimal("8.00"))

    def test_inicio_del_modulo_recorta_los_intervalos_anteriores(self):
        r = self.calcular([Intervalo("A", 1, f(9, 12), f(10, 12))], desde=f(10, 0))
        self.assertEqual(a_horas(r.por_clave["A"]), Decimal("12.00"))
        r = self.calcular([Intervalo("A", 1, f(9, 12), f(9, 18))], desde=f(10, 0))
        self.assertEqual(r.por_clave, {})

    def test_precision_en_minutos_sin_redondeo_por_sector(self):
        r = self.calcular([Intervalo("A", 1, f(10, 8, 0), f(10, 8, 20))])
        self.assertEqual(a_horas(r.por_clave["A"]), Decimal("0.33"))

    def test_mes_se_corta_en_medianoche_local_sin_saltos_de_horario(self):
        inicio, fin = limites_mes(f(1, mes=10).date())
        self.assertEqual((inicio, fin), (f(1, mes=10), f(1, mes=11)))
        self.assertEqual(fin - inicio, timedelta(days=31))
