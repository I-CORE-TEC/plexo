"""
Organización dueña de la ticketera: un financiador o una institución (#367).

Todo el módulo trabaja con `Organizacion` (tipo + id) y no con el modelo del
dueño, así las reglas, los permisos y el catálogo son los mismos para las dos.
Lo único que cambia entre ellas está acá:

- Quién es miembro y con qué nivel. El financiador ya usa `admin`, `operador`
  y `auditor` (`MembresiaFinanciador`). En la institución se traduce el rol de
  `Membresia`: `admin` → admin; `auditor` y `reportes` → auditor (solo mira);
  el resto de los roles institucionales → operador. Con varias membresías en
  la misma institución gana el nivel más alto. El superusuario es admin en
  cualquier organización activa.
- Cómo se llega a un ticket desde una notificación.

Un financiador y una institución con el mismo id son organizaciones distintas:
todo filtro lleva el campo del tipo (`financiador_id` o `institucion_id`).
"""
from dataclasses import dataclass

FINANCIADOR = "financiador"
INSTITUCION = "institucion"
TIPOS = (FINANCIADOR, INSTITUCION)

NIVELES = ("auditor", "operador", "admin")  # de menor a mayor
NIVEL_INSTITUCION = {
    "admin": "admin",
    "auditor": "auditor",
    "reportes": "auditor",
    "configurador": "operador",
    "jefe_area": "operador",
    "administrativo": "operador",
    "enfermeria": "operador",
    "medico": "operador",
}


@dataclass(frozen=True)
class Organizacion:
    tipo: str
    id: int

    def __post_init__(self):
        if self.tipo not in TIPOS:
            raise ValueError(f"Tipo de organización desconocido: {self.tipo!r}")

    @property
    def filtro(self):
        """Filtro ORM de los registros de esta organización (`financiador_id=…`)."""
        return {f"{self.tipo}_id": self.id}

    def filtro_de(self, relacion):
        """Mismo filtro a través de una relación (`area__financiador_id=…`)."""
        return {f"{relacion}__{self.tipo}_id": self.id}

    def es_duena(self, registro):
        return registro is not None and getattr(registro, f"{self.tipo}_id") == self.id

    @property
    def carpeta(self):
        """Carpeta de adjuntos. El financiador conserva la suya (`<id>`); la
        institución lleva prefijo para no compartir carpeta con un financiador de igual id."""
        return str(self.id) if self.tipo == FINANCIADOR else f"{INSTITUCION}-{self.id}"


def de(registro):
    """La organización dueña de un registro de la ticketera (o un Financiador/Institucion)."""
    from apps.financiadores.models import Financiador
    from apps.instituciones.models import Institucion

    if isinstance(registro, Organizacion):
        return registro
    if isinstance(registro, Financiador):
        return Organizacion(FINANCIADOR, registro.pk)
    if isinstance(registro, Institucion):
        return Organizacion(INSTITUCION, registro.pk)
    if getattr(registro, "financiador_id", None):
        return Organizacion(FINANCIADOR, registro.financiador_id)
    if getattr(registro, "institucion_id", None):
        return Organizacion(INSTITUCION, registro.institucion_id)
    raise ValueError("El registro no tiene organización dueña.")


def activa(organizacion):
    """El modelo de la organización si existe y está activa; si no, None."""
    if organizacion.tipo == FINANCIADOR:
        from apps.financiadores.models import Financiador

        return Financiador.objects.filter(pk=organizacion.id, activo=True).first()
    return _instituciones_activas().filter(pk=organizacion.id).first()


def _instituciones_activas():
    """Instituciones en funcionamiento: no dadas de baja (`activa`) ni inactivas.
    Una institución «En configuración» ya tiene personal y puede usar la ticketera."""
    from apps.instituciones.models import Institucion

    return Institucion.objects.filter(activa=True).exclude(estado=Institucion.Estado.INACTIVA)


def nombre(organizacion):
    modelo = activa(organizacion)
    return modelo.nombre if modelo else ""


def _mayor(niveles):
    niveles = [n for n in niveles if n in NIVELES]
    return max(niveles, key=NIVELES.index) if niveles else None


def nivel(usuario, organizacion):
    """`admin`, `operador`, `auditor` o None (sin acceso)."""
    if organizacion.tipo == FINANCIADOR:
        from apps.financiadores.permisos import rol_financiador

        return rol_financiador(usuario, organizacion.id)
    from apps.accounts.models import Membresia
    from apps.financiadores.permisos import superusuario

    if not usuario.is_authenticated or not usuario.is_active:
        return None
    if not _instituciones_activas().filter(pk=organizacion.id).exists():
        return None
    if superusuario(usuario):
        return "admin"
    # `Membresia.objects` respeta el corte de sesión de una baja reciente (#172).
    roles = Membresia.objects.filter(
        usuario=usuario, institucion_id=organizacion.id, activo=True,
    ).values_list("rol", flat=True)
    return _mayor(NIVEL_INSTITUCION.get(rol) for rol in roles)


def niveles_de_miembros(organizacion, cuentas_activas=True):
    """usuario id → nivel, de las membresías activas (y cuentas activas, salvo que se pida lo contrario)."""
    cuentas = {"usuario__is_active": True} if cuentas_activas else {}
    if organizacion.tipo == FINANCIADOR:
        from apps.financiadores.models import MembresiaFinanciador

        return dict(MembresiaFinanciador.objects.filter(
            perfil_surge="",
            financiador_id=organizacion.id, activo=True, **cuentas,
        ).values_list("usuario_id", "rol"))
    from apps.accounts.models import Membresia

    por_usuario = {}
    for usuario_id, rol in Membresia.objects_sin_corte.filter(
            institucion_id=organizacion.id, activo=True, **cuentas,
    ).values_list("usuario_id", "rol"):
        por_usuario.setdefault(usuario_id, []).append(NIVEL_INSTITUCION.get(rol))
    return {u: n for u, niveles in por_usuario.items() if (n := _mayor(niveles))}


def enlace_ticket(ticket):
    """Ruta del frontend que abre el ticket (para notificaciones)."""
    if ticket.financiador_id:
        return f"/financiadores/tickets/{ticket.pk}"
    return f"/mesa-de-entradas/{ticket.pk}?institucion={ticket.institucion_id}"
