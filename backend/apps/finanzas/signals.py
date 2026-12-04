"""Origen de los hechos operativos de estudios y traslados (tramo 4b, #11).

Un `post_save` corre dentro de la misma transacción que guarda el estudio o el
traslado, sin importar si lo carga la API o el flujo, y no obliga a tocar cada
camino de escritura. Un fallo económico jamás deshace el acto clínico.
"""
import logging

from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

logger = logging.getLogger(__name__)


@receiver(post_save, sender="registros.Estudio", dispatch_uid="finanzas_hecho_estudio")
def hecho_por_estudio(sender, instance, **kwargs):
    if not instance.realizado or kwargs.get("raw"):
        return
    from .models import HechoCosteableOperativo
    from .operativos import registrar_hecho_operativo
    try:
        with transaction.atomic():
            registrar_hecho_operativo(
                fuente=HechoCosteableOperativo.Fuente.ESTUDIO, origen_id=instance.pk,
                institucion=instance.historia.ciudadano.institucion,
                descripcion=instance.tipo,
            )
    except Exception:  # noqa: BLE001
        logger.exception("No se pudo registrar el hecho económico del estudio %s", instance.pk)


@receiver(post_save, sender="red.Traslado", dispatch_uid="finanzas_hecho_traslado")
def hecho_por_traslado(sender, instance, **kwargs):
    from apps.red.models import Traslado
    if instance.estado != Traslado.Estado.RECIBIDO or kwargs.get("raw"):
        return
    from .models import HechoCosteableOperativo
    from .operativos import registrar_hecho_operativo
    try:
        with transaction.atomic():
            registrar_hecho_operativo(
                fuente=HechoCosteableOperativo.Fuente.TRASLADO, origen_id=instance.pk,
                institucion=instance.origen, ocurrida_en=instance.llegada_at,
                area=instance.caso_origen.area_actual, caso=instance.caso_origen,
                descripcion="Traslado",
            )
    except Exception:  # noqa: BLE001
        logger.exception("No se pudo registrar el hecho económico del traslado %s", instance.pk)
