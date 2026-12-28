"""Admin de la ticketera: solo lectura. Todo cambio pasa por `motor.py` y `catalogo.py`.

Ticket y evento pueden apuntar a una cuenta del portal del paciente (#358): son
datos de pacientes, así que su lectura pide motivo y queda registrada (#172).
"""
from django.contrib import admin

from apps.admin_alcance import AlcanceInstitucionalAdmin
from apps.admin_lecturas import LecturaAuditadaAdmin

from .models import AreaTicketera, EventoTicket, MotivoTicket, Ticket


class SoloLecturaAdmin(AlcanceInstitucionalAdmin, admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AreaTicketera)
class AreaTicketeraAdmin(SoloLecturaAdmin):
    list_display = ("nombre", "financiador", "institucion", "activa", "es_mesa_entradas")
    list_filter = ("activa", "es_mesa_entradas")
    search_fields = ("nombre",)


@admin.register(MotivoTicket)
class MotivoTicketAdmin(SoloLecturaAdmin):
    list_display = ("nombre", "financiador", "institucion", "area_destino", "activo", "es_otros", "orden")
    list_filter = ("activo", "es_otros")
    search_fields = ("nombre",)


@admin.register(Ticket)
class TicketAdmin(LecturaAuditadaAdmin, SoloLecturaAdmin):
    list_display = ("codigo", "financiador", "institucion", "estado", "prioridad", "motivo", "area", "creado")
    list_filter = ("estado", "prioridad", "canal")
    search_fields = ("solicitante_nombre",)


@admin.register(EventoTicket)
class EventoTicketAdmin(LecturaAuditadaAdmin, SoloLecturaAdmin):
    list_display = ("ticket", "tipo", "actor", "creado")
    list_filter = ("tipo",)
