from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.registros.models import Ciudadano, Estudio

from .hl7v2 import MOTIVOS
from .models import CodigoLoinc, EventoMensajeHL7, MensajeHL7, ResultadoLaboratorio


class CodigoLoincSerializer(serializers.ModelSerializer):
    class Meta:
        model = CodigoLoinc
        fields = ["id", "codigo", "nombre", "nombre_es", "nombre_usual", "muestra", "metodo", "unidad_sugerida",
                  "estado", "frecuente", "version", "terminos"]


class ResultadoLaboratorioSerializer(serializers.ModelSerializer):
    loinc_detalle = CodigoLoincSerializer(source="loinc", read_only=True)
    estado_display = serializers.CharField(source="get_estado_display", read_only=True)
    origen_display = serializers.CharField(source="get_origen_display", read_only=True)
    vigente = serializers.BooleanField(read_only=True)
    fuera_de_rango = serializers.CharField(read_only=True, allow_null=True)
    critico = serializers.BooleanField(read_only=True)
    # Fecha para ordenar y graficar: la de la muestra o, si falta, la del estudio.
    fecha = serializers.SerializerMethodField()
    corregido_por = serializers.SerializerMethodField()
    autor_nombre = serializers.CharField(source="autor.nombre_completo", read_only=True, default=None)
    confirmado_por_nombre = serializers.CharField(
        source="confirmado_por.nombre_completo", read_only=True, default=None)
    procedencia = serializers.SerializerMethodField()

    class Meta:
        model = ResultadoLaboratorio
        fields = [
            "id", "estudio", "analisis", "loinc", "loinc_detalle", "valor_numerico", "comparador", "valor_texto",
            "unidad", "rango_minimo", "rango_maximo", "rango_texto", "bandera", "fecha_muestra", "nota", "fecha",
            "estado", "estado_display", "origen", "origen_display", "vigente", "fuera_de_rango", "critico",
            "corrige", "corregido_por", "motivo", "autor_nombre", "confirmado_por_nombre", "confirmado_at",
            "matricula", "creado", "procedencia",
        ]
        read_only_fields = ["bandera", "estado", "origen", "corrige", "motivo", "confirmado_at", "matricula", "creado"]
        extra_kwargs = {"analisis": {"required": False, "allow_blank": True}}

    def get_fecha(self, obj) -> str:
        if obj.fecha_muestra:
            return timezone.localtime(obj.fecha_muestra).isoformat()
        return obj.estudio.fecha.isoformat()

    def get_corregido_por(self, obj) -> int | None:
        return obj.corregido_por.pk if hasattr(obj, "corregido_por") else None

    @extend_schema_field({"type": "object", "nullable": True, "properties": {
        "prestador": {"type": "string"}, "mensaje": {"type": "integer"}, "codigo": {"type": "string"},
        "recibido": {"type": "string", "format": "date-time"}, "nota_informe": {"type": "string"}}})
    def get_procedencia(self, obj):
        if obj.mensaje is None:
            return None
        return {"prestador": obj.mensaje.prestador.nombre, "mensaje": obj.mensaje_id,
                "codigo": obj.codigo_origen, "recibido": obj.mensaje.recibido_at,
                # El comentario del informe entero, no el de este análisis.
                "nota_informe": obj.estudio.informe_laboratorio.nota}

    def validate_loinc(self, loinc):
        if loinc is not None and not loinc.activo:
            raise serializers.ValidationError("Ese código LOINC está discontinuado.")
        return loinc

    def validate_fecha_muestra(self, fecha):
        if fecha and fecha > timezone.now():
            raise serializers.ValidationError("La fecha de la muestra no puede ser futura.")
        return fecha

    def validate(self, datos):
        loinc = datos.get("loinc")
        datos["analisis"] = (datos.get("analisis") or "").strip()
        if not datos["analisis"]:
            if loinc is None:
                raise serializers.ValidationError({"analisis": ["Indicá qué análisis es."]})
            datos["analisis"] = (loinc.nombre_usual or loinc.nombre_es or loinc.nombre)[:200]
        numerico, texto = datos.get("valor_numerico"), (datos.get("valor_texto") or "").strip()
        datos["valor_texto"] = texto
        if (numerico is None) == (not texto):
            raise serializers.ValidationError(
                {"valor_numerico": ["Cargá un valor: un número o un texto, no los dos."]})
        if numerico is None and datos.get("comparador"):
            raise serializers.ValidationError({"comparador": ["El comparador va con un valor numérico."]})
        minimo, maximo = datos.get("rango_minimo"), datos.get("rango_maximo")
        if minimo is not None and maximo is not None and minimo > maximo:
            raise serializers.ValidationError({"rango_maximo": ["El máximo no puede ser menor que el mínimo."]})
        return datos


class MotivoSerializer(serializers.Serializer):
    motivo = serializers.CharField(min_length=5, max_length=250)


class ConfirmarVariosSerializer(serializers.Serializer):
    """Los resultados que la persona tiene a la vista, no «todos los del estudio»."""

    ids = serializers.ListField(child=serializers.IntegerField(min_value=1), allow_empty=False, max_length=200)


class EstudioPorConfirmarSerializer(serializers.ModelSerializer):
    ciudadano = serializers.IntegerField(source="historia.ciudadano_id", read_only=True)
    paciente = serializers.SerializerMethodField()
    origen = serializers.SerializerMethodField()
    sin_confirmar = serializers.IntegerField(read_only=True)
    criticos = serializers.IntegerField(read_only=True)
    fuera_de_rango = serializers.SerializerMethodField()

    class Meta:
        model = Estudio
        fields = ["id", "tipo", "fecha", "ciudadano", "paciente", "origen", "sin_confirmar", "fuera_de_rango", "criticos"]
        read_only_fields = fields

    def get_paciente(self, obj) -> str:
        c = obj.historia.ciudadano
        return f"{c.apellido}, {c.nombre}".strip(", ")

    def get_origen(self, obj) -> str:
        """El laboratorio que lo envió, o vacío si se cargó a mano."""
        informe = getattr(obj, "informe_laboratorio", None)
        return informe.prestador.nombre if informe else ""

    def get_fuera_de_rango(self, obj) -> int:
        return sum(1 for r in obj.por_confirmar if r.fuera_de_rango)


class CorreccionSerializer(ResultadoLaboratorioSerializer):
    """El valor nuevo y por qué se corrige."""

    motivo = serializers.CharField(min_length=5, max_length=300)

    class Meta(ResultadoLaboratorioSerializer.Meta):
        read_only_fields = [c for c in ResultadoLaboratorioSerializer.Meta.read_only_fields
                            if c != "motivo"] + ["estudio"]


class EventoMensajeSerializer(serializers.ModelSerializer):
    tipo_display = serializers.CharField(source="get_tipo_display", read_only=True)
    usuario_nombre = serializers.CharField(source="usuario.nombre_completo", read_only=True, default=None)

    class Meta:
        model = EventoMensajeHL7
        fields = ["id", "tipo", "tipo_display", "detalle", "usuario_nombre", "momento"]


class MensajeHL7Serializer(serializers.ModelSerializer):
    """Una fila de la bandeja: sin datos del paciente ni valores."""

    prestador_nombre = serializers.CharField(source="prestador.nombre", read_only=True)
    institucion_nombre = serializers.CharField(source="institucion.nombre", read_only=True, default=None)
    estado_display = serializers.CharField(source="get_estado_display", read_only=True)
    motivo_display = serializers.SerializerMethodField()

    class Meta:
        model = MensajeHL7
        fields = ["id", "prestador_nombre", "institucion", "institucion_nombre", "control_id", "estado",
                  "estado_display", "motivo", "motivo_display", "intentos", "fecha_mensaje", "recibido_at",
                  "procesado_at"]
        read_only_fields = fields

    def get_motivo_display(self, obj) -> str:
        return MOTIVOS.get(obj.motivo, "")


class AsignacionSerializer(MotivoSerializer):
    ciudadano = serializers.PrimaryKeyRelatedField(queryset=Ciudadano.objects.all())


class ReprocesoSerializer(serializers.Serializer):
    motivo = serializers.CharField(max_length=250, required=False, allow_blank=True, default="")
    aceptar_cambios = serializers.BooleanField(default=False)

    def validate(self, datos):
        if datos["aceptar_cambios"] and len(datos["motivo"].strip()) < 5:
            raise serializers.ValidationError({"motivo": ["Indicá por qué se acepta el valor nuevo."]})
        return datos
