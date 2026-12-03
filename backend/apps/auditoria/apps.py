from django.apps import AppConfig


class AuditoriaConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.auditoria"
    verbose_name = "auditoría de accesos"

    def ready(self):
        from apps.auditoria import checks  # noqa: F401  (registra los checks de despliegue)
