"""Hechos costeables operativos: farmacia, estudios y traslados (tramo 4b, #11).

Cada hecho nace dentro de la transacción del dominio que lo produce (consumo
de stock, estudio realizado, traslado recibido), sin trabajo extra para el
personal clínico. Es único por origen, inmutable y se costea con la misma
política que las atenciones: sin valor vigente no se inventa un cero, queda
pendiente («sin valor») y es visible en el reporte.

* Farmacia: costo unitario = precio promedio ponderado vigente al consumir,
  congelado en el hecho. Si no se conocía, el hecho queda sin valor: el
  promedio de mañana no se aplica con efecto retroactivo.
* Estudio y traslado: catálogo de componentes (`ValorComponente` vigente al
  momento del hecho). Un valor cargado después se recupera con
  `costear_pendientes_operativos`.
"""
import logging
from decimal import ROUND_HALF_UP, Decimal

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from .models import CostoOperativo, DefinicionComponente, HechoCosteableOperativo, ValorComponente

logger = logging.getLogger(__name__)

CENTAVO = Decimal("0.01")


def importe_de(cantidad, costo_unitario):
    """cantidad x costo unitario, a centavos con ROUND_HALF_UP (nunca float)."""
    return (Decimal(cantidad) * Decimal(costo_unitario)).quantize(CENTAVO, rounding=ROUND_HALF_UP)


def registrar_hecho_operativo(*, fuente, origen_id, institucion, ocurrida_en=None, area=None, caso=None,
                              descripcion="", referencia_id=None, cantidad=1, costo_unitario=None):
    """Crea una vez el hecho de ese origen y lo costea; idempotente por origen.

    Se llama dentro de la transacción del dominio. El costeo corre en un
    savepoint: un fallo suyo deja el hecho durable y recuperable, y nunca
    deshace el movimiento de stock, el estudio ni el traslado.
    """
    defaults = {
        "institucion": institucion,
        "ocurrida_en": ocurrida_en or timezone.now(),
        "area": area, "area_origen_id": getattr(area, "pk", None),
        "caso": caso, "caso_origen_id": getattr(caso, "pk", None),
        "descripcion": (descripcion or "")[:200],
        "referencia_id": referencia_id,
        "cantidad": cantidad,
        "costo_unitario": costo_unitario,
    }
    try:
        with transaction.atomic():
            hecho, creado = HechoCosteableOperativo.objects.get_or_create(
                fuente=fuente, origen_id=origen_id, defaults=defaults,
            )
    except IntegrityError:  # carrera entre dos creadores: el otro ya lo registró.
        return HechoCosteableOperativo.objects.get(fuente=fuente, origen_id=origen_id)
    if creado:
        try:
            with transaction.atomic():
                costear_hecho_operativo(hecho.pk)
        except Exception:  # noqa: BLE001 - recuperable con `costear_pendientes_operativos`.
            logger.exception("No se pudo costear de inmediato el hecho operativo %s", hecho.pk)
    return hecho


def _componente_catalogo(hecho):
    """Componente que costea un estudio o traslado, o None si no hay catálogo.

    Se busca entre las prestaciones activas de la institución: primero la que
    tiene por código la descripción del hecho (por ejemplo, el tipo de estudio)
    y, si no existe, la genérica cuyo código es la fuente (`estudio` o `traslado`).
    """
    base = DefinicionComponente.objects.filter(
        activo=True, fuente=hecho.fuente, prestacion__activo=True,
        prestacion__institucion_id=hecho.institucion_id,
    ).order_by("orden", "id")
    for codigo in (hecho.descripcion, hecho.fuente):
        if codigo:
            componente = base.filter(prestacion__codigo__iexact=codigo).first()
            if componente is not None:
                return componente
    return None


def costear_hecho_operativo(hecho_id):
    """Calcula el costo si hay dato; seguro de reintentar. Devuelve CostoOperativo o None."""
    with transaction.atomic():
        hecho = HechoCosteableOperativo.objects.select_for_update().get(pk=hecho_id)
        existente = CostoOperativo.objects.filter(hecho=hecho).first()
        if existente is not None:
            return existente
        if hecho.fuente == HechoCosteableOperativo.Fuente.FARMACIA:
            if hecho.costo_unitario is None:
                return None
            return CostoOperativo.objects.create(
                hecho=hecho, importe=importe_de(hecho.cantidad, hecho.costo_unitario),
                costo_unitario=hecho.costo_unitario, moneda=hecho.moneda,
            )
        componente = _componente_catalogo(hecho)
        if componente is None:
            return None
        valor = (
            ValorComponente.objects.filter(componente=componente, vigente_desde__lte=hecho.ocurrida_en)
            .filter(Q(vigente_hasta__isnull=True) | Q(vigente_hasta__gt=hecho.ocurrida_en))
            .order_by("-vigente_desde", "-id").first()
        )
        if valor is None:
            return None
        return CostoOperativo.objects.create(
            hecho=hecho, importe=importe_de(hecho.cantidad, valor.importe),
            costo_unitario=valor.importe, componente=componente, valor=valor, moneda=valor.moneda,
        )


def costear_pendientes_operativos(limite=100):
    """Reintenta los hechos de catálogo sin costo. Farmacia sin promedio no se reintenta."""
    ids = list(
        HechoCosteableOperativo.objects.filter(costo__isnull=True)
        .exclude(fuente=HechoCosteableOperativo.Fuente.FARMACIA)
        .order_by("ocurrida_en", "id").values_list("id", flat=True)[:limite]
    )
    costeados = 0
    for hecho_id in ids:
        try:
            if costear_hecho_operativo(hecho_id) is not None:
                costeados += 1
        except Exception:  # noqa: BLE001
            logger.exception("No se pudo reprocesar el hecho operativo %s", hecho_id)
    return len(ids), costeados
