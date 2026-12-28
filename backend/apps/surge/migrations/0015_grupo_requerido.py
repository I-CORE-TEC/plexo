from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("surge", "0014_grupos")]
    operations = [
        migrations.AlterField(
            model_name="versionprestacionsurge",
            name="grupo_catalogo",
            field=models.ForeignKey(
                blank=True, on_delete=models.PROTECT, related_name="versiones", to="surge.gruposurge",
            ),
        ),
    ]
