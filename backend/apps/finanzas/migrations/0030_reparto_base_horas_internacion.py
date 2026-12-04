from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('finanzas', '0029_gasto_identidad_reintento'),
    ]

    operations = [
        migrations.AddField(
            model_name='atribucionreparto',
            name='minutos_base',
            field=models.PositiveBigIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='reglarepartoactividad',
            name='base',
            field=models.CharField(choices=[('actividad', 'Cantidad de atenciones'), ('horas_internacion', 'Horas de internación')], db_default='actividad', default='actividad', max_length=20),
        ),
        migrations.AddField(
            model_name='repartogasto',
            name='minutos_base_total',
            field=models.PositiveBigIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name='repartogasto',
            name='motivo_no_atribuido',
            field=models.CharField(blank=True, choices=[('sin_horas', 'Sin horas de internación en el período'), ('caso_sin_atencion', 'Casos con horas de internación sin atención a la que atribuir su parte')], db_default='', max_length=20),
        ),
        migrations.AlterField(
            model_name='repartogasto',
            name='motivo',
            field=models.CharField(blank=True, choices=[('sin_regla', 'Sin regla aplicable'), ('sin_cobertura', 'Sin cobertura acreditada'), ('actividad_incompleta', 'Actividad técnicamente incompleta'), ('fuente_no_elegible', 'Fuente no elegible'), ('sin_atenciones_para_atribuir', 'Hay horas de internación pero ninguna atención a la que atribuirlas')], max_length=30),
        ),
    ]
