from django.core.management.base import BaseCommand
from django.db import transaction

from apps.surge.models import GrupoSurge, VersionPrestacionSurge, clave_grupo


class Command(BaseCommand):
    help = "Vincula versiones creadas por procesos anteriores durante el despliegue de SURGE."

    @transaction.atomic
    def handle(self, *args, **options):
        pendientes = VersionPrestacionSurge.objects.filter(grupo_catalogo__isnull=True)
        cantidad = 0
        for original in pendientes.order_by("grupo").values_list("grupo", flat=True).distinct():
            nombre = " ".join(original.split()) or "Sin grupo"
            grupo, _ = GrupoSurge.objects.get_or_create(clave=clave_grupo(nombre), defaults={"nombre": nombre})
            cantidad += pendientes.filter(grupo=original).update(grupo_catalogo_id=grupo.pk)
        self.stdout.write(f"Versiones vinculadas: {cantidad}")
