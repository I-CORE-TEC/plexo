"""Configuración de financiadores, sólo superusuario.

Los financiadores no cuelgan de una institución, así que no aplica el alcance
institucional de #172 (`AlcanceInstitucionalAdmin`). Para no abrir a un staff
común los catálogos de todos los financiadores, el acceso queda restringido a
superusuarios.
"""
from django.contrib import admin

from .models import CodigoFinanciador, ConfiguracionFiltrosPadron, PlazoAreaAutorizacion
from .padron_filtros import CAMPOS_FILTRO_PADRON


class SoloSuperusuarioAdmin(admin.ModelAdmin):
    def has_module_permission(self, request):
        return request.user.is_active and request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return self.has_module_permission(request)

    def has_change_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_delete_permission(self, request, obj=None):
        return self.has_module_permission(request)


@admin.register(CodigoFinanciador)
class CodigoFinanciadorAdmin(SoloSuperusuarioAdmin):
    list_display = ("financiador", "tabla", "codigo", "descripcion", "activo", "actualizado")
    list_filter = ("financiador", "tabla", "activo")
    search_fields = ("codigo", "descripcion")
    ordering = ("financiador", "tabla", "codigo")
    readonly_fields = ("actualizado",)


@admin.register(ConfiguracionFiltrosPadron)
class ConfiguracionFiltrosPadronAdmin(SoloSuperusuarioAdmin):
    list_display = ("nombre_financiador",)
    list_select_related = ("financiador",)
    fieldsets = ((None, {
        "fields": ("financiador", "campos"),
        "description": 'Ingresá claves en un arreglo JSON ordenado, por ejemplo ["localidad", "provincia", "tipo_familia"]. '
                       "Una lista vacía no ofrece filtros en el panel. Sin configuración se ofrece el catálogo completo.",
    }),)

    @admin.display(description="Financiador", ordering="financiador__nombre")
    def nombre_financiador(self, obj):
        return obj.financiador.nombre

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        form.base_fields["financiador"].label_from_instance = lambda financiador: financiador.nombre
        form.base_fields["campos"].help_text = "Claves disponibles: " + ", ".join(CAMPOS_FILTRO_PADRON)
        return form


@admin.register(PlazoAreaAutorizacion)
class PlazoAreaAutorizacionAdmin(SoloSuperusuarioAdmin):
    """Parámetro D12 (#383) hasta que exista la pantalla de parámetros de auditoría."""
    list_display = ("financiador", "area", "dias_habiles")
    list_filter = ("financiador", "area")
    ordering = ("financiador", "area")
