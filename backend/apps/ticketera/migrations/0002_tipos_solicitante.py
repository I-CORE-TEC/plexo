"""Catálogo global de tipos de solicitante (#347)."""
from django.db import migrations

TIPOS = [
    ("afiliado", "Afiliado", 1),
    ("prestador", "Prestador", 2),
    ("otro", "Otro", 3),
    ("personal_interno", "Personal interno", 4),
]


def crear_tipos(apps, schema_editor):
    TipoSolicitante = apps.get_model("ticketera", "TipoSolicitante")
    for codigo, nombre, orden in TIPOS:
        TipoSolicitante.objects.update_or_create(codigo=codigo, defaults={"nombre": nombre, "orden": orden})


def quitar_tipos(apps, schema_editor):
    TipoSolicitante = apps.get_model("ticketera", "TipoSolicitante")
    TipoSolicitante.objects.filter(codigo__in=[codigo for codigo, _, _ in TIPOS]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("ticketera", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(crear_tipos, quitar_tipos),
    ]
