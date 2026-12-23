from django.core.management.base import BaseCommand

from apps.auditoria.latidos import latir
from apps.surge.renovaciones import vencimientos_pendientes


class Command(BaseCommand):
    help = "Registra avisos de vencimiento para empadronamientos SURGE vinculados."

    def handle(self, *args, **options):
        cantidad = vencimientos_pendientes()
        latir("avisar_renovaciones_surge")
        self.stdout.write(f"Avisos programados: {cantidad}.")
