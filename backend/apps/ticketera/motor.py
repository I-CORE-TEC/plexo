"""
Reglas del ticket: la única puerta para cambiar estado, área y prioridad (#348).

Cada función valida quién actúa (`PermissionDenied` → 403) y la regla
(`ErrorTicket` → 400 con el texto), relee el ticket con candado dentro de la
transacción y deja su evento en el historial. Nada fuera de este módulo hace
`update` de `estado`, `area`, `prioridad`, `tomado_*`, `en_area_desde` ni `alerta_sin_tomar_en`.

Estados: Recibido → En análisis (tomar) → Esperando un dato tuyo (pedir un
dato) → En análisis (responde quien cargó) → Solucionado (final). Derivar
devuelve el ticket a Recibido en el área nueva.

Los adjuntos llegan ya validados y guardados por `adjuntos.py` como
descriptores `{ruta, nombre, content_type, tamano, sha256}`; acá solo se
registran, dentro de la misma transacción que el alta o el comentario.
"""
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from apps.portal.models import CuentaPaciente

from . import organizacion as org
from . import permisos
from .models import (
    AdjuntoTicket, AreaTicketera, ComentarioTicket, ContadorTicket, EventoTicket,
    MotivoTicket, Ticket, TipoSolicitante,
)

Estado = Ticket.Estado
CANALES_TERCEROS = {Ticket.Canal.PAPEL, Ticket.Canal.MAIL, Ticket.Canal.TELEFONO}
ABIERTOS = {Estado.RECIBIDO, Estado.EN_ANALISIS, Estado.ESPERANDO_DATO}
DERIVABLES = {Estado.RECIBIDO, Estado.EN_ANALISIS}


class ErrorTicket(Exception):
    """Regla de la ticketera incumplida. La API la traduce a un 400 con el texto."""


def _bloquear(ticket):
    """Relee el ticket con candado: la instancia de la vista es una foto vieja."""
    return Ticket.objects.select_for_update().get(pk=ticket.pk)


def _autoria(actor, campo, campo_paciente):
    """El actor va al campo de usuario o, si es una cuenta del portal (#358), al del paciente."""
    return {campo_paciente: actor} if isinstance(actor, CuentaPaciente) else {campo: actor}


def _evento(ticket, tipo, actor, **campos):
    return EventoTicket.objects.create(ticket=ticket, tipo=tipo, **_autoria(actor, "actor", "actor_paciente"),
                                       **campos)


def _cambiar_estado(ticket, nuevo, actor, detalle=""):
    anterior = ticket.estado
    ticket.estado = nuevo
    _evento(ticket, EventoTicket.Tipo.CAMBIO_ESTADO, actor,
            estado_anterior=anterior, estado_nuevo=nuevo, detalle=detalle)


def _texto_obligatorio(texto, mensaje):
    texto = (texto or "").strip()
    if not texto:
        raise ErrorTicket(mensaje)
    return texto


def _registrar_adjuntos(ticket, actor, adjuntos, comentario=None):
    interno = bool(comentario and comentario.interno)
    for datos in adjuntos or ():
        adjunto = AdjuntoTicket.objects.create(ticket=ticket, comentario=comentario,
                                               **_autoria(actor, "subido_por", "subido_por_paciente"), **datos)
        _evento(ticket, EventoTicket.Tipo.ADJUNTO, actor, adjunto=adjunto, comentario=comentario,
                detalle=adjunto.nombre, interno=interno)


def _comentario(ticket, actor, texto, interno=False, es_pedido_dato=False, adjuntos=()):
    comentario = ComentarioTicket.objects.create(
        ticket=ticket, texto=texto, interno=interno, es_pedido_dato=es_pedido_dato,
        **_autoria(actor, "autor", "autor_paciente"),
    )
    _evento(ticket, EventoTicket.Tipo.COMENTARIO, actor, comentario=comentario, interno=interno)
    _registrar_adjuntos(ticket, actor, adjuntos, comentario)
    return comentario


def _guardar(ticket, campos):
    ticket.save(update_fields=[*campos, "actualizado"])
    return ticket


def _alcance_operativo(usuario, ticket):
    """El lado área del ticket: quien puede trabajarlo. Si no, 403."""
    alcance = permisos.requerir_alcance(usuario, org.de(ticket))
    if not alcance.opera_area(ticket.area_id):
        raise PermissionDenied("No podés operar tickets de esta área.")
    return alcance


# --- Alta ----------------------------------------------------------------- #

def _siguiente_numero(organizacion):
    """Próximo número de la organización, con el contador bloqueado.

    El `get_or_create` resuelve la carrera del primer ticket: si dos altas
    crean el contador a la vez, una choca con el único y relee la fila ya
    confirmada. El `select_for_update` serializa las altas hasta el commit, así
    el número no se repite aunque lleguen juntas.
    """
    ContadorTicket.objects.get_or_create(**organizacion.filtro)
    contador = ContadorTicket.objects.select_for_update().get(**organizacion.filtro)
    contador.ultimo += 1
    contador.save(update_fields=["ultimo"])
    return contador.ultimo


def crear(*, financiador=None, institucion=None, usuario, motivo, descripcion, tipo_solicitante=None,
          canal=Ticket.Canal.WEB, solicitante_nombre="", solicitante_identificacion="",
          solicitante_contacto="", adjuntos=()):
    """Alta de un ticket: el área sale del motivo y queda Recibido.

    Alta propia (`canal=web`): cualquier miembro, como personal interno y a su
    nombre. Alta a nombre de terceros (papel, mail, teléfono): solo operadores
    de la mesa de entradas y admin, con el nombre del solicitante.

    La organización dueña es `financiador` o `institucion`, exactamente una.
    """
    if (financiador is None) == (institucion is None):
        raise ValueError("El ticket pertenece a un financiador o a una institución, exactamente uno.")
    organizacion = org.de(financiador or institucion)
    alcance = permisos.requerir_alcance(usuario, organizacion)
    if canal == Ticket.Canal.WEB:
        interno = TipoSolicitante.objects.get(codigo=TipoSolicitante.PERSONAL_INTERNO)
        if tipo_solicitante is not None and tipo_solicitante.pk != interno.pk:
            raise ErrorTicket("El alta propia se registra como personal interno; "
                              "para otro tipo de solicitante, cargalo desde la mesa de entradas.")
        tipo_solicitante = interno
        solicitante_nombre = usuario.nombre_completo or usuario.email
        solicitante_identificacion = ""
        solicitante_contacto = usuario.email
    elif canal in CANALES_TERCEROS:
        if not alcance.carga_por_terceros:
            raise PermissionDenied("Solo la mesa de entradas carga tickets a nombre de terceros.")
        solicitante_nombre = _texto_obligatorio(solicitante_nombre, "Indicá el nombre del solicitante.")
        if tipo_solicitante is None:
            raise ErrorTicket("Indicá el tipo de solicitante.")
    else:
        raise ErrorTicket("El canal de origen no es válido.")
    if not tipo_solicitante.activo:
        raise ErrorTicket("El tipo de solicitante no está disponible.")
    if not organizacion.es_duena(motivo) or not motivo.activo:
        raise ErrorTicket("El motivo no está disponible.")
    if not motivo.tipos.filter(pk=tipo_solicitante.pk).exists():
        raise ErrorTicket("El motivo elegido no corresponde a ese tipo de solicitante.")
    descripcion = _texto_obligatorio(descripcion, "Contá brevemente qué necesitás.")

    with transaction.atomic():
        area = AreaTicketera.objects.get(pk=motivo.area_destino_id)
        if not area.activa:
            raise ErrorTicket("El área de ese motivo no está disponible. Elegí «Otros».")
        ticket = Ticket.objects.create(
            **organizacion.filtro, en_area_desde=timezone.now(), numero=_siguiente_numero(organizacion),
            tipo_solicitante=tipo_solicitante, motivo=motivo, area=area,
            estado=Estado.RECIBIDO, descripcion=descripcion,
            solicitante_nombre=solicitante_nombre[:160],
            solicitante_identificacion=(solicitante_identificacion or "").strip()[:60],
            solicitante_contacto=(solicitante_contacto or "").strip()[:160],
            canal=canal, creado_por=usuario,
        )
        _evento(ticket, EventoTicket.Tipo.ALTA, usuario, estado_nuevo=Estado.RECIBIDO,
                area_nueva=area, detalle=f"Canal: {ticket.get_canal_display()}")
        _registrar_adjuntos(ticket, usuario, adjuntos)
    return ticket


# --- Transiciones del lado área ------------------------------------------ #

@transaction.atomic
def tomar(ticket, usuario):
    ticket = _bloquear(ticket)
    _alcance_operativo(usuario, ticket)
    if ticket.tomado_por_id:
        raise ErrorTicket(f"Este ticket ya lo tomó {ticket.tomado_por.nombre_completo or ticket.tomado_por.email}.")
    if ticket.estado != Estado.RECIBIDO:
        raise ErrorTicket("Solo se toma un ticket recibido.")
    _cambiar_estado(ticket, Estado.EN_ANALISIS, usuario)
    ticket.tomado_por = usuario
    ticket.tomado_en = timezone.now()
    return _guardar(ticket, ["estado", "tomado_por", "tomado_en"])


@transaction.atomic
def pedir_dato(ticket, usuario, texto, adjuntos=()):
    ticket = _bloquear(ticket)
    _alcance_operativo(usuario, ticket)
    texto = _texto_obligatorio(texto, "Escribí qué dato necesitás.")
    if ticket.estado != Estado.EN_ANALISIS:
        raise ErrorTicket("Solo se pide un dato con el ticket en análisis.")
    _comentario(ticket, usuario, texto, es_pedido_dato=True, adjuntos=adjuntos)
    _cambiar_estado(ticket, Estado.ESPERANDO_DATO, usuario)
    return _guardar(ticket, ["estado"])


@transaction.atomic
def solucionar(ticket, usuario, texto):
    ticket = _bloquear(ticket)
    _alcance_operativo(usuario, ticket)
    texto = _texto_obligatorio(texto, "Escribí el comentario de cierre.")
    if ticket.estado not in ABIERTOS:
        raise ErrorTicket("El ticket ya está solucionado.")
    _comentario(ticket, usuario, texto)
    _cambiar_estado(ticket, Estado.SOLUCIONADO, usuario)
    ticket.cerrado = timezone.now()
    return _guardar(ticket, ["estado", "cerrado"])


@transaction.atomic
def derivar(ticket, usuario, area, motivo):
    ticket = _bloquear(ticket)
    _alcance_operativo(usuario, ticket)
    motivo = _texto_obligatorio(motivo, "Indicá el motivo de la derivación.")
    if ticket.estado not in DERIVABLES:
        raise ErrorTicket("Solo se deriva un ticket recibido o en análisis.")
    if area is None or not org.de(ticket).es_duena(area) or not area.activa:
        raise ErrorTicket("El área de destino no está disponible.")
    if area.pk == ticket.area_id:
        raise ErrorTicket("El ticket ya está en esa área.")
    anterior = ticket.area
    ticket.area = area
    _evento(ticket, EventoTicket.Tipo.DERIVACION, usuario, area_anterior=anterior, area_nueva=area,
            estado_anterior=ticket.estado, estado_nuevo=Estado.RECIBIDO, detalle=motivo)
    if ticket.estado != Estado.RECIBIDO:
        _cambiar_estado(ticket, Estado.RECIBIDO, usuario, detalle="Derivado a otra área")
    # Llega sin responsable: el historial de quién lo tomó vive en los eventos.
    ticket.tomado_por = None
    ticket.tomado_en = None
    ticket.alerta_sin_tomar_en = None
    ticket.en_area_desde = timezone.now()
    return _guardar(ticket, ["area", "estado", "tomado_por", "tomado_en", "alerta_sin_tomar_en", "en_area_desde"])


@transaction.atomic
def registrar_alerta_sin_tomar(ticket, ahora, llegada_esperada=None):
    """Marca que se avisó por la llegada actual. None si ya no corresponde avisar.

    `llegada_esperada` es la llegada al área con la que se calculó el plazo: si el ticket
    se derivó mientras tanto, ese plazo ya no vale.
    """
    ticket = _bloquear(ticket)
    if llegada_esperada is not None and ticket.en_area_desde != llegada_esperada:
        return None
    if ticket.estado != Estado.RECIBIDO or ticket.tomado_por_id or ticket.alerta_sin_tomar_en:
        return None
    Ticket.objects.filter(pk=ticket.pk).update(alerta_sin_tomar_en=ahora)
    ticket.alerta_sin_tomar_en = ahora
    return ticket


@transaction.atomic
def marcar_prioridad(ticket, usuario, prioridad):
    ticket = _bloquear(ticket)
    alcance = permisos.requerir_alcance(usuario, org.de(ticket))
    if not alcance.prioriza_area(ticket.area_id):
        raise PermissionDenied("Solo el referente del área marca la prioridad.")
    if prioridad not in Ticket.Prioridad.values:
        raise ErrorTicket("La prioridad no es válida.")
    if ticket.estado == Estado.SOLUCIONADO:
        raise ErrorTicket("No se cambia la prioridad de un ticket solucionado.")
    if ticket.prioridad == prioridad:
        return ticket
    _evento(ticket, EventoTicket.Tipo.PRIORIDAD, usuario,
            detalle=f"{ticket.get_prioridad_display()} → {Ticket.Prioridad(prioridad).label}")
    ticket.prioridad = prioridad
    return _guardar(ticket, ["prioridad"])


# --- Comentarios (ambos lados) ------------------------------------------- #

@transaction.atomic
def comentar(ticket, usuario, texto, interno=False, adjuntos=()):
    """Comentario de quien cargó el ticket o del lado área.

    Lo interno lo decide operar el área: quien cargó el ticket sin operarla no
    deja internos. Si quien cargó el ticket deja un comentario no interno con
    el ticket esperando un dato, vuelve a En análisis; un interno no cambia el estado.
    """
    ticket = _bloquear(ticket)
    texto = _texto_obligatorio(texto, "El comentario no puede estar vacío.")
    alcance = permisos.requerir_alcance(usuario, org.de(ticket))
    opera = alcance.opera_area(ticket.area_id)
    propio = permisos.es_quien_cargo(alcance, ticket)
    if not (propio or opera):
        raise PermissionDenied("No podés comentar este ticket.")
    if interno and not opera:
        raise ErrorTicket("Quien cargó el ticket no deja comentarios internos.")
    if ticket.estado == Estado.SOLUCIONADO:
        raise ErrorTicket("El ticket está solucionado y no admite comentarios.")
    _comentario(ticket, usuario, texto, interno=bool(interno), adjuntos=adjuntos)
    if propio and not interno and ticket.estado == Estado.ESPERANDO_DATO:
        _cambiar_estado(ticket, Estado.EN_ANALISIS, usuario, detalle="Respondió el solicitante")
        return _guardar(ticket, ["estado"])
    return _guardar(ticket, [])


# --- Portal del paciente (#358) ------------------------------------------ #

def _nombre_paciente(cuenta):
    return f"{cuenta.nombre} {cuenta.apellido}".strip() or cuenta.email


def crear_desde_portal(*, financiador, cuenta, motivo, descripcion, adjuntos=()):
    """Alta del afiliado desde el portal: tipo afiliado, canal portal, a su nombre.

    Quien llama ya comprobó que la cuenta tiene identidad validada y cobertura
    vigente en `financiador` (`portal_tickets.financiadores_de`). El área sale del
    motivo, igual que en el core.
    """
    tipo = TipoSolicitante.objects.get(codigo=TipoSolicitante.AFILIADO)
    if motivo.financiador_id != financiador.pk or not motivo.activo:
        raise ErrorTicket("El motivo no está disponible.")
    if not motivo.tipos.filter(pk=tipo.pk).exists():
        raise ErrorTicket("El motivo elegido no corresponde a ese tipo de solicitante.")
    descripcion = _texto_obligatorio(descripcion, "Contá brevemente qué necesitás.")

    with transaction.atomic():
        area = AreaTicketera.objects.get(pk=motivo.area_destino_id)
        if not area.activa:
            raise ErrorTicket("El área de ese motivo no está disponible. Elegí «Otros».")
        ticket = Ticket.objects.create(
            financiador=financiador, en_area_desde=timezone.now(), numero=_siguiente_numero(org.de(financiador)),
            tipo_solicitante=tipo, motivo=motivo, area=area, estado=Estado.RECIBIDO, descripcion=descripcion,
            solicitante_nombre=_nombre_paciente(cuenta)[:160],
            solicitante_identificacion=f"DNI {cuenta.documento}"[:60],
            solicitante_contacto=cuenta.email[:160],
            canal=Ticket.Canal.PORTAL, cuenta_paciente=cuenta,
        )
        _evento(ticket, EventoTicket.Tipo.ALTA, cuenta, estado_nuevo=Estado.RECIBIDO,
                area_nueva=area, detalle=f"Canal: {ticket.get_canal_display()}")
        _registrar_adjuntos(ticket, cuenta, adjuntos)
    return ticket


@transaction.atomic
def comentar_desde_portal(ticket, cuenta, texto, adjuntos=()):
    """Comentario del afiliado en su ticket: nunca interno; responde un pedido de dato."""
    ticket = _bloquear(ticket)
    if ticket.cuenta_paciente_id != cuenta.pk:
        raise PermissionDenied("No podés comentar este ticket.")
    texto = _texto_obligatorio(texto, "El comentario no puede estar vacío.")
    if ticket.estado == Estado.SOLUCIONADO:
        raise ErrorTicket("El ticket está solucionado y no admite comentarios.")
    _comentario(ticket, cuenta, texto, adjuntos=adjuntos)
    if ticket.estado == Estado.ESPERANDO_DATO:
        _cambiar_estado(ticket, Estado.EN_ANALISIS, cuenta, detalle="Respondió el solicitante")
        return _guardar(ticket, ["estado"])
    return _guardar(ticket, [])


def lado(ticket, autor_id, autor_paciente_id=None):
    """`solicitante` si el autor cargó el ticket por la web o desde el portal; si no, `area`.

    En los tickets a nombre de terceros quien comenta es siempre personal.
    """
    if autor_paciente_id is not None:
        return "solicitante" if autor_paciente_id == ticket.cuenta_paciente_id else "area"
    web = ticket.canal == Ticket.Canal.WEB
    return "solicitante" if web and autor_id is not None and autor_id == ticket.creado_por_id else "area"


def acciones(alcance, ticket):
    """Qué puede hacer el usuario con el ticket en su estado actual."""
    opera = alcance.opera_area(ticket.area_id)
    propio = permisos.es_quien_cargo(alcance, ticket)
    abierto = ticket.estado != Estado.SOLUCIONADO
    return {
        "tomar": opera and ticket.estado == Estado.RECIBIDO and not ticket.tomado_por_id,
        "comentar": abierto and (opera or propio),
        "comentar_interno": abierto and opera,
        "pedir_dato": opera and ticket.estado == Estado.EN_ANALISIS,
        "solucionar": opera and abierto,
        "derivar": opera and ticket.estado in DERIVABLES,
        "marcar_prioridad": abierto and alcance.prioriza_area(ticket.area_id),
    }


def motivos_para(organizacion, tipo_solicitante):
    """Motivos activos de la organización que ve ese tipo de solicitante."""
    return MotivoTicket.objects.filter(
        **org.de(organizacion).filtro, activo=True, tipos=tipo_solicitante, area_destino__activa=True,
    )
