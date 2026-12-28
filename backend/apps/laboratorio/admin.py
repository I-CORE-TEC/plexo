"""
Configuración de laboratorio, sólo para el superusuario.

Los mensajes y los resultados no están en el Admin: tienen datos de pacientes y
se ven en la bandeja y en la historia clínica, que registran cada acceso.
"""
from django.contrib import admin, messages
from django.utils import timezone

from apps.admin_alcance import AlcanceInstitucionalAdmin
from apps.simulacion.contexto import usuario_real

from .models import CodigoLoinc, EquivalenciaCodigo, HabilitacionPrestador, PrestadorLaboratorio


class SoloSuperusuario(AlcanceInstitucionalAdmin):
    def has_module_permission(self, request):
        return request.user.is_active and request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    has_change_permission = has_view_permission

    def has_add_permission(self, request):
        return self.has_module_permission(request)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CodigoLoinc)
class CodigoLoincAdmin(SoloSuperusuario, admin.ModelAdmin):
    list_display = ("codigo", "nombre", "muestra", "unidad_sugerida", "estado", "frecuente", "version")
    list_filter = ("frecuente", "estado")
    search_fields = ("codigo", "busqueda")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class HabilitacionInline(admin.TabularInline):
    model = HabilitacionPrestador
    extra = 1


@admin.register(PrestadorLaboratorio)
class PrestadorLaboratorioAdmin(SoloSuperusuario, admin.ModelAdmin):
    list_display = ("nombre", "activo", "codificacion", "creado")
    inlines = [HabilitacionInline]
    actions = ["renovar_credencial"]

    def save_model(self, request, obj, form, change):
        credencial = None if change else obj.nueva_credencial()
        super().save_model(request, obj, form, change)
        if credencial:
            self._mostrar(request, obj, credencial)

    @admin.action(description="Generar una credencial nueva (la anterior deja de servir)")
    def renovar_credencial(self, request, queryset):
        for prestador in queryset:
            credencial = prestador.nueva_credencial()
            prestador.save(update_fields=["credencial_hash"])
            self.log_change(request, prestador, "Credencial renovada")
            self._mostrar(request, prestador, credencial)

    def _mostrar(self, request, prestador, credencial):
        self.message_user(request, f"Credencial de {prestador}: {credencial} — copiala ahora, no se vuelve a mostrar.",
                          messages.WARNING)


@admin.register(EquivalenciaCodigo)
class EquivalenciaCodigoAdmin(SoloSuperusuario, admin.ModelAdmin):
    list_display = ("prestador", "codigo", "sistema", "loinc", "aprobada_por", "aprobada_at")
    list_filter = ("prestador",)
    search_fields = ("codigo", "loinc__codigo", "loinc__busqueda")
    autocomplete_fields = ("loinc",)
    readonly_fields = ("aprobada_por", "aprobada_at")
    actions = ["aprobar"]

    def has_delete_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def save_model(self, request, obj, form, change):
        # Cambiar lo que se aprobó invalida la aprobación.
        obj.aprobada_por = obj.aprobada_at = None
        super().save_model(request, obj, form, change)

    @admin.action(description="Aprobar las equivalencias elegidas")
    def aprobar(self, request, queryset):
        n = queryset.filter(aprobada_at__isnull=True).update(
            aprobada_por=usuario_real(request), aprobada_at=timezone.now())
        self.message_user(request, f"{n} equivalencias aprobadas.")
