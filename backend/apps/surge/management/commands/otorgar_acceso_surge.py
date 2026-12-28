from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Otorga configuración de SURGE a una cuenta activa de PLEXO autorizada por I-CORE."

    def add_arguments(self, parser):
        parser.add_argument("cuenta", help="Identificador de inicio de sesión de PLEXO")

    def handle(self, *args, **options):
        usuario_modelo = get_user_model()
        try:
            usuario = usuario_modelo.objects.get_by_natural_key(options["cuenta"])
        except usuario_modelo.DoesNotExist as error:
            raise CommandError("La cuenta no existe en este entorno.") from error
        if not usuario.is_active:
            raise CommandError("La cuenta debe estar activa.")
        permiso = Permission.objects.get(content_type__app_label="surge", codename="configurar_surge")
        usuario.user_permissions.add(permiso)
        self.stdout.write(self.style.SUCCESS("Permiso de configuración de SURGE asignado."))
