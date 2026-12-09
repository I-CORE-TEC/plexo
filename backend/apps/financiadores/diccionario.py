"""Lectura y carga idempotente de diccionarios de códigos de un financiador.

El diccionario OSTEL no contiene datos personales. La carga sólo crea o
actualiza códigos: no borra los ausentes ni asigna parentescos, familias,
planes o derechos (eso queda para #181 y siguientes).
"""
import csv
import zipfile
from datetime import date, datetime
from io import BytesIO, StringIO
from pathlib import Path

from django.core.exceptions import ValidationError
from django.db import transaction

from .models import CodigoFinanciador

MAX_BYTES = 5 * 1024 * 1024
# Tablas de Catalogo_completo confirmadas por las hojas con nombre del
# diccionario OSTEL. Las demás conservan su número: "ostel_05", "ostel_10"...
TABLAS_OSTEL = {"01": "planes", "02": "motivos_baja", "03": "tipos_documento", "04": "tipos_afiliado"}
# Tope de bytes descomprimidos del zip ERIC (el real ronda 0,7 MB sin el PDF) y de cada CSV.
MAX_BYTES_ZIP = 20 * 1024 * 1024
MAX_BYTES_CSV = 8 * 1024 * 1024
PARENTESCOS = ("CODPAR", "DESCRI", "ACTIVO")
CATALOGO = ("TABLA", "CODIGO", "DESCRIP", "ACTIVO")


def _texto(valor):
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return str(valor).strip()


def _atributo(valor):
    return valor.isoformat() if isinstance(valor, (date, datetime)) else valor


def _hoja(libro, nombre, requeridas):
    if nombre not in libro.sheetnames:
        raise ValidationError(f"Falta la hoja {nombre} del diccionario.")
    filas = libro[nombre].iter_rows(values_only=True)
    encabezado = [_texto(v) for v in next(filas, ())]
    faltantes = [c for c in requeridas if c not in encabezado]
    if faltantes:
        raise ValidationError(f"La hoja {nombre} no tiene las columnas {', '.join(faltantes)}.")
    for valores in filas:
        if any(v not in (None, "") for v in valores):
            yield dict(zip(encabezado, valores))


def leer_diccionario_ostel(contenido):
    """Devuelve ({(tabla, codigo): {"descripcion", "activo", "atributos"}}, omitidas).

    Las filas sin código (OSTEL informa un «DESCONOCIDO» sin código en la tabla
    12) no se cargan: no hay clave con la cual buscarlas. Se cuentan como omitidas.
    """
    from openpyxl import load_workbook

    if not isinstance(contenido, bytes) or len(contenido) > MAX_BYTES:
        raise ValidationError("El diccionario debe ser un XLSX de hasta 5 MiB.")
    try:
        libro = load_workbook(BytesIO(contenido), read_only=True, data_only=True, keep_links=False)
    except Exception:
        raise ValidationError("El diccionario no es una planilla XLSX legible.") from None
    codigos, omitidas = {}, 0
    try:
        fuentes = [("parentescos", fila, "CODPAR", "DESCRI") for fila in _hoja(libro, "Parentescos", PARENTESCOS)]
        for fila in _hoja(libro, "Catalogo_completo", CATALOGO):
            tabla = _texto(fila["TABLA"])
            fuentes.append((TABLAS_OSTEL.get(tabla, f"ostel_{tabla}"), fila, "CODIGO", "DESCRIP"))
        for tabla, fila, columna_codigo, columna_descripcion in fuentes:
            codigo = _texto(fila[columna_codigo])
            if not codigo:
                omitidas += 1
                continue
            if len(codigo) > 40 or len(tabla) > 40:
                raise ValidationError(f"Código demasiado largo en la tabla {tabla}.")
            if (tabla, codigo) in codigos:
                raise ValidationError(f"Código repetido en la tabla {tabla}: {codigo}.")
            excluidas = {columna_codigo, columna_descripcion, "ACTIVO", "TABLA"}
            codigos[(tabla, codigo)] = {
                "descripcion": _texto(fila[columna_descripcion])[:160],
                "activo": fila["ACTIVO"] is not False,
                "atributos": {k: _atributo(v) for k, v in fila.items() if k and k not in excluidas},
            }
    finally:
        libro.close()
    return codigos, omitidas


# Archivos CSV del zip ERIC y las columnas que no pueden faltar (ACTIVO es opcional).
ARCHIVOS_ERIC = {
    "ERIC_pariente.csv": ("CODPAR", "DESCRI"),
    "ERIC_tablas.csv": ("TABLA", "CODIGO", "DESCRIP"),
    "ERIC_provin.csv": ("CODPROV", "DESCRI"),
    "ERIC_localida.csv": ("CODPROV", "CODLOCA", "DESLOCA", "CODPOS"),
    "ERIC_tab_nove.csv": ("CODMOV", "DESCRIP"),
}


def _miembros_eric(zf):
    """{nombre ERIC en minúscula: ZipInfo}; ignora carpetas y otros archivos (el PDF)."""
    return {Path(i.filename).name.lower(): i for i in zf.infolist() if not i.is_dir()
            and Path(i.filename).name.lower().startswith("eric_") and i.filename.lower().endswith(".csv")}


def es_zip_eric(contenido):
    """True si el contenido es un zip con CSV `ERIC_*` (un XLSX también es zip: se decide por los miembros)."""
    try:
        with zipfile.ZipFile(BytesIO(contenido)) as zf:
            return bool(_miembros_eric(zf))
    except (zipfile.BadZipFile, ValueError, OSError):
        return False


def _filas_csv(zf, miembros, nombre, requeridas):
    info = miembros.get(nombre.lower())
    if info is None:
        raise ValidationError(f"Falta el archivo {nombre} en el zip del diccionario.")
    with zf.open(info) as f:
        crudo = f.read(MAX_BYTES_CSV + 1)
    if len(crudo) > MAX_BYTES_CSV:
        raise ValidationError(f"El archivo {nombre} es demasiado grande.")
    try:
        texto = crudo.decode("utf-8-sig").replace("\x00", "")
    except UnicodeDecodeError:
        raise ValidationError(f"El archivo {nombre} no está en UTF-8.") from None
    lector = csv.DictReader(StringIO(texto, newline=""), delimiter=";")
    encabezado = [(c or "").strip() for c in (lector.fieldnames or ())]
    faltantes = [c for c in requeridas if c not in encabezado]
    if faltantes:
        raise ValidationError(f"El archivo {nombre} no tiene las columnas {', '.join(faltantes)}.")
    lector.fieldnames = encabezado
    for fila in lector:
        fila = {k: (v or "").strip() for k, v in fila.items() if k}
        if any(fila.values()):
            yield fila


def leer_catalogos_eric(contenido):
    """Igual que `leer_diccionario_ostel`, pero desde el zip ERIC de OSTEL (CSV `;`, UTF-8).

    Tablas: parentescos (PARIENTE), TABLAS 02/03 como el xlsx, provincias
    (codigo = CODPROV), localidades (codigo = CODPROV-CODLOCA) y novedades_sss
    (TAB_NOVE, codigo = CODMOV). ACTIVO `F` es inactivo; sin la columna, activo.
    """
    if not isinstance(contenido, bytes) or len(contenido) > MAX_BYTES:
        raise ValidationError("El diccionario debe ser un ZIP de hasta 5 MiB.")
    try:
        zf = zipfile.ZipFile(BytesIO(contenido))
    except zipfile.BadZipFile:
        raise ValidationError("El diccionario no es un ZIP legible.") from None
    with zf:
        miembros = _miembros_eric(zf)
        if sum(i.file_size for i in zf.infolist()) > MAX_BYTES_ZIP:
            raise ValidationError("El ZIP del diccionario descomprimido es demasiado grande.")
        codigos, omitidas = {}, 0
        # (tabla, codigo, descripcion, columnas que no van a atributos) por archivo.
        reglas = {
            "ERIC_pariente.csv": (lambda f: ("parentescos", f["CODPAR"], f["DESCRI"]), {"CODPAR", "DESCRI", "ACTIVO"}),
            "ERIC_tablas.csv": (lambda f: (TABLAS_OSTEL.get(f["TABLA"], f"ostel_{f['TABLA']}"), f["CODIGO"], f["DESCRIP"]),
                                {"TABLA", "CODIGO", "DESCRIP", "ACTIVO"}),
            "ERIC_provin.csv": (lambda f: ("provincias", f["CODPROV"], f["DESCRI"]), {"CODPROV", "DESCRI", "ACTIVO"}),
            "ERIC_localida.csv": (lambda f: ("localidades", f"{f['CODPROV']}-{f['CODLOCA']}" if f["CODPROV"] and f["CODLOCA"] else "",
                                             f["DESLOCA"]), {"DESLOCA", "ACTIVO"}),
            "ERIC_tab_nove.csv": (lambda f: ("novedades_sss", f["CODMOV"], f["DESCRIP"]), {"CODMOV", "DESCRIP", "ACTIVO"}),
        }
        for nombre, requeridas in ARCHIVOS_ERIC.items():
            clasificar, excluidas = reglas[nombre]
            for fila in _filas_csv(zf, miembros, nombre, requeridas):
                tabla, codigo, descripcion = clasificar(fila)
                if not codigo:
                    omitidas += 1
                    continue
                if len(codigo) > 40 or len(tabla) > 40:
                    raise ValidationError(f"Código demasiado largo en la tabla {tabla}.")
                if (tabla, codigo) in codigos:
                    raise ValidationError(f"Código repetido en la tabla {tabla}: {codigo}.")
                codigos[(tabla, codigo)] = {
                    "descripcion": descripcion[:160],
                    "activo": fila.get("ACTIVO", "T").upper() != "F",
                    "atributos": {k: v for k, v in fila.items() if k not in excluidas},
                }
    return codigos, omitidas


def leer_diccionario(contenido):
    """Lee el zip ERIC o el XLSX del diccionario, según su contenido."""
    return leer_catalogos_eric(contenido) if es_zip_eric(contenido) else leer_diccionario_ostel(contenido)


@transaction.atomic
def cargar_codigos(financiador, codigos):
    """Crea o actualiza; repetir la misma carga no cambia nada."""
    resultado = {"creados": 0, "actualizados": 0, "sin_cambios": 0}
    existentes = {(c.tabla, c.codigo): c for c in
                  CodigoFinanciador.objects.select_for_update().filter(financiador=financiador)}
    for (tabla, codigo), datos in sorted(codigos.items()):
        actual = existentes.get((tabla, codigo))
        if actual is None:
            CodigoFinanciador.objects.create(financiador=financiador, tabla=tabla, codigo=codigo, **datos)
            resultado["creados"] += 1
        elif any(getattr(actual, k) != v for k, v in datos.items()):
            for k, v in datos.items():
                setattr(actual, k, v)
            actual.save()
            resultado["actualizados"] += 1
        else:
            resultado["sin_cambios"] += 1
    resultado["no_informados"] = len(existentes.keys() - codigos.keys())
    return resultado
