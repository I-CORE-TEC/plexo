from django.db import migrations

# Copia fija de `catalogo.ROLES_GENERICOS`: una migración no importa código vivo.
ROLES_GENERICOS = (("Coordinación", True), ("NN1", False), ("NN2", False))


def sembrar_roles(apps, schema_editor):
    """Áreas existentes sin ningún rol: les deja los roles genéricos (#380).

    Un área que ya tiene roles no se toca. Solo crea filas; no cambia tickets.
    """
    Area = apps.get_model("ticketera", "AreaTicketera")
    RolArea = apps.get_model("ticketera", "RolArea")
    nuevas = [
        RolArea(area_id=area_id, nombre=nombre, coordinador=coordinador)
        for area_id in Area.objects.filter(roles__isnull=True).values_list("pk", flat=True)
        for nombre, coordinador in ROLES_GENERICOS
    ]
    RolArea.objects.bulk_create(nuevas, batch_size=500)


class Migration(migrations.Migration):

    dependencies = [
        ("ticketera", "0003_sin_referente"),
    ]

    operations = [
        migrations.RunPython(sembrar_roles, migrations.RunPython.noop),
    ]
