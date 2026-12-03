"""Vigila la condición de `/api/estado/` y avisa cuando algo falla (#30)."""
import signal
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import connections

from apps.auditoria.monitor import Monitor

DORMIR = time.sleep


class Command(BaseCommand):
    help = ("Cada --intervalo segundos evalúa el estado de los procesos periódicos y el health del "
            "backend; avisa por ALERTA_ESTADO_CORREOS / ALERTA_ESTADO_WEBHOOK y siempre por el log.")

    def add_arguments(self, parser):
        parser.add_argument("--intervalo", type=int, default=60, help="Segundos entre pasadas.")
        parser.add_argument("--una-vez", action="store_true",
                            help="Una sola pasada; sale con código 1 si hay algo mal.")

    def handle(self, *args, intervalo, una_vez, **opciones):
        if intervalo < 1:
            raise CommandError("--intervalo debe ser de al menos 1 segundo.")
        monitor = Monitor.desde_entorno(salida=self.stdout)
        if una_vez:
            problemas = monitor.pasada()
            if problemas:
                raise CommandError(f"Con problemas: {', '.join(sorted(problemas))}.")
            return
        detenido = []
        signal.signal(signal.SIGTERM, lambda *_: detenido.append(1))
        signal.signal(signal.SIGINT, lambda *_: detenido.append(1))
        while not detenido:
            try:
                monitor.pasada()
            except Exception as exc:  # noqa: BLE001 - el monitor no puede morirse por una pasada
                self.stdout.write(f"ERROR [vigilar_estado] pasada fallida: {type(exc).__name__}: {exc}")
                # Una conexión vieja (Postgres reiniciado) fallaría todas las pasadas siguientes.
                for conexion in connections.all(initialized_only=True):
                    if not conexion.in_atomic_block:
                        conexion.close()
            for _ in range(intervalo):
                if detenido:
                    break
                DORMIR(1)
