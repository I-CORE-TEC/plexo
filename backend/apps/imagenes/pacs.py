"""
Consultas de PLEXO al PACS por DICOMweb (QIDO-RS). Nunca trae imágenes.

La dirección sale de la configuración de infraestructura y no de un usuario, por
eso no pasa por la política de egreso de `http_seguro`: el PACS está a propósito
en una red interna. Sí se comparte con ella no seguir redirecciones ni proxies.
"""
import base64
import json
import logging
import re
from dataclasses import dataclass
from datetime import date, datetime
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from django.conf import settings

from apps.http_seguro import _SinRedirecciones

log = logging.getLogger(__name__)
UID = re.compile(r"^[0-9]+(\.[0-9]+)*$")
MAXIMO = 4 * 1024 * 1024
CAMPOS = ("StudyDescription", "ModalitiesInStudy", "PatientBirthDate")


class PacsNoDisponible(Exception):
    """El PACS no contestó o contestó algo que no se entiende."""


@dataclass
class EstudioPacs:
    uid: str
    modalidad: str
    descripcion: str
    fecha: date | None
    documento: str
    apellido: str
    nombre: str
    nacimiento: date | None


def uid_valido(uid):
    return bool(uid) and len(uid) <= 64 and bool(UID.match(uid))


def _valores(atributos, etiqueta):
    return (atributos.get(etiqueta) or {}).get("Value") or []


def _texto(atributos, etiqueta):
    valores = _valores(atributos, etiqueta)
    if not valores:
        return ""
    if isinstance(valores[0], dict):  # PN: {"Alphabetic": "APELLIDO^NOMBRE"}
        return str(valores[0].get("Alphabetic") or "")
    return "/".join(str(v) for v in valores)


def _fecha(texto):
    try:
        return datetime.strptime(texto, "%Y%m%d").date()
    except ValueError:
        return None


def _leer(atributos):
    apellido, _, resto = _texto(atributos, "00100010").partition("^")
    return EstudioPacs(
        uid=_texto(atributos, "0020000D"), modalidad=_texto(atributos, "00080061")[:40],
        descripcion=_texto(atributos, "00081030")[:200], fecha=_fecha(_texto(atributos, "00080020")),
        documento=_texto(atributos, "00100020"), apellido=apellido, nombre=resto.replace("^", " ").strip(),
        nacimiento=_fecha(_texto(atributos, "00100030")),
    )


def _buscar(**filtros):
    consulta = urlencode([*filtros.items(), ("limit", 50), *(("includefield", c) for c in CAMPOS)])
    pedido = Request(f"{settings.IMAGENES_PACS_URL}/studies?{consulta}", headers={"Accept": "application/dicom+json"})
    if settings.IMAGENES_PACS_USUARIO:
        par = f"{settings.IMAGENES_PACS_USUARIO}:{settings.IMAGENES_PACS_CLAVE}".encode()
        pedido.add_header("Authorization", f"Basic {base64.b64encode(par).decode()}")
    try:
        with build_opener(ProxyHandler({}), _SinRedirecciones()).open(pedido, timeout=settings.IMAGENES_PACS_TIMEOUT) as r:
            cuerpo = r.read(MAXIMO + 1)
        if len(cuerpo) > MAXIMO:
            raise ValueError("respuesta demasiado grande")
        filas = json.loads(cuerpo) if cuerpo.strip() else []
        estudios = [_leer(f) for f in filas]
    except (HTTPError, URLError, OSError, ValueError, AttributeError, TypeError) as error:
        # El tipo alcanza: la URL lleva el documento del paciente.
        log.warning("imágenes: el PACS no respondió bien (%s)", type(error).__name__)
        raise PacsNoDisponible() from None
    return [e for e in estudios if uid_valido(e.uid)]


def por_documento(documento):
    # `*` y `?` son comodines en DICOM: sólo se busca por letras y números.
    return _buscar(PatientID=documento) if documento and documento.isalnum() else []


def por_uid(uid):
    if not uid_valido(uid):
        return None
    return next((e for e in _buscar(StudyInstanceUID=uid) if e.uid == uid), None)
