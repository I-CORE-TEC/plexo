"""Worker y conciliación de los envíos POST de integraciones (#172 AUD-006)."""
import json
import logging
import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from apps.auditoria.latidos import latir
from apps.casos import entregas
from apps.laboratorio import recepcion

log = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Envía las integraciones POST pendientes (con Idempotency-Key y reintentos acotados). "
        "Sin opciones corre como servicio; --estado y --reintentar concilian."
    )

    def add_arguments(self, parser):
        parser.add_argument("--una-pasada", action="store_true", help="Vacía lo listo y termina (para un cron).")
        parser.add_argument("--max-trabajos", type=int, default=100, help="Tope de envíos por pasada.")
        parser.add_argument("--estado", action="store_true", help="Muestra los conteos por estado (JSON) y termina.")
        parser.add_argument("--reintentar", type=int, metavar="ID",
                            help="Vuelve a «pendiente» una entrega fallida, con la misma clave.")

    def _pasada(self, tope):
        hechos = 0
        while hechos < tope and entregas.procesar_siguiente():
            hechos += 1
        self._laboratorio(tope)
        latir(entregas.SERVICIO)
        return hechos

    def _laboratorio(self, tope):
        """Mensajes HL7 recibidos (#517). Un fallo acá no frena los envíos, ni al revés."""
        try:
            recepcion.procesar_pendientes(tope)
        except Exception as error:  # noqa: BLE001
            # Sin traza: podría citar valores del mensaje.
            log.error("integraciones: falló la pasada de mensajes HL7 (%s)", type(error).__name__)

    def handle(self, *args, **options):
        if options["estado"]:
            self.stdout.write(json.dumps(entregas.conteo_por_estado(), sort_keys=True))
            return
        if options["reintentar"] is not None:
            resultado = entregas.reintentar(options["reintentar"])
            if resultado is None:
                raise CommandError(f"No existe la entrega {options['reintentar']}.")
            if resultado is False:
                raise CommandError("Sólo se puede reintentar una entrega en estado «fallido».")
            self.stdout.write(f"Entrega {options['reintentar']} vuelta a «pendiente» con la misma clave.")
            return
        if options["una_pasada"]:
            self._pasada(options["max_trabajos"])
            return
        espera = getattr(settings, "INTEGRACIONES_ENTREGA_ESPERA_SEGUNDOS", 5)
        while True:
            close_old_connections()
            self._pasada(options["max_trabajos"])
            time.sleep(espera)
