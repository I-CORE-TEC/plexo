"""
Adjuntos de la ticketera: validación y almacenamiento privado (#354).

Se guardan bajo `uploads/ticketera/<carpeta>/` (`<id>` del financiador o
`institucion-<id>`, ver `Organizacion.carpeta`): `config/urls.py` ya bloquea
esa carpeta en `/media/` y `DescargarArchivoView` la rechaza (su segundo
segmento no es una institución). La única descarga es la de la ticketera, que
pasa por el permiso del ticket.

`guardar` valida TODOS los archivos antes de escribir el primero y devuelve los
descriptores que `motor.py` registra dentro de su transacción; si el motor
rechaza la operación, quien llamó usa `borrar` para no dejar archivos huérfanos.
"""
import logging
import uuid
from pathlib import PurePosixPath

from django.conf import settings
from django.core.files.storage import default_storage

from apps.common import ARCHIVO_CLINICO_TIPOS, ErrorArchivo, _sha256_archivo, validar_archivo

from . import organizacion as org
from .motor import ErrorTicket

logger = logging.getLogger(__name__)


def _tipos_permitidos():
    """Del mapa de tipos clínicos, solo las extensiones que la configuración habilita."""
    habilitadas = {f".{ext}" for ext in settings.TICKETERA_ADJUNTO_TIPOS}
    tipos = {}
    for content_type, extensiones in ARCHIVO_CLINICO_TIPOS.items():
        comunes = extensiones & habilitadas
        if comunes:
            tipos[content_type] = comunes
    return tipos, habilitadas


def _mb(max_bytes):
    if max_bytes >= 1024 * 1024:
        return f"{max_bytes / (1024 * 1024):g} MB"
    if max_bytes >= 1024:
        return f"{max_bytes / 1024:g} KB"
    return f"{max_bytes} bytes"


def _validar(archivo, tipos, habilitadas):
    nombre = PurePosixPath(archivo.name).name
    max_bytes = settings.TICKETERA_ADJUNTO_MAX_BYTES
    permitidos = ", ".join(ext.upper() for ext in settings.TICKETERA_ADJUNTO_TIPOS)
    ext = PurePosixPath(nombre).suffix.lower()
    if ext not in habilitadas:
        raise ErrorTicket(f"El archivo «{nombre}» no es de un tipo permitido ({permitidos}).")
    try:
        _, ext, tamano = validar_archivo(archivo, nombre, tipos=tipos, max_bytes=max_bytes)
    except ErrorArchivo as error:
        mensajes = {
            "vacio": f"El archivo «{nombre}» está vacío.",
            "tamano": f"El archivo «{nombre}» supera el máximo de {_mb(max_bytes)}.",
            "tipo": f"El archivo «{nombre}» no es de un tipo permitido ({permitidos}).",
            "extension": f"La extensión del archivo «{nombre}» no coincide con su tipo.",
            "firma": f"El contenido del archivo «{nombre}» no coincide con su tipo.",
        }
        raise ErrorTicket(mensajes[error.codigo]) from None
    return nombre, ext, tamano


def guardar(organizacion, archivos):
    """Valida y guarda los archivos; devuelve `[{ruta, nombre, content_type, tamano, sha256}]`."""
    archivos = list(archivos or ())
    maximo = settings.TICKETERA_ADJUNTOS_POR_ENVIO
    if len(archivos) > maximo:
        raise ErrorTicket(f"Podés adjuntar hasta {maximo} archivos por envío.")
    tipos, habilitadas = _tipos_permitidos()
    validados = [(archivo, *_validar(archivo, tipos, habilitadas)) for archivo in archivos]

    descriptores = []
    try:
        for archivo, nombre, ext, tamano in validados:
            ruta = default_storage.save(f"uploads/ticketera/{org.de(organizacion).carpeta}/{uuid.uuid4().hex}{ext}", archivo)
            descriptores.append({
                "ruta": ruta, "nombre": nombre[:255], "content_type": archivo.content_type.split(";")[0].strip().lower(),
                "tamano": tamano, "sha256": _sha256_archivo(archivo),
            })
    except Exception:
        borrar(descriptores)
        raise
    return descriptores


def borrar(descriptores):
    """Quita del almacenamiento lo que `guardar` escribió; un fallo al borrar no tapa el original."""
    for descriptor in descriptores or ():
        try:
            default_storage.delete(descriptor["ruta"])
        except Exception:
            logger.exception("No se pudo borrar el adjunto huérfano %s", descriptor["ruta"])
