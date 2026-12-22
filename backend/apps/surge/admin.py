from django.contrib import admin
from django.core.exceptions import ValidationError

from .models import PrestacionSurge, VersionPrestacionSurge


class AdministracionSurge(admin.ModelAdmin):
    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(PrestacionSurge)
class PrestacionSurgeAdmin(AdministracionSurge):
    list_display = ("codigo", "nombre")
    search_fields = ("codigo", "nombre")


@admin.register(VersionPrestacionSurge)
class VersionPrestacionSurgeAdmin(AdministracionSurge):
    list_display = ("prestacion", "numero", "categoria", "tipo", "vigente_desde", "publicada_en")
    list_filter = ("categoria", "tipo")
    readonly_fields = ("numero", "publicada_en", "publicada_por")
    actions = ("publicar_version",)

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and not (obj and obj.publicada_en)

    @admin.action(description="Publicar una versión seleccionada")
    def publicar_version(self, request, queryset):
        if queryset.count() != 1:
            self.message_user(request, "Seleccioná una sola versión.", level="error")
            return
        try:
            version = VersionPrestacionSurge.publicar(queryset.get().pk, request.user)
        except ValidationError as error:
            self.message_user(request, " · ".join(error.messages), level="error")
            return
        self.message_user(request, f"Versión {version.numero} publicada.")
