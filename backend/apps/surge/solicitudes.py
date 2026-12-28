"""Presentación de solicitudes y adjuntos privados del afiliado."""

import hashlib
import json
import logging
from contextlib import contextmanager
from pathlib import PurePosixPath
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from django.forms import FileField
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import APIException, NotFound, ValidationError

from apps.common import ErrorArchivo, _sha256_archivo, _tipo_archivo, validar_archivo
from apps.financiadores.auditoria_parametros import sumar_dias_habiles
from apps.financiadores.prescripciones_autorizacion import almacenamiento
from apps.portal.models import CuentaPaciente

from .avisos import programar_aviso
from .configuracion import FORMATO_DOCX, FORMATOS_DOCUMENTO, LIMITE_DOCUMENTO_MB, items_prestacion
from .forms import EXTENSIONES_POR_FORMATO, formulario_afiliado
from .models import AdjuntoSurge, AvisoSurge, EventoSolicitudSurge, ParametrosSurge, SolicitudSurge, VersionRequisitosSurge

log = logging.getLogger(__name__)


class ConflictoEnvio(APIException):
    status_code = 409


class ConfiguracionIncompleta(APIException):
    status_code = 503
    default_detail = "El plazo de auditoría de SURGE todavía no está configurado."


def _validar_adjunto(archivo, formatos, limite):
    if _tipo_archivo(archivo) == FORMATO_DOCX and FORMATO_DOCX in formatos:
        if not 0 < archivo.size <= limite or PurePosixPath(archivo.name).suffix.lower() != ".docx":
            raise ErrorArchivo("tipo")
        try:
            with ZipFile(archivo) as zip_doc:
                entradas = set(zip_doc.namelist())
                if not {"[Content_Types].xml", "word/document.xml"}.issubset(entradas):
                    raise ErrorArchivo("firma")
        except BadZipFile as error:
            raise ErrorArchivo("firma") from error
        finally:
            archivo.seek(0)
        return FORMATO_DOCX, ".docx", archivo.size
    tipos = {formato: {"." + ext for ext in EXTENSIONES_POR_FORMATO[formato]} for formato in formatos}
    return validar_archivo(archivo, archivo.name, tipos=tipos, max_bytes=limite)


@contextmanager
def archivos_privados():
    """Borra los objetos nuevos si se revierte la operación asociada."""
    storage = None
    rutas = []

    def guardar(solicitud, clave, archivo, tipo, extension, tamano, vencimiento=None, evento=None):
        nonlocal storage
        if storage is None:
            storage = almacenamiento()
        ruta = storage.save(f"surge/{uuid4().hex}{extension}", archivo)
        rutas.append(ruta)
        return AdjuntoSurge.objects.create(
            solicitud=solicitud, evento=evento, clave=clave, nombre=PurePosixPath(archivo.name).name[:255],
            ruta=ruta, content_type=tipo, tamano=tamano, vencimiento=vencimiento,
        )

    try:
        yield guardar
    except Exception:
        for ruta in rutas:
            try:
                storage.delete(ruta)
            except Exception:
                log.error("No se pudo limpiar un adjunto de un envío fallido de SURGE.")
        raise


MAX_ADJUNTOS_RESPUESTA = 5


def formatos_respuesta(solicitud):
    configuracion = solicitud.requisitos or solicitud.version
    permite_word = any(FORMATO_DOCX in documento["formatos"] for documento in configuracion.documentos)
    return FORMATOS_DOCUMENTO | ({FORMATO_DOCX} if permite_word else set())


def validar_adjuntos_respuesta(archivos, formatos):
    if len(archivos) > MAX_ADJUNTOS_RESPUESTA:
        raise ValidationError({"adjuntos": f"Podés adjuntar hasta {MAX_ADJUNTOS_RESPUESTA} archivos."})
    validados = []
    for archivo in archivos:
        try:
            tipo, extension, tamano = _validar_adjunto(
                archivo, formatos, LIMITE_DOCUMENTO_MB * 1024 * 1024,
            )
        except ErrorArchivo as error:
            raise ValidationError({
                "adjuntos": [f"Adjuntá archivos válidos en los formatos admitidos de hasta {LIMITE_DOCUMENTO_MB} MB."],
            }) from error
        validados.append((archivo, tipo, extension, tamano))
    return validados


def expediente_para_pedido(*, id_anterior, cuenta, afiliacion, version, bloquear=False):
    if id_anterior is None:
        return None
    alcance = SolicitudSurge.objects.filter(
        pk=id_anterior, cuenta=cuenta, afiliado=afiliacion,
        version__prestacion_id=version.prestacion_id,
        estado=SolicitudSurge.Estado.ACEPTADO,
    )
    if bloquear:
        alcance = alcance.select_for_update()
    expediente = alcance.first()
    if not expediente or version.categoria == version.Categoria.MEDICAMENTO:
        raise NotFound("El expediente autorizado no está disponible para un pedido adicional.")
    return expediente


def documentos_reutilizables(anterior, version, requisitos):
    if not anterior or anterior.version_id != version.pk or anterior.requisitos_id != getattr(requisitos, "pk", None):
        return {}
    vigentes = Q(vencimiento__isnull=True) | Q(vencimiento__gte=timezone.localdate())
    relacionados = Q(solicitud=anterior) | Q(pk__in=anterior.adjuntos_reutilizados.values("pk"))
    adjuntos = AdjuntoSurge.objects.filter(relacionados, vigentes, clave__startswith="documento_").order_by("pk")
    return {adjunto.clave: adjunto for adjunto in adjuntos}


def _tipos_certificado(config, adjuntos):
    tipos = {}
    claves = set()
    for documento in config.documentos:
        clave = "documento_" + documento["clave"]
        claves.add(clave)
        tipo = str(documento.get("tipo_certificado", documento["clave"])).upper()
        if tipo in {"RNP", "CUD"}:
            tipos[clave] = (tipo, documento.get("etiqueta") or tipo)

    # Los expedientes antiguos podían registrar renovaciones sin un requisito explícito.
    for archivo in adjuntos:
        if archivo.clave not in claves and archivo.clave in {"documento_cud", "documento_rnp"} and archivo.vencimiento:
            tipo = archivo.clave.removeprefix("documento_").upper()
            tipos[archivo.clave] = (tipo, tipo)
    return tipos


def requisitos_certificado(solicitud):
    config = solicitud.requisitos or solicitud.version
    adjuntos = [*solicitud.adjuntos_reutilizados.all(), *solicitud.adjuntos.all()]
    tipos = _tipos_certificado(config, adjuntos)
    if not tipos:
        return {}
    # Aplicar las mismas condiciones y canales que en la presentación original.
    archivos = {a.clave: a for a in adjuntos}
    campos = formulario_afiliado(config, solicitud.respuestas, archivos).fields
    return {clave: tipo for clave, tipo in tipos.items() if clave in campos or clave in archivos}


def certificados_de(solicitud):
    adjuntos = [*solicitud.adjuntos_reutilizados.all(), *solicitud.adjuntos.all()]
    tipos = _tipos_certificado(solicitud.requisitos or solicitud.version, adjuntos)
    certificados = {}
    adjuntos = [*solicitud.adjuntos_reutilizados.all(), *solicitud.adjuntos.all()]
    for adjunto in sorted(adjuntos, key=lambda archivo: archivo.pk):
        if adjunto.clave in tipos and adjunto.vencimiento:
            certificados[adjunto.clave] = (tipos[adjunto.clave][0], adjunto.vencimiento)
    return certificados.values()


def presentar(*, cuenta, afiliacion, version, requisitos, clave_envio, datos, archivos, vencimientos, id_anterior=None):
    config = requisitos or version
    anterior = expediente_para_pedido(
        id_anterior=id_anterior, cuenta=cuenta, afiliacion=afiliacion, version=version,
    )
    reutilizables = documentos_reutilizables(anterior, version, requisitos)
    formulario = formulario_afiliado(config, data=datos, files=archivos)
    reutilizados = {
        clave: adjunto for clave, adjunto in reutilizables.items()
        if clave in formulario.fields and clave not in archivos
    }
    for clave in reutilizados:
        formulario.fields[clave].required = False
    inesperados = set(archivos) - {
        clave for clave, campo in formulario.fields.items() if isinstance(campo, FileField)
    }
    if inesperados:
        raise ValidationError("Hay adjuntos que no corresponden al formulario vigente.")
    if not formulario.is_valid():
        raise ValidationError(formulario.errors.get_json_data())
    items = items_prestacion(config)
    if items and not any(formulario.cleaned_data.get("item_" + item["clave"]) for item in items):
        raise ValidationError({"detail": "Ingresá la cantidad de al menos un ítem."})
    reglas = {"documento_" + doc["clave"]: doc for doc in config.documentos}
    respuestas, adjuntos = {}, []
    for clave, valor in formulario.cleaned_data.items():
        if clave not in archivos:
            respuestas[clave] = valor
            continue
        regla = reglas.get(clave, {})
        formatos = regla.get("formatos", FORMATOS_DOCUMENTO)
        max_mb = regla.get("limite_mb", LIMITE_DOCUMENTO_MB)
        try:
            tipo, extension, tamano = _validar_adjunto(valor, formatos, max_mb * 1024 * 1024)
        except ErrorArchivo as error:
            raise ValidationError({clave: f"Adjuntá un archivo del formato requerido de hasta {max_mb} MB."}) from error
        adjuntos.append((clave, valor, tipo, extension, tamano, _sha256_archivo(valor)))
    firma = json.dumps(
        [afiliacion.pk, version.pk, requisitos.pk if requisitos else None, respuestas,
         sorted((clave, huella, vencimientos.get(clave)) for clave, *_, huella in adjuntos)]
        + ([id_anterior, sorted(adjunto.pk for adjunto in reutilizados.values())] if id_anterior else []),
        cls=DjangoJSONEncoder, sort_keys=True, separators=(",", ":"),
    )
    huella_envio = hashlib.sha256(firma.encode()).hexdigest()
    with archivos_privados() as guardar, transaction.atomic():
        CuentaPaciente.objects.select_for_update().get(pk=cuenta.pk)
        previa = SolicitudSurge.objects.filter(cuenta=cuenta, clave_envio=clave_envio).first()
        if previa:
            if previa.huella_envio != huella_envio:
                raise ConflictoEnvio("Este envío ya se usó para una solicitud diferente.")
            return previa, False
        if anterior:
            expediente_para_pedido(
                id_anterior=anterior.pk, cuenta=cuenta, afiliacion=afiliacion, version=version, bloquear=True,
            )
        actuales = version.prestacion.version_vigente()
        if actuales != version or VersionRequisitosSurge.version_publicada(version, afiliacion.financiador) != requisitos:
            raise ConflictoEnvio("El formulario cambió. Volvé a abrir la prestación antes de enviar.")
        parametros = ParametrosSurge.objects.first()
        if parametros is None:
            raise ConfiguracionIncompleta()
        solicitud = SolicitudSurge.objects.create(
            cuenta=cuenta, afiliado=afiliacion, version=version, requisitos=requisitos,
            expediente_anterior=anterior, clave_envio=clave_envio, huella_envio=huella_envio,
            respuestas=json.loads(json.dumps(respuestas, cls=DjangoJSONEncoder)),
            plazo_auditoria=sumar_dias_habiles(timezone.localtime(), parametros.dias_habiles_auditor),
        )
        solicitud.adjuntos_reutilizados.set(reutilizados.values())
        EventoSolicitudSurge.objects.create(
            solicitud=solicitud, cuenta=cuenta, accion="enviar",
            estado_anterior="", estado_resultante=solicitud.estado,
        )
        for clave, archivo, tipo, extension, tamano, _ in adjuntos:
            guardar(solicitud, clave, archivo, tipo, extension, tamano, vencimiento=vencimientos.get(clave))
        programar_aviso(solicitud, AvisoSurge.Evento.RECIBIDA)
        return solicitud, True
