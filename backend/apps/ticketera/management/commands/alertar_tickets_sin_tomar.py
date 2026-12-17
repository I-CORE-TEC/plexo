"""
Proceso periódico de la ticketera: avisa al coordinador del área de los tickets sin tomar.

Un ticket derivado a un área queda sin responsable hasta que alguien lo toma. Si pasan
más de `dias_alerta_sin_tomar` días (parámetro de la organización, 5 por defecto), se
crea una notificación para el coordinador del área (o los admin si no hay). Una sola
alerta por llegada al área; correrlo dos veces no duplica el aviso.

    python manage.py alertar_tickets_sin_tomar
"""
from django.core.management.base import BaseCommand

from apps.auditoria.candados import candado_exclusivo
from apps.auditoria.latidos import latir
from apps.ticketera import alertas


class Command(BaseCommand):
    help = "Avisa al coordinador del área de los tickets que nadie tomó a tiempo."

    def handle(self, *args, **opciones):
        with candado_exclusivo("alertar_tickets_sin_tomar") as obtenido:
            if not obtenido:
                self.stdout.write("No hago nada: otra pasada está corriendo.")
                return
            avisados = alertas.alertar_sin_tomar()
            resumen = f"{avisados} ticket(s) sin tomar avisado(s)."
            self.stdout.write(resumen)
            latir("alertar_tickets_sin_tomar", resumen)
