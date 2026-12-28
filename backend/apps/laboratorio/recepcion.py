"""
Recepción y procesamiento de resultados HL7 v2 (#517).

Son dos pasos separados a propósito:

1. `recibir` guarda el mensaje y recién después de confirmada la transacción
   devuelve el ACK. Si falla el guardado no hay ACK y el laboratorio reenvía.
2. `procesar` corre aparte (worker `procesar_integraciones`): identifica al
   paciente y crea los resultados, todo o nada.

Ante cualquier duda el mensaje va a la bandeja y no se carga ningún resultado.
Los logs llevan sólo el número interno del mensaje y un código.
"""
import logging

from django.conf import settings
from django.db import IntegrityError, OperationalError, transaction
from django.utils import timezone

from apps.instituciones.models import Institucion
from apps.registros.identidad import discrepancias
from apps.registros.models import Ciudadano, Estudio, HistoriaClinica, normalizar_documento

from . import hl7v2
from .models import (
    CodigoLoinc, EquivalenciaCodigo, EventoMensajeHL7, HabilitacionPrestador, InformeLaboratorio,
    MensajeHL7, PrestadorLaboratorio, ResultadoLaboratorio,
)

log = logging.getLogger(__name__)
Estado = MensajeHL7.Estado
Tipo = EventoMensajeHL7.Tipo
# Estados de OBX-11 que todavía no son definitivos: el final los reemplaza.
PROVISORIOS = {"P", "R", "S"}


class Duda(Exception):
    """El mensaje necesita que lo mire una persona. `motivo` es clave de MOTIVOS."""

    def __init__(self, motivo):
        super().__init__(motivo)
        self.motivo = motivo


def admite_pruebas():
    return settings.ENTORNO != "produccion"


def _evento(mensaje, tipo, detalle="", usuario=None):
    EventoMensajeHL7.objects.create(mensaje=mensaje, tipo=tipo, detalle=detalle[:300], usuario=usuario)


# --------------------------------------------------------------------------- #
# Recepción
# --------------------------------------------------------------------------- #
def recibir(prestador, contenido):
    """Guarda el mensaje y devuelve `(aceptado, ack)`. El ACK sale tras el commit."""
    leido, institucion = None, None
    try:
        leido = hl7v2.Mensaje(contenido, prestador.codificacion)
        leido.validar(admite_pruebas=admite_pruebas())
        habilitacion = HabilitacionPrestador.objects.select_related("institucion").filter(
            prestador=prestador, codigo_receptor=leido.receptor, activa=True,
        ).exclude(institucion__estado=Institucion.Estado.INACTIVA).first() if leido.receptor else None
        if habilitacion is None:
            raise hl7v2.MensajeInvalido("institucion_no_habilitada")
        institucion = habilitacion.institucion
        _guardar(prestador, contenido, leido, institucion)
    except hl7v2.MensajeInvalido as error:
        return False, _rechazar(prestador, contenido, institucion, error.motivo)
    return True, leido.ack("AA")


def _guardar(prestador, contenido, leido, institucion):
    huella = hl7v2.huella(contenido)
    vigentes = MensajeHL7.objects.exclude(estado=Estado.RECHAZADO)
    try:
        # durable: el ACK promete que el mensaje quedó guardado, así que esto
        # tiene que ser la transacción completa y no un tramo de otra.
        with transaction.atomic(durable=True):
            mensaje = MensajeHL7.objects.create(
                prestador=prestador, institucion=institucion, control_id=leido.control_id,
                contenido=contenido, codificacion=leido.codificacion, huella=huella, fecha_mensaje=leido.fecha,
            )
            _evento(mensaje, Tipo.RECIBIDO)
    except IntegrityError:
        previo = vigentes.filter(prestador=prestador, control_id=leido.control_id).first()
        if previo is None:
            raise
        if previo.huella != huella:
            raise hl7v2.MensajeInvalido("identificador_repetido") from None
        # El laboratorio no recibió el ACK y reenvió: se vuelve a contestar que sí.
        _evento(previo, Tipo.REPETIDO)


def _rechazar(prestador, contenido, institucion, motivo):
    # La cabecera puede servir para el ACK aunque el resto no se haya podido leer.
    cabecera = _cabecera(contenido)
    with transaction.atomic(durable=True):
        mensaje = MensajeHL7.objects.create(
            prestador=prestador, institucion=institucion, contenido=contenido, huella=hl7v2.huella(contenido),
            control_id=cabecera.control_id if cabecera else "", fecha_mensaje=cabecera.fecha if cabecera else None,
            estado=Estado.RECHAZADO, motivo=motivo,
        )
        _evento(mensaje, Tipo.RECHAZADO, hl7v2.MOTIVOS[motivo])
    log.warning("hl7: mensaje %s rechazado (%s)", mensaje.pk, motivo)
    if cabecera is None:
        return hl7v2.ack_sin_mensaje(motivo)
    return cabecera.ack(hl7v2.codigo_ack(motivo), motivo)


def _cabecera(contenido):
    # latin-1 lee cualquier byte; la cabecera es ASCII en la práctica.
    primera = contenido.strip(b"\x0b\x1c\r\n \t").replace(b"\n", b"\r").split(b"\r", 1)[0]
    campos = primera.split(primera[3:4]) if len(primera) > 3 else []
    if len(campos) > 17:
        campos[17] = b""
        primera = primera[3:4].join(campos)
    try:
        return hl7v2.Mensaje(primera, "iso8859-1")
    except hl7v2.MensajeInvalido:
        return None


# --------------------------------------------------------------------------- #
# Procesamiento
# --------------------------------------------------------------------------- #
def procesar_pendientes(tope=100):
    """Procesa lo recibido, en orden de llegada. Devuelve cuántos mensajes tomó."""
    hechos = 0
    for pk in list(MensajeHL7.objects.filter(estado=Estado.RECIBIDO)
                   .order_by("recibido_at", "id").values_list("pk", flat=True)[:tope]):
        procesar(pk)
        hechos += 1
    return hechos


def procesar(mensaje_id):
    """Procesa un mensaje pendiente. Devuelve su estado, o None si no había qué hacer."""
    with transaction.atomic():
        mensaje = (MensajeHL7.objects.select_for_update(skip_locked=True, of=("self",))
                   .select_related("prestador", "institucion", "ciudadano")
                   .filter(pk=mensaje_id, estado=Estado.RECIBIDO).first())
        if mensaje is None:
            return None
        # Dos mensajes del mismo laboratorio pueden traer el mismo informe: van de
        # a uno. `no_key` no frena la recepción, que referencia esta misma fila.
        PrestadorLaboratorio.objects.select_for_update(no_key=True).get(pk=mensaje.prestador_id)
        mensaje.intentos += 1
        try:
            with transaction.atomic():
                omitidos = _incorporar(mensaje)
        except Duda as duda:
            mensaje.estado, mensaje.motivo = Estado.REVISION, duda.motivo
            _evento(mensaje, Tipo.REVISION, hl7v2.MOTIVOS[duda.motivo])
        except OperationalError:
            # La base no está bien, no el mensaje: sigue pendiente.
            raise
        except Exception as error:  # noqa: BLE001
            # Sin traza: la excepción puede citar valores del mensaje.
            log.error("hl7: falló el mensaje %s (%s)", mensaje.pk, type(error).__name__)
            mensaje.estado, mensaje.motivo = Estado.ERROR, "error_interno"
            _evento(mensaje, Tipo.ERROR, type(error).__name__)
        else:
            mensaje.estado, mensaje.motivo = Estado.PROCESADO, ""
            for detalle in omitidos:
                _evento(mensaje, Tipo.OMITIDO, detalle)
            _evento(mensaje, Tipo.PROCESADO)
        mensaje.procesado_at = timezone.now()
        mensaje.save(update_fields=["estado", "motivo", "intentos", "procesado_at", "ciudadano"])
        return mensaje.estado


def leer(mensaje):
    return hl7v2.Mensaje(bytes(mensaje.contenido), mensaje.codificacion or mensaje.prestador.codificacion)


def _identificar(mensaje, leido):
    if mensaje.paciente_asignado and mensaje.ciudadano_id:
        return mensaje.ciudadano
    datos = leido.paciente(mensaje.prestador.tipos_documento)
    documento = normalizar_documento(datos.documento)
    if not documento:
        raise Duda("paciente_sin_documento")
    ciudadano = Ciudadano.objects.filter(institucion=mensaje.institucion, documento=documento).first()
    if ciudadano is None:
        raise Duda("paciente_no_encontrado")
    diferencias = discrepancias(ciudadano, documento=documento, apellido=datos.apellido,
                                nombre=datos.nombre, nacimiento=datos.nacimiento)
    if "sin_documento" in diferencias:
        raise Duda("paciente_sin_documento")
    if diferencias:
        raise Duda("paciente_no_coincide")
    return ciudadano


def _incorporar(mensaje):
    """Crea estudios y resultados. Devuelve lo que no se incorporó, sin valores."""
    leido = leer(mensaje)
    ciudadano = _identificar(mensaje, leido)
    omitidos, tocados = [], 0
    for informe in leido.informes():
        omitidos += informe.omitidos
        if not informe.lineas and not informe.retiros:
            continue
        estudio = _estudio(mensaje, ciudadano, informe)
        # En orden de id, igual que al confirmar varios, para que no se traben.
        vigentes = {r.clave_origen: r for r in ultimos(estudio).select_for_update(of=("self",)).order_by("pk")}
        for clave in informe.retiros:
            if clave not in vigentes:
                continue
            if vigentes[clave].vigente and not _atrasado(mensaje, vigentes[clave]):
                raise Duda("retiro_de_resultado")
            # Ya no vale, o hay algo más reciente: no queda nada por hacer.
            tocados += 1
        vistas = {}
        for linea in informe.lineas:
            if linea.clave in vistas:
                if _iguales(vistas[linea.clave], _datos(mensaje, linea)):
                    continue
                raise Duda("linea_repetida")
            datos = _datos(mensaje, linea)
            vistas[linea.clave] = datos
            tocados += 1
            detalle = _asentar(mensaje, estudio, vigentes.get(linea.clave), linea, datos)
            if detalle:
                omitidos.append(detalle)
    if not tocados:
        raise Duda("sin_resultados")
    mensaje.ciudadano = ciudadano
    return omitidos


def ultimos(estudio):
    """El último eslabón de cada análisis del estudio, vigente o anulado."""
    return ResultadoLaboratorio.objects.filter(
        estudio=estudio, corregido_por__isnull=True).exclude(clave_origen="")


def informe_previo(mensaje, informe):
    """El informe de ese laboratorio con el mismo número y panel, si ya se cargó."""
    return InformeLaboratorio.objects.select_related("estudio__historia").filter(
        prestador=mensaje.prestador, institucion=mensaje.institucion, numero=informe.numero, panel=informe.panel,
    ).first()


def _estudio(mensaje, ciudadano, informe):
    if not informe.numero:
        raise Duda("informe_sin_numero")
    provisorio = informe.estado in PROVISORIOS
    previo = informe_previo(mensaje, informe)
    if previo is not None:
        if previo.estudio.historia.ciudadano_id != ciudadano.pk:
            raise Duda("informe_de_otro_paciente")
        if informe.nota and informe.nota not in previo.nota:
            previo.nota = f"{previo.nota}\n{informe.nota}".strip()
            previo.save(update_fields=["nota"])
        if not previo.estudio.realizado and not provisorio:
            previo.estudio.realizado = True
            previo.estudio.save(update_fields=["realizado"])
        return previo.estudio
    historia, _ = HistoriaClinica.objects.get_or_create(ciudadano=ciudadano)
    fecha = informe.fecha or mensaje.fecha_mensaje or mensaje.recibido_at
    estudio = Estudio.objects.create(
        historia=historia, tipo=informe.nombre or "Laboratorio", autor=mensaje.prestador.nombre[:150],
        fecha=timezone.localtime(fecha).date(), realizado=not provisorio,
    )
    InformeLaboratorio.objects.create(
        estudio=estudio, prestador=mensaje.prestador, institucion=mensaje.institucion,
        numero=informe.numero, panel=informe.panel, nota=informe.nota,
    )
    return estudio


def _loinc(mensaje, linea):
    """El código del mensaje si está activo en el catálogo, o la equivalencia aprobada."""
    if linea.loinc:
        codigo = CodigoLoinc.objects.filter(codigo=linea.loinc).first()
        if codigo and codigo.activo:
            return codigo
    equivalencia = EquivalenciaCodigo.objects.select_related("loinc").filter(
        prestador=mensaje.prestador, codigo=linea.codigo, sistema=linea.sistema, aprobada_at__isnull=False,
    ).first()
    return equivalencia.loinc if equivalencia and equivalencia.loinc.activo else None


def _datos(mensaje, linea):
    return {
        "analisis": linea.analisis, "loinc": _loinc(mensaje, linea),
        "valor_numerico": linea.numerico, "comparador": linea.comparador, "valor_texto": linea.texto,
        "unidad": linea.unidad, "rango_minimo": linea.minimo, "rango_maximo": linea.maximo,
        "rango_texto": linea.rango, "bandera": linea.bandera, "nota": linea.nota,
    }


# Qué hace que dos resultados digan lo mismo. El LOINC queda afuera: aprobar una
# equivalencia después no convierte un reenvío en un resultado nuevo.
_COMPARABLES = ("valor_numerico", "comparador", "valor_texto", "unidad", "rango_texto", "bandera", "nota")


def _iguales(a, b):
    return all(a[campo] == b[campo] for campo in _COMPARABLES)


def _atrasado(mensaje, previo):
    """¿El laboratorio ya había dicho algo más reciente sobre este análisis?"""
    return bool(previo.fecha_origen and mensaje.fecha_mensaje and mensaje.fecha_mensaje < previo.fecha_origen)


def _asentar(mensaje, estudio, previo, linea, datos):
    """Crea el resultado o reconoce que ya estaba. Devuelve un aviso o ''."""
    if previo is not None:
        if _atrasado(mensaje, previo):
            return "un resultado ya tenía un valor más reciente del laboratorio"
        if _iguales({c: getattr(previo, c) for c in _COMPARABLES}, datos):
            previo.fecha_origen = mensaje.fecha_mensaje or previo.fecha_origen
            if previo.estado == ResultadoLaboratorio.Estado.PRELIMINAR and previo.estado_origen in PROVISORIOS:
                # El provisorio pasó a final con el mismo valor.
                previo.estado_origen = linea.estado
            previo.save(update_fields=["estado_origen", "fecha_origen"])
            return ""
        # Lo que corrigió una persona no lo pisa un mensaje sin que otra lo decida.
        solo = previo.origen == ResultadoLaboratorio.Origen.HL7 and (
            linea.estado == "C" or previo.estado_origen in PROVISORIOS)
        if not (solo or mensaje.acepta_cambios):
            raise Duda("valor_distinto")
    ResultadoLaboratorio.objects.create(
        estudio=estudio, corrige=previo, mensaje=mensaje, origen=ResultadoLaboratorio.Origen.HL7,
        fecha_muestra=linea.fecha, codigo_origen=linea.codigo, sistema_origen=linea.sistema,
        clave_origen=linea.clave, estado_origen=linea.estado,
        fecha_origen=mensaje.fecha_mensaje or (previo.fecha_origen if previo else None),
        motivo="Corrección informada por el laboratorio" if previo else "", **datos,
    )
    if linea.loinc and datos["loinc"] is None:
        return "un código LOINC del mensaje no está activo en el catálogo: el resultado quedó sin código"
    return ""


# --------------------------------------------------------------------------- #
# Bandeja
# --------------------------------------------------------------------------- #
class AccionInvalida(Exception):
    pass


def _tomar_de_bandeja(mensaje_id):
    mensaje = MensajeHL7.objects.select_for_update(of=("self",)).select_related("institucion").get(pk=mensaje_id)
    if mensaje.estado not in (Estado.REVISION, Estado.ERROR):
        raise AccionInvalida("Este mensaje ya no está pendiente de revisión.")
    return mensaje


def asignar(mensaje_id, ciudadano, motivo, usuario):
    with transaction.atomic():
        mensaje = _tomar_de_bandeja(mensaje_id)
        if ciudadano.institucion_id != mensaje.institucion_id:
            raise AccionInvalida("El paciente no es de la institución del mensaje.")
        mensaje.ciudadano, mensaje.paciente_asignado = ciudadano, True
        mensaje.estado, mensaje.motivo = Estado.RECIBIDO, ""
        mensaje.save(update_fields=["ciudadano", "paciente_asignado", "estado", "motivo"])
        _evento(mensaje, Tipo.ASIGNADO, motivo, usuario)
    return procesar(mensaje_id)


def reprocesar(mensaje_id, usuario, *, motivo="", aceptar_cambios=False):
    with transaction.atomic():
        mensaje = _tomar_de_bandeja(mensaje_id)
        if aceptar_cambios and mensaje.motivo != "valor_distinto":
            raise AccionInvalida("Este mensaje no trae un valor distinto para aceptar.")
        mensaje.acepta_cambios = aceptar_cambios
        mensaje.estado, mensaje.motivo = Estado.RECIBIDO, ""
        mensaje.save(update_fields=["acepta_cambios", "estado", "motivo"])
        _evento(mensaje, Tipo.REPROCESO,
                f"Acepta el valor nuevo: {motivo}" if aceptar_cambios else motivo, usuario)
    return procesar(mensaje_id)


def descartar(mensaje_id, motivo, usuario):
    with transaction.atomic():
        mensaje = _tomar_de_bandeja(mensaje_id)
        mensaje.estado = Estado.DESCARTADO
        mensaje.procesado_at = timezone.now()
        mensaje.save(update_fields=["estado", "procesado_at"])
        _evento(mensaje, Tipo.DESCARTADO, motivo, usuario)
    return Estado.DESCARTADO
