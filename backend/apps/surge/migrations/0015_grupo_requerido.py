import unicodedata

from django.db import migrations


def vincular_grupos(apps, schema_editor):
    db = schema_editor.connection.alias
    grupos = apps.get_model("surge", "GrupoSurge").objects.using(db)
    versiones = apps.get_model("surge", "VersionPrestacionSurge").objects.using(db).filter(grupo_catalogo__isnull=True)
    for original in versiones.order_by("grupo").values_list("grupo", flat=True).distinct():
        nombre = " ".join(original.split()) or "Sin grupo"
        texto = unicodedata.normalize("NFD", nombre.casefold())
        clave = "".join(c for c in texto if not unicodedata.combining(c))
        grupo, _ = grupos.get_or_create(clave=clave, defaults={"nombre": nombre})
        versiones.filter(grupo=original).update(grupo_catalogo_id=grupo.pk)


class Migration(migrations.Migration):
    dependencies = [("surge", "0014_grupos")]
    operations = [
        migrations.RunPython(vincular_grupos, migrations.RunPython.noop),
    ]
