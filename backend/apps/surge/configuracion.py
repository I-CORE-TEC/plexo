"""Validación de la configuración del formulario y de sus adjuntos."""

from django.core.exceptions import ValidationError

from .condiciones import canal, validar_condicion

TIPOS_CAMPO = {"texto", "numero", "seleccion", "fecha", "archivo", "multiple", "informacion"}
RESPONSABLES = {"afiliado", "auditor"}
FORMATOS_DOCUMENTO = {"application/pdf", "image/jpeg", "image/png", "image/webp"}
FORMATO_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
LIMITE_DOCUMENTO_MB = 20


def validar_campos(campos):
    claves = set()
    for campo in campos:
        clave = campo.get("clave")
        if not isinstance(clave, str) or not clave.strip() or clave in claves:
            raise ValidationError("Cada campo necesita un identificador interno único.")
        if clave.startswith("@filas:"):
            raise ValidationError("Este identificador está reservado para las cantidades de filas.")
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
        if responsable == "auditor" and tipo in ("multiple", "informacion"):
            raise ValidationError("Ese tipo es exclusivo del cuestionario del afiliado.")
        if tipo == "informacion" and (not campo.get("etiqueta", "").strip() or campo.get("obligatorio")):
            raise ValidationError("Ingresá un texto informativo sin respuesta obligatoria.")
        if tipo in ("seleccion", "multiple"):
            if campo.get("presentacion", "lista") not in ("lista", "buscador"):
                raise ValidationError("Revisá la presentación de las opciones.")
            opciones = campo.get("opciones")
            if not isinstance(opciones, list) or not opciones or not all(
                isinstance(opcion, str) and opcion.strip() for opcion in opciones
            ):
                raise ValidationError("Un campo de selección requiere opciones de texto.")
            if len(set(opciones)) != len(opciones):
                raise ValidationError("Las opciones deben ser distintas.")


def validar_documentos(documentos, formatos_admitidos=FORMATOS_DOCUMENTO):
    claves = set()
    for documento in documentos:
        clave = documento.get("clave")
        if not isinstance(clave, str) or not clave.strip() or clave in claves:
            raise ValidationError("Cada documento necesita un identificador interno único.")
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


def secciones_formulario(version):
    base = getattr(version, "base", version)
    return base.reglas.get("secciones", [])


def contenido_seccion(campos, documentos, items, paso):
    identificador = paso.get("id")
    pendientes = {
        "campos": [f for f in campos if f.get("seccion") == identificador and f["responsable"] == "afiliado"],
        "documentos": [f for f in documentos if f.get("seccion") == identificador],
        "items": [f for f in items if f.get("seccion") == identificador],
    }
    for bloque in paso.get("orden", []):
        if pendientes[bloque]:
            yield bloque, pendientes[bloque].pop(0)
    for bloque, filas in pendientes.items():
        for fila in filas:
            yield bloque, fila


def validar_visibilidad(campos, documentos, secciones=(), items=()):
    if not isinstance(secciones, (list, tuple)):
        raise ValidationError("Ingresá una lista de secciones.")
    indices, titulos = {}, set()
    for i, seccion in enumerate(secciones):
        if not isinstance(seccion, dict):
            raise ValidationError("Revisá el formato de las secciones.")
        clave, titulo = seccion.get("id"), seccion.get("titulo")
        if not isinstance(clave, str) or not clave.strip() or clave in indices:
            raise ValidationError("Cada sección necesita un identificador único.")
        if not isinstance(titulo, str) or not titulo.strip() or titulo.strip().casefold() in titulos:
            raise ValidationError("Cada sección necesita un nombre distinto.")
        orden = seccion.get("orden", [])
        if not isinstance(orden, list) or any(b not in ("campos", "items", "documentos") for b in orden):
            raise ValidationError("Revisá el orden de los elementos de la sección.")
        if seccion.get("canal", "ambos") not in ("ambos", "portal", "app") or not isinstance(seccion.get("repetible", False), bool):
            raise ValidationError("Revisá el canal y la repetición de la sección.")
        if any(not isinstance(seccion.get(k, ""), str) for k in ("subtitulo", "etiqueta_fila", "texto_boton")):
            raise ValidationError("Revisá los textos de la sección.")
        indices[clave] = i
        titulos.add(titulo.strip().casefold())

    def posicion(fila):
        clave = fila.get("seccion")
        if clave is None:
            return len(indices)
        if not isinstance(clave, str) or clave not in indices:
            raise ValidationError("La sección asignada no existe.")
        return indices[clave]

    for fila in [*campos, *documentos, *items]:
        posicion(fila)
        if "grupo" in fila and not isinstance(fila["grupo"], str):
            raise ValidationError("El grupo debe ser un título de texto.")
        if fila.get("canal", "ambos") not in ("ambos", "portal", "app"):
            raise ValidationError("Elegí un canal válido.")
    anteriores = {}
    for paso in [*secciones, {}]:
        identificador = paso.get("id")
        repetible = paso.get("repetible", False)
        validar_condicion(paso.get("visible_si"), anteriores, canal(paso))
        for bloque, fila in contenido_seccion(campos, documentos, items, paso):
            if canal(paso) != "ambos" and canal(fila) not in ("ambos", canal(paso)):
                raise ValidationError("El canal del campo no coincide con el de la sección.")
            if bloque == "items" or (bloque == "campos" and fila["clave"] == "pedido"):
                if (paso.get("visible_si") and bloque == "items") or repetible or canal(fila, paso) == "app":
                    raise ValidationError("Las cantidades requieren una sección única disponible en el portal.")
            if bloque == "campos" and fila["tipo"] == "archivo" and len(fila["clave"]) > (146 if repetible else 154):
                raise ValidationError("El identificador interno de la pregunta de archivo es demasiado largo.")
            if bloque == "documentos" and repetible:
                raise ValidationError("Usá preguntas de archivo para adjuntos por fila y dejá los certificados en una sección única.")
            validar_condicion(fila.get("visible_si"), anteriores, canal(fila, paso), identificador)
            if bloque == "campos" and fila["tipo"] != "informacion":
                anteriores[fila["clave"]] = {**fila, "canal": canal(fila, paso), "repetible": repetible}
        if repetible:
            anteriores["@filas:" + identificador] = {"tipo": "numero", "canal": canal(paso)}
    for fila in campos:
        if fila["responsable"] == "auditor":
            validar_condicion(fila.get("visible_si"), anteriores, "portal")


def items_prestacion(version):
    """Lee también versiones anteriores con ítems incompletos."""
    base = getattr(version, "base", version)
    return [
        item for item in base.items
        if isinstance(item, dict) and isinstance(item.get("clave"), str) and item["clave"].strip()
    ]
