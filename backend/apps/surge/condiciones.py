"""Condiciones de los cuestionarios SURGE. Las reglas antiguas son igualdades."""
from datetime import date
from decimal import Decimal, InvalidOperation
from operator import eq, ge, gt, le, lt, ne

from django.core.exceptions import ValidationError
from django.utils import timezone

COMPARAR = {"eq": eq, "ne": ne, "lt": lt, "le": le, "gt": gt, "ge": ge}
SIN_VALOR = {"vacio", "completo", "adjuntado", "no_adjuntado"}
OPERADORES = {
    "texto": {"es", "no_es"},
    "numero": set(COMPARAR),
    "seleccion": {"es", "no_es", "es_alguno"},
    "multiple": {"incluye", "no_incluye", "incluye_alguno"},
    "fecha": {"es", "anterior", "posterior", "edad_menor", "edad_mayor", "edad_igual", "edad_entre"},
    "archivo": {"adjuntado", "no_adjuntado"},
}
MAX_FILAS = 50


def canal(fila, paso=None):
    return fila.get("canal", "ambos") if not paso or paso.get("canal", "ambos") == "ambos" else paso["canal"]


def validar_condicion(condicion, anteriores, destino="ambos", seccion=None):
    if condicion is None:
        return
    if not isinstance(condicion, dict) or condicion.get("modo", "todas") not in ("todas", "alguna"):
        raise ValidationError("Elegí si deben cumplirse todas las reglas o alguna.")
    reglas = condicion.get("reglas", [condicion])
    if not isinstance(reglas, list) or not reglas:
        raise ValidationError("Agregá una regla de visibilidad.")
    for regla in reglas:
        if not isinstance(regla, dict) or not isinstance(regla.get("campo"), str):
            raise ValidationError("Elegí la pregunta de origen.")
        campo = anteriores.get(regla["campo"])
        if not campo or campo["canal"] not in ("ambos", destino):
            raise ValidationError("La condición debe usar una pregunta anterior disponible en el mismo canal.")
        repetida = campo.get("repetible") and campo.get("seccion") != seccion
        if (repetida and regla.get("filas") not in ("alguna", "ninguna", "todas")) or (
            not repetida and regla.get("filas") is not None
        ):
            raise ValidationError("Revisá las filas que evalúa la condición.")
        tipo = campo["tipo"]
        op = regla.get("op", "eq" if tipo == "numero" else "es")
        permitidos = OPERADORES[tipo] | (set() if tipo == "archivo" else {"vacio", "completo"})
        if not isinstance(op, str) or op not in permitidos:
            raise ValidationError("El operador no corresponde al tipo de respuesta.")
        if op in SIN_VALOR:
            continue
        valor = regla.get("valor")
        valores = valor if op in ("es_alguno", "incluye_alguno", "edad_entre") else [valor]
        if not isinstance(valores, list) or not valores or not all(isinstance(v, str) and v.strip() for v in valores):
            raise ValidationError("Completá el valor de la condición.")
        if tipo in ("seleccion", "multiple") and not set(valores).issubset(campo["opciones"]):
            raise ValidationError("La respuesta debe coincidir con una opción.")
        try:
            if tipo == "numero" and not Decimal(valor).is_finite():
                raise ValueError
            if tipo == "fecha":
                if op.startswith("edad_"):
                    if not all(v.isdecimal() for v in valores) or (op == "edad_entre" and (
                        len(valores) != 2 or int(valores[0]) > int(valores[1])
                    )):
                        raise ValueError
                else:
                    date.fromisoformat(valor)
        except (InvalidOperation, ValueError):
            raise ValidationError("Revisá el número, fecha o rango de la regla.")


def cumple(regla, dato):
    op, valor = regla.get("op", "es"), regla.get("valor")
    if dato is None or dato == [] or not str(dato).strip():
        return op in ("vacio", "no_adjuntado")
    if op in SIN_VALOR:
        return op in ("completo", "adjuntado")
    if op in ("es", "no_es"):
        return (str(dato) == valor) == (op == "es")
    if op == "es_alguno":
        return dato in valor
    if op in ("incluye", "no_incluye", "incluye_alguno"):
        return isinstance(dato, list) and (any(v in dato for v in valor) if op == "incluye_alguno"
                                          else (valor in dato) == (op == "incluye"))
    try:
        if op in COMPARAR:
            return COMPARAR[op](Decimal(str(dato)), Decimal(valor))
        fecha = date.fromisoformat(str(dato))
        if op in ("anterior", "posterior"):
            return (lt if op == "anterior" else gt)(fecha, date.fromisoformat(valor))
        hoy = timezone.localdate()
        edad = hoy.year - fecha.year - ((hoy.month, hoy.day) < (fecha.month, fecha.day))
        if op == "edad_entre":
            return int(valor[0]) <= edad <= int(valor[1])
        return {"edad_menor": lt, "edad_mayor": gt, "edad_igual": eq}[op](edad, int(valor))
    except (ValueError, InvalidOperation, TypeError, KeyError):
        return False


def es_visible(fila, respuestas):
    condicion = fila.get("visible_si")
    if not condicion:
        return True

    def evaluar(regla):
        dato = respuestas.get(regla["campo"])
        filas = regla.get("filas")
        if not filas:
            return cumple(regla, dato)
        resultados = [cumple(regla, v) for v in (dato or [])]
        if filas == "todas":
            return bool(resultados) and all(resultados)
        return any(resultados) == (filas == "alguna")

    combinar = any if condicion.get("modo") == "alguna" else all
    return combinar(evaluar(r) for r in condicion.get("reglas", [condicion]))
