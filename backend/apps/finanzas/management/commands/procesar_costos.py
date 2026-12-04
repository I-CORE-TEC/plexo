"""Recupera costos directos pendientes sin entrar en el recorrido clínico."""
import logging

from django.core.management.base import BaseCommand, CommandError
from django.db.models import F, Q

from apps.auditoria.latidos import latir

from ...models import HechoAtencionCosteable, PendienteCosteo
from ...operativos import costear_pendientes_operativos
from ...services import procesar_hecho_atencion, registrar_error_recuperable


logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Procesa en lotes los hechos de atención con costos pendientes."

    def add_arguments(self, parser):
        parser.add_argument("--seco", action="store_true", help="Muestra qué hechos procesaría, sin escribir.")
        parser.add_argument("--limite", type=int, default=100, help="Tope de hechos por pasada.")

    def handle(self, *args, **opciones):
        limite = opciones["limite"]
        if limite <= 0:
            raise CommandError("--limite debe ser mayor que cero")
        seco = opciones["seco"]
        ids = list(
            HechoAtencionCosteable.objects.filter(
                Q(componentes_congelados=False)
                | Q(componentes_esperados__isnull=False, imputaciones__isnull=True)
                | Q(
                    pendientes__resuelto=False,
                    pendientes__motivo__in=[
                        PendienteCosteo.Motivo.ERROR_RECUPERABLE,
                        PendienteCosteo.Motivo.SIN_VALOR,
                    ],
                )
            # Primero los nunca revisados, luego los menos recientemente
            # revisados. Un faltante persistente no monopoliza cada lote.
            ).order_by(F("ultimo_costeo_en").asc(nulls_first=True), "ocurrida_en", "id").distinct().values_list("id", flat=True)[:limite]
        )
        procesados = 0
        for hecho_id in ids:
            if seco:
                self.stdout.write(f"  procesaría el hecho #{hecho_id}")
                procesados += 1
                continue
            try:
                procesar_hecho_atencion(hecho_id)
                procesados += 1
            except Exception:  # noqa: BLE001
                logger.exception("No se pudo reprocesar el hecho de atención costeable %s", hecho_id)
                try:
                    registrar_error_recuperable(hecho_id)
                except Exception:  # noqa: BLE001
                    logger.exception("No se pudo marcar el error recuperable del hecho %s", hecho_id)
                self.stderr.write(f"  hecho #{hecho_id}: no se pudo procesar; quedará para recuperar")
        if not seco:
            # Hechos de estudios y traslados sin costo (#11): se recuperan al
            # cargar el valor del catálogo. Farmacia sin promedio no se revalúa.
            revisados, costeados = costear_pendientes_operativos(limite)
            if revisados:
                self.stdout.write(f"  operativos: {costeados} de {revisados} hecho(s) costeado(s)")
        resumen = f"{procesados} hecho(s) procesado(s)"
        self.stdout.write(("[en seco] " if seco else "") + resumen)
        if not seco:
            latir("procesar_costos", resumen)
