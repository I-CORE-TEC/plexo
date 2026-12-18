from django.core.exceptions import PermissionDenied
from django.db.models import Q

from apps.accounts.models import Membresia
from apps.common import ROL_CAPACIDADES, tiene_capacidad
from apps.finanzas.permisos import tiene_concesion_financiera
from apps.simulacion.contexto import autor_real
from .models import Financiador, MembresiaFinanciador


def plataforma(usuario):
    return bool(usuario.is_authenticated and usuario.is_active and (usuario.is_superuser or tiene_capacidad(usuario, "gobierno_plataforma")))


def superusuario(usuario):
    """Privilegio técnico de la identidad efectiva, nunca del autor de simulación."""
    return bool(usuario.is_authenticated and usuario.is_active and usuario.is_superuser)


def rol_financiador(usuario, financiador_id):
    if superusuario(usuario):
        return "admin"
    if not usuario.is_authenticated or not usuario.is_active:
        return None
    return MembresiaFinanciador.objects.filter(
        usuario=usuario, financiador_id=financiador_id, financiador__activo=True, activo=True,
    ).values_list("rol", flat=True).first()


def requerir_financiador(usuario, financiador_id, escritura=False, admin=False):
    if not usuario.is_authenticated or not usuario.is_active:
        raise PermissionDenied("La sesión no tiene acceso al financiador.")
    rol = rol_financiador(usuario, financiador_id)
    if not rol or (admin and rol != "admin") or (escritura and rol == "auditor"):
        raise PermissionDenied("No tenés permiso para esta operación en el financiador.")
    return rol


def puede_designar_admin_inicial(usuario, financiador_id):
    """Alta organizacional acotada; el POST revalida bajo bloqueo del financiador."""
    from apps.simulacion.perfiles import DOMINIO

    if not plataforma(usuario) or superusuario(usuario):
        return False
    if not Financiador.objects.filter(pk=financiador_id, activo=True).exists():
        return False
    return not MembresiaFinanciador.objects.filter(
        financiador_id=financiador_id, activo=True, rol="admin", usuario__is_active=True,
    ).exclude(
        Q(usuario__email__iendswith=f"@{DOMINIO}") | Q(usuario__cuenta_referencia__isnull=False),
    ).exists()


def puede_resolver_autorizaciones(usuario, financiador_id):
    """Ni administración ni plataforma sustituyen la designación explícita."""
    return bool(usuario.is_authenticated and usuario.is_active and MembresiaFinanciador.objects.filter(
        usuario=usuario, financiador_id=financiador_id, financiador__activo=True,
        activo=True, resuelve_autorizaciones=True, rol__in=["admin", "operador"],
    ).exists())


def puede_consultar_prescripciones(usuario, financiador_id):
    """Designación clínica propia; ningún rol administrativo la sustituye."""
    if (type(financiador_id) is not int or financiador_id <= 0
            or not usuario.is_authenticated or not usuario.is_active):
        return False
    real = autor_real(usuario)
    if plataforma(usuario) or (real != usuario and plataforma(real)):
        return False
    return MembresiaFinanciador.objects.filter(
        usuario=usuario, usuario__is_active=True, financiador_id=financiador_id,
        financiador__activo=True, activo=True,
    ).filter(Q(auditoria_medica=True) | Q(auditoria_odontologica=True) | Q(auditoria_servicio_social=True)).exists()


# Área del circuito (#383) → designación por persona en `MembresiaFinanciador`.
DESIGNACION_AREA = {
    "administrativa": "auditoria_administrativa",
    "medica": "auditoria_medica",
    "odontologica": "auditoria_odontologica",
    "servicio_social": "auditoria_servicio_social",
    "gerencia": "auditoria_gerencia",
}
# Ingresada y En cierre son bandejas de Auditoría Administrativa.
AREA_DE_ETAPA = {"ingresada": "administrativa", "cierre": "administrativa"}


def areas_designadas(usuario, financiador_id):
    """Áreas propias; ni administración ni plataforma las sustituyen."""
    if not usuario.is_authenticated or not usuario.is_active or plataforma(autor_real(usuario)):
        return set()
    fila = MembresiaFinanciador.objects.filter(
        usuario=usuario, financiador_id=financiador_id, financiador__activo=True, activo=True,
    ).values(*DESIGNACION_AREA.values()).first()
    return {area for area, campo in DESIGNACION_AREA.items() if fila and fila[campo]}


def puede_ver_bandeja_area(usuario, financiador_id, etapa):
    """Cada área ve su bandeja; Auditoría Administrativa, dueña de la solicitud, ve todas."""
    areas = areas_designadas(usuario, financiador_id)
    return "administrativa" in areas or AREA_DE_ETAPA.get(etapa, etapa) in areas


def circuito_en_uso(financiador_id):
    """El financiador usa el circuito entre áreas desde que designa Auditoría Administrativa (#383)."""
    return MembresiaFinanciador.objects.filter(
        financiador_id=financiador_id, activo=True, auditoria_administrativa=True,
        usuario__is_active=True,
    ).exists()


def puede_resolver_en_un_paso(usuario, financiador_id, solicitud=None):
    """Resolución en un paso (R10). Con el circuito en uso es de Auditoría Administrativa.

    Medicamentos, prótesis y órtesis conservan la regla anterior hasta el pase a
    Compras al cerrar (#389): los aprueba quien tiene lectura clínica y resuelve.
    """
    if not puede_resolver_autorizaciones(usuario, financiador_id):
        return False
    if solicitud is not None and solicitud.comun.tipo_producto_compra:
        return True
    return not circuito_en_uso(financiador_id) or "administrativa" in areas_designadas(usuario, financiador_id)


def puede_actuar_area(usuario, financiador_id, area):
    """Actuar exige la designación del área y el permiso de resolver (leer y resolver separados)."""
    return area in areas_designadas(usuario, financiador_id) and puede_resolver_autorizaciones(usuario, financiador_id)


def requerir_actuar_area(usuario, financiador_id, area):
    if not puede_actuar_area(usuario, financiador_id, area):
        raise PermissionDenied("Necesitás la designación de esta área y el permiso de resolver autorizaciones.")


def requerir_consultar_prescripciones(usuario, financiador_id):
    if not puede_consultar_prescripciones(usuario, financiador_id):
        raise PermissionDenied("Se requiere designación de Auditoría Médica, Odontológica o Servicio Social de este financiador.")


def puede_padron_protegido(usuario, financiador_id, bloque, escritura=False):
    """Designación propia; plataforma y autorizaciones no conceden este acceso."""
    if bloque not in ("salud", "cobranza") or not usuario.is_authenticated or not usuario.is_active:
        return False
    qs = MembresiaFinanciador.objects.filter(
        usuario=usuario, financiador_id=financiador_id, financiador__activo=True,
        activo=True, **{f"acceso_padron_{bloque}": True},
    )
    if escritura:
        qs = qs.filter(rol__in=["admin", "operador"])
    return qs.exists()


def requerir_padron_protegido(usuario, financiador_id, bloque, escritura=False):
    if not puede_padron_protegido(usuario, financiador_id, bloque, escritura):
        raise PermissionDenied("Necesitás designación específica para este bloque del padrón.")


def puede_gestionar_permisos_padron(usuario, financiador_id):
    return bool(usuario.is_authenticated and usuario.is_active and not plataforma(autor_real(usuario)) and MembresiaFinanciador.objects.filter(
        usuario=usuario, financiador_id=financiador_id, financiador__activo=True,
        activo=True, rol="admin",
    ).exists())


def requerir_admin_real(usuario, financiador_id):
    if not puede_gestionar_permisos_padron(usuario, financiador_id):
        raise PermissionDenied("La designación sensible requiere un administrador activo del financiador sin rol de plataforma.")


def puede_cargar_manual(usuario, financiador_id):
    return bool(usuario.is_authenticated and usuario.is_active and not plataforma(usuario)
        and MembresiaFinanciador.objects.filter(usuario=usuario, financiador_id=financiador_id,
            financiador__activo=True, activo=True, rol__in=["admin", "operador"]).exists())


def requerir_carga_manual(usuario, financiador_id):
    if not puede_cargar_manual(usuario, financiador_id):
        raise PermissionDenied("No tenés permiso para operar solicitudes manuales de este financiador.")


def puede_consultar_historia_clinica(usuario, financiador_id):
    """Admin de la organización o designado para resolver autorizaciones (#93 R6).

    Plataforma no: la lectura clínica exige una membresía real del financiador.
    """
    if not usuario.is_authenticated or not usuario.is_active or plataforma(usuario):
        return False
    return MembresiaFinanciador.objects.filter(
        usuario=usuario, financiador_id=financiador_id, financiador__activo=True, activo=True,
    ).filter(Q(rol="admin") | Q(resuelve_autorizaciones=True, rol="operador")).exists()


def requerir_consultar_historia_clinica(usuario, financiador_id):
    if not puede_consultar_historia_clinica(usuario, financiador_id):
        raise PermissionDenied("Sólo el administrador o un usuario designado consulta la historia clínica del financiador.")


def requerir_resolver_autorizaciones(usuario, financiador_id):
    if not puede_resolver_autorizaciones(usuario, financiador_id):
        raise PermissionDenied("Necesitás designación explícita para resolver autorizaciones de este financiador.")


def requerir_hospital(usuario, institucion_id, accion, area_id=None, sensible=False):
    if not tiene_concesion_financiera(usuario, accion, institucion_id, area_id, sensible=sensible):
        raise PermissionDenied("Necesitás un permiso financiero explícito para esta operación.")


def requerir_caso(usuario, caso, certificar=False):
    if superusuario(usuario):
        return
    if not usuario.is_active or not tiene_capacidad(usuario, "casos_operar", caso.institucion_id):
        raise PermissionDenied("No tenés permiso para operar este caso.")
    roles = [rol for rol, capacidades in ROL_CAPACIDADES.items() if "casos_operar" in capacidades]
    membresias = Membresia.objects.filter(usuario=usuario, institucion_id=caso.institucion_id, activo=True, rol__in=roles)
    if certificar:
        membresias = membresias.filter(rol__in=["medico", "enfermeria", "jefe_area"])
    if not membresias.filter(Q(areas=caso.area_actual_id) | Q(areas__isnull=True)).exists():
        raise PermissionDenied("La operación requiere personal autorizado del área del caso.")
