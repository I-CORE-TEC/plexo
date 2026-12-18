# Tickets desde el portal del paciente (#358): autoría de usuario o de cuenta del portal.

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('portal', '0003_alter_eventoportal_tipo'),
        ('ticketera', '0005_bandeja_institucion'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='adjuntoticket',
            name='subido_por_paciente',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='portal.cuentapaciente'),
        ),
        migrations.AddField(
            model_name='comentarioticket',
            name='autor_paciente',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='portal.cuentapaciente'),
        ),
        migrations.AddField(
            model_name='eventoticket',
            name='actor_paciente',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='portal.cuentapaciente'),
        ),
        migrations.AddField(
            model_name='ticket',
            name='cuenta_paciente',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='tickets', to='portal.cuentapaciente'),
        ),
        migrations.AlterField(
            model_name='adjuntoticket',
            name='subido_por',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AlterField(
            model_name='comentarioticket',
            name='autor',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AlterField(
            model_name='eventoticket',
            name='actor',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AlterField(
            model_name='ticket',
            name='canal',
            field=models.CharField(choices=[('web', 'Web'), ('papel', 'Papel'), ('mail', 'Mail'), ('telefono', 'Teléfono'), ('portal', 'Portal del paciente')], default='web', max_length=10),
        ),
        migrations.AlterField(
            model_name='ticket',
            name='creado_por',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='tickets_cargados', to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddConstraint(
            model_name='adjuntoticket',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('subido_por__isnull', False), ('subido_por_paciente__isnull', True)), models.Q(('subido_por__isnull', True), ('subido_por_paciente__isnull', False)), _connector='OR'), name='ticketera_adjunto_una_autoria'),
        ),
        migrations.AddConstraint(
            model_name='comentarioticket',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('autor__isnull', False), ('autor_paciente__isnull', True)), models.Q(('autor__isnull', True), ('autor_paciente__isnull', False)), _connector='OR'), name='ticketera_comentario_una_autoria'),
        ),
        migrations.AddConstraint(
            model_name='eventoticket',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('actor__isnull', False), ('actor_paciente__isnull', True)), models.Q(('actor__isnull', True), ('actor_paciente__isnull', False)), _connector='OR'), name='ticketera_evento_una_autoria'),
        ),
        migrations.AddConstraint(
            model_name='ticket',
            constraint=models.CheckConstraint(condition=models.Q(models.Q(('creado_por__isnull', False), ('cuenta_paciente__isnull', True)), models.Q(('creado_por__isnull', True), ('cuenta_paciente__isnull', False)), _connector='OR'), name='ticketera_ticket_una_autoria'),
        ),
    ]
