"""Base temporal de internación: horas por sector y por caso a partir de las estadías.

Función pura de los intervalos (sin consultas): cada mes da siempre las mismas
horas aunque la estadía se cierre después. Sólo mide tiempo; no genera costos.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time
from decimal import Decimal

from django.utils import timezone

CENTESIMO = Decimal("0.01")


@dataclass(frozen=True)
class Intervalo:
    clave: object  # sector o área al que se atribuye el tiempo
    caso: object
    desde: datetime
    hasta: datetime | None  # None: estadía abierta


@dataclass
class ResultadoHoras:
    por_clave: dict = field(default_factory=dict)  # minutos
    por_caso: dict = field(default_factory=dict)  # minutos
    abiertas: dict = field(default_factory=dict)  # estadías abiertas contadas por clave


def limites_mes(inicio):
    """Mes como intervalo semiabierto entre medianoches locales del día 1."""
    fin = date(inicio.year + (inicio.month == 12), inicio.month % 12 + 1, 1)
    return (
        timezone.make_aware(datetime.combine(inicio.replace(day=1), time.min)),
        timezone.make_aware(datetime.combine(fin, time.min)),
    )


def a_horas(minutos):
    """Minutos a horas con dos decimales; el redondeo se hace sólo al presentar."""
    return (Decimal(minutos) / 60).quantize(CENTESIMO)


def _minuto(valor):
    return valor.replace(second=0, microsecond=0)


def calcular_horas(estadias, ventana_desde, ventana_hasta, ahora, desde=None):
    """
    Minutos por clave y por caso dentro de la ventana.

    Las abiertas cuentan hasta min(ahora, fin de ventana). Por caso se recorre la
    línea de tiempo una sola vez: un instante cubierto por varias estadías se
    atribuye a la que empezó antes, así la suma por clave nunca supera al caso.
    """
    corte = _minuto(min(ahora, ventana_hasta))
    piso = _minuto(max(ventana_desde, desde) if desde else ventana_desde)
    resultado = ResultadoHoras()
    por_caso = defaultdict(list)
    for e in estadias:
        por_caso[e.caso].append(e)
    por_clave, totales, abiertas = defaultdict(int), {}, defaultdict(int)
    for caso, lista in por_caso.items():
        cursor, total = piso, 0
        for e in sorted(lista, key=lambda x: _minuto(x.desde)):
            fin = corte if e.hasta is None else min(_minuto(e.hasta), corte)
            inicio = max(_minuto(e.desde), cursor)
            if fin <= max(_minuto(e.desde), piso):
                continue
            if e.hasta is None:
                abiertas[e.clave] += 1
            if fin <= inicio:
                continue
            minutos = int((fin - inicio).total_seconds() // 60)
            por_clave[e.clave] += minutos
            total += minutos
            cursor = fin
        if total:
            totales[caso] = total
    resultado.por_clave, resultado.por_caso, resultado.abiertas = dict(por_clave), totales, dict(abiertas)
    return resultado
