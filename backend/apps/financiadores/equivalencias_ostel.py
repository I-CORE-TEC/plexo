"""Equivalencias OSTEL -> modelo genérico (TIPODOC, CODPAR, provincia y localidad), leídas del catálogo.

La fuente es el diccionario de códigos de OSTEL, cargado como datos del
financiador (`CodigoFinanciador`, tablas `tipos_documento` y `parentescos`) con
`cargar_diccionario_ostel`. Para actualizar una equivalencia basta recargar el
diccionario: no hay tablas en el código. Sólo se fija aquí qué significan las
claves oficiales de OSTEL (CODSSS y CODAFIP) para el modelo genérico; el
código propio (CODPAR) nunca se interpreta por su prefijo. Un lote conserva
siempre el original (CODPAR y TIPODOC) sin tocar. La clasificación genérica
nunca revela discapacidad: el CODPAR sólo vive en el bloque protegido de salud.
"""
from .models import CodigoFinanciador
from .ostel_importacion import _texto

VERSION_EQUIVALENCIAS = "2026-12-09-catalogo-ostel"

TABLA_TIPOS = "tipos_documento"
TABLA_PARENTESCOS = "parentescos"
TABLA_PROVINCIAS = "provincias"
TABLA_LOCALIDADES = "localidades"
# Índice (CODPROV, CODPOS) -> claves de localidades, armado una vez por lote.
INDICE_CP = "localidades_por_cp"
# Valores del modelo `Afiliado.tipo_documento` que el archivo puede traer tal cual.
TIPOS_LITERALES = ("DNI", "LE", "LC", "CI", "PAS", "OTRO", "DU", "ET", "CM")
# CODSSS de TIPODOC -> modelo; el único alias es PA (pasaporte) -> PAS.
_ALIAS_TIPO = {"PA": "PAS"}
# CODSSS de PARIENTE (SSS): 00 titular, 01 cónyuge, 02 conviviente,
# 03/04/05/09 hijo o hija según sexo, 07/08 otro vínculo.
_SSS_FIJO = {"01": "conyuge", "02": "conviviente", "07": "otro", "08": "otro"}
_SSS_HIJO = {"03", "04", "05", "09"}
# CODAFIP, sólo cuando la fila no trae CODSSS.
_AFIP_FIJO = {"1": "conyuge", "3": "otro", "5": "otro", "6": "otro", "7": "otro", "9": "otro"}
_AFIP_HIJO = {"2"}


def _codigo(valor):
    try:
        return _texto(valor).upper()
    except Exception:
        return ""


def _atributo(fila, nombre, ancho=0):
    codigo = _codigo((fila or {}).get(nombre))
    return codigo.zfill(ancho) if codigo.isdigit() else codigo


def catalogo(financiador, geografia=False):
    """Catálogo del financiador, cargado una vez (una consulta) para todo un lote.

    Con `geografia` trae también provincias y localidades (unas 18.000 filas),
    que sólo necesita la previsualización; sus filas llevan además la
    descripción oficial en `DESCRIPCION`.
    """
    resultado = {TABLA_TIPOS: {}, TABLA_PARENTESCOS: {}}
    if geografia:
        resultado.update({TABLA_PROVINCIAS: {}, TABLA_LOCALIDADES: {}})
    geografia = (TABLA_PROVINCIAS, TABLA_LOCALIDADES)
    indice = {}
    filas = CodigoFinanciador.objects.filter(
        financiador=financiador, tabla__in=tuple(resultado)).values_list("tabla", "codigo", "atributos", "descripcion")
    for tabla, codigo, atributos, descripcion in filas:
        clave = codigo.strip().upper()
        fila = atributos or {}
        if tabla in geografia:
            fila = {**fila, "DESCRIPCION": descripcion}
        resultado[tabla][clave] = fila
        if tabla == TABLA_LOCALIDADES:
            indice.setdefault((_atributo(fila, "CODPROV"), _atributo(fila, "CODPOS")), []).append(clave)
    resultado[INDICE_CP] = indice
    return resultado


def hay_geografia(catalogo):
    """True si el financiador tiene cargado el catálogo de provincias de OSTEL."""
    return bool((catalogo or {}).get(TABLA_PROVINCIAS))


def provincia(codprov, catalogo):
    """Fila de `provincias` para un CODPROV, o None si no está en el catálogo."""
    return ((catalogo or {}).get(TABLA_PROVINCIAS) or {}).get(_codigo(codprov))


def localidad(codprov, codloca, codpos, catalogo):
    """(fila, aviso) de `localidades`. Nunca se deriva del código postal solo.

    Con CODLOCA: clave CODPROV+CODLOCA (CODLOCA se completa a 6 dígitos); si no
    existe, fila None y aviso. Sin CODLOCA: CODPROV+CODPOS debe dar una sola
    localidad; si hay varias, fila None y aviso; si no hay ninguna, fila None
    y sin aviso (queda el texto del archivo).
    """
    prov, loca, cp = _codigo(codprov), _atributo({"v": codloca}, "v", 6), _codigo(codpos)
    filas = (catalogo or {}).get(TABLA_LOCALIDADES) or {}
    if loca:
        if not prov:
            return None, f"CODLOCA {loca} viene sin CODPROV; no se traduce la localidad."
        fila = filas.get(f"{prov}-{loca}")
        if fila is None:
            return None, (f"CODPROV+CODLOCA {prov}-{loca} no está en el catálogo de localidades de OSTEL; "
                          "no se traduce la localidad.")
        return fila, ""
    if not (prov and cp):
        return None, ""
    claves = ((catalogo or {}).get(INDICE_CP) or {}).get((prov, cp)) or []
    if len(claves) == 1:
        return filas[claves[0]], ""
    if claves:
        return None, (f"CODPROV {prov} con CODPOS {cp} corresponde a más de una localidad del catálogo de "
                      "OSTEL; no se traduce la localidad (se conserva DESLOCA).")
    return None, ""


def tipo_documento(valor, catalogo):
    """Valor del modelo para un TIPODOC, o None si no hay equivalencia.

    Primero el diccionario del financiador (CODSSS); sin esa fila, sólo se
    acepta un valor literal del modelo (DNI, PAS...).
    """
    codigo = _codigo(valor)
    fila = ((catalogo or {}).get(TABLA_TIPOS) or {}).get(codigo)
    if fila is not None:
        sss = _atributo(fila, "CODSSS")
        sss = _ALIAS_TIPO.get(sss, sss)
        return sss if sss in TIPOS_LITERALES else None
    return codigo if codigo in TIPOS_LITERALES else None


def _fila_parentesco(codpar, catalogo):
    return ((catalogo or {}).get(TABLA_PARENTESCOS) or {}).get(_codigo(codpar))


def es_titular(codpar, catalogo):
    fila = _fila_parentesco(codpar, catalogo)
    return fila is not None and _atributo(fila, "CODSSS", 2) == "00"


def parentesco(codpar, sexo, catalogo):
    """Clase genérica de `Afiliado.parentesco`; "" = pendiente de clasificar.

    Sale de CODSSS (o CODAFIP si falta) de la fila del catálogo, nunca del
    prefijo del código. Hijo/hija sólo se resuelve con el sexo ya informado
    (F/M); nunca se infiere. Un código fuera del catálogo queda pendiente.
    """
    fila = _fila_parentesco(codpar, catalogo)
    if fila is None:
        return ""
    por_sexo = {"F": "hija", "M": "hijo"}
    sss = _atributo(fila, "CODSSS", 2)
    if sss:
        if sss in _SSS_HIJO:
            return por_sexo.get(sexo, "")
        return _SSS_FIJO.get(sss, "")
    afip = _atributo(fila, "CODAFIP")
    if afip in _AFIP_HIJO:
        return por_sexo.get(sexo, "")
    return _AFIP_FIJO.get(afip, "")
