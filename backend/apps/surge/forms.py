"""Formulario renderizado a partir de una versión del catálogo."""

from django import forms
from django.core.validators import FileExtensionValidator

from .configuracion import FORMATO_DOCX, LIMITE_DOCUMENTO_MB

EXTENSIONES_POR_FORMATO = {
    "application/pdf": ["pdf"],
    "image/jpeg": ["jpg", "jpeg"],
    "image/png": ["png"],
    "image/webp": ["webp"],
    FORMATO_DOCX: ["docx"],
}


def formulario_afiliado(version):
    formulario = forms.Form()
    for campo in version.campos:
        if campo["responsable"] != "afiliado":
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
        formulario.fields["campo_" + campo["clave"]] = entrada

    for documento in version.documentos:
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
