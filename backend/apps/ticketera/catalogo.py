"""
Catálogo de la ticketera de un financiador: carga inicial y configuración (#347).

`asegurar_catalogo` crea, la primera vez que se usa la ticketera, las áreas y
los motivos del documento «Ticketera PLEXO» (sección 5), y cada área nace con
los roles genéricos (Coordinación, NN1, NN2). Después el catálogo es
del administrador: los servicios de abajo son lo único que lo cambia, validan
las reglas y levantan `motor.ErrorTicket` con un mensaje claro. Nada se borra:
se desactiva, y desactivar no toca los tickets existentes.
"""
from django.db import IntegrityError, transaction
from django.db.models import Max

from apps.financiadores.models import MembresiaFinanciador

from .models import (
    AreaTicketera, ConfiguracionTicketera, ContadorTicket, IntegranteArea, MotivoTicket, RolArea, Ticket,
    TipoSolicitante,
)
from .motor import ErrorTicket

MESA_ENTRADAS = "Mesa de entradas"
TODOS = (TipoSolicitante.AFILIADO, TipoSolicitante.PRESTADOR, TipoSolicitante.OTRO,
         TipoSolicitante.PERSONAL_INTERNO)

AREAS = (
    MESA_ENTRADAS, "Tesorería", "Liquidaciones", "Autorizaciones", "Auditoría médica", "Compras",
    "Atención al afiliado", "Beneficiarios / Padrón", "Informática", "Soporte PLEXO",
)

# Roles genéricos de cada área (#380): (nombre, coordinador). Son datos editables;
# quedan hasta que la organización defina los suyos.
ROLES_GENERICOS = (("Coordinación", True), ("NN1", False), ("NN2", False))

# (motivo, códigos de tipo de solicitante, área destino). «Otros» va al final y
# es el único `es_otros`.
MOTIVOS = (
    ("Reclamo de pago / retenciones", (TipoSolicitante.PRESTADOR,), "Tesorería"),
    ("Enviar facturas o documentación para cobrar", (TipoSolicitante.PRESTADOR,), "Liquidaciones"),
    ("Pedir una autorización", (TipoSolicitante.AFILIADO, TipoSolicitante.PRESTADOR), "Autorizaciones"),
    ("Paciente internado / novedades de internación", (TipoSolicitante.PRESTADOR,), "Auditoría médica"),
    ("Medicamentos de alto costo e insumos", (TipoSolicitante.PRESTADOR, TipoSolicitante.AFILIADO),
     "Auditoría médica"),
    ("Consulta de cobertura", (TipoSolicitante.AFILIADO,), "Atención al afiliado"),
    ("No figuro en el padrón / alta / datos personales", (TipoSolicitante.AFILIADO,),
     "Beneficiarios / Padrón"),
    ("Quiero ser prestador / afiliado", (TipoSolicitante.OTRO,), MESA_ENTRADAS),
    ("No puedo entrar / me falta un acceso en PLEXO", (TipoSolicitante.PERSONAL_INTERNO,), "Informática"),
    ("Problema con el sistema PLEXO", TODOS, "Soporte PLEXO"),
    ("Otros", TODOS, MESA_ENTRADAS),
)


def _bloquear_organizacion(financiador):
    """Candado por organización: serializa altas de catálogo y de configuración.

    Reutiliza la fila del contador de tickets. El `get_or_create` resuelve la
    carrera de la primera vez (el segundo choca con el único y relee la fila).
    """
    ContadorTicket.objects.get_or_create(financiador=financiador)
    ContadorTicket.objects.select_for_update().get(financiador=financiador)


TIPOS = (
    (TipoSolicitante.AFILIADO, "Afiliado", 1),
    (TipoSolicitante.PRESTADOR, "Prestador", 2),
    (TipoSolicitante.OTRO, "Otro", 3),
    (TipoSolicitante.PERSONAL_INTERNO, "Personal interno", 4),
)


def asegurar_tipos():
    """Crea solo los tipos de solicitante que faltan; nunca pisa uno existente.

    La migración los crea, pero un `flush` (recarga del entorno demo) los borra.
    Con los cuatro presentes cuesta una consulta.
    """
    existentes = set(TipoSolicitante.objects.values_list("codigo", flat=True))
    for codigo, nombre, orden in TIPOS:
        if codigo not in existentes:
            TipoSolicitante.objects.get_or_create(codigo=codigo, defaults={"nombre": nombre, "orden": orden})


def asegurar_catalogo(financiador):
    """Crea el catálogo inicial si el financiador no tiene ninguna área.

    Idempotente: con cualquier área existente no hace nada, así lo que el
    administrador renombró o desactivó nunca se deshace. Devuelve True si creó.
    También repone los tipos de solicitante que falten.
    """
    asegurar_tipos()
    with transaction.atomic():
        _bloquear_organizacion(financiador)
        if AreaTicketera.objects.filter(financiador=financiador).exists():
            return False
        areas = {
            nombre: AreaTicketera.objects.create(
                financiador=financiador, nombre=nombre, es_mesa_entradas=nombre == MESA_ENTRADAS,
            )
            for nombre in AREAS
        }
        for area in areas.values():
            _sembrar_roles_genericos(area)
        tipos = {t.codigo: t for t in TipoSolicitante.objects.all()}
        for orden, (nombre, codigos, area) in enumerate(MOTIVOS, start=1):
            motivo = MotivoTicket.objects.create(
                financiador=financiador, nombre=nombre, area_destino=areas[area],
                es_otros=nombre == "Otros", orden=orden,
            )
            motivo.tipos.set([tipos[codigo] for codigo in codigos])
    return True


def _sembrar_roles_genericos(area):
    RolArea.objects.bulk_create(
        [RolArea(area=area, nombre=nombre, coordinador=coordinador) for nombre, coordinador in ROLES_GENERICOS])


# --- Validaciones comunes -------------------------------------------------- #

def _nombre_valido(modelo, financiador, nombre, largo, excluir=None):
    nombre = " ".join((nombre or "").split())
    if not nombre:
        raise ErrorTicket("Indicá un nombre.")
    if len(nombre) > largo:
        raise ErrorTicket(f"El nombre no puede superar los {largo} caracteres.")
    repetidos = modelo.objects.filter(financiador=financiador, nombre__iexact=nombre)
    if excluir is not None:
        repetidos = repetidos.exclude(pk=excluir.pk)
    if repetidos.exists():
        raise ErrorTicket(f"Ya existe «{nombre}» en esta organización.")
    return nombre


def _area_activa_propia(financiador, area):
    if area is None or area.financiador_id != financiador.pk or not area.activa:
        raise ErrorTicket("El área de destino debe ser un área activa de la organización.")
    return area


def _tipos_validos(tipos):
    try:
        ids = {int(t) for t in tipos or ()}
    except (TypeError, ValueError):
        raise ErrorTicket("Los tipos de solicitante no son válidos.") from None
    if not ids:
        raise ErrorTicket("Elegí al menos un tipo de solicitante.")
    encontrados = list(TipoSolicitante.objects.filter(pk__in=ids, activo=True))
    if len(encontrados) != len(ids):
        raise ErrorTicket("Algún tipo de solicitante no existe o no está disponible.")
    return encontrados


def _guardar(instancia):
    """Guarda atrapando una carrera contra un único: nunca escapa un IntegrityError."""
    try:
        with transaction.atomic():
            instancia.save()
    except IntegrityError:
        raise ErrorTicket("Otro cambio simultáneo chocó con este. Recargá e intentá de nuevo.") from None


# --- Áreas ----------------------------------------------------------------- #

def crear_area(financiador, *, nombre, activa=True):
    with transaction.atomic():
        _bloquear_organizacion(financiador)
        area = AreaTicketera(
            financiador=financiador, activa=bool(activa),
            nombre=_nombre_valido(AreaTicketera, financiador, nombre, 120),
        )
        _guardar(area)
        _sembrar_roles_genericos(area)
    return area


def _validar_desactivacion_area(area):
    if area.es_mesa_entradas:
        raise ErrorTicket("La mesa de entradas no se puede desactivar.")
    if area.motivos.filter(activo=True).exists():
        raise ErrorTicket("El área es destino de motivos activos: reasignalos o desactivalos primero.")
    if Ticket.objects.filter(area=area).exclude(estado=Ticket.Estado.SOLUCIONADO).exists():
        raise ErrorTicket("El área tiene tickets sin solucionar: derivalos o cerralos primero.")


_SIN_DATO = object()


def _reemplazar_roles(area, roles):
    """Los roles del área pasan a ser exactamente `roles` (por nombre).

    Los integrantes de un rol que desaparece quedan sin rol. Un ticket nunca
    referencia roles, así que el historial no cambia.
    """
    pedidos = {}
    for fila in roles:
        nombre = " ".join((fila.get("nombre") or "").split())
        if not nombre:
            raise ErrorTicket("Indicá un nombre para cada rol.")
        if len(nombre) > 60:
            raise ErrorTicket("El nombre del rol no puede superar los 60 caracteres.")
        if nombre.lower() in pedidos:
            raise ErrorTicket(f"Hay dos roles con el nombre «{nombre}».")
        pedidos[nombre.lower()] = (nombre, bool(fila.get("coordinador", False)))
    if sum(1 for _, coordinador in pedidos.values() if coordinador) > 1:
        raise ErrorTicket("Un área tiene un solo rol coordinador.")
    existentes = {r.nombre.lower(): r for r in area.roles.all()}
    area.roles.exclude(pk__in=[r.pk for clave, r in existentes.items() if clave in pedidos]).delete()
    area.roles.update(coordinador=False)
    for clave, (nombre, coordinador) in pedidos.items():
        RolArea.objects.update_or_create(
            pk=existentes[clave].pk if clave in existentes else None,
            defaults={"area": area, "nombre": nombre, "coordinador": coordinador},
        )


def _reemplazar_integrantes(area, integrantes):
    pedidos = {}
    for fila in integrantes:
        try:
            usuario_id = int(fila["usuario"])
        except (KeyError, TypeError, ValueError):
            raise ErrorTicket("Cada integrante necesita un usuario válido.") from None
        if usuario_id in pedidos:
            raise ErrorTicket("Una persona no puede figurar dos veces en el área.")
        pedidos[usuario_id] = (bool(fila.get("referente", False)), fila.get("rol_area", _SIN_DATO))
    miembros = set(MembresiaFinanciador.objects.filter(
        financiador_id=area.financiador_id, usuario_id__in=pedidos, activo=True, usuario__is_active=True,
    ).values_list("usuario_id", flat=True))
    if set(pedidos) - miembros:
        raise ErrorTicket("Solo pueden integrar el área personas con acceso activo a la organización.")
    roles = {r.nombre.lower(): r for r in area.roles.all()}
    resueltos = {}
    for usuario_id, (_, nombre) in pedidos.items():
        nombre = " ".join(nombre.split()) if isinstance(nombre, str) else nombre
        if nombre is _SIN_DATO:
            continue
        if not nombre:
            resueltos[usuario_id] = None
        elif nombre.lower() in roles:
            resueltos[usuario_id] = roles[nombre.lower()]
        else:
            raise ErrorTicket(f"El rol «{nombre}» no existe en el área.")
    area.integrantes.exclude(usuario_id__in=pedidos).delete()
    for usuario_id, (referente, _) in pedidos.items():
        defaults = {"referente": referente}
        if usuario_id in resueltos:
            defaults["rol"] = resueltos[usuario_id]
        IntegranteArea.objects.update_or_create(area=area, usuario_id=usuario_id, defaults=defaults)


def actualizar_area(area, *, nombre=None, activa=None, integrantes=None, roles=None):
    """Cambia nombre, estado, roles e integrantes; `roles` e `integrantes` reemplazan el conjunto."""
    with transaction.atomic():
        area = AreaTicketera.objects.select_for_update().get(pk=area.pk)
        if nombre is not None:
            area.nombre = _nombre_valido(AreaTicketera, area.financiador, nombre, 120, excluir=area)
        if activa is not None and bool(activa) != area.activa:
            if not activa:
                _validar_desactivacion_area(area)
            area.activa = bool(activa)
        _guardar(area)
        if roles is not None:
            _reemplazar_roles(area, roles)
        if integrantes is not None:
            _reemplazar_integrantes(area, integrantes)
    return area


# --- Parámetros ------------------------------------------------------------ #

def dias_alerta_sin_tomar(financiador):
    """Días sin tomar antes de avisar al coordinador; 5 si nadie lo configuró."""
    fila = ConfiguracionTicketera.objects.filter(financiador=financiador).first()
    return fila.dias_alerta_sin_tomar if fila else ConfiguracionTicketera._meta.get_field(
        "dias_alerta_sin_tomar").default


def actualizar_parametros(financiador, dias):
    if isinstance(dias, bool) or not isinstance(dias, int) or not 0 <= dias <= 365:
        raise ErrorTicket("Indicá los días como un número entero entre 0 y 365.")
    with transaction.atomic():
        _bloquear_organizacion(financiador)
        ConfiguracionTicketera.objects.update_or_create(
            financiador=financiador, defaults={"dias_alerta_sin_tomar": dias})
    return dias


# --- Motivos --------------------------------------------------------------- #

def crear_motivo(financiador, *, nombre, area_destino, tipos, activo=True):
    with transaction.atomic():
        _bloquear_organizacion(financiador)
        motivo = MotivoTicket(
            financiador=financiador, activo=bool(activo),
            nombre=_nombre_valido(MotivoTicket, financiador, nombre, 160),
            area_destino=_area_activa_propia(financiador, area_destino),
            orden=(MotivoTicket.objects.filter(financiador=financiador).aggregate(m=Max("orden"))["m"] or 0) + 1,
        )
        encontrados = _tipos_validos(tipos)
        _guardar(motivo)
        motivo.tipos.set(encontrados)
    return motivo


def actualizar_motivo(motivo, *, nombre=None, area_destino=None, tipos=None, activo=None):
    with transaction.atomic():
        motivo = MotivoTicket.objects.select_for_update().get(pk=motivo.pk)
        financiador = motivo.financiador
        if nombre is not None:
            motivo.nombre = _nombre_valido(MotivoTicket, financiador, nombre, 160, excluir=motivo)
        if area_destino is not None and area_destino.pk != motivo.area_destino_id:
            if motivo.es_otros:
                raise ErrorTicket("«Otros» siempre llega a la mesa de entradas.")
            motivo.area_destino = _area_activa_propia(financiador, area_destino)
        if activo is not None:
            if not activo and motivo.es_otros:
                raise ErrorTicket("«Otros» no se puede desactivar.")
            if activo and not motivo.area_destino.activa:
                raise ErrorTicket("Para activar el motivo, su área de destino debe estar activa.")
            motivo.activo = bool(activo)
        encontrados = _tipos_validos(tipos) if tipos is not None else None
        _guardar(motivo)
        if encontrados is not None:
            motivo.tipos.set(encontrados)
    return motivo
