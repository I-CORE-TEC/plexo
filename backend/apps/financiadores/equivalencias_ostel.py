"""Equivalencias versionadas OSTEL -> modelo genérico (TIPODOC y CODPAR).

Decisión interna en nombre de OSTEL (02/12/2026, DI-2 y DI-3): OSTEL no
respondió, así que estas tablas son una interpretación propia, revisable. Se
basan en el diccionario de parentescos informado el 20/10 y en el catálogo
00-05 de #142. Para revisarlas basta editar las tablas y subir
`VERSION_EQUIVALENCIAS`; los lotes ya aplicados conservan el original (CODPAR
y TIPODOC) sin tocar. La clasificación genérica nunca revela discapacidad: el
CODPAR sólo vive en el bloque protegido de salud.
"""
from .ostel_importacion import _texto

VERSION_EQUIVALENCIAS = "2026-12-02-interna"

TIPOS_DOCUMENTO = {"1": "DNI", "2": "LE", "3": "LC", "4": "CI", "5": "PAS"}
TIPOS_LITERALES = ("DNI", "LE", "LC", "CI", "PAS", "OTRO")

# Prefijos de 2 caracteres del diccionario OSTEL (H01-H15 comparten "H0"/"H1").
_CONYUGE = {"CO", "XC"}
_CONVIVIENTE = {"CC", "XQ"}
_HIJO_SEGUN_SEXO = {"H0", "H1", "HJ", "ME", "IN", "MD", "XH", "XJ", "XI", "XM", "XD"}
_OTRO = {"MG", "PA", "PP", "HE", "TI", "SO", "AB", "NI", "MF", "OT", "XG", "XE", "XP", "XN", "XO"}
# Catálogo numérico de #142.
_NUMERICO = {"01": "conyuge", "05": "otro"}
_NUMERICO_HIJO = {"02", "03", "04"}


def _codigo(valor):
    try:
        return _texto(valor).upper()
    except Exception:
        return ""


def tipo_documento(valor):
    """Valor del modelo para un TIPODOC, o None si no hay equivalencia."""
    codigo = _codigo(valor)
    if codigo in TIPOS_DOCUMENTO:
        return TIPOS_DOCUMENTO[codigo]
    return codigo if codigo in TIPOS_LITERALES else None


def es_titular(codpar):
    codigo = _codigo(codpar)
    return codigo in ("AAA", "00")


def parentesco(codpar, sexo):
    """Clase genérica de `Afiliado.parentesco`; "" = pendiente de clasificar.

    Hijo/hija sólo se resuelve con el sexo ya informado (F/M); nunca se infiere
    del código.
    """
    codigo = _codigo(codpar)
    if not codigo or es_titular(codigo):
        return ""
    if codigo.isdigit() and len(codigo) == 1:
        codigo = codigo.zfill(2)
    por_sexo = {"F": "hija", "M": "hijo"}
    if codigo in _NUMERICO_HIJO:
        return por_sexo.get(sexo, "")
    if codigo in _NUMERICO:
        return _NUMERICO[codigo]
    prefijo, resto = codigo[:2], codigo[2:]
    if resto and not resto.isdigit():
        return ""  # sólo se acepta el prefijo del diccionario con numeración (H01, XD1), no texto libre
    if prefijo in _CONYUGE:
        return "conyuge"
    if prefijo in _CONVIVIENTE:
        return "conviviente"
    if prefijo in _HIJO_SEGUN_SEXO:
        return por_sexo.get(sexo, "")
    if prefijo in _OTRO:
        return "otro"
    return ""
