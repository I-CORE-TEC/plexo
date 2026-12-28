"""Formulario renderizado a partir de una versión del catálogo."""

from decimal import Decimal

from django import forms
from django.core.validators import FileExtensionValidator

from .configuracion import FORMATO_DOCX, LIMITE_DOCUMENTO_MB, es_visible, items_prestacion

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
    for campo in version.campos:
        if campo["responsable"] != responsable or not es_visible(campo, respuestas_visibles):
            continue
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
        elif tipo == "fecha":
            entrada = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}), **opciones)
        elif tipo == "archivo":
            entrada = forms.FileField(**opciones)
        else:
            entrada = forms.CharField(**opciones)
        nombre = "campo_" + campo["clave"]
        formulario.fields[nombre] = entrada
        if data is not None and nombre in data:
            respuestas_visibles[campo["clave"]] = data[nombre]

    return formulario, respuestas_visibles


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

    for documento in version.documentos:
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
