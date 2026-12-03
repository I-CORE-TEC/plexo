"""Corre procesos periódicos en paralelo, con tope de tiempo y señal de fallo (#30)."""
import signal
import time

from django.core.management.base import BaseCommand, CommandError

from apps.auditoria.periodicas import TAREAS, Planificador, lanzar_subproceso

RELOJ = time.monotonic
DORMIR = time.sleep


class Command(BaseCommand):
    help = "Corre las tareas periódicas indicadas cada --intervalo segundos, cada una en su proceso."

    def add_arguments(self, parser):
        parser.add_argument("tareas", nargs="+", help="Tareas: " + ", ".join(TAREAS))
        parser.add_argument("--intervalo", type=int, required=True, help="Segundos entre inicios.")
        parser.add_argument("--timeout", type=int, default=None,
                            help="Tope por pasada (por defecto, el de cada tarea).")
        parser.add_argument("--una-vez", action="store_true", help="Corre cada tarea una vez y sale.")

    def handle(self, *args, tareas, intervalo, timeout, una_vez, **opciones):
        desconocidas = [t for t in tareas if t not in TAREAS]
        if desconocidas:
            raise CommandError(f"Tarea desconocida: {', '.join(desconocidas)}. Válidas: {', '.join(TAREAS)}.")
        if intervalo < 1 or (timeout is not None and timeout < 1):
            raise CommandError("--intervalo y --timeout deben ser de al menos 1 segundo.")
        plan = Planificador(list(dict.fromkeys(tareas)), intervalo, timeout=timeout,
                            lanzar=lanzar_subproceso, reloj=RELOJ, dormir=DORMIR, salida=self.stdout)
        if una_vez:
            fallidas = plan.una_vez()
            if fallidas:
                raise CommandError(f"Fallaron: {', '.join(fallidas)}.")
            return

        def parar(*_):
            plan.detenido = True

        signal.signal(signal.SIGTERM, parar)
        signal.signal(signal.SIGINT, parar)
        plan.ejecutar()
        plan.detener()
