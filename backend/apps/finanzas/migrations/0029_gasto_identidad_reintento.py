from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("finanzas", "0028_valorcomponente_motivo_importe_cero"),
    ]

    operations = [
        migrations.AddField(
            model_name="gasto",
            name="clave_reintento",
            field=models.UUIDField(blank=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="gasto",
            name="referencia_documento",
            field=models.CharField(blank=True, db_default="", default="", max_length=120),
        ),
        migrations.AddConstraint(
            model_name="gasto",
            constraint=models.UniqueConstraint(
                condition=models.Q(("clave_reintento__isnull", False)),
                fields=("institucion", "clave_reintento"),
                name="gasto_clave_reintento_unica",
            ),
        ),
    ]
