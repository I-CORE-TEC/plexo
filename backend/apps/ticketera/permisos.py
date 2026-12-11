"""
Quién ve y quién opera en la ticketera de un financiador (#357).

Reutiliza el esquema de PLEXO: el acceso es la membresía del financiador
(`rol_financiador`); el área se asigna en la configuración (`IntegranteArea`).

- Cualquier miembro crea tickets propios y ve los que cargó.
- Integrante de un área: ve la bandeja y el detalle de esa área. Si su rol es
  operador (o admin), además la trabaja. El auditor solo mira.
- Referente operador: además marca prioridad en su área.
- Operador de la mesa de entradas: carga a nombre de terceros.
- Admin del financiador (y superusuario, que `rol_financiador` trata como
  admin): ve, opera y configura todo.

Nunca se cruzan organizaciones: todo se calcula para UN financiador y los
tickets siempre se filtran por él. Un ticket que el usuario no puede ver se
responde como inexistente (404).
"""
from dataclasses import dataclass, field

from django.core.exceptions import PermissionDenied
from django.db.models import Q

from apps.financiadores.permisos import rol_financiador

from .models import AdjuntoTicket, ComentarioTicket, EventoTicket, IntegranteArea, Ticket

ROLES_OPERATIVOS = {"admin", "operador"}


@dataclass(frozen=True)
class Alcance:
    """Lo que un usuario puede hacer en la ticketera de un financiador."""

    usuario: object
    financiador_id: int
    rol: str
    # area_id → es referente
    areas: dict = field(default_factory=dict)
    mesa_entradas: bool = False

    @property
    def admin(self):
        return self.rol == "admin"

    @property
    def operativo(self):
        return self.rol in ROLES_OPERATIVOS

    def ve_area(self, area_id):
        return self.admin or area_id in self.areas

    def opera_area(self, area_id):
        return self.admin or (self.operativo and area_id in self.areas)

    def prioriza_area(self, area_id):
        return self.admin or (self.operativo and self.areas.get(area_id, False))

    @property
    def carga_por_terceros(self):
        return self.admin or (self.operativo and self.mesa_entradas)

    @property
    def configura(self):
        return self.admin

    @property
    def ve_todas_las_areas(self):
        return self.admin


def alcance(usuario, financiador_id):
    """El `Alcance` del usuario en el financiador, o None si no es miembro."""
    rol = rol_financiador(usuario, financiador_id)
    if not rol:
        return None
    # Incluye áreas desactivadas: sus integrantes siguen viendo los tickets
    # cerrados de esa área (desactivar no toca tickets existentes).
    integraciones = IntegranteArea.objects.filter(
        usuario=usuario, area__financiador_id=financiador_id,
    ).values_list("area_id", "referente", "area__es_mesa_entradas")
    areas, mesa = {}, False
    for area_id, referente, es_mesa in integraciones:
        areas[area_id] = referente
        mesa = mesa or es_mesa
    return Alcance(usuario=usuario, financiador_id=financiador_id, rol=rol, areas=areas, mesa_entradas=mesa)


def requerir_alcance(usuario, financiador_id):
    """`Alcance` del miembro; sin membresía activa, 403."""
    resultado = alcance(usuario, financiador_id)
    if resultado is None:
        raise PermissionDenied("No tenés acceso a la ticketera de este financiador.")
    return resultado


def alcance_de_ticket(usuario, ticket):
    """`Alcance` sobre el ticket si lo puede ver; si no, None (la vista responde 404)."""
    if not ticket.financiador_id:
        return None
    resultado = alcance(usuario, ticket.financiador_id)
    if resultado is None or not puede_ver(resultado, ticket):
        return None
    return resultado


def es_quien_cargo(alcance_usuario, ticket):
    return ticket.creado_por_id == alcance_usuario.usuario.pk


def puede_ver(alcance_usuario, ticket):
    return (ticket.financiador_id == alcance_usuario.financiador_id
            and (es_quien_cargo(alcance_usuario, ticket) or alcance_usuario.ve_area(ticket.area_id)))


def ve_internos(alcance_usuario, ticket):
    """Lado área: ve comentarios, adjuntos y eventos internos."""
    return ticket.financiador_id == alcance_usuario.financiador_id and alcance_usuario.ve_area(ticket.area_id)


def tickets_visibles(alcance_usuario, vista=None):
    """Tickets del financiador que el usuario puede ver.

    `vista="mios"`: los que cargó. `vista="bandeja"`: los de sus áreas (admin:
    todas). Sin vista: la unión de ambas.
    """
    qs = Ticket.objects.filter(financiador_id=alcance_usuario.financiador_id)
    propios = Q(creado_por=alcance_usuario.usuario)
    bandeja = Q() if alcance_usuario.admin else Q(area_id__in=list(alcance_usuario.areas))
    if vista == "mios":
        return qs.filter(propios)
    if vista == "bandeja":
        return qs.filter(bandeja) if alcance_usuario.admin or alcance_usuario.areas else qs.none()
    return qs if alcance_usuario.admin else qs.filter(propios | bandeja)


def comentarios_visibles(alcance_usuario, ticket):
    qs = ComentarioTicket.objects.filter(ticket=ticket)
    return qs if ve_internos(alcance_usuario, ticket) else qs.filter(interno=False)


def adjuntos_visibles(alcance_usuario, ticket):
    """Los adjuntos de un comentario interno siguen la visibilidad del comentario."""
    qs = AdjuntoTicket.objects.filter(ticket=ticket)
    if ve_internos(alcance_usuario, ticket):
        return qs
    return qs.filter(Q(comentario__isnull=True) | Q(comentario__interno=False))


def eventos_visibles(alcance_usuario, ticket):
    qs = EventoTicket.objects.filter(ticket=ticket)
    return qs if ve_internos(alcance_usuario, ticket) else qs.filter(interno=False)


def puede_descargar(usuario, adjunto):
    """Descarga solo para quien ve el ticket y, si es interno, el lado área."""
    ticket = adjunto.ticket
    alcance_usuario = alcance_de_ticket(usuario, ticket)
    if alcance_usuario is None:
        return False
    return adjuntos_visibles(alcance_usuario, ticket).filter(pk=adjunto.pk).exists()
