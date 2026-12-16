from rest_framework import serializers

from apps.common import identifica_paciente

from apps.flujos.models import VersionFlujo

from .models import Caso, EventoCaso, ItemFila, Notificacion, ValorCampo


class NotificacionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notificacion
        fields = ["id", "titulo", "detalle", "caso", "enlace", "leida", "creada"]
        read_only_fields = ["creada", "enlace"]


class ValorCampoSerializer(serializers.ModelSerializer):
    campo_label = serializers.CharField(source="campo.label", read_only=True)
    campo_tipo = serializers.CharField(source="campo.tipo", read_only=True)

    class Meta:
        model = ValorCampo
        fields = ["id", "caso", "campo", "campo_label", "campo_tipo", "nodo", "valor", "cargado"]
        read_only_fields = ["cargado"]


class ItemFilaSerializer(serializers.ModelSerializer):
    persona = serializers.SerializerMethodField()
    nodo_titulo = serializers.CharField(source="nodo.titulo", read_only=True)
    # Área del flujo al que pertenece la fila (para mostrar la fila por área).
    area = serializers.IntegerField(source="nodo.version.flujo.area_id", read_only=True)
    area_nombre = serializers.SerializerMethodField()
    box_nombre = serializers.CharField(source="box.nombre", read_only=True, default=None)
    # El escalón de urgencia con el que el servidor ordena la cola.
    #
    # La pantalla decidía sola si se puede adelantar a alguien mirando `urgente`,
    # pero el orden también pesa la prioridad del caso: la flecha quedaba
    # habilitada, el toast decía «se adelantó un lugar» y la fila no se movía.
    # Exponer el mismo escalón que usa el orden hace que las dos reglas no puedan
    # discrepar.
    rango = serializers.SerializerMethodField()

    identifica_paciente = serializers.SerializerMethodField()

    class Meta:
        model = ItemFila
        # `llamado_at` y `atendido_at` se exponen porque son los tiempos que un
        # jefe de guardia mira para entender la demora: cuánto esperó a que lo
        # llamaran y cuánto duró la atención.
        fields = [
            "id", "caso", "nodo", "nodo_titulo", "area", "area_nombre", "ticket",
            "persona", "urgente", "rango", "orden", "atendido", "ausente",
            "box", "box_nombre", "ingreso", "llamado_at", "atendido_at",
            "veces_llamado", "identifica_paciente",
        ]
        read_only_fields = ["ingreso", "llamado_at", "atendido_at"]

    def get_identifica_paciente(self, obj) -> bool:
        return identifica_paciente(self, obj.caso.institucion_id)

    def to_representation(self, obj):
        # AUD-039 P1 (tramo 4b): con sólo `reportes` en la institución la cola se
        # cuenta sin decir quién espera. El CSV sale de esta misma representación.
        datos = super().to_representation(obj)
        if not datos["identifica_paciente"]:
            datos.update({"persona": None, "caso": None})
        return datos

    def get_rango(self, obj) -> int:
        # Mismo criterio que `motor.cola_ordenada`, que es quien ordena de verdad.
        if obj.urgente or obj.caso.prioridad == Caso.Prioridad.URGENTE:
            return 0
        return 1 if obj.caso.prioridad == Caso.Prioridad.ALTA else 2

    def get_persona(self, obj) -> str | None:
        c = obj.caso.ciudadano
        return f"{c.nombre} {c.apellido}".strip() if c else None

    def get_area_nombre(self, obj) -> str | None:
        a = obj.nodo.version.flujo.area
        return a.nombre if a else None


class EventoCasoSerializer(serializers.ModelSerializer):
    autor_nombre = serializers.SerializerMethodField()

    class Meta:
        model = EventoCaso
        fields = ["id", "caso", "titulo", "detalle", "autor", "autor_nombre", "nodo", "fecha"]
        read_only_fields = ["fecha"]

    def get_autor_nombre(self, obj) -> str | None:
        return obj.autor.nombre_completo if obj.autor else "Sistema"


class CasoCreateSerializer(serializers.ModelSerializer):
    """Alta minima de un caso; la ejecucion se modifica solo por acciones del motor."""

    class Meta:
        model = Caso
        fields = ["id", "institucion", "version", "ciudadano", "prioridad", "creado", "actualizado"]
        read_only_fields = ["id", "creado", "actualizado"]

    def validate(self, attrs):
        institucion = attrs.get("institucion")
        version = attrs.get("version")
        ciudadano = attrs.get("ciudadano")
        errores = {}

        if ciudadano is None:
            errores["ciudadano"] = "El caso debe asociarse a un paciente."
        if version is not None and version.estado != VersionFlujo.Estado.PUBLICADA:
            errores["version"] = "Solo se pueden iniciar casos sobre una version publicada."
        if institucion is not None and version is not None and version.flujo.institucion_id != institucion.id:
            errores["version"] = "La version indicada no pertenece a la institucion del caso."
        if institucion is not None and ciudadano is not None and ciudadano.institucion_id != institucion.id:
            errores["ciudadano"] = "El paciente indicado no pertenece a la institucion del caso."

        if errores:
            raise serializers.ValidationError(errores)
        return attrs


class CasoSerializer(serializers.ModelSerializer):
    estado_display = serializers.CharField(source="get_estado_display", read_only=True)
    prioridad_display = serializers.CharField(source="get_prioridad_display", read_only=True)
    flujo_titulo = serializers.CharField(source="version.flujo.titulo", read_only=True)
    paso_actual = serializers.CharField(source="nodo_actual.titulo", read_only=True)
    nodo_tipo = serializers.CharField(source="nodo_actual.tipo", read_only=True)
    area_nombre = serializers.SerializerMethodField()
    ciudadano_nombre = serializers.SerializerMethodField()
    documento_resumen = serializers.SerializerMethodField()
    asignado_nombre = serializers.SerializerMethodField()
    # Grupos responsables del paso actual y si el usuario actual puede tomarlo.
    responsables = serializers.SerializerMethodField()
    puede_tomar = serializers.SerializerMethodField()
    # Si el usuario actual es jefe/supervisor del área del caso (cancelar/reasignar/priorizar).
    puede_supervisar = serializers.SerializerMethodField()
    puede_continuar_autorizacion = serializers.SerializerMethodField()
    # Trazabilidad de derivaciones entre flujos.
    origen_flujo = serializers.CharField(source="origen.version.flujo.titulo", read_only=True, default=None)
    # Si este caso vino a realizar un estudio, su tipo (el operador carga el resultado).
    estudio_tipo = serializers.CharField(source="estudio.tipo", read_only=True, default=None)
    # El paso actual es una atención con fila de espera previa.
    nodo_con_fila = serializers.SerializerMethodField()
    # El caso está encolado esperando ser llamado: se opera SOLO desde la Fila,
    # no desde la bandeja. Señal autoritativa para no duplicar la vista.
    en_fila = serializers.SerializerMethodField()

    class Meta:
        model = Caso
        fields = [
            "id", "institucion", "version", "flujo_titulo", "ciudadano", "ciudadano_nombre", "documento_resumen",
            "estado", "estado_display", "prioridad", "prioridad_display",
            "nodo_actual", "paso_actual", "nodo_tipo", "nodo_con_fila", "en_fila", "area_actual", "area_nombre",
            "asignado_a", "asignado_nombre", "responsables", "puede_tomar", "puede_supervisar", "esperando",
            "espera_autorizacion", "puede_continuar_autorizacion",
            "origen", "origen_flujo", "estudio", "estudio_tipo", "creado", "actualizado", "paso_desde",
        ]
        read_only_fields = [
            "id", "institucion", "version", "ciudadano", "estado", "prioridad",
            "nodo_actual", "area_actual", "asignado_a", "esperando", "origen",
            "estudio", "creado", "actualizado", "paso_desde", "espera_autorizacion",
        ]

    def get_documento_resumen(self, obj) -> str:
        documento = (obj.ciudadano.documento or "") if obj.ciudadano_id else ""
        return f"••••{documento[-3:]}" if len(documento) > 3 else ("••••" if documento else "")

    def get_nodo_con_fila(self, obj) -> bool:
        return bool(obj.nodo_actual and (obj.nodo_actual.config or {}).get("con_fila"))

    def get_puede_continuar_autorizacion(self, obj) -> bool:
        from apps.financiadores.esperas import puede_continuar_autorizacion
        request = self.context.get("request")
        return bool(request and puede_continuar_autorizacion(request.user, obj))

    def get_en_fila(self, obj) -> bool:
        # Hay un ítem de fila activo y todavía sin llamar (sin box) en el paso actual.
        if not obj.nodo_actual_id:
            return False
        return any(
            (it.nodo_id == obj.nodo_actual_id and not it.atendido and it.box_id is None)
            for it in obj.en_filas.all()
        )

    def validate(self, attrs):
        # Un ingreso es siempre de una persona: al crear, exigir paciente.
        if self.instance is None and not attrs.get("ciudadano"):
            raise serializers.ValidationError({"ciudadano": "El caso debe asociarse a un paciente."})
        return attrs

    def get_area_nombre(self, obj) -> str | None:
        return obj.area_actual.nombre if obj.area_actual_id else None

    def get_responsables(self, obj) -> list[dict]:
        if not obj.nodo_actual_id:
            return []
        # `grupos_vigentes` lo deja el Prefetch del viewset. Filtrar acá contra la
        # relación sin filtro no aprovecha la caché del prefetch y cuesta una
        # consulta por caso; el fallback es para las vistas que serializan un caso
        # suelto y no arman el prefetch.
        vigentes = getattr(obj.nodo_actual, "grupos_vigentes", None)
        if vigentes is None:
            vigentes = obj.nodo_actual.grupos.filter(activo=True, area__activa=True)
        return [{"id": g.id, "nombre": g.nombre} for g in vigentes]

    def get_puede_tomar(self, obj) -> bool:
        # Abierto a todos si el paso no declara grupos; si los declara, el usuario
        # debe integrar alguno (el super admin pasa siempre).
        if not obj.nodo_actual_id:
            return True
        gids = [g.id for g in obj.nodo_actual.grupos.all()]
        if not gids:
            return True
        if self.context.get("es_superuser"):
            return True
        user_gids = self.context.get("user_grupo_ids") or set()
        return any(g in user_gids for g in gids)

    def get_puede_supervisar(self, obj) -> bool:
        if self.context.get("es_superuser"):
            return True
        area_id = obj.area_actual_id or (obj.version.flujo.area_id if obj.version_id else None)
        return area_id is not None and area_id in (self.context.get("areas_supervisadas") or set())

    def get_ciudadano_nombre(self, obj) -> str | None:
        if obj.ciudadano_id:
            return f"{obj.ciudadano.nombre} {obj.ciudadano.apellido}".strip()
        return None

    def get_asignado_nombre(self, obj) -> str | None:
        return obj.asignado_a.nombre_completo if obj.asignado_a_id else None


class CasoDetalleSerializer(CasoSerializer):
    """Caso con valores, fila y trazabilidad anidados (vista de detalle)."""

    valores = ValorCampoSerializer(many=True, read_only=True)
    eventos = EventoCasoSerializer(many=True, read_only=True)
    # Casos generados por derivación desde éste (ingreso → especialidades).
    derivados = serializers.SerializerMethodField()
    # En una atención con fila: ¿ya fue llamado a un box? (si no, está esperando).
    llamado = serializers.SerializerMethodField()
    # Box al que se lo llamó y cuántas veces (para el banner de «rellamar»).
    llamado_box = serializers.SerializerMethodField()
    veces_llamado = serializers.SerializerMethodField()
    # Se lo dio por ausente y sigue parado en este paso: la pantalla no puede
    # ofrecer atenderlo (no está), pero sí reencolarlo si aparece.
    ausente = serializers.SerializerMethodField()
    # Dónde está internado, si lo está: la pantalla lo necesita para ofrecer el
    # pase de sector o el egreso.
    cama = serializers.SerializerMethodField()

    class Meta(CasoSerializer.Meta):
        fields = CasoSerializer.Meta.fields + [
            "valores", "eventos", "derivados", "llamado", "llamado_box", "veces_llamado",
            "ausente", "cama",
        ]

    def get_cama(self, obj) -> dict | None:
        e = (
            obj.estadias.select_related("cama__subarea", "cama__area")
            .filter(hasta__isnull=True).first()
        )
        if e is None:
            return None
        return {
            "id": e.cama_id, "nombre": e.cama.nombre,
            "sector": e.cama.sector_nombre, "desde": e.desde,
        }

    def get_ausente(self, obj) -> bool:
        if not obj.nodo_actual_id:
            return False
        return obj.en_filas.filter(nodo=obj.nodo_actual, ausente=True).exists()

    def _item_llamado(self, obj):
        if not obj.nodo_actual_id:
            return None
        return obj.en_filas.filter(nodo=obj.nodo_actual, atendido=False, box__isnull=False).first()

    def get_llamado(self, obj) -> bool:
        return self._item_llamado(obj) is not None

    def get_llamado_box(self, obj) -> str | None:
        it = self._item_llamado(obj)
        return it.box.nombre if it and it.box_id else None

    def get_veces_llamado(self, obj) -> int:
        it = self._item_llamado(obj)
        return it.veces_llamado if it else None

    def get_derivados(self, obj) -> list[dict]:
        return [
            {"id": d.id, "flujo_titulo": d.version.flujo.titulo, "estado": d.estado}
            for d in obj.derivados.select_related("version__flujo").all()
        ]
