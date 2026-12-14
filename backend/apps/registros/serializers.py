from datetime import datetime

from django.core.exceptions import ValidationError as ErrorDeDjango
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from apps.geografia.serializers import CampoGeografia, DomicilioSerializerMixin

from apps.common import capacidades_de

from . import reglas
from .telefonos import normalizar_contacto
from .models import (
    ALCANCES_COMUNICACION, Ciudadano, ConsentimientoComunicaciones, ConsentimientoDatos,
    ContactoCiudadano, EntradaHistoria, Estudio, HistoriaClinica, Receta, es_nn,
    normalizar_documento,
)


class HistoriaFija:
    """
    La historia se elige al crear y no cambia después.

    Vale para todo lo que cuelga del expediente: una atención, un estudio. Con la
    FK abierta, un PATCH `{"historia": otra}` mueve el asiento a la ficha de otra
    persona —al paciente que lo generó le falta de su evolución y al otro le
    sobra—, y si después alguien lo firma, el sello certifica esa ubicación
    equivocada como correcta. El permiso no ayuda: se valida contra el objeto
    viejo, así que el destino ni se mira.

    Un registro cargado en la historia equivocada se corrige con uno nuevo en la
    correcta, igual que una entrada firmada.
    """

    def validate(self, datos):
        datos = super().validate(datos)
        nueva = datos.get("historia")
        if self.instance is not None and nueva is not None and nueva.pk != self.instance.historia_id:
            raise serializers.ValidationError({
                "historia": "Un registro no cambia de paciente. Cargalo en la historia "
                            "correcta y dejá asentado el error en la que lo tenía."
            })
        return datos


class EntradaHistoriaSerializer(HistoriaFija, serializers.ModelSerializer):
    revision = serializers.SerializerMethodField()
    revision_esperada = serializers.CharField(write_only=True, required=False, allow_blank=True, trim_whitespace=False)

    def get_revision(self, obj) -> str:
        from .revision_borrador import revision_de_entrada

        return revision_de_entrada(obj)

    def create(self, validated_data):
        validated_data.pop("revision_esperada", None)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        validated_data.pop("revision_esperada", None)
        return super().update(instance, validated_data)

    def validate(self, datos):
        datos = super().validate(datos)
        historia = datos.get("historia", getattr(self.instance, "historia", None))
        caso = datos.get("caso", getattr(self.instance, "caso", None))
        if caso and historia and caso.ciudadano_id != historia.ciudadano_id:
            raise serializers.ValidationError({"caso": "El caso debe pertenecer al paciente de esta historia clínica."})
        return datos

    # Quién firmó, no sólo su id. Una entrada marcada como «Firmada» sin firmante
    # visible no sirve como registro: la matrícula ya se guarda al firmar, y el
    # nombre evita que el cliente tenga que cruzar contra /usuarios/.
    autor_nombre = serializers.CharField(source="autor.nombre_completo", read_only=True, default=None)
    # Si la entrada dice hoy lo mismo que cuando se firmó. `null` = firmada antes
    # de que existiera el sellado: no se puede afirmar ni lo uno ni lo otro, y
    # decir «intacta» sin poder probarlo sería peor que no decir nada.
    integra = serializers.SerializerMethodField()

    class Meta:
        model = EntradaHistoria
        fields = [
            "id", "historia", "titulo", "contenido", "autor", "autor_nombre",
            "caso", "firmada", "matricula", "fecha", "firmada_at", "sello", "sello_version", "integra",
            "revision", "revision_esperada",
        ]
        # El sello no se escribe desde afuera: lo calcula el sistema al firmar, y
        # poder mandarlo permitiría sellar contenido alterado.
        #
        # `autor` tampoco: quién atendió sale de la sesión. Mandarlo en el cuerpo
        # permitía dejar un «Alta médica» firmado a nombre de una médica que
        # nunca vio al paciente.
        read_only_fields = ["fecha", "matricula", "firmada_at", "sello", "sello_version", "autor"]

    def get_integra(self, obj) -> bool | None:
        from .integridad import verificar

        return verificar(obj)["ok"]


class EstudioSerializer(HistoriaFija, serializers.ModelSerializer):
    resultado_display = serializers.CharField(source="get_resultado_display", read_only=True)
    # El archivo tiene dueño confirmado: este estudio y su paciente (#172, AUD-050).
    archivo_asociado = serializers.SerializerMethodField()

    def get_archivo_asociado(self, obj) -> bool:
        from .adjuntos import pertenece_al_estudio
        from .models import ArchivoClinico

        if not obj.archivo:
            return False
        return pertenece_al_estudio(ArchivoClinico.objects.filter(ruta=obj.archivo).first(), obj)

    class Meta:
        model = Estudio
        fields = ["id", "historia", "tipo", "resultado", "resultado_display", "realizado", "archivo",
                  "archivo_asociado", "autor", "fecha"]
        # `autor` acá es texto libre: si además se manda desde el cuerpo, quién
        # pidió el estudio es una cadena que nadie puede verificar. Sale de la
        # sesión.
        read_only_fields = ["autor"]


class RecetaSerializer(serializers.ModelSerializer):
    autor_nombre = serializers.CharField(source="autor.nombre_completo", read_only=True, default=None)

    class Meta:
        model = Receta
        fields = ["id", "historia", "detalle", "activa", "autor", "autor_nombre", "fecha"]
        # `autor` sale de la sesión: una receta atribuida a quien no la
        # prescribió no se puede desmentir, porque la receta no lleva sello ni
        # matrícula. `activa` no se escribe directo: suspender una medicación es
        # un acto clínico con motivo, y va por la acción `suspender`.
        read_only_fields = ["fecha", "autor", "activa"]


class HistoriaClinicaSerializer(serializers.ModelSerializer):
    entradas = EntradaHistoriaSerializer(many=True, read_only=True)
    estudios = EstudioSerializer(many=True, read_only=True)
    recetas = RecetaSerializer(many=True, read_only=True)
    # Quién cargó los antecedentes. Con esto la pantalla puede decir «se
    # preguntó y no tiene» en vez de afirmar «sin alergias» sobre un paciente al
    # que nunca se le preguntó.
    antecedentes_por_nombre = serializers.CharField(
        source="antecedentes_por.nombre_completo", read_only=True, default=None
    )

    class Meta:
        model = HistoriaClinica
        fields = [
            "id", "ciudadano", "alergias", "condiciones", "creada",
            "antecedentes_por", "antecedentes_por_nombre", "antecedentes_at",
            "entradas", "estudios", "recetas",
        ]
        # Quién y cuándo los cargó lo pone el servidor: un antecedente que se
        # puede atribuir a cualquiera no contesta «¿quién preguntó?».
        read_only_fields = ["creada", "antecedentes_por", "antecedentes_at"]

    def validate(self, datos):
        """
        La historia no cambia de dueño. Los antecedentes son lo único editable.

        Un PATCH `{"ciudadano": otro}` —un integrador, un formulario que manda el
        objeto entero— mudaba el expediente completo: el paciente A quedaba sin
        historia y el B con trece atenciones ajenas, y el médico prescribe
        leyendo eso. Peor todavía: el canónico del sello incluye el ciudadano, así
        que `verificar_historia` pasaba a denunciar «el contenido cambió después
        de firmarse» sobre entradas que nadie tocó. Ese falso positivo es el peor
        error posible del módulo: convierte la única prueba de integridad que
        tiene el hospital en una acusación contra sí mismo, y no se puede deshacer
        desde la aplicación.

        Mandar el MISMO ciudadano no es error: el formulario que reenvía el objeto
        entero tiene que seguir funcionando.
        """
        nuevo = datos.get("ciudadano")
        if self.instance is not None and nuevo is not None and nuevo.pk != self.instance.ciudadano_id:
            raise serializers.ValidationError({
                "ciudadano": "Una historia clínica no se puede pasar a otro paciente."
            })
        return datos


class CiudadanoListSerializer(serializers.ListSerializer):
    def to_representation(self, data):
        from apps.financiadores.administrativa import resumenes_administrativos

        filas = list(data.all() if hasattr(data, "all") else data)
        self.child._coberturas_administrativas = resumenes_administrativos(filas)
        return super().to_representation(filas)


class CiudadanoSerializer(DomicilioSerializerMixin, serializers.ModelSerializer):
    geografia = CampoGeografia(required=False)
    # Resumen de la historia clínica (para la lista de HC).
    condiciones = serializers.SerializerMethodField()
    alergias = serializers.SerializerMethodField()
    entradas = serializers.SerializerMethodField()
    estudios = serializers.SerializerMethodField()
    recetas_activas = serializers.SerializerMethodField()
    ultima = serializers.SerializerMethodField()
    # Estado del consentimiento (Ley 25.326). Derivado del último registro, no
    # un campo editable: lo que vale es el historial, y un booleano suelto no
    # puede contestar «¿cuándo lo dio?».
    consentimiento = serializers.SerializerMethodField()
    # Último consentimiento de comunicaciones (canal con el paciente), o null.
    consentimiento_comunicaciones = serializers.SerializerMethodField()
    cobertura_administrativa = serializers.SerializerMethodField()

    class Meta:
        model = Ciudadano
        fields = [
            "id", "institucion", "codigo", "nombre", "apellido", "documento",
            "fecha_nacimiento", "domicilio", "geografia", "creado",
            "condiciones", "alergias", "entradas", "estudios", "recetas_activas", "ultima",
            "consentimiento", "consentimiento_comunicaciones", "cobertura_administrativa",
        ]
        list_serializer_class = CiudadanoListSerializer
        read_only_fields = ["creado"]
        # DRF arma solo un `UniqueTogetherValidator` desde la constraint del
        # modelo, y contesta «Los campos institucion, documento deben formar un
        # conjunto único» bajo `non_field_errors`. Eso es cierto y no sirve: al
        # administrativo que está cargando al paciente que volvió no le dice a
        # quién corresponde ese documento ni adónde ir. Se desactiva para que la
        # respuesta sea la de `validate`, más abajo.
        validators = []

    def validate_documento(self, valor):
        # Se normaliza ANTES de buscar el duplicado: el filtro de abajo compara
        # cadenas, y con «30.111.222» contra «30111222» guardado no encuentra
        # nada, devuelve 201 y deja al paciente con dos historias clínicas. El
        # DNI con puntos es como está impreso en el documento, o sea lo que el
        # administrativo copia.
        return normalizar_documento(valor)

    def validate(self, datos):
        """
        Frena el alta del mismo documento dos veces en la misma institución.

        La constraint de la base ya lo impide, pero sola devolvería un 500: acá
        se contesta 400 diciendo A QUIÉN corresponde ese documento, que es lo
        único que le sirve al administrativo que lo está cargando —el caso real
        es el paciente que vuelve y no aparece por un error de tipeo del ingreso
        anterior—.

        El paciente sin documento no entra en esta regla: el NN de guardia tiene
        que poder anotarse igual, y varios a la vez.
        """
        documento = (datos.get("documento") if "documento" in datos else getattr(self.instance, "documento", "")) or ""
        institucion = datos.get("institucion") or getattr(self.instance, "institucion", None)
        if (
            self.instance is not None
            and "institucion" in datos
            and institucion.pk != self.instance.institucion_id
        ):
            raise serializers.ValidationError({
                "institucion": "Un registro de padron no se mueve de institucion por edicion comun."
            })

        if not documento.strip() or institucion is None:
            return datos

        otros = Ciudadano.objects.filter(institucion=institucion, documento=documento)
        if self.instance is not None:
            otros = otros.exclude(pk=self.instance.pk)
        existente = otros.first()
        if existente is not None:
            nombre = f"{existente.nombre} {existente.apellido}".strip()
            raise reglas.RegistroDuplicado(
                f"El documento {documento} ya es de {nombre} en esta institución. "
                f"Abrí su historia en vez de crear una copia: cada copia arranca "
                f"su propia historia clínica y no hay forma de fusionarlas."
            )
        return datos

    # Los campos derivados salen de ANOTACIONES del queryset, no de una consulta
    # por fila.
    #
    # Antes cada paciente costaba seis consultas —una por resumen— y el padrón se
    # degradaba solo a medida que la institución lo usaba: con 30 pacientes en la
    # página eran 155 consultas para abrir una pantalla. `CiudadanoViewSet` las
    # anota de una sola vez; acá sólo se leen, con el cálculo viejo de respaldo
    # para cuando el serializer se usa fuera de esa lista —al responder un alta,
    # por ejemplo, donde el objeto recién creado no viene anotado—.

    def get_cobertura_administrativa(self, obj) -> dict:
        from apps.financiadores.administrativa import resumenes_administrativos

        cache = getattr(self, "_coberturas_administrativas", None)
        if cache is None:
            cache = resumenes_administrativos([obj])
        return cache[obj.pk]

    def get_consentimiento(self, obj) -> dict | None:
        # `all()` y no `order_by()`: cualquier cambio al queryset saltea la
        # precarga y vuelve a consultar por fila. El orden lo pone el Prefetch.
        c = next(iter(obj.consentimientos.all()), None)
        if c is None:
            # Nunca se registró. No es lo mismo que revocado, y confundirlos
            # haría creer que el paciente dijo que no.
            return None
        return {
            "id": c.id,
            "otorgado": c.otorgado,
            "modo": c.modo,
            "momento": c.momento,
            "alcance": c.alcance,
        }

    def get_consentimiento_comunicaciones(self, obj) -> dict | None:
        # Igual que `get_consentimiento`: el orden y la precarga los pone el Prefetch.
        c = next(iter(obj.consentimientos_comunicaciones.all()), None)
        if c is None:
            return None
        return {
            "id": c.id, "otorgado": c.otorgado, "modo": c.modo,
            "alcance": c.alcance, "momento": c.momento,
        }

    def _puede_ver_historia(self, obj) -> bool:
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if not (user and user.is_authenticated):
            return False
        cache = getattr(self, "_caps_por_inst", None)
        if cache is None:
            cache = self._caps_por_inst = {}
        inst_id = obj.institucion_id
        if inst_id not in cache:
            cache[inst_id] = capacidades_de(user, inst_id)
        return "historia_clinica" in cache[inst_id]

    def _hc(self, obj):
        if not self._puede_ver_historia(obj):
            return None
        return getattr(obj, "historia_clinica", None)

    def _anotado(self, obj, nombre, calcular):
        valor = getattr(obj, nombre, None)
        return calcular() if valor is None else valor

    def get_condiciones(self, obj) -> str:
        hc = self._hc(obj)
        return hc.condiciones if hc else ""

    def get_alergias(self, obj) -> str:
        hc = self._hc(obj)
        return hc.alergias if hc else ""

    def get_entradas(self, obj) -> int:
        if not self._puede_ver_historia(obj):
            return 0
        hc = self._hc(obj)
        return self._anotado(obj, "_entradas", lambda: hc.entradas.count() if hc else 0)

    def get_estudios(self, obj) -> int:
        if not self._puede_ver_historia(obj):
            return 0
        hc = self._hc(obj)
        return self._anotado(obj, "_estudios", lambda: hc.estudios.count() if hc else 0)

    def get_recetas_activas(self, obj) -> int:
        if not self._puede_ver_historia(obj):
            return 0
        hc = self._hc(obj)
        return self._anotado(
            obj, "_recetas_activas",
            lambda: hc.recetas.filter(activa=True).count() if hc else 0,
        )

    def get_ultima(self, obj) -> datetime | None:
        if not self._puede_ver_historia(obj):
            return None
        if hasattr(obj, "_ultima"):
            return obj._ultima
        hc = self._hc(obj)
        if not hc:
            return None
        e = hc.entradas.order_by("-fecha").first()
        return e.fecha if e else None


class CiudadanoListadoSerializer(CiudadanoSerializer):
    """El listado permite ubicar pacientes sin entregar sus datos completos."""
    ocultar_geografia = True

    documento = serializers.SerializerMethodField()
    fecha_nacimiento = serializers.SerializerMethodField()
    domicilio = serializers.SerializerMethodField()
    edad = serializers.SerializerMethodField()

    class Meta(CiudadanoSerializer.Meta):
        fields = [*CiudadanoSerializer.Meta.fields, "edad"]

    def get_documento(self, obj) -> str:
        documento = obj.documento or ""
        return f"••••{documento[-3:]}" if len(documento) > 3 else ("••••" if documento else "")

    @extend_schema_field(serializers.DateField(allow_null=True))
    def get_fecha_nacimiento(self, obj):
        return None

    def get_domicilio(self, obj) -> str:
        return "••••••" if obj.domicilio else ""

    def get_edad(self, obj) -> int | None:
        nacimiento = obj.fecha_nacimiento
        if not nacimiento:
            return None
        hoy = timezone.localdate()
        return hoy.year - nacimiento.year - ((hoy.month, hoy.day) < (nacimiento.month, nacimiento.day))


class ConsentimientoDatosSerializer(serializers.ModelSerializer):
    otorgado = serializers.BooleanField(required=True)
    modo = serializers.ChoiceField(choices=ConsentimientoDatos.Modo.choices, required=True)
    evidencia_archivo = serializers.FileField(write_only=True, required=False)
    paciente = serializers.SerializerMethodField()
    tomado_por_nombre = serializers.SerializerMethodField()
    modo_display = serializers.CharField(source="get_modo_display", read_only=True)

    class Meta:
        model = ConsentimientoDatos
        fields = [
            "id", "ciudadano", "paciente", "otorgado", "modo", "modo_display",
            "alcance", "tomado_por", "tomado_por_nombre", "institucion",
            "momento", "observaciones", "version_texto", "texto_comunicado",
            "motivo_revocacion", "consentimiento_referido", "evidencia", "evidencia_archivo",
        ]
        # No se edita ni se borra: una revocación es un registro NUEVO, no una
        # corrección del anterior. Poder editarlo dejaría sin poder contestar
        # qué se consintió y cuándo, que es la pregunta de la ley.
        read_only_fields = ["momento", "tomado_por", "institucion", "evidencia"]

    def validate(self, attrs):
        ciudadano = attrs.get("ciudadano")
        if not (attrs.get("alcance") or "").strip():
            raise serializers.ValidationError({"alcance": "Indicá el alcance del consentimiento o de la revocación."})
        if attrs.get("otorgado"):
            if not (attrs.get("version_texto") or "").strip():
                raise serializers.ValidationError({"version_texto": "Identificá la versión del texto comunicado."})
            if attrs.get("modo") == ConsentimientoDatos.Modo.VERBAL:
                if not (attrs.get("texto_comunicado") or "").strip():
                    raise serializers.ValidationError({"texto_comunicado": "Transcribí el texto comunicado verbalmente."})
            elif not attrs.get("evidencia_archivo"):
                raise serializers.ValidationError({"evidencia_archivo": "Adjuntá el documento comunicado y aceptado."})
        else:
            if not (attrs.get("motivo_revocacion") or "").strip():
                raise serializers.ValidationError({"motivo_revocacion": "Indicá el motivo de la revocación."})
            referido = attrs.get("consentimiento_referido")
            if referido is None or referido.ciudadano_id != ciudadano.id or not referido.otorgado:
                raise serializers.ValidationError({"consentimiento_referido": "Indicá un consentimiento vigente de esta persona."})
            ultimo = ciudadano.consentimientos.order_by("-momento", "-id").first()
            if ultimo is None or ultimo.id != referido.id:
                raise serializers.ValidationError({"consentimiento_referido": "El consentimiento indicado ya no está vigente."})
        return attrs

    def get_paciente(self, obj) -> str:
        c = obj.ciudadano
        return f"{c.nombre} {c.apellido}".strip()

    def get_tomado_por_nombre(self, obj) -> str | None:
        return obj.tomado_por.nombre_completo if obj.tomado_por_id else None


class ContactoCiudadanoSerializer(serializers.ModelSerializer):
    """
    Contacto del paciente. El valor se normaliza al guardar (E.164 / minúsculas).

    Alta: `ciudadano`, `tipo`, `valor` y, opcionalmente, `preferido`. Siempre
    nace sin verificar y activo: verificar es una acción aparte. Edición
    (PATCH): sólo `preferido` y `activo`, y `activo` sólo pasa de true a false.
    Para cambiar un número se agrega uno nuevo y se desactiva el viejo.
    """

    verificado_por_nombre = serializers.SerializerMethodField()

    class Meta:
        model = ContactoCiudadano
        fields = [
            "id", "ciudadano", "tipo", "valor", "verificado", "verificado_at", "verificado_via",
            "verificado_por_nombre", "preferido", "activo", "creado",
        ]
        read_only_fields = ["verificado", "verificado_at", "verificado_via", "creado"]

    def get_verificado_por_nombre(self, obj) -> str | None:
        return obj.verificado_por.nombre_completo if obj.verificado_por_id else None

    def validate(self, attrs):
        if self.instance is not None:
            for campo in ("ciudadano", "tipo", "valor"):
                if campo in attrs and attrs[campo] != getattr(self.instance, campo):
                    raise serializers.ValidationError({
                        campo: "No se puede cambiar. Agregá un contacto nuevo y desactivá el anterior."
                    })
            if attrs.get("activo") is True and not self.instance.activo:
                raise serializers.ValidationError({"activo": "Un contacto desactivado no se reactiva: agregá uno nuevo."})
            if attrs.get("preferido") and not attrs.get("activo", self.instance.activo):
                raise serializers.ValidationError({"preferido": "Un contacto inactivo no puede ser el preferido."})
            return attrs
        tipo = attrs.get("tipo")
        pais = attrs["ciudadano"].institucion.pais_telefono
        try:
            attrs["valor"] = normalizar_contacto(tipo, attrs.get("valor"), pais)
        except ErrorDeDjango as e:
            raise serializers.ValidationError({"valor": e.messages})
        attrs["activo"] = True
        return attrs


class ConsentimientoComunicacionesSerializer(serializers.ModelSerializer):
    """
    Consentimiento de comunicaciones. Sólo alta: el vigente es el último.

    Otorgar exige un `alcance` no vacío dentro de turnos/llamados/resultados.
    Revocar es `otorgado=false` con `alcance=[]`. Un paciente sin documento (NN)
    no puede dar consentimiento: no hay identidad que lo respalde.
    """

    otorgado = serializers.BooleanField(required=True)
    modo = serializers.ChoiceField(choices=ConsentimientoDatos.Modo.choices, required=True)
    alcance = serializers.ListField(
        child=serializers.ChoiceField(choices=[(a, a) for a in ALCANCES_COMUNICACION]),
        required=False, default=list,
    )
    tomado_por_nombre = serializers.SerializerMethodField()

    class Meta:
        model = ConsentimientoComunicaciones
        fields = [
            "id", "ciudadano", "otorgado", "modo", "alcance", "tomado_por_nombre",
            "institucion", "momento", "observaciones",
        ]
        read_only_fields = ["institucion", "momento"]

    def get_tomado_por_nombre(self, obj) -> str | None:
        return obj.tomado_por.nombre_completo if obj.tomado_por_id else None

    def validate(self, attrs):
        if es_nn(attrs["ciudadano"]):
            raise serializers.ValidationError({
                "ciudadano": "Un paciente sin documento (NN) no puede dar consentimiento de comunicaciones: "
                             "identificalo primero."
            })
        alcance = list(dict.fromkeys(attrs.get("alcance") or []))
        if attrs["otorgado"] and not alcance:
            raise serializers.ValidationError({"alcance": "Indicá para qué acepta que lo contacten: turnos, llamados o resultados."})
        if not attrs["otorgado"] and alcance:
            raise serializers.ValidationError({"alcance": "Una revocación es total: no lleva alcance."})
        attrs["alcance"] = alcance
        return attrs
