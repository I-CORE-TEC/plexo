"""Validación de la vista personal con el mismo contrato de consulta del padrón."""

from drf_spectacular.utils import extend_schema_serializer
from rest_framework import serializers

from .padron_consulta import COLUMNAS_PADRON, consultar_padron


_FILTROS_HISTORICOS = {
    "plan", "estado", "derecho", "documento", "estado_administrativo", "regimen",
    "alta_desde", "alta_hasta", "baja_desde", "baja_hasta",
}


@extend_schema_serializer(component_name="VistaPadron")
class VistaPadronSerializer(serializers.Serializer):
    columnas = serializers.ListField(
        child=serializers.ChoiceField(
            choices=COLUMNAS_PADRON,
            error_messages={"invalid_choice": "Columna no admitida."},
        ),
        allow_empty=False,
        max_length=len(COLUMNAS_PADRON),
    )
    filtros = serializers.DictField(child=serializers.CharField(max_length=255, trim_whitespace=False))

    def to_internal_value(self, datos):
        # No aceptar conversión implícita de valores JSON ni campos ignorados.
        if not isinstance(datos, dict) or set(datos) != {"columnas", "filtros"}:
            raise serializers.ValidationError({"detail": "La vista requiere columnas y filtros, sin otros campos."})
        filtros = datos["filtros"]
        if not isinstance(filtros, dict) or any(
            not isinstance(valor, str) or (clave not in _FILTROS_HISTORICOS and not clave.startswith("flt_"))
            for clave, valor in filtros.items()
        ):
            raise serializers.ValidationError({"filtros": "Solo se guardan filtros del padrón."})
        return super().to_internal_value(datos)

    def validate(self, attrs):
        columnas = ",".join(attrs["columnas"])
        # Construye la consulta sin ejecutarla: reutiliza filtros tipados, rangos,
        # claves admitidas y columnas requeridas sin leer filas para guardar la vista.
        consultar_padron(
            financiador=self.context["financiador"],
            parametros={**attrs["filtros"], "columnas": columnas},
        )
        return attrs
