from rest_framework import serializers

from apps.registros.identidad import DISCREPANCIAS

from .models import ReferenciaDicom


class ReferenciaDicomSerializer(serializers.ModelSerializer):
    estado_display = serializers.CharField(source="get_estado_display", read_only=True)
    diferencias = serializers.SerializerMethodField()
    asociada_por_nombre = serializers.CharField(source="asociada_por.nombre_completo", read_only=True)
    revisada_por_nombre = serializers.CharField(source="revisada_por.nombre_completo", read_only=True, default=None)

    class Meta:
        model = ReferenciaDicom
        fields = ["id", "estudio", "study_uid", "modalidad", "descripcion", "fecha", "estado", "estado_display",
                  "diferencias", "asociada_por_nombre", "asociada_at", "revisada_por_nombre", "revisada_at", "motivo"]
        read_only_fields = [f for f in fields if f not in ("estudio", "study_uid")]

    def get_diferencias(self, obj) -> list[str]:
        return [DISCREPANCIAS[d] for d in obj.discrepancias if d in DISCREPANCIAS]


class CandidatoSerializer(serializers.Serializer):
    """Un estudio del PACS. No trae datos del paciente: sólo en qué difieren."""

    study_uid = serializers.CharField()
    modalidad = serializers.CharField()
    descripcion = serializers.CharField()
    fecha = serializers.DateField(allow_null=True)
    diferencias = serializers.ListField(child=serializers.CharField())
    ya_asociado = serializers.BooleanField()


class PersonaSerializer(serializers.Serializer):
    documento = serializers.CharField()
    apellido = serializers.CharField()
    nombre = serializers.CharField()
    nacimiento = serializers.DateField(allow_null=True)


class ComparacionSerializer(serializers.Serializer):
    recibido = PersonaSerializer()
    ficha = PersonaSerializer()


class RevisionSerializer(serializers.Serializer):
    confirmar = serializers.BooleanField()
    motivo = serializers.CharField(min_length=5, max_length=300)


class UrlVisorSerializer(serializers.Serializer):
    url = serializers.URLField()


class DisponibleSerializer(serializers.Serializer):
    disponible = serializers.BooleanField()
