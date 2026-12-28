from rest_framework.permissions import BasePermission

PERMISO_CONFIGURAR_SURGE = "surge.configurar_surge"


def puede_configurar_surge(usuario):
    return usuario.is_authenticated and usuario.is_active and usuario.has_perm(PERMISO_CONFIGURAR_SURGE)


class PuedeConfigurarSurge(BasePermission):
    def has_permission(self, request, view):
        return getattr(request, "simulacion", None) is None and puede_configurar_surge(request.user)


def puede_auditar_surge(usuario, financiador_id):
    from apps.financiadores.models import MembresiaFinanciador
    from apps.financiadores.permisos import plataforma, puede_consultar_prescripciones

    if not usuario.is_authenticated or not usuario.is_active or plataforma(usuario):
        return False
    if MembresiaFinanciador.objects.filter(
        usuario=usuario, financiador_id=financiador_id, financiador__activo=True, activo=True, perfil_surge="medico",
    ).exists():
        return True
    return puede_consultar_prescripciones(usuario, financiador_id) and MembresiaFinanciador.objects.filter(
        usuario=usuario, financiador_id=financiador_id, activo=True, auditoria_medica=True,
    ).exists()


def integrantes_auditoria_2(financiador_id):
    from apps.financiadores.models import MembresiaFinanciador

    return MembresiaFinanciador.objects.filter(
        financiador_id=financiador_id, financiador__activo=True, activo=True,
        usuario__is_active=True,
        usuario__id__in=_integrantes_configurados(financiador_id), perfil_surge__in=["", "externo"],
    )


def _integrantes_configurados(financiador_id):
    from .models import CircuitoApelacionSurge

    return CircuitoApelacionSurge.objects.filter(financiador_id=financiador_id).values("integrantes")


def puede_auditar_surge_segunda_instancia(usuario, financiador_id):
    from apps.financiadores.permisos import plataforma

    return (
        usuario.is_authenticated and usuario.is_active and not plataforma(usuario)
        and integrantes_auditoria_2(financiador_id).filter(usuario=usuario).exists()
    )


def puede_configurar_apelaciones(usuario, financiador_id):
    from apps.financiadores.models import MembresiaFinanciador

    return usuario.is_authenticated and usuario.is_active and MembresiaFinanciador.objects.filter(
        usuario=usuario, financiador_id=financiador_id, financiador__activo=True, activo=True, rol="admin",
    ).exists()
