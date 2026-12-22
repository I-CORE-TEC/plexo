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
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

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


def presentar(*, cuenta, afiliacion, version, requisitos, clave_envio, datos, archivos, vencimientos):
    config = requisitos or version
    formulario = formulario_afiliado(config, data=datos, files=archivos)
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
         sorted((clave, huella, vencimientos.get(clave)) for clave, *_, huella in adjuntos)],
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
        actuales = version.prestacion.version_vigente()
        if actuales != version or VersionRequisitosSurge.version_publicada(version, afiliacion.financiador) != requisitos:
            raise ConflictoEnvio("El formulario cambió. Volvé a abrir la prestación antes de enviar.")
        parametros = ParametrosSurge.objects.first()
        if parametros is None:
            raise ConfiguracionIncompleta()
        solicitud = SolicitudSurge.objects.create(
            cuenta=cuenta, afiliado=afiliacion, version=version, requisitos=requisitos,
            clave_envio=clave_envio, huella_envio=huella_envio,
            respuestas=json.loads(json.dumps(respuestas, cls=DjangoJSONEncoder)),
            plazo_auditoria=sumar_dias_habiles(timezone.localtime(), parametros.dias_habiles_auditor),
        )
        EventoSolicitudSurge.objects.create(
            solicitud=solicitud, cuenta=cuenta, accion="enviar",
            estado_anterior="", estado_resultante=solicitud.estado,
        )
        for clave, archivo, tipo, extension, tamano, _ in adjuntos:
            guardar(solicitud, clave, archivo, tipo, extension, tamano, vencimiento=vencimientos.get(clave))
        programar_aviso(solicitud, AvisoSurge.Evento.RECIBIDA)
        return solicitud, True
