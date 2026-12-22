from rest_framework.permissions import BasePermission

PERMISO_CONFIGURAR_SURGE = "surge.configurar_surge"


def puede_configurar_surge(usuario):
    return usuario.is_authenticated and usuario.is_active and usuario.has_perm(PERMISO_CONFIGURAR_SURGE)


class PuedeConfigurarSurge(BasePermission):
    def has_permission(self, request, view):
        return getattr(request, "simulacion", None) is None and puede_configurar_surge(request.user)
