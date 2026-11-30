"""
Contratos versionados de `Nodo.config` por tipo de nodo (#28).

`Nodo.config` es un JSON libre: el editor lo escribe, la API lo guarda y el
motor lo interpreta, y hasta acá cada capa suponía la forma por su cuenta. Un
contrato fija esa forma en un solo lugar y le pone número de versión:

  - `errores_config(tipo, config)` valida y devuelve un error por clave. Lo usan
    la API al crear o editar el nodo y `motor.validar_version` al publicar.
  - `normalizar_config(tipo, config)` devuelve la forma que se persiste: sin
    nulos, con los tipos canónicos y con la versión estampada en `contrato`.
  - `leer_integracion(config)` es como el motor lee la config: aplica los
    defaults y NO valida, porque una versión ya publicada tiene que seguir
    ejecutándose igual que antes aunque su config no cumpla el contrato.

Compatibilidad: una config sin `contrato` se interpreta como versión 1, que es
exactamente la forma que el editor ya guardaba. No hace falta migrar datos.

Por ahora sólo Integración tiene contrato. Los demás tipos pasan sin cambios
hasta que les toque: para sumar uno, se agrega su entrada en `_CONTRATOS`.
"""
from __future__ import annotations

CLAVE_VERSION = "contrato"

INTEGRACION_VERSION = 1
METODOS_INTEGRACION = ("GET", "POST")
FHIR_RECURSOS = ("Patient",)

# Claves que no son de la integración sino del nodo en general y que valida
# otra regla (`NodoSerializer.validate` y `validar_version`) o que se leen para
# todos los tipos (`minutos_de_sla`). El contrato las deja pasar tal cual.
_CLAVES_COMUNES = frozenset({
    "esperar_autorizacion", "exigir_aceptacion_paciente", "sla_minutos", "sla_accion",
})

_DEFAULTS_INTEGRACION = {
    CLAVE_VERSION: INTEGRACION_VERSION,
    "url": "",
    "metodo": "GET",
    "cuerpo": None,
    "guardar_en": None,
    "ruta": "",
    "obligatorio": False,
    "fhir": None,
    "sistema": None,
}


def _es_entero(valor) -> bool:
    return isinstance(valor, int) and not isinstance(valor, bool)


def _id_campo(valor):
    """`guardar_en` como entero, o None si no es un id. El editor guarda un
    número; la API aceptaba también el texto «12», y el motor siempre hizo
    `int()`, así que las dos formas siguen valiendo."""
    if _es_entero(valor):
        return valor if valor > 0 else None
    if isinstance(valor, str) and valor.strip().isdigit():
        numero = int(valor.strip())
        return numero if numero > 0 else None
    return None


def _errores_integracion(config: dict) -> dict[str, str]:
    errores: dict[str, str] = {}
    v = f"contrato {INTEGRACION_VERSION}"

    version = config.get(CLAVE_VERSION)
    if version is not None and (not _es_entero(version) or version != INTEGRACION_VERSION):
        errores[CLAVE_VERSION] = (
            f"Esta instalación entiende el {v} de Integración y la configuración declara "
            f"«{version}». Volvé a guardar el paso desde el editor."
        )

    url = config.get("url")
    if url is not None and not isinstance(url, str):
        errores["url"] = "La URL tiene que ser texto, por ejemplo https://padron.gob.ar/api/afiliado."

    metodo = config.get("metodo")
    if metodo is not None and (not isinstance(metodo, str) or metodo.upper() not in METODOS_INTEGRACION):
        errores["metodo"] = f"El método tiene que ser GET o POST; llegó «{metodo}»."

    cuerpo = config.get("cuerpo")
    if cuerpo is not None and not isinstance(cuerpo, (dict, list)):
        errores["cuerpo"] = "El cuerpo tiene que ser un objeto o una lista JSON, no texto suelto."

    guardar_en = config.get("guardar_en")
    if guardar_en not in (None, "") and _id_campo(guardar_en) is None:
        errores["guardar_en"] = "«Guardar la respuesta en» tiene que ser el id de un campo de formulario."

    ruta = config.get("ruta")
    if ruta is not None and not isinstance(ruta, str):
        errores["ruta"] = "La ruta dentro de la respuesta tiene que ser texto, por ejemplo afiliado.plan."

    obligatorio = config.get("obligatorio")
    if obligatorio is not None and not isinstance(obligatorio, bool):
        errores["obligatorio"] = "«Detener el caso si falla» tiene que ser verdadero o falso."

    fhir = config.get("fhir")
    if fhir not in (None, "") and fhir not in FHIR_RECURSOS:
        errores["fhir"] = f"El modo FHIR sólo admite «Patient» (padrón de pacientes); llegó «{fhir}»."

    sistema = config.get("sistema")
    if sistema is not None and not isinstance(sistema, str):
        errores["sistema"] = "El sistema del documento tiene que ser texto, por ejemplo http://www.renaper.gob.ar/dni."

    conocidas = set(_DEFAULTS_INTEGRACION) | _CLAVES_COMUNES
    for clave in config:
        if clave not in conocidas:
            errores[str(clave)] = (
                f"El {v} de Integración no tiene la clave «{clave}»: quitala o revisá cómo se escribe."
            )
    return errores


def _normalizar_integracion(config: dict) -> dict:
    limpio = {}
    for clave, valor in config.items():
        if valor is None:
            continue
        if clave == "url":
            valor = valor.strip()
        elif clave == "metodo":
            valor = valor.upper()
        elif clave == "guardar_en":
            valor = _id_campo(valor)
            if valor is None:
                continue
        elif clave == "fhir" and valor == "":
            continue
        limpio[clave] = valor
    limpio[CLAVE_VERSION] = INTEGRACION_VERSION
    return limpio


def leer_integracion(config) -> dict:
    """La config de una integración con los defaults del contrato aplicados.

    Lectura tolerante para el motor: no valida ni rechaza, conserva los valores
    tal como estaban (el motor sigue haciendo sus propias conversiones) y sólo
    completa lo que falta. `obligatorio` se lee por verdad, como siempre.
    """
    config = config if isinstance(config, dict) else {}
    leido = dict(_DEFAULTS_INTEGRACION)
    for clave in _DEFAULTS_INTEGRACION:
        if config.get(clave) is not None:
            leido[clave] = config[clave]
    leido["url"] = leido["url"] if isinstance(leido["url"], str) else ""
    leido["metodo"] = (config.get("metodo") or "GET").upper() if isinstance(config.get("metodo") or "GET", str) else "GET"
    leido["ruta"] = config.get("ruta") or ""
    leido["obligatorio"] = bool(config.get("obligatorio"))
    return leido


# tipo de nodo -> (versión vigente, validador, normalizador)
_CONTRATOS = {
    "integracion": (INTEGRACION_VERSION, _errores_integracion, _normalizar_integracion),
}


def version_contrato(tipo) -> int | None:
    """Versión vigente del contrato del tipo, o None si el tipo no tiene."""
    contrato = _CONTRATOS.get(tipo)
    return contrato[0] if contrato else None


def errores_config(tipo, config) -> dict[str, str]:
    """Un error accionable por clave de `config`; vacío si cumple el contrato
    (o si el tipo todavía no tiene contrato)."""
    contrato = _CONTRATOS.get(tipo)
    if contrato is None:
        return {}
    if not isinstance(config, dict):
        return {"config": "La configuración del nodo tiene que ser un objeto JSON."}
    return contrato[1](config)


def normalizar_config(tipo, config):
    """Forma persistida de `config`. Sólo llamar cuando `errores_config` está vacío."""
    contrato = _CONTRATOS.get(tipo)
    if contrato is None:
        return config
    return contrato[2](config or {})
