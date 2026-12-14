"""Catálogo administrativo del menú de filtros, separado de las columnas."""

import json
from pathlib import Path

from django.core.exceptions import ValidationError
from rest_framework import serializers

from .models import Afiliado, ConfiguracionFiltrosPadron


COLUMNAS_PADRON = {c["key"]: c for c in json.loads(Path(__file__).with_name("padron_columnas.json").read_text(encoding="utf-8"))}
FILTROS_ESPECIALES = {
    "tipo_familia": {
        "label": "Tipo de vínculo familiar",
        "type": "choice",
        "options": {"titular": "Titular (sin titular vinculado)", "familiar": "Familiar"},
    },
    "categoria_ostel": {
        "label": "Categoría OSTEL",
        "type": "choice",
        "options": dict(Afiliado.CategoriaOstel.choices),
    },
}
CAMPOS_FILTRO_PADRON = {**COLUMNAS_PADRON, **FILTROS_ESPECIALES}


def validar_campos(campos):
    if (
        not isinstance(campos, list)
        or any(not isinstance(clave, str) or clave not in CAMPOS_FILTRO_PADRON for clave in campos)
        or len(campos) != len(set(campos))
    ):
        raise ValidationError({"campos": "Ingresá una lista de claves del catálogo administrativo, sin repetir."})


def configuracion_filtros(financiador):
    return {
        "campos": ConfiguracionFiltrosPadron.objects.filter(financiador=financiador).values_list("campos", flat=True).first(),
        "especiales": [{"key": clave, **campo} for clave, campo in FILTROS_ESPECIALES.items()],
    }


class FiltroEspecialPadronSerializer(serializers.Serializer):
    key = serializers.CharField()
    label = serializers.CharField()
    type = serializers.ChoiceField(choices=["choice"])
    options = serializers.DictField(child=serializers.CharField())


class FiltrosPadronSerializer(serializers.Serializer):
    campos = serializers.ListField(child=serializers.CharField(), allow_null=True)
    especiales = FiltroEspecialPadronSerializer(many=True)
