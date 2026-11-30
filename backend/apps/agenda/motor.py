"""
Operaciones sobre la agenda de turnos.

Igual que el motor de casos: acá vive la regla, y la API y las pantallas sólo la
invocan. Nada de esto se puede hacer editando el modelo directamente sin romper
alguna cuenta.
"""
from datetime import datetime, timedelta
from uuid import UUID

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import URLValidator
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone

from apps.casos import contrato as contrato_casos
from apps.casos.models import Caso

from .models import Agenda, Bloqueo, Disponibilidad, Turno


class ErrorAgenda(Exception):
    """Regla de agenda incumplida. La API la traduce a un 400 con el texto."""

    def __init__(self, mensaje, caso_id=None):
        super().__init__(mensaje)
        self.caso_id = caso_id


def motivo_no_cancelable_portal(turno, ahora):
    """La misma política orienta el listado y se exige bajo lock al operar."""
    if turno.estado not in (Turno.Estado.RESERVADO, Turno.Estado.CONFIRMADO):
        return "Este turno ya no se puede cancelar."
    if turno.inicio - ahora < timedelta(hours=24):
        return "Faltan menos de 24 horas para el turno. Para cancelarlo, comunicate con la institución."
    return None


def motivo_no_confirmable_portal(turno, ahora):
    if turno.estado != Turno.Estado.RESERVADO:
        return "Sólo se puede confirmar un turno reservado."
    if turno.inicio <= ahora:
        return "El turno ya pasó."
    return None


def _zona(fecha, hora):
    return timezone.make_aware(datetime.combine(fecha, hora), timezone.get_current_timezone())


def _fila(momento, duracion, cupos, tope_extras, ocupantes, extras,
          bloqueado=False, fuera=False):
    ocupante = ocupantes[0] if ocupantes else None
    # Cuántos lugares quedan en ESTE horario. Con `cupos=1` —el consultorio— es
    # el «libre / ocupado» de siempre; con tres puestos en paralelo, un horario
    # con un paciente sigue teniendo dos lugares y la pantalla tiene que poder
    # ofrecerlos.
    libres = max(0, cupos - len(ocupantes))
    return {
        "inicio": momento,
        "duracion_min": duracion,
        "cupos": cupos,
        "libres": libres,
        "ocupado": libres == 0,
        "turno_id": ocupante.id if ocupante else None,
        "paciente": (
            f"{ocupante.ciudadano.nombre} {ocupante.ciudadano.apellido}".strip()
            if ocupante else None
        ),
        "estado": ocupante.estado if ocupante else None,
        # Cuántos titulares hay de verdad. Si son más que los cupos, alguno de
        # esos pacientes tiene el papel en la mano y para la pantalla no existe,
        # así que la grilla tiene que poder decirlo en vez de callarlo.
        "titulares": len(ocupantes),
        "sobreturnos": len(extras),
        "sobreturnos_max": tope_extras,
        # Sobre un horario bloqueado o fuera de grilla no se apila nada más: lo
        # que hay que hacer ahí es llamar al paciente, no sumarle otro. Y
        # mientras queda cupo tampoco: el sobreturno es para el horario lleno.
        "admite_sobreturno": (
            not bloqueado and not fuera and libres == 0 and len(extras) < tope_extras
        ),
        "bloqueado": bloqueado,
        "fuera_de_grilla": fuera,
    }


def _grilla(agenda, fecha, disponibilidades, bloqueos, turnos):
    """
    Arma la grilla de un día con los datos YA cargados.

    Separada de `horarios_del_dia` para que `proximos_libres` pueda mirar 30
    días sin repetir las mismas tres consultas por cada uno.
    """
    normales, sobre = {}, {}
    for t in turnos:
        (sobre if t.sobreturno else normales).setdefault(t.inicio, []).append(t)

    salida, emitidos = [], set()
    for d in disponibilidades:
        for momento in d.horarios(fecha):
            if momento in emitidos:
                continue
            ocupantes = normales.get(momento, [])
            extras = sobre.get(momento, [])
            fin = momento + timedelta(minutes=d.paso_min)
            bloqueado = any(b.solapa(momento, fin) for b in bloqueos)
            # Un horario bloqueado SIN turnos no se ofrece: la agenda no atiende.
            # Pero uno bloqueado CON turnos dados se emite igual, marcado.
            # Saltearlo borraba de la pantalla a los doce pacientes que ya
            # tenían hora: nadie se queda con la lista para llamarlos y viajan
            # al hospital para nada.
            if bloqueado and not ocupantes and not extras:
                continue
            emitidos.add(momento)
            salida.append(_fila(momento, d.paso_min, d.cupos, d.tope_sobreturnos,
                                ocupantes, extras, bloqueado=bloqueado))
    salida.sort(key=lambda h: h["inicio"])

    # Red de seguridad: todo turno vigente cuyo `inicio` no cae en ningún
    # horario generado. Pasa cada vez que se desactiva una franja, se le pone
    # `vigente_hasta` o se le cambia la duración: los turnos viejos dejan de
    # caer en la grilla nueva y desaparecían de la pantalla sin avisar.
    sueltos = []
    for momento in sorted(set(normales) | set(sobre)):
        if momento in emitidos:
            continue
        ocupantes = normales.get(momento, [])
        extras = sobre.get(momento, [])
        duracion = (ocupantes or extras)[0].duracion_min
        # Su franja ya no existe, así que los cupos de ese horario son los que
        # están usados: la fila está para no perder de vista a esos pacientes, no
        # para ofrecer lugares que la agenda ya no tiene.
        sueltos.append(_fila(momento, duracion, len(ocupantes), agenda.sobreturnos_max,
                             ocupantes, extras, fuera=True))
    return salida + sueltos


def horarios_del_dia(agenda, fecha):
    """
    Horarios de esa agenda ese día, con su ocupación.

    Devuelve `[{inicio, duracion_min, ocupado, turno_id, paciente, titulares,
    sobreturnos, admite_sobreturno, bloqueado, fuera_de_grilla}]`. Un horario
    ocupado sigue apareciendo: quien atiende el mostrador necesita ver la grilla
    completa, no sólo lo que queda —si no, no puede decir «a las 10 está la Dra.
    con otro paciente, ¿le sirve 10:20?».

    Ningún turno vigente puede quedar afuera de esta respuesta, aunque su
    horario esté bloqueado o ya no exista en la agenda: la lista de a quién hay
    que llamar sale de acá.
    """
    inicio_dia = _zona(fecha, datetime.min.time())
    fin_dia = inicio_dia + timedelta(days=1)
    disponibilidades = list(agenda.disponibilidades.filter(activa=True))
    bloqueos = list(agenda.bloqueos.filter(desde__lt=fin_dia, hasta__gt=inicio_dia))
    # Un turno cancelado libera el horario; el resto lo ocupa.
    turnos = list(
        agenda.turnos.select_related("ciudadano")
        .filter(inicio__gte=inicio_dia, inicio__lt=fin_dia)
        .exclude(estado__in=[Turno.Estado.CANCELADO, Turno.Estado.REALIZADO])
    )
    return _grilla(agenda, fecha, disponibilidades, bloqueos, turnos)


def turnos_en_rango(agenda, desde, hasta):
    """
    Turnos vigentes de esa agenda entre dos momentos.

    Es lo que hay que mirar ANTES de bloquear un día: bloquear no cancela nada,
    así que si nadie ve esta lista los turnos quedan dados y sin avisar.
    """
    # Con los relacionados que serializa `TurnoSerializer`: la lista puede tener
    # doce turnos y sin esto son doce consultas más por cada campo.
    max_duracion = (
        agenda.turnos.filter(inicio__lt=hasta)
        .aggregate(max_duracion=Max("duracion_min"))
        .get("max_duracion")
        or 0
    )
    candidatos = (
        agenda.turnos.select_related("ciudadano", "agenda__area", "resuelto_por")
        .filter(inicio__gte=desde - timedelta(minutes=max_duracion), inicio__lt=hasta)
        .exclude(estado__in=[Turno.Estado.CANCELADO, Turno.Estado.REALIZADO])
        .order_by("inicio")
    )
    return [t for t in candidatos if t.fin > desde]


def _valida_horario(agenda, inicio):
    """
    ¿Ese horario existe en la agenda y no está bloqueado?

    Devuelve la FRANJA que lo genera, no sólo su duración: de ella salen también
    los cupos del horario y los sobreturnos que admite, y las tres cosas tienen
    que venir de la misma franja —la de la mañana puede tener tres puestos y la
    de la tarde uno—.
    """
    fecha = timezone.localtime(inicio).date()
    bloqueos = list(agenda.bloqueos.all())
    for d in agenda.disponibilidades.filter(activa=True):
        if inicio in d.horarios(fecha):
            fin = inicio + timedelta(minutes=d.paso_min)
            if any(b.solapa(inicio, fin) for b in bloqueos):
                raise ErrorAgenda("La agenda está bloqueada en ese horario.")
            return d
    raise ErrorAgenda("Ese horario no está en la agenda.")


def _cupo_libre(cupos, titulares):
    """
    Qué lugar del horario le toca al turno nuevo.

    Se busca el hueco más bajo y no `len(titulares)`: cancelar el turno del
    puesto 0 y dar otro dejaba dos turnos en el puesto 1 —el nuevo y el que ya
    estaba—, y la base rechazaba el segundo con un error que en la pantalla no
    quería decir nada.
    """
    usados = {t.posicion for t in titulares}
    for i in range(cupos):
        if i not in usados:
            return i
    return None


def _resuelve_modalidad(agenda, modalidad, enlace):
    """
    Con qué modalidad y con qué sala queda el turno.

    Un turno virtual sin enlace es el equivalente de la agenda sin flujo: se da,
    pero el día del turno el paciente no tiene por dónde entrar y nadie se
    enteró. Por eso la sala de la agenda se copia acá, al reservar, y no se
    resuelve al mostrarlo: si mañana cambia la sala de la agenda, el link que
    se le dio a la gente esta semana tiene que seguir siendo el que funcionaba.
    """
    modalidad = modalidad or agenda.modalidad_por_defecto
    if not agenda.admite(modalidad):
        raise ErrorAgenda(
            f"Esta agenda atiende {agenda.get_modalidad_display().lower()}: "
            f"no se puede dar un turno {modalidad}."
        )
    if modalidad != Turno.Modalidad.VIRTUAL:
        # Un enlace colgando de un turno presencial es peor que ninguno: alguien
        # lo lee y se conecta en vez de venir.
        return modalidad, ""
    link = (enlace or agenda.enlace_virtual or "").strip()
    if link:
        # Se valida acá y no en el serializer porque el turno no se crea por el
        # serializer. Sin esto, un texto pegado de cualquier lado quedaba
        # guardado como si fuera una sala —el botón «Abrir sala» no abre nada—, y
        # uno de más de 200 caracteres reventaba con un 500 en vez de un 400.
        try:
            URLValidator()(link)
        except DjangoValidationError:
            raise ErrorAgenda("El enlace de la sala no parece una dirección web.")
        if len(link) > 200:
            raise ErrorAgenda("El enlace de la sala es demasiado largo (máximo 200 caracteres).")
    return modalidad, link


def _resuelve_origen(origen):
    origen = origen or Turno.Origen.MOSTRADOR
    if origen not in Turno.Origen.values:
        raise ErrorAgenda("Origen de turno invalido.")
    return origen


@transaction.atomic
def reservar(agenda, ciudadano, inicio, autor=None, motivo="", origen=Turno.Origen.MOSTRADOR,
             sobreturno=False, modalidad=None, enlace="") -> Turno:
    """
    Da un turno.

    Dos personas pueden estar sacando turno para el mismo horario al mismo
    tiempo —una por teléfono y otra en el mostrador—, así que la comprobación de
    ocupado y la reserva van bajo el mismo candado.

    El candado va sobre la AGENDA y no sobre los turnos del horario: cuando el
    horario está libre no hay ninguna fila de turno que bloquear, y en Postgres
    un `SELECT ... FOR UPDATE` que no matchea nada no bloquea nada. Las dos
    transacciones leían la lista vacía, las dos pasaban el chequeo y quedaban
    dos titulares a las 10:00 —de los cuales la grilla muestra uno solo, así que
    el segundo paciente tiene el turno impreso y para el mostrador no existe—.
    """
    agenda = Agenda.objects.select_for_update().order_by().get(pk=agenda.pk)
    if inicio <= timezone.now():
        raise ErrorAgenda("Ese horario ya pasó. Registrá la atención pasada con un motivo.")
    if ciudadano.institucion_id != agenda.institucion_id:
        raise ErrorAgenda("El paciente no pertenece a la institucion de la agenda.")
    if not agenda.activa:
        raise ErrorAgenda("La agenda no está activa.")
    franja = _valida_horario(agenda, inicio)
    duracion, cupos, tope = franja.paso_min, franja.cupos, franja.tope_sobreturnos
    modalidad, enlace = _resuelve_modalidad(agenda, modalidad, enlace)
    origen = _resuelve_origen(origen)

    ocupados = list(
        Turno.objects.filter(agenda=agenda, inicio=inicio)
        .exclude(estado__in=[Turno.Estado.CANCELADO, Turno.Estado.REALIZADO])
    )
    normales = [t for t in ocupados if not t.sobreturno]
    extras = [t for t in ocupados if t.sobreturno]

    posicion = 0
    if not sobreturno:
        posicion = _cupo_libre(cupos, normales)
        if posicion is None:
            lleno = (
                "Ese horario ya está tomado." if cupos == 1
                else f"Ese horario ya está completo: {len(normales)} de {cupos} lugares."
            )
            raise ErrorAgenda(
                f"{lleno} Se puede dar como sobreturno ({len(extras)} de {tope} usados)."
            )
    else:
        if len(normales) < cupos:
            # Pedir sobreturno sobre un horario con lugar es casi siempre un
            # error de quien opera; darlo igual desordena la grilla sin motivo.
            raise ErrorAgenda(
                "Ese horario está libre: no hace falta un sobreturno." if cupos == 1
                else f"Ese horario todavía tiene {cupos - len(normales)} lugar(es): "
                     "no hace falta un sobreturno."
            )
        if len(extras) >= tope:
            raise ErrorAgenda(
                f"Ya hay {len(extras)} sobreturnos en ese horario, el máximo de esta franja."
            )

    # Un paciente no puede tener dos turnos activos en la misma agenda el mismo
    # día: casi siempre es un doble clic o alguien que llamó dos veces, y ocupa
    # un lugar que otro necesita.
    dia = timezone.localtime(inicio).date()
    ya = Turno.objects.filter(
        agenda=agenda, ciudadano=ciudadano,
        inicio__date=dia,
        estado__in=[Turno.Estado.RESERVADO, Turno.Estado.CONFIRMADO],
    ).exists()
    if ya:
        raise ErrorAgenda("Esa persona ya tiene un turno ese día en esta agenda.")

    try:
        # Savepoint propio: si la restricción de la base salta, la transacción
        # de afuera tiene que poder seguir para devolver el 400 en vez de un 500.
        with transaction.atomic():
            return Turno.objects.create(
                agenda=agenda, ciudadano=ciudadano, inicio=inicio, duracion_min=duracion,
                sobreturno=sobreturno, motivo=motivo[:200], origen=origen, creado_por=autor,
                modalidad=modalidad, enlace=enlace, posicion=posicion,
            )
    except IntegrityError:
        # La red de abajo del candado: `un_turno_por_cupo`. Llega acá si alguien
        # crea turnos por fuera de esta función (el admin, una carga).
        raise ErrorAgenda("Ese horario ya está tomado.")


@transaction.atomic
def registrar_pasado(agenda, ciudadano, inicio, duracion_min, motivo_registro, clave_operacion, autor=None) -> tuple[Turno, bool]:
    """Registra administrativamente una atención ya ocurrida sin reservar cupo ni abrir un caso."""
    if isinstance(duracion_min, bool) or not isinstance(duracion_min, int) or duracion_min <= 0:
        raise ErrorAgenda("Indicá la duración real de la atención en minutos.")
    motivo_registro = (motivo_registro or "").strip()
    if not motivo_registro:
        raise ErrorAgenda("Indicá por qué se registra esta atención pasada.")
    if len(motivo_registro) > 300:
        raise ErrorAgenda("El motivo no puede superar los 300 caracteres.")
    try:
        clave = UUID(str(clave_operacion))
        if clave.version != 4:
            raise ValueError
    except (TypeError, ValueError, AttributeError):
        raise ErrorAgenda("Indicá una clave de operación UUID v4 válida.")
    if inicio >= timezone.now():
        raise ErrorAgenda("La atención registrada debe haber ocurrido en el pasado.")
    agenda = Agenda.objects.select_for_update().order_by().get(pk=agenda.pk)
    if ciudadano.institucion_id != agenda.institucion_id:
        raise ErrorAgenda("El paciente no pertenece a la institución de la agenda.")
    anterior = Turno.objects.filter(clave_operacion=clave).first()
    if anterior:
        if (anterior.agenda_id, anterior.ciudadano_id, anterior.inicio,
                anterior.duracion_min, anterior.motivo_registro) == (
            agenda.pk, ciudadano.pk, inicio, duracion_min, motivo_registro,
        ):
            return anterior, False
        raise ErrorAgenda("La clave de operación ya se usó con otros datos. Revisá el registro antes de reintentar.")
    coincidentes = list(Turno.objects.filter(agenda=agenda, ciudadano=ciudadano, inicio=inicio).order_by("id"))
    if len(coincidentes) > 1:
        raise ErrorAgenda("Hay varios turnos de esta persona en el mismo horario. Revisalos antes de registrar la atención.")
    ahora = timezone.now()
    try:
        with transaction.atomic():
            if coincidentes:
                turno = coincidentes[0]
                if turno.caso_id:
                    raise ErrorAgenda(
                        f"El turno {turno.pk} ya tiene un caso abierto. Revisá el caso antes de registrar otra atención.",
                        caso_id=turno.caso_id,
                    )
                if turno.estado == Turno.Estado.REALIZADO:
                    raise ErrorAgenda(f"Esta atención ya está registrada en el turno {turno.pk}.")
                if turno.estado not in (Turno.Estado.RESERVADO, Turno.Estado.CONFIRMADO):
                    raise ErrorAgenda(
                        f"El turno {turno.pk} ya fue resuelto como {turno.get_estado_display().lower()}. "
                        "Revisalo antes de registrar otra atención."
                    )
                turno.estado = Turno.Estado.REALIZADO
                turno.duracion_min = duracion_min
                turno.motivo_registro = motivo_registro
                turno.clave_operacion = clave
                turno.resuelto_por = autor
                turno.resuelto_at = ahora
                turno.save(update_fields=["estado", "duracion_min", "motivo_registro",
                                          "clave_operacion", "resuelto_por", "resuelto_at"])
                return turno, False
            turno = Turno.objects.create(
                agenda=agenda, ciudadano=ciudadano, inicio=inicio,
                duracion_min=duracion_min, estado=Turno.Estado.REALIZADO,
                motivo_registro=motivo_registro, clave_operacion=clave, creado_por=autor,
                resuelto_por=autor, resuelto_at=ahora,
                modalidad=agenda.modalidad_por_defecto,
            )
            return turno, True
    except IntegrityError:
        # Otro pedido con esta clave pudo terminar mientras esperábamos el INSERT.
        anterior = Turno.objects.filter(clave_operacion=clave).first()
        if anterior is None:
            raise
        if (anterior.agenda_id, anterior.ciudadano_id, anterior.inicio,
                anterior.duracion_min, anterior.motivo_registro) == (
            agenda.pk, ciudadano.pk, inicio, duracion_min, motivo_registro,
        ):
            return anterior, False
        raise ErrorAgenda("La clave de operación ya se usó con otros datos. Revisá el registro antes de reintentar.")


def _bajo_candado(turno: Turno) -> Turno:
    """
    Relee el turno bloqueando su fila.

    El turno llega desde `get_object()`, leído fuera de toda transacción: sin
    esto, dos «Llegó» solapados —el administrativo que aprieta de nuevo porque
    no respondió, o dos mostradores a la vez— leen los dos `reservado`, abren
    los dos un caso y el segundo `save` pisa `turno.caso`. Queda un caso
    fantasma en la fila del área: lo llaman por altavoz, no aparece nadie, y no
    se cierra nunca. Lo mismo deja pasar el cruce cancelar/llegada, que termina
    en un turno cancelado con un caso abierto y circulando.
    """
    return Turno.objects.select_for_update().order_by().get(pk=turno.pk)


def _firma(turno: Turno, autor):
    """
    Deja anotado quién movió el turno y cuándo.

    El reclamo típico del mostrador es «me cancelaron el turno y nadie me
    avisó», y el «no vino» es el estado que perjudica al paciente: sin esto no
    hay a quién preguntarle. Las tres funciones ya recibían `autor` y lo
    tiraban a la basura.
    """
    turno.resuelto_por = autor
    turno.resuelto_at = timezone.now()


@transaction.atomic
def cancelar(turno: Turno, autor=None, motivo="", via=Turno.Via.SISTEMA) -> Turno:
    """Cancela el turno y libera el horario."""
    turno = _bajo_candado(turno)
    if via == Turno.Via.PORTAL:
        impedimento = motivo_no_cancelable_portal(turno, timezone.now())
        if impedimento:
            raise ErrorAgenda(impedimento)
    if turno.estado in (Turno.Estado.PRESENTE, Turno.Estado.AUSENTE, Turno.Estado.REALIZADO):
        raise ErrorAgenda("El turno ya fue resuelto: no se puede cancelar.")
    if turno.estado == Turno.Estado.CANCELADO:
        raise ErrorAgenda("El turno ya estaba cancelado.")
    turno.estado = Turno.Estado.CANCELADO
    turno.cancelado_at = timezone.now()
    turno.cancelado_via = via
    if motivo:
        turno.observaciones = (turno.observaciones + "\n" + motivo).strip()
    _firma(turno, autor)
    turno.save(update_fields=["estado", "cancelado_at", "cancelado_via", "observaciones",
                              "resuelto_por", "resuelto_at"])
    return turno


@transaction.atomic
def marcar_ausente(turno: Turno, autor=None) -> Turno:
    """
    La persona no vino y no avisó.

    Se guarda aparte de «cancelado» a propósito: son dos problemas distintos
    —el turno cancelado con tiempo se puede reasignar, el ausente ya se
    perdió— y mezclarlos hace que el indicador de ausentismo no sirva para
    decidir nada.
    """
    turno = _bajo_candado(turno)
    if turno.estado not in (Turno.Estado.RESERVADO, Turno.Estado.CONFIRMADO):
        raise ErrorAgenda("Sólo un turno pendiente puede quedar como ausente.")
    turno.estado = Turno.Estado.AUSENTE
    _firma(turno, autor)
    turno.save(update_fields=["estado", "resuelto_por", "resuelto_at"])
    return turno


@transaction.atomic
def confirmar(turno: Turno, autor=None, via=Turno.Via.SISTEMA) -> Turno:
    """El paciente avisó que viene (llamado de recordatorio contestado)."""
    turno = _bajo_candado(turno)
    if via == Turno.Via.PORTAL:
        impedimento = motivo_no_confirmable_portal(turno, timezone.now())
        if impedimento:
            raise ErrorAgenda(impedimento)
    if turno.estado != Turno.Estado.RESERVADO:
        raise ErrorAgenda("Sólo un turno reservado se puede confirmar.")
    turno.estado = Turno.Estado.CONFIRMADO
    turno.recordado_at = timezone.now()
    turno.confirmado_via = via
    _firma(turno, autor)
    turno.save(update_fields=["estado", "recordado_at", "confirmado_via", "resuelto_por", "resuelto_at"])
    return turno


@transaction.atomic
def registrar_llegada(turno: Turno, autor=None) -> Turno:
    """
    El paciente se presentó: arranca el caso.

    Esto es lo que hace que un turno valga algo. Sin este paso el turno es una
    anotación en una grilla y alguien tiene que abrir el caso a mano, copiando
    los datos que el sistema ya tiene.

    Si la agenda no declara flujo, el turno igual queda como presentado: es
    mejor registrar que la persona vino —el ausentismo depende de eso— que
    negarse porque falta una configuración.
    """
    turno = _bajo_candado(turno)
    if turno.estado in (Turno.Estado.CANCELADO, Turno.Estado.AUSENTE, Turno.Estado.REALIZADO):
        raise ErrorAgenda("El turno ya fue resuelto.")
    if turno.estado == Turno.Estado.PRESENTE:
        raise ErrorAgenda("La llegada ya estaba registrada.")

    turno.estado = Turno.Estado.PRESENTE
    _firma(turno, autor)
    campos = ["estado", "resuelto_por", "resuelto_at"]

    flujo = turno.agenda.flujo
    if flujo is not None:
        version = flujo.versiones.filter(estado="publicada").order_by("-numero").first()
        if version is None:
            raise ErrorAgenda(
                f"El flujo «{flujo.titulo}» no tiene una versión publicada: "
                "no se puede abrir el caso."
            )
        caso = Caso.objects.create(
            institucion=turno.agenda.institucion,
            version=version,
            ciudadano=turno.ciudadano,
            area_actual=turno.agenda.area,
            # El turno lo trae quien lo atiende: si la agenda es de un
            # profesional, el caso ya nace con dueño.
            asignado_a=turno.agenda.profesional,
        )
        contrato_casos.iniciar(caso, autor=autor)
        turno.caso = caso
        campos.append("caso")

    turno.save(update_fields=campos)
    return turno


@transaction.atomic
def cambiar_modalidad(turno: Turno, modalidad=None, enlace=None, autor=None) -> Turno:
    """
    Pasa un turno de presencial a virtual, o al revés.

    Es un pedido de todos los días —«no puedo ir, ¿lo hacemos por video?»— y
    hasta acá la única salida era cancelar y volver a dar el turno, que libera
    el horario: entre una cosa y la otra se lo lleva otro paciente y la persona
    que llamó para arreglar queda sin nada.

    Sólo sobre un turno pendiente: cambiarle la modalidad a uno ya atendido o
    cancelado reescribe lo que pasó, y con eso no se puede medir nada.
    """
    turno = _bajo_candado(turno)
    if turno.estado not in (Turno.Estado.RESERVADO, Turno.Estado.CONFIRMADO):
        raise ErrorAgenda("Sólo un turno pendiente puede cambiar de modalidad.")
    agenda = turno.agenda
    nueva, link = _resuelve_modalidad(
        agenda,
        modalidad or turno.modalidad,
        turno.enlace if enlace is None else enlace,
    )
    if nueva == turno.modalidad and link == turno.enlace:
        return turno
    # Queda escrito el cambio, igual que en `reprogramar`: el paciente puede
    # llegar al mostrador con el papel que decía «presencial», y quien lo
    # atiende tiene que poder ver que el turno se pasó a video.
    #
    # No se firma con `resuelto_por`: ese campo responde «quién lo canceló o lo
    # dio por ausente», y ensuciarlo con esto deja el reclamo sin respuesta.
    turno.observaciones = (
        turno.observaciones
        + f"\nModalidad: {turno.get_modalidad_display()} → {Turno.Modalidad(nueva).label}."
    ).strip()
    turno.modalidad = nueva
    turno.enlace = link
    turno.save(update_fields=["modalidad", "enlace", "observaciones"])
    return turno


@transaction.atomic
def reprogramar(turno: Turno, nuevo_inicio, autor=None) -> Turno:
    """
    Mueve un turno a otro horario de la misma agenda.

    Existe porque reprogramar es lo que más se pide después de dar el turno, y
    la forma obvia de hacerlo —un PATCH a `inicio`— no pasaba por ninguna regla:
    dejaba apilar un segundo titular sobre un horario tomado, meter el turno
    adentro de un bloqueo, o ponerlo a las 3 de la mañana de un día en que la
    agenda no atiende.
    """
    agenda = Agenda.objects.select_for_update().order_by().get(pk=turno.agenda_id)
    turno = _bajo_candado(turno)
    if turno.estado not in (Turno.Estado.RESERVADO, Turno.Estado.CONFIRMADO):
        raise ErrorAgenda("Sólo un turno pendiente se puede reprogramar.")
    if nuevo_inicio <= timezone.now():
        raise ErrorAgenda("El horario nuevo debe ser futuro.")
    if nuevo_inicio == turno.inicio:
        return turno
    if not agenda.activa:
        raise ErrorAgenda("La agenda no está activa.")
    franja = _valida_horario(agenda, nuevo_inicio)
    duracion, cupos, tope = franja.paso_min, franja.cupos, franja.tope_sobreturnos

    ocupados = list(
        Turno.objects.filter(agenda=agenda, inicio=nuevo_inicio)
        .exclude(estado__in=[Turno.Estado.CANCELADO, Turno.Estado.REALIZADO])
        .exclude(pk=turno.pk)
    )
    titulares = [t for t in ocupados if not t.sobreturno]
    extras = [t for t in ocupados if t.sobreturno]
    posicion = turno.posicion
    if turno.sobreturno:
        if len(titulares) < cupos:
            raise ErrorAgenda(
                "Ese horario está libre: no hace falta un sobreturno." if cupos == 1
                else f"Ese horario todavía tiene {cupos - len(titulares)} lugar(es): "
                     "no hace falta un sobreturno."
            )
        if len(extras) >= tope:
            raise ErrorAgenda(
                f"Ya hay {len(extras)} sobreturnos en ese horario, el máximo de esta franja."
            )
    else:
        # El lugar se recalcula en el horario nuevo: el que ocupaba en el viejo
        # puede estar tomado acá, y la franja de destino puede tener menos cupos.
        posicion = _cupo_libre(cupos, titulares)
        if posicion is None:
            lleno = (
                "Ese horario ya está tomado." if cupos == 1
                else f"Ese horario ya está completo: {len(titulares)} de {cupos} lugares."
            )
            raise ErrorAgenda(
                f"{lleno} Se puede dar como sobreturno ({len(extras)} de {tope} usados)."
            )

    ya = (
        Turno.objects.filter(
            agenda=agenda, ciudadano_id=turno.ciudadano_id,
            inicio__date=timezone.localtime(nuevo_inicio).date(),
            estado__in=[Turno.Estado.RESERVADO, Turno.Estado.CONFIRMADO],
        )
        .exclude(pk=turno.pk)
        .exists()
    )
    if ya:
        raise ErrorAgenda("Esa persona ya tiene un turno ese día en esta agenda.")

    anterior = timezone.localtime(turno.inicio)
    turno.inicio = nuevo_inicio
    turno.duracion_min = duracion
    turno.posicion = posicion
    # Queda escrito de dónde venía: si el paciente llega con el papel del
    # horario viejo, el mostrador tiene con qué explicarle qué pasó.
    turno.observaciones = (
        turno.observaciones + f"\nReprogramado desde el {anterior:%d/%m %H:%M}."
    ).strip()
    _firma(turno, autor)
    try:
        with transaction.atomic():
            turno.save(update_fields=["inicio", "duracion_min", "posicion", "observaciones",
                                      "resuelto_por", "resuelto_at"])
    except IntegrityError:
        raise ErrorAgenda("Ese horario ya está tomado.")
    return turno


def _datos_de_rango(agenda, desde_fecha, dias):
    """
    Los datos de la agenda para un rango de días, en TRES consultas.

    Una por día eran ~90 idas y vueltas a la base para mirar un mes, con alguien
    esperando en el teléfono del otro lado. Ninguna de las tres depende del día,
    así que se hacen una vez y la grilla de cada fecha se arma en memoria.
    """
    inicio_rango = _zona(desde_fecha, datetime.min.time())
    fin_rango = _zona(desde_fecha + timedelta(days=dias), datetime.min.time())
    disponibilidades = list(agenda.disponibilidades.filter(activa=True))
    bloqueos = list(agenda.bloqueos.filter(desde__lt=fin_rango, hasta__gt=inicio_rango))
    por_dia = {}
    for t in (
        agenda.turnos.select_related("ciudadano")
        .filter(inicio__gte=inicio_rango, inicio__lt=fin_rango)
        .exclude(estado__in=[Turno.Estado.CANCELADO, Turno.Estado.REALIZADO])
    ):
        por_dia.setdefault(timezone.localdate(t.inicio), []).append(t)
    return disponibilidades, bloqueos, por_dia


def grilla_de_dias(agenda, desde_fecha, dias=7):
    """
    La grilla de varios días seguidos, para ver la semana de una agenda.

    Existe porque «¿qué tiene la doctora esta semana?» es la otra pregunta del
    mostrador, y contestarla apretando «Día siguiente» siete veces son siete
    pantallas y catorce consultas para algo que se lee de un vistazo.
    """
    disponibilidades, bloqueos, por_dia = _datos_de_rango(agenda, desde_fecha, dias)
    salida = []
    for i in range(dias):
        fecha = desde_fecha + timedelta(days=i)
        salida.append({
            "fecha": fecha,
            "horarios": _grilla(agenda, fecha, disponibilidades, bloqueos,
                                por_dia.get(fecha, [])),
        })
    return salida


def proximos_libres(agenda, desde=None, dias=30, cuantos=10):
    """
    Los próximos horarios libres. Es lo que se necesita para dar un turno por
    teléfono sin tener que ir mirando día por día.
    """
    ahora = desde or timezone.now()
    hoy = timezone.localdate(ahora)
    disponibilidades, bloqueos, por_dia = _datos_de_rango(agenda, hoy, dias)

    libres = []
    for i in range(dias):
        fecha = hoy + timedelta(days=i)
        for h in _grilla(agenda, fecha, disponibilidades, bloqueos, por_dia.get(fecha, [])):
            if h["ocupado"] or h["bloqueado"] or h["fuera_de_grilla"]:
                continue
            if h["inicio"] > ahora:
                libres.append(h)
                if len(libres) >= cuantos:
                    return libres
    return libres
