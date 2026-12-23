from django.contrib import admin
from django.core.exceptions import ValidationError
from django.template.response import TemplateResponse

from .forms import formulario_afiliado
from .models import AvisoSurge, ParametrosSurge, PrestacionSurge, VersionPrestacionSurge, VersionRequisitosSurge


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
    actions = ("previsualizar_version", "publicar_version")

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and not (obj and obj.publicada_en)

    @admin.action(description="Publicar una versión seleccionada")
    def publicar_version(self, request, queryset):
        if queryset.count() != 1:
            self.message_user(request, "Seleccioná una sola versión.", level="error")
            return
        try:
            version = self.model.publicar(queryset.get().pk, request.user)
        except ValidationError as error:
            self.message_user(request, " · ".join(error.messages), level="error")
            return
        self.message_user(request, f"Versión {version.numero} publicada.")

    @admin.action(description="Previsualizar el formulario para el afiliado")
    def previsualizar_version(self, request, queryset):
        if queryset.count() != 1:
            self.message_user(request, "Seleccioná una sola versión.", level="error")
            return
        version = queryset.get()
        try:
            version.full_clean()
        except ValidationError as error:
            self.message_user(request, " · ".join(error.messages), level="error")
            return
        return TemplateResponse(
            request,
            "admin/surge/vista_previa.html",
            {
                **self.admin_site.each_context(request),
                "title": f"Vista previa · {version}",
                "formulario": formulario_afiliado(version),
            },
        )


@admin.register(ParametrosSurge)
class ParametrosSurgeAdmin(AdministracionSurge):
    def has_add_permission(self, request):
        return super().has_add_permission(request) and not ParametrosSurge.objects.exists()


@admin.register(AvisoSurge)
class AvisoSurgeAdmin(AdministracionSurge):
    list_display = ("evento", "activo", "asunto")


@admin.register(VersionRequisitosSurge)
class VersionRequisitosSurgeAdmin(VersionPrestacionSurgeAdmin):
    list_display = ("financiador", "base", "numero", "publicada_en")
    list_filter = ("financiador",)
    readonly_fields = ("numero", "publicada_en")
