"""Re-homologación del TIPODOC de lotes OSTEL ya aplicados (#318).

Hasta el 09/12/2026 TIPODOC se tradujo con una tabla interna (DI-2) que
cruzaba el 1 y el 4. Este módulo recalcula el tipo de documento desde el
`original` de cada fila aplicada con el catálogo de OSTEL vigente
(`equivalencias_ostel`) y corrige sólo lo que la tabla interna escribió:

- Se toma la última fila aplicada (alta, modificación o reingreso) de cada
  afiliado; las bajas no escriben ficha.
- Si el valor actual es el que produjo la tabla interna (o vacío, cuando la
  tabla interna no lo tradujo), se reemplaza por el del catálogo.
- Si el valor actual es otro, alguien lo cambió después: no se toca y se
  informa como conflicto para revisión humana.

Cada corrección pasa por `padron.editar_ficha` (historial con motivo y lote,
revisión nueva). Repetir la re-homologación no cambia nada.
"""
from django.core.exceptions import ValidationError
from django.db import transaction

from . import equivalencias_ostel as equivalencias, models as m, padron
from .ostel_importacion import VERSION

# Tabla interna DI-2 (versión 2026-12-02-interna), congelada como evidencia de
# lo que se escribió con ella. No se usa para importar.
ANTERIOR = {"1": "DNI", "2": "LE", "3": "LC", "4": "CI", "5": "PAS"}
LITERALES_ANTERIORES = ("DNI", "LE", "LC", "CI", "PAS", "OTRO")


def _codigo(valor):
    if isinstance(valor, bool) or not isinstance(valor, (str, int, float)):
        return ""
    if isinstance(valor, float):
        if not valor.is_integer():
            return ""
        valor = int(valor)
    return str(valor).strip().upper()


def _anterior(valor):
    """Valor que escribió la tabla interna para este TIPODOC ("" = no escribió)."""
    codigo = _codigo(valor)
    if codigo in ANTERIOR:
        return ANTERIOR[codigo]
    return codigo if codigo in LITERALES_ANTERIORES else ""


def _ultimas_filas(financiador):
    """{afiliado_id: (lote, fila)} con la última fila aplicada que informó TIPODOC.

    Una fila sin TIPODOC no escribió tipo: no tapa a la anterior que sí lo hizo.
    """
    ultimas = {}
    lotes = m.Importacion.objects.filter(financiador=financiador, tipo="padron", version=VERSION).order_by("pk")
    for lote in lotes.iterator(chunk_size=20):
        for fila in lote.filas:
            if (fila.get("estado") == "aplicada" and fila.get("afiliado") and fila.get("grupo") != "baja"
                    and isinstance(fila.get("original"), dict) and _codigo(fila["original"].get("TIPODOC"))):
                ultimas[fila["afiliado"]] = (lote, fila)
    return ultimas


def planificar(financiador):
    """Lista de decisiones, sin escribir. Cada una: afiliado, lote, fila,
    tipodoc, actual, nuevo y `accion` (corregir, sin_cambios, sin_equivalencia,
    conflicto)."""
    catalogo = equivalencias.catalogo(financiador)
    ultimas = _ultimas_filas(financiador)
    actuales = dict(m.Afiliado.objects.filter(financiador=financiador, pk__in=ultimas)
                    .values_list("pk", "tipo_documento"))
    plan = []
    for afiliado_id, (lote, fila) in sorted(ultimas.items()):
        if afiliado_id not in actuales:
            continue
        tipodoc = fila["original"].get("TIPODOC")
        actual, nuevo = actuales[afiliado_id], equivalencias.tipo_documento(tipodoc, catalogo)
        if not nuevo:
            accion = "sin_equivalencia"
        elif actual == nuevo:
            accion = "sin_cambios"
        elif actual == _anterior(tipodoc):
            accion = "corregir"
        else:
            accion = "conflicto"
        plan.append({"afiliado": afiliado_id, "lote": lote.pk, "fila": fila.get("fila"),
                     "tipodoc": _codigo(tipodoc), "actual": actual, "nuevo": nuevo or "", "accion": accion})
    return plan


def aplicar(*, financiador, usuario):
    """Ejecuta las correcciones del plan. Devuelve (resumen, decisiones).

    Cada afiliado va en su propia transacción: un error (por ejemplo una ficha
    que ya no valida) no frena al resto y queda informado como `error`.
    """
    plan = planificar(financiador)
    for decision in plan:
        if decision["accion"] != "corregir":
            continue
        lote = m.Importacion.objects.get(pk=decision["lote"])
        try:
            with transaction.atomic():
                obj = m.Afiliado.objects.select_for_update().get(pk=decision["afiliado"])
                # Releer con lock: si cambió desde el plan, no se pisa.
                if obj.tipo_documento != decision["actual"]:
                    decision["accion"] = "conflicto"
                    continue
                motivo = (f"Re-homologación TIPODOC {decision['tipodoc']} con el catálogo de OSTEL "
                          f"v{equivalencias.VERSION_EQUIVALENCIAS}: lote {lote.pk}, fila {decision['fila']}.")
                padron.editar_ficha(afiliado=obj, usuario=usuario, origen="importacion", lote=lote,
                                    entrada={"revision": obj.revision, "motivo": motivo,
                                             "tipo_documento": decision["nuevo"]})
                decision["accion"] = "corregida"
        except ValidationError as exc:
            decision.update(accion="error", error=" ".join(exc.messages))
    resumen = {}
    for decision in plan:
        resumen[decision["accion"]] = resumen.get(decision["accion"], 0) + 1
    return resumen, plan
