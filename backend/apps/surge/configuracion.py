"""Validación de la configuración del formulario y de sus adjuntos."""

from django.core.exceptions import ValidationError

TIPOS_CAMPO = {"texto", "numero", "seleccion", "fecha", "archivo"}
RESPONSABLES = {"afiliado", "auditor"}
FORMATOS_DOCUMENTO = {"application/pdf", "image/jpeg", "image/png", "image/webp"}
FORMATO_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
LIMITE_DOCUMENTO_MB = 20


def validar_campos(campos):
    claves = set()
    for campo in campos:
        clave = campo.get("clave")
        if not isinstance(clave, str) or not clave.strip() or clave in claves:
            raise ValidationError("Cada campo necesita una clave única.")
        claves.add(clave)
        tipo, responsable = campo.get("tipo"), campo.get("responsable")
        if not isinstance(tipo, str) or tipo not in TIPOS_CAMPO or not isinstance(
            responsable, str
        ) or responsable not in RESPONSABLES:
            raise ValidationError("Cada campo requiere un tipo y un responsable válidos.")
        if clave in {"pedido", "autorizado"}:
            responsable = "afiliado" if clave == "pedido" else "auditor"
            if campo["tipo"] != "numero" or campo["responsable"] != responsable:
                raise ValidationError(f"El campo {clave} debe ser numérico y corresponder a {responsable}.")
        for atributo in ("etiqueta", "ayuda"):
            if atributo in campo and not isinstance(campo[atributo], str):
                raise ValidationError("La etiqueta y la ayuda deben ser texto.")
        if "obligatorio" in campo and not isinstance(campo["obligatorio"], bool):
            raise ValidationError("Indicá si el campo es obligatorio con true o false.")
        if campo["tipo"] == "numero":
            minimo, maximo = campo.get("minimo"), campo.get("maximo")
            if any(limite is not None and type(limite) not in (int, float) for limite in (minimo, maximo)):
                raise ValidationError("Los límites del campo numérico deben ser números.")
            if minimo is not None and maximo is not None and minimo > maximo:
                raise ValidationError("El valor mínimo no puede superar al máximo.")
        if campo["tipo"] == "seleccion":
            opciones = campo.get("opciones")
            if not isinstance(opciones, list) or not opciones or not all(
                isinstance(opcion, str) and opcion.strip() for opcion in opciones
            ):
                raise ValidationError("Un campo de selección requiere opciones de texto.")


def validar_documentos(documentos, formatos_admitidos=FORMATOS_DOCUMENTO):
    claves = set()
    for documento in documentos:
        clave = documento.get("clave")
        if not isinstance(clave, str) or not clave.strip() or clave in claves:
            raise ValidationError("Cada documento requiere una clave única.")
        claves.add(clave)
        formatos = documento.get("formatos")
        if not isinstance(formatos, list) or not formatos or not all(
            isinstance(formato, str) and formato in formatos_admitidos for formato in formatos
        ):
            raise ValidationError("Configurá formatos admitidos para este requisito.")
        limite = documento.get("limite_mb", LIMITE_DOCUMENTO_MB)
        if type(limite) is not int or not 1 <= limite <= LIMITE_DOCUMENTO_MB:
            raise ValidationError("El límite de cada documento debe estar entre 1 y 20 MB.")
        if "obligatorio" in documento and not isinstance(documento["obligatorio"], bool):
            raise ValidationError("Indicá si el documento es obligatorio con true o false.")


def validar_documentos_del_financiador(documentos):
    validar_documentos(documentos, FORMATOS_DOCUMENTO | {FORMATO_DOCX})


def validar_visibilidad(campos, documentos):
    anteriores = {}
    for fila in [*campos, *documentos]:
        if "grupo" in fila and not isinstance(fila["grupo"], str):
            raise ValidationError("El grupo debe ser un título de texto.")
        condicion = fila.get("visible_si")
        if condicion is not None:
            if not isinstance(condicion, dict):
                raise ValidationError("La condición debe indicar un campo y un valor.")
            origen, valor = condicion.get("campo"), condicion.get("valor")
            if not isinstance(origen, str) or not isinstance(valor, str) or not valor.strip():
                raise ValidationError("Elegí un campo anterior y el valor que muestra el requisito.")
            campo = anteriores.get(origen)
            if campo is None or campo["tipo"] not in {"texto", "numero", "seleccion", "fecha"}:
                raise ValidationError("La condición debe usar un campo anterior que completa el afiliado.")
            if campo["tipo"] == "seleccion" and valor not in campo["opciones"]:
                raise ValidationError("El valor de la condición debe coincidir con una opción del campo.")
        if fila.get("responsable") == "afiliado":
            anteriores[fila["clave"]] = fila


def es_visible(fila, respuestas):
    condicion = fila.get("visible_si")
    if not condicion:
        return True
    return str(respuestas.get(condicion["campo"], "")) == condicion["valor"]


def items_prestacion(version):
    """Lee también versiones anteriores con ítems incompletos."""
    base = getattr(version, "base", version)
    return [
        item for item in base.items
        if isinstance(item, dict) and isinstance(item.get("clave"), str) and item["clave"].strip()
    ]
