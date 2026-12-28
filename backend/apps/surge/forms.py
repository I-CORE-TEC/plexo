"""Formulario renderizado a partir de una versión del catálogo."""

from decimal import Decimal

from django import forms
from django.core.validators import FileExtensionValidator

from .condiciones import MAX_FILAS, canal, es_visible
from .configuracion import FORMATO_DOCX, LIMITE_DOCUMENTO_MB, items_prestacion, secciones_formulario

EXTENSIONES_POR_FORMATO = {
    "application/pdf": ["pdf"],
    "image/jpeg": ["jpg", "jpeg"],
    "image/png": ["png"],
    "image/webp": ["webp"],
    FORMATO_DOCX: ["docx"],
}


def formulario_campos(version, data=None, files=None, *, responsable="afiliado", respuestas_iniciales=None):
    formulario = forms.Form(data=data, files=files)
    respuestas_visibles = dict(respuestas_iniciales or {})

    def agregar(campo, contexto, prefijo=""):
        if campo["tipo"] == "informacion" or not es_visible(campo, contexto):
            return
        opciones = {
            "label": campo.get("etiqueta", campo["clave"]),
            "help_text": campo.get("ayuda", ""),
            "required": campo.get("obligatorio", False),
        }
        tipo = campo["tipo"]
        if tipo == "numero":
            entrada = forms.DecimalField(min_value=campo.get("minimo"), max_value=campo.get("maximo"), **opciones)
        elif tipo == "seleccion":
            entrada = forms.ChoiceField(choices=[("", "Seleccioná")] + [(v, v) for v in campo["opciones"]], **opciones)
        elif tipo == "multiple":
            entrada = forms.MultipleChoiceField(choices=[(v, v) for v in campo["opciones"]], **opciones)
        elif tipo == "fecha":
            entrada = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}), **opciones)
        elif tipo == "archivo":
            entrada = forms.FileField(**opciones)
        else:
            entrada = forms.CharField(**opciones)
        clave = campo["clave"]
        nombre = prefijo + "campo_" + clave
        formulario.fields[nombre] = entrada
        if tipo == "archivo":
            contexto[clave] = "adjunto" if files and files.get(nombre) else ""
        elif tipo == "multiple" and hasattr(data, "getlist"):
            contexto[clave] = data.getlist(nombre)
        else:
            contexto[clave] = (data or {}).get(nombre, "")

    campos = [f for f in version.campos if f["responsable"] == responsable]
    if responsable == "auditor":
        for campo in campos:
            agregar(campo, respuestas_visibles)
        return formulario, respuestas_visibles

    for paso in [*secciones_formulario(version), {}]:
        if canal(paso) == "app" or not es_visible(paso, respuestas_visibles):
            continue
        grupo = [c for c in campos if c.get("seccion") == paso.get("id") and canal(c, paso) != "app"]
        if not grupo:
            continue
        if not paso.get("repetible"):
            for campo in grupo:
                agregar(campo, respuestas_visibles)
            continue
        nombre = "filas_" + paso["id"]
        contador = forms.IntegerField(min_value=0, max_value=MAX_FILAS)
        formulario.fields[nombre] = contador
        try:
            cantidad = contador.clean((data or {}).get(nombre))
        except forms.ValidationError:
            cantidad = 0  # is_valid informa el error sin expandir una cantidad arbitraria.
        columnas = {c["clave"]: [] for c in grupo}
        for i in range(cantidad):
            contexto = respuestas_visibles.copy()
            for campo in grupo:
                agregar(campo, contexto, f"fila_{i}_")
                columnas[campo["clave"]].append(contexto.get(campo["clave"]))
        respuestas_visibles.update(columnas)
        respuestas_visibles["@filas:" + paso["id"]] = cantidad
    return formulario, respuestas_visibles


def contexto_solicitud(config, solicitud):
    """Reconstruye el contexto de reglas del auditor con las respuestas ya validadas."""
    archivos = {a.clave: True for a in solicitud.adjuntos.all()}
    return formulario_campos(config, solicitud.respuestas, archivos)[1]


def formulario_afiliado(version, data=None, files=None):
    formulario, respuestas_visibles = formulario_campos(version, data, files)
    for item in items_prestacion(version):
        formulario.fields["item_" + item["clave"]] = forms.DecimalField(
            label=item.get("nombre") or item["clave"], required=False,
            min_value=Decimal("0.0001"), max_digits=14, decimal_places=4,
        )

        if item.get("pide_profesional"):
            formulario.fields["profesional_" + item["clave"]] = forms.CharField(
                label="Profesional o matrícula", required=False, max_length=160,
            )

    por_id = {s["id"]: s for s in secciones_formulario(version)}
    for documento in version.documentos:
        paso = por_id.get(documento.get("seccion"), {})
        if canal(documento, paso) == "app" or not es_visible(paso, respuestas_visibles):
            continue
        if not es_visible(documento, respuestas_visibles):
            continue
        formatos = documento["formatos"]
        extensiones = [extension for formato in formatos for extension in EXTENSIONES_POR_FORMATO[formato]]
        limite = documento.get("limite_mb", LIMITE_DOCUMENTO_MB)
        formulario.fields["documento_" + documento["clave"]] = forms.FileField(
            label=documento.get("etiqueta", documento["clave"]),
            required=documento.get("obligatorio", False),
            help_text=f"Máximo {limite} MB por archivo.",
            widget=forms.ClearableFileInput(attrs={"accept": ",".join(formatos)}),
            validators=[FileExtensionValidator(extensiones)],
        )
    return formulario
