from datetime import date

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.demo.entorno import exigir_entorno_de_prueba
from apps.surge.models import PrestacionSurge, VersionPrestacionSurge


class Command(BaseCommand):
    help = "Crea tres prestaciones sintéticas de SURGE como borradores."

    @transaction.atomic
    def handle(self, *args, **options):
        exigir_entorno_de_prueba("seed_surge_demo")
        version = VersionPrestacionSurge
        ejemplos = (
            ("medicamento", "Medicación para hipertensión arterial", "Medicamentos", version.Categoria.MEDICAMENTO, 6),
            ("protesis", "Prótesis total de cadera", "Prótesis y ortesis", version.Categoria.TRATAMIENTO, None),
            ("terapia", "Psicopedagogía", "Discapacidad", version.Categoria.DISCAPACIDAD, None),
        )
        for codigo, nombre, grupo, categoria, meses in ejemplos:
            prestacion, _ = PrestacionSurge.objects.get_or_create(
                codigo=f"demo-{codigo}", defaults={"nombre": nombre}
            )
            if not prestacion.versiones.exists():
                version.objects.create(
                    prestacion=prestacion,
                    categoria=categoria,
                    tipo=version.Tipo.CRONICA if meses else version.Tipo.USO_UNICO,
                    grupo=grupo,
                    vigente_desde=date(2026, 1, 1),
                    norma_origen="Ejemplo sin vigencia normativa",
                    meses_empadronamiento=meses,
                    campos=[
                        {"clave": "pedido", "tipo": "numero", "responsable": "afiliado"},
                        {"clave": "autorizado", "tipo": "numero", "responsable": "auditor"},
                    ],
                )
        self.stdout.write("Catálogo sintético de SURGE disponible en borrador.")
