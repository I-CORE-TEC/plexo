"""Add OSTEL identity fields and the titular-change expiry to ``Afiliado`` (#320).

Additive only: three blank-by-default text fields (CODEMP, CARNET, NIV) and one
nullable date. No unique constraint, so history is preserved.
"""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("financiadores", "0022_retirar_borradorregladerechos"),
    ]

    operations = [
        migrations.AddField(
            model_name="afiliado",
            name="codemp",
            field=models.CharField(blank=True, db_default="", default="", max_length=40),
        ),
        migrations.AddField(
            model_name="afiliado",
            name="carnet",
            field=models.CharField(blank=True, db_default="", default="", max_length=40),
        ),
        migrations.AddField(
            model_name="afiliado",
            name="niv",
            field=models.CharField(blank=True, db_default="", default="", max_length=10),
        ),
        migrations.AddField(
            model_name="afiliado",
            name="vence_cambio_titular",
            field=models.DateField(blank=True, null=True),
        ),
    ]
