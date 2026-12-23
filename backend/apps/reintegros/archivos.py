"""Adjuntos en almacenamiento privado, fuera de MEDIA_ROOT."""
import logging
from contextlib import contextmanager
from pathlib import PurePosixPath
from uuid import uuid4

from django.http import FileResponse
from rest_framework.exceptions import NotFound, ValidationError

from apps.auditoria.models import AccesoClinico
from apps.common import ErrorArchivo, validar_archivo
from apps.financiadores.prescripciones_autorizacion import almacenamiento

from . import reglas
from .models import AdjuntoReintegro

log = logging.getLogger(__name__)


def validar(campo, archivo):
    try:
        return validar_archivo(archivo, archivo.name, tipos=reglas.FORMATOS, max_bytes=reglas.LIMITE_MB * 1024 * 1024)
    except ErrorArchivo as error:
        mensaje = (
            f"El archivo supera los {reglas.LIMITE_MB} MB." if error.codigo == "tamano"
            else "No pudimos usar este archivo. Subí una foto o un PDF."
        )
        raise ValidationError({campo: [mensaje]}) from error


@contextmanager
def guardado():
    """Borra los archivos nuevos si se revierte la operación."""
    rutas = []
    storage = almacenamiento()

    def guardar(evento, clave, documento, archivo, validado):
        tipo, extension, tamano = validado
        ruta = storage.save(f"reintegros/{uuid4().hex}{extension}", archivo)
        rutas.append(ruta)
        return AdjuntoReintegro.objects.create(
            reintegro=evento.reintegro, evento=evento, clave=clave, documento=documento,
            nombre=PurePosixPath(archivo.name).name[:255], ruta=ruta, content_type=tipo, tamano=tamano,
        )

    try:
        yield guardar
    except Exception:
        for ruta in rutas:
            try:
                storage.delete(ruta)
            except Exception:
                log.error("Reintegros: no se pudo limpiar un adjunto de una operación fallida.")
        raise


def descargar(adjunto, **autor):
    """Entrega el archivo sólo si el acceso quedó registrado."""
    try:
        archivo = almacenamiento().open(adjunto.ruta, "rb")
    except FileNotFoundError as error:
        raise NotFound("El adjunto ya no está disponible.") from error
    try:
        AccesoClinico.objects.create(
            recurso="reintegros-adjuntos", objeto_id=str(adjunto.pk), detalle="Descarga de adjunto de reintegro", **autor)
    except Exception:
        archivo.close()
        raise
    respuesta = FileResponse(archivo, as_attachment=True, filename=adjunto.nombre, content_type=adjunto.content_type)
    respuesta["X-Content-Type-Options"] = "nosniff"
    return respuesta
