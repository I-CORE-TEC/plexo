"""Carga o actualiza el catálogo LOINC (#515). Se puede repetir sin duplicar."""
import csv
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.laboratorio.models import CodigoLoinc

FRECUENTES = Path(__file__).resolve().parents[2] / "datos" / "loinc_frecuentes.csv"
VERSION_FRECUENTES = "2.83"
LOTE = 2000
# Columna del archivo oficial → campo.
COLUMNAS = {
    "LONG_COMMON_NAME": "nombre", "COMPONENT": "componente", "PROPERTY": "propiedad", "TIME_ASPCT": "tiempo",
    "SYSTEM": "muestra", "SCALE_TYP": "escala", "METHOD_TYP": "metodo", "EXAMPLE_UCUM_UNITS": "unidad_sugerida",
    "STATUS": "estado",
}


class Command(BaseCommand):
    help = (
        "Importa códigos LOINC. Sin --archivo carga el subconjunto frecuente incluido. "
        "Con --archivo carga el Loinc.csv oficial (hay que descargarlo de loinc.org aceptando su licencia)."
    )

    def add_arguments(self, parser):
        parser.add_argument("--archivo", help="Ruta a Loinc.csv.")
        parser.add_argument("--catalogo-version", help="Versión del archivo, por ejemplo 2.83. Obligatoria con --archivo.")
        parser.add_argument("--nombres-es", help="Ruta a la variante lingüística oficial en español (csv).")

    def handle(self, *args, **opciones):
        archivo, version = opciones["archivo"], opciones["catalogo_version"]
        if archivo and not version:
            raise CommandError("Indicá --catalogo-version junto con --archivo.")
        frecuentes = {f["LOINC_NUM"]: f for f in self._leer(FRECUENTES)}
        filas = self._leer(archivo) if archivo else frecuentes.values()
        nombres = self._nombres_es(opciones["nombres_es"])
        with transaction.atomic():
            nuevos, cambiados, iguales = self._cargar(filas, version or VERSION_FRECUENTES, frecuentes, nombres,
                                                      completo=bool(archivo))
        self.stdout.write(f"LOINC: {nuevos} nuevos, {cambiados} actualizados, {iguales} sin cambios.")

    def _leer(self, ruta):
        try:
            with open(ruta, encoding="utf-8-sig", newline="") as f:
                lector = csv.DictReader(f)
                faltan = {"LOINC_NUM", "LONG_COMMON_NAME", "STATUS"} - set(lector.fieldnames or ())
                if faltan:
                    raise CommandError(f"Al archivo le faltan columnas: {', '.join(sorted(faltan))}.")
                yield from lector
        except OSError as e:
            raise CommandError(f"No se pudo leer el archivo: {e.strerror}.") from None

    def _nombres_es(self, ruta):
        """La variante oficial trae las partes traducidas; el nombre largo puede faltar."""
        if not ruta:
            return {}
        nombres = {}
        try:
            with open(ruta, encoding="utf-8-sig", newline="") as f:
                for fila in csv.DictReader(f):
                    largo = (fila.get("LONG_COMMON_NAME") or "").strip()
                    partes = ":".join(filter(None, (
                        (fila.get(c) or "").strip() for c in ("COMPONENT", "PROPERTY", "SYSTEM", "METHOD_TYP"))))
                    if fila.get("LOINC_NUM") and (largo or partes):
                        nombres[fila["LOINC_NUM"].strip()] = (largo or partes)[:500]
        except OSError as e:
            raise CommandError(f"No se pudo leer el archivo: {e.strerror}.") from None
        return nombres

    def _cargar(self, filas, version, frecuentes, nombres, *, completo):
        existentes = {c.codigo: c for c in CodigoLoinc.objects.all()}
        campos = ["version", "nombre_es", "frecuente", "terminos", "nombre_usual", "busqueda", *COLUMNAS.values()]
        nuevos, cambiados, iguales = [], [], 0
        vistos = set()
        for fila in filas:
            codigo = (fila["LOINC_NUM"] or "").strip()
            if not codigo or codigo in vistos:
                continue
            vistos.add(codigo)
            actual = existentes.get(codigo)
            if actual is not None and not completo and _numero(actual.version) > _numero(version):
                # El subconjunto incluido no pisa un catálogo más nuevo.
                iguales += 1
                continue
            objeto = actual or CodigoLoinc(codigo=codigo)
            antes = [getattr(objeto, c) for c in campos]
            objeto.version = version
            for columna, campo in COLUMNAS.items():
                valor = (fila.get(columna) or "").strip()
                setattr(objeto, campo, valor[:CodigoLoinc._meta.get_field(campo).max_length])
            objeto.nombre_es = nombres.get(codigo, objeto.nombre_es)
            objeto.frecuente = codigo in frecuentes
            objeto.terminos = frecuentes[codigo]["TERMINOS_PLEXO"] if codigo in frecuentes else ""
            objeto.nombre_usual = frecuentes[codigo]["NOMBRE_PLEXO"] if codigo in frecuentes else ""
            objeto.busqueda = objeto.armar_busqueda()
            if actual is None:
                nuevos.append(objeto)
            elif antes != [getattr(objeto, c) for c in campos]:
                cambiados.append(objeto)
            else:
                iguales += 1
        CodigoLoinc.objects.bulk_create(nuevos, batch_size=LOTE)
        CodigoLoinc.objects.bulk_update(cambiados, campos, batch_size=LOTE)
        # Un código que ya no viene en el archivo no se toca: puede tener
        # resultados. LOINC no los quita, los marca DEPRECATED.
        return len(nuevos), len(cambiados), iguales


def _numero(version):
    return tuple(int(p) if p.isdigit() else 0 for p in version.split("."))
