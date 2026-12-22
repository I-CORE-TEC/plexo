from rest_framework.permissions import BasePermission

PERMISO_CONFIGURAR_SURGE = "surge.configurar_surge"


def puede_configurar_surge(usuario):
    return usuario.is_authenticated and usuario.is_active and usuario.has_perm(PERMISO_CONFIGURAR_SURGE)


class PuedeConfigurarSurge(BasePermission):
    def has_permission(self, request, view):
        return getattr(request, "simulacion", None) is None and puede_configurar_surge(request.user)


def puede_auditar_surge(usuario, financiador_id):
    from apps.financiadores.models import MembresiaFinanciador
    from apps.financiadores.permisos import puede_consultar_prescripciones

    return puede_consultar_prescripciones(usuario, financiador_id) and MembresiaFinanciador.objects.filter(
        usuario=usuario, financiador_id=financiador_id, activo=True, auditoria_medica=True,
    ).exists()
