from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from django.utils import timezone
from . import models
from .facturas import clave_duplicado


class RegistroFacturaSerializer(serializers.ModelSerializer):
    convenio = serializers.PrimaryKeyRelatedField(queryset=models.Convenio.objects.none(), allow_null=True, required=False)
    afiliado = serializers.PrimaryKeyRelatedField(queryset=models.Afiliado.objects.none(), allow_null=True, required=False)
    contraparte_nombre = serializers.CharField(max_length=160, required=False, allow_blank=True)
    contraparte_identificador = serializers.CharField(max_length=80, required=False, allow_blank=True)
    adjunto_disponible = serializers.SerializerMethodField()

    class Meta:
        model = models.RegistroFactura
        fields = ["id", "direccion", "contraparte_tipo", "convenio", "afiliado", "contraparte_nombre", "contraparte_identificador", "tipo", "letra", "numero", "fecha", "importe", "periodo", "concepto", "observaciones", "creado_por", "creado", "actualizado", "adjunto_nombre", "adjunto_content_type", "adjunto_tamano", "adjunto_disponible"]
        read_only_fields = ["creado_por", "creado", "actualizado", "adjunto_nombre", "adjunto_content_type", "adjunto_tamano"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        financiador = self.context.get("financiador")
        if financiador:
            self.fields["convenio"].queryset = models.Convenio.objects.filter(financiador=financiador)
            self.fields["afiliado"].queryset = models.Afiliado.objects.filter(financiador=financiador)

    def get_adjunto_disponible(self, obj) -> bool:
        from django.conf import settings
        return bool(settings.SALUD_FACTURAS_ADJUNTOS)

    def validate(self, attrs):
        datos = {campo: getattr(self.instance, campo) for campo in ["direccion", "contraparte_tipo", "convenio", "afiliado", "contraparte_nombre", "contraparte_identificador", "tipo", "letra", "numero", "fecha", "importe", "periodo", "concepto", "observaciones"]} if self.instance else {}
        datos.update(attrs)
        tipo = datos.get("contraparte_tipo")
        convenio, afiliado = datos.get("convenio"), datos.get("afiliado")
        if (tipo == "institucion" and afiliado) or (tipo == "afiliado" and convenio) or (convenio and afiliado):
            raise serializers.ValidationError("La contraparte y su vínculo deben corresponder al mismo tipo.")
        vinculo_cambio = not self.instance or any(campo in attrs for campo in ("contraparte_tipo", "convenio", "afiliado"))
        if convenio and vinculo_cambio:
            datos["contraparte_nombre"] = convenio.institucion.nombre
        elif afiliado and vinculo_cambio:
            datos["contraparte_nombre"] = afiliado.nombre
        elif not str(datos.get("contraparte_nombre", "")).strip():
            raise serializers.ValidationError({"contraparte_nombre": "Indicá el nombre de la contraparte sin vínculo."})
        if datos.get("fecha") and datos["fecha"] > timezone.localdate():
            raise serializers.ValidationError({"fecha": "La fecha no puede ser futura."})
        if datos.get("importe") is not None and datos["importe"] <= 0:
            raise serializers.ValidationError({"importe": "El importe debe ser mayor que cero."})
        if all(datos.get(campo) is not None for campo in ["direccion", "contraparte_tipo", "tipo", "numero"]):
            attrs["clave_duplicado"] = clave_duplicado(datos)
            existentes = models.RegistroFactura.objects.filter(financiador=self.context.get("financiador"), clave_duplicado=attrs["clave_duplicado"])
            if self.instance:
                existentes = existentes.exclude(pk=self.instance.pk)
            if existentes.exists():
                raise serializers.ValidationError("Ya está registrada una factura con la misma dirección, contraparte, tipo, letra y número.")
        attrs["contraparte_nombre"] = datos["contraparte_nombre"].strip()
        return attrs


class FinanciadorSerializer(serializers.ModelSerializer):
    rol = serializers.SerializerMethodField()
    puede_designar_admin_inicial = serializers.SerializerMethodField()
    resuelve_autorizaciones = serializers.SerializerMethodField()
    carga_solicitudes_manuales = serializers.SerializerMethodField()
    consulta_historia_clinica = serializers.SerializerMethodField()
    consulta_prescripciones = serializers.SerializerMethodField()
    audita_surge = serializers.SerializerMethodField()
    configura_apelaciones_surge = serializers.SerializerMethodField()
    areas_reintegros = serializers.SerializerMethodField()
    acceso_padron_salud = serializers.SerializerMethodField()
    acceso_padron_cobranza = serializers.SerializerMethodField()
    gestiona_permisos_padron = serializers.SerializerMethodField()
    planes_activos = serializers.SerializerMethodField()
    convenios_vigentes = serializers.SerializerMethodField()

    class Meta:
        model = models.Financiador
        fields = ["id", "nombre", "tipo", "activo", "rol", "puede_designar_admin_inicial", "resuelve_autorizaciones", "carga_solicitudes_manuales", "consulta_historia_clinica", "consulta_prescripciones", "audita_surge", "configura_apelaciones_surge", "areas_reintegros", "planes_activos", "convenios_vigentes", "acceso_padron_salud", "acceso_padron_cobranza", "gestiona_permisos_padron"]

    def to_representation(self, instance):
        from .permisos import plataforma

        request = self.context["request"]
        if not plataforma(request.user):
            perfil = models.MembresiaFinanciador.objects.filter(
                usuario=request.user, financiador=instance, activo=True,
            ).values_list("perfil_surge", flat=True).first()
            if perfil:
                return {
                    "id": instance.pk, "nombre": instance.nombre, "tipo": instance.tipo, "activo": instance.activo,
                    "rol": "auditor", "perfil_surge": perfil, "audita_surge": self.get_audita_surge(instance),
                }
        return super().to_representation(instance)

    def get_puede_designar_admin_inicial(self, obj) -> bool:
        from .permisos import puede_designar_admin_inicial
        return puede_designar_admin_inicial(self.context["request"].user, obj.pk)

    def get_gestiona_permisos_padron(self, obj) -> bool:
        from .permisos import puede_gestionar_permisos_padron
        return puede_gestionar_permisos_padron(self.context["request"].user, obj.pk)

    def get_acceso_padron_salud(self, obj) -> bool:
        from .permisos import puede_padron_protegido
        return puede_padron_protegido(self.context["request"].user, obj.pk, "salud")

    def get_acceso_padron_cobranza(self, obj) -> bool:
        from .permisos import puede_padron_protegido
        return puede_padron_protegido(self.context["request"].user, obj.pk, "cobranza")

    def get_audita_surge(self, obj) -> bool:
        from apps.surge.permisos import puede_auditar_surge, puede_auditar_surge_segunda_instancia

        request = self.context.get("request")
        return bool(request and not getattr(request, "simulacion", None) and (
            puede_auditar_surge(request.user, obj.pk) or puede_auditar_surge_segunda_instancia(request.user, obj.pk)
        ))

    def get_configura_apelaciones_surge(self, obj) -> bool:
        from apps.surge.permisos import puede_configurar_apelaciones

        request = self.context.get("request")
        return bool(request and not getattr(request, "simulacion", None) and puede_configurar_apelaciones(request.user, obj.pk))

    def get_areas_reintegros(self, obj) -> list[str]:
        from apps.reintegros.permisos import areas_lectura

        request = self.context.get("request")
        return areas_lectura(request.user, obj.pk) if request and not getattr(request, "simulacion", None) else []

    def get_consulta_prescripciones(self, obj) -> bool:
        from .permisos import puede_consultar_prescripciones
        return puede_consultar_prescripciones(self.context["request"].user, obj.pk)

    def get_consulta_historia_clinica(self, obj) -> bool:
        from .permisos import puede_consultar_historia_clinica
        return puede_consultar_historia_clinica(self.context["request"].user, obj.pk)

    def get_resuelve_autorizaciones(self, obj) -> bool:
        from .permisos import puede_resolver_autorizaciones
        return puede_resolver_autorizaciones(self.context["request"].user, obj.pk)

    def get_carga_solicitudes_manuales(self, obj) -> bool:
        from .permisos import puede_cargar_manual
        return puede_cargar_manual(self.context["request"].user, obj.pk)

    def get_planes_activos(self, obj) -> int:
        if hasattr(obj, "planes_activos"):
            return obj.planes_activos
        return obj.plan_set.filter(activo=True).count()

    def get_convenios_vigentes(self, obj) -> int:
        if hasattr(obj, "convenios_vigentes"):
            return obj.convenios_vigentes
        from .vigencias import convenios_vigentes
        return convenios_vigentes().filter(financiador=obj).count()

    def get_rol(self, obj) -> str | None:
        from .permisos import rol_financiador
        return rol_financiador(self.context["request"].user, obj.pk)


class PlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = models.Plan
        fields = ["id", "codigo", "nombre", "activo", "tipo"]


class CatalogoSerializer(serializers.ModelSerializer):
    class Meta:
        model = models.PrestacionComun
        fields = ["id", "codigo", "nombre", "categoria", "activo", "tipo_producto_compra"]


class ReglaSerializer(serializers.ModelSerializer):
    class Meta:
        model = models.ReglaCobertura
        fields = ["id", "plan", "prestacion", "categoria", "porcentaje", "cupo", "periodo", "vigente_desde", "requiere_autorizacion", "sin_dictamen", "area_dictamen"]


class AfiliadoSerializer(serializers.ModelSerializer):
    titular_nombre = serializers.SerializerMethodField()
    geografia = serializers.SerializerMethodField()
    geografia_laboral = serializers.SerializerMethodField()

    def get_geografia(self, obj) -> dict | None:
        from apps.geografia.servicios import presentacion
        return presentacion(obj)

    def get_geografia_laboral(self, obj) -> dict | None:
        from apps.geografia.servicios import presentacion
        return presentacion(obj, "geografia_laboral")
    vigente = serializers.SerializerMethodField()
    derecho = serializers.SerializerMethodField()
    estado_administrativo = serializers.SerializerMethodField()
    plan_tipo = serializers.CharField(source="plan.tipo", read_only=True, default="")
    vencimiento_edad = serializers.SerializerMethodField()

    def get_vencimiento_edad(self, obj) -> dict:
        # Sólo lectura: informa el vencimiento, no finaliza nada. Los parentescos
        # se cargan una vez por financiador y serializador, no por fila.
        # Sin CODPAR no hay nada que buscar: no se consulta el diccionario.
        from .vencimiento_edad import _codpar, parentescos_del_financiador, vencimiento_edad
        cache = self.__dict__.setdefault("_parentescos", {})
        if _codpar(obj) and obj.financiador_id not in cache:
            cache[obj.financiador_id] = parentescos_del_financiador(obj.financiador_id)
        v = vencimiento_edad(obj, parentescos=cache.get(obj.financiador_id, {}))
        # edad_limite y motivo salen del bloque salud: sin acceso, sólo estado y vence.
        permisos = self.__dict__.setdefault("_acceso_salud", {})
        if obj.financiador_id not in permisos:
            from .permisos import puede_padron_protegido
            request = self.context.get("request")
            usuario = getattr(request, "user", None)
            permisos[obj.financiador_id] = bool(usuario is not None and puede_padron_protegido(usuario, obj.financiador_id, "salud"))
        if not permisos[obj.financiador_id]:
            return {"estado": v["estado"], "vence": v["vence"]}
        return v

    def get_titular_nombre(self, obj) -> str | None:
        from .padron_consulta import nombre_titular_padron
        return nombre_titular_padron(obj)

    def get_estado_administrativo(self, obj) -> str:
        from .padron import estado_administrativo
        return estado_administrativo(obj)

    def _con_financiador(self, obj):
        # A padrón page shares one financiador: load it once, not once per row.
        if not models.Afiliado.financiador.is_cached(obj):
            cache = self.__dict__.setdefault("_financiadores", {})
            if obj.financiador_id not in cache:
                cache[obj.financiador_id] = models.Financiador.objects.get(pk=obj.financiador_id)
            obj.financiador = cache[obj.financiador_id]
        return obj

    def get_vigente(self, obj) -> bool:
        from .vigencias import tiene_cobertura
        return tiene_cobertura(self._con_financiador(obj))[0]

    def get_derecho(self, obj) -> str:
        from .vigencias import derecho_padron
        return derecho_padron(self._con_financiador(obj))

    fin_prestacional_aviso = serializers.SerializerMethodField()
    fin_prestacional_regla = serializers.SerializerMethodField()
    fin_cobertura = serializers.SerializerMethodField()

    def get_fin_cobertura(self, obj) -> dict | None:
        from .vigencias import descripciones_motivos, fin_cobertura_visible
        fin = fin_cobertura_visible(self._con_financiador(obj))
        # Load the tabla 02 descriptions only when a row shows a motivo, once per financiador:
        # listing affiliates without a coverage end must not add a query (#184).
        if fin and fin["motivo_baja_codigo"]:
            cache = self.__dict__.setdefault("_motivos_baja", {})
            if obj.financiador_id not in cache:
                cache[obj.financiador_id] = descripciones_motivos(obj.financiador_id)
            fin["motivo_descripcion"] = cache[obj.financiador_id].get(fin["motivo_baja_codigo"], "")
        return fin

    def get_fin_prestacional_aviso(self, obj) -> str:
        from .fin_cobertura import aviso
        return aviso(obj)

    def get_fin_prestacional_regla(self, obj) -> dict | None:
        r = obj.fin_prestacional_regla
        if r is None:
            return None
        return {"id": r.pk, "motivo": r.motivo, "regimen": r.regimen, "calculo": r.calculo, "calculo_etiqueta": r.get_calculo_display(),
                "meses": r.meses, "vigente_desde": r.vigente_desde, "vigente_hasta": r.vigente_hasta}

    class Meta:
        model = models.Afiliado
        from .padron import CAMPOS_GENERALES
        fields = ["id", "numero", "numero_interno", "titular_nombre", "documento", "nombre", "plan", "desde", "vigente", "derecho", "finalizado_en", "motivo_finalizacion", "revision", "estado_administrativo", "plan_tipo", "vencimiento_edad", "vence_cambio_titular", *CAMPOS_GENERALES, "geografia", "geografia_laboral",
                  "fin_prestacional", "fin_prestacional_origen", "fin_prestacional_aviso", "fin_prestacional_regla", "motivo_baja_codigo", "motivo_notificado", "fin_cobertura"]
        # Calculados al registrar la baja; la ficha no los edita.
        read_only_fields = ["numero_interno", "vence_cambio_titular", "fin_prestacional", "fin_prestacional_origen", "motivo_baja_codigo", "motivo_notificado"]


class ReglaFinCoberturaSerializer(serializers.ModelSerializer):
    """Versión de una regla de fin de cobertura; `context["descripciones"]` mapea código de motivo a texto."""
    motivo_descripcion = serializers.SerializerMethodField()
    calculo_etiqueta = serializers.CharField(source="get_calculo_display", read_only=True)
    vigente = serializers.SerializerMethodField()
    creado_por_nombre = serializers.CharField(source="creado_por.nombre_completo", read_only=True)
    cerrado_por_nombre = serializers.SerializerMethodField()
    reemplaza = serializers.PrimaryKeyRelatedField(read_only=True)

    def get_motivo_descripcion(self, obj) -> str:
        return self.context.get("descripciones", {}).get(obj.motivo, "")

    def get_vigente(self, obj) -> bool:
        hoy = timezone.localdate()
        return obj.vigente_desde <= hoy and (obj.vigente_hasta is None or obj.vigente_hasta > hoy)

    def get_cerrado_por_nombre(self, obj) -> str | None:
        return obj.cerrado_por.nombre_completo if obj.cerrado_por_id else None

    class Meta:
        model = models.ReglaFinCobertura
        fields = ["id", "motivo", "motivo_descripcion", "regimen", "calculo", "calculo_etiqueta", "meses", "vigente_desde", "vigente_hasta", "vigente",
                  "creado_por_nombre", "creado", "cerrado_por_nombre", "cerrado_en", "motivo_cambio", "reemplaza"]


class ConsumoSerializer(serializers.ModelSerializer):
    afiliado_numero = serializers.CharField(source="afiliado.numero", read_only=True)
    afiliado_nombre = serializers.CharField(source="afiliado.nombre", read_only=True)
    afiliado_documento = serializers.CharField(source="afiliado.documento", read_only=True)
    class Meta:
        model = models.ConsumoExterno
        fields = ["id", "afiliado", "afiliado_numero", "afiliado_nombre", "afiliado_documento", "prestacion", "fecha", "cantidad", "referencia", "corrige", "motivo", "creado"]


class ConvenioSerializer(serializers.ModelSerializer):
    institucion_nombre = serializers.CharField(source="institucion.nombre")
    financiador_nombre = serializers.CharField(source="financiador.nombre")

    class Meta:
        model = models.Convenio
        fields = ["id", "institucion", "institucion_nombre", "financiador", "financiador_nombre", "estado", "propuesto_por", "porcentaje_default", "plazo_autorizacion_horas", "aceptado_en", "cerrado_en", "motivo_cierre"]


class ImportacionSerializer(serializers.ModelSerializer):
    # Encabezados del archivo, en orden: la revisión de una fila los usa como campos.
    columnas = serializers.SerializerMethodField()

    def to_representation(self, instance):
        respuesta = super().to_representation(instance)
        if instance.version == 3:
            # Sólo la presentación administrativa: no mutar el JSON persistido,
            # la huella de sincronización ni la evidencia que usa salud.
            for campo in ("filas", "filas_cambiadas"):
                if campo in respuesta:
                    respuesta[campo] = [
                        {**fila, "original": {
                            k: v for k, v in fila["original"].items() if k != "CODPAR"
                        }} for fila in respuesta[campo]
                    ]
        return respuesta

    class Meta:
        model = models.Importacion
        fields = ["id", "tipo", "version", "estado", "resumen", "filas", "creado", "columnas"]

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_columnas(self, obj):
        if obj.version == 3:
            from .ostel_prevalidacion import COLUMNAS
            return list(COLUMNAS)
        from .importaciones import encabezados
        return list(encabezados(obj.tipo, obj.version))


class ConfirmarImportacionSerializer(serializers.Serializer):
    importacion = serializers.IntegerField(min_value=1)
    revisiones_duplicados = serializers.DictField(child=serializers.CharField(max_length=255), required=False)
    revisiones_cobertura = serializers.DictField(child=serializers.CharField(max_length=255), required=False)
    modo_respuesta = serializers.ChoiceField(choices=["completa", "cambios"], default="completa")
    huella_lote = serializers.RegexField(regex=r"^[0-9a-f]{64}$", required=False)
    # Obligatorio para el padrón mensual de OSTEL (contrato 4); queda en el historial.
    motivo = serializers.CharField(max_length=255, required=False, allow_blank=True, trim_whitespace=True)


class ImportacionRespuestaCompletaSerializer(ImportacionSerializer):
    filas = serializers.JSONField(read_only=True)
    # La respuesta tradicional no incluye estos campos. No declararlos read_only:
    # drf-spectacular marcaría como obligatorios aun con required=False.
    modo_respuesta = serializers.ChoiceField(choices=["completa"], required=False)
    huella_lote = serializers.CharField(required=False)

    class Meta(ImportacionSerializer.Meta):
        fields = [*ImportacionSerializer.Meta.fields, "modo_respuesta", "huella_lote"]


class ImportacionCambiosSerializer(ImportacionSerializer):
    modo_respuesta = serializers.ChoiceField(choices=["cambios"], read_only=True)
    huella_lote = serializers.CharField(read_only=True)
    base_huella = serializers.CharField(read_only=True)
    filas_cambiadas = serializers.JSONField(read_only=True)

    class Meta(ImportacionSerializer.Meta):
        fields = ["id", "tipo", "version", "estado", "resumen", "creado", "columnas",
                  "modo_respuesta", "huella_lote", "base_huella", "filas_cambiadas"]


class ReservaSerializer(serializers.ModelSerializer):
    distribucion = serializers.SerializerMethodField()
    uso_autorizacion = serializers.SerializerMethodField()
    antigua = serializers.SerializerMethodField()
    prestacion_nombre = serializers.CharField(source="prestacion.nombre")
    caso_titulo = serializers.SerializerMethodField()
    puede_liberar = serializers.SerializerMethodField()
    puede_resolver = serializers.SerializerMethodField()
    puede_completar = serializers.SerializerMethodField()
    puede_completar_arancel = serializers.SerializerMethodField()
    paciente_documento = serializers.SerializerMethodField()

    class Meta:
        model = models.ReservaCobertura
        fields = ["id", "caso", "caso_titulo", "prestacion", "prestacion_nombre", "fecha", "cantidad", "cubiertas", "estado", "evaluacion", "aceptacion", "discrepancia", "creado", "antigua", "puede_liberar", "puede_resolver", "puede_completar", "puede_completar_arancel", "paciente_documento", "distribucion", "uso_autorizacion"]

    def get_uso_autorizacion(self, obj) -> dict | None:
        uso = getattr(obj, "uso_autorizacion", None)
        return {"solicitud": uso.solicitud_id, "estado": uso.estado, "cantidad": uso.cantidad, "hecho": uso.hecho_id} if uso else None

    def get_puede_completar_arancel(self, obj) -> bool:
        from apps.finanzas.permisos import tiene_concesion_financiera
        request = self.context.get("request")
        return bool(self.get_puede_completar(obj) and tiene_concesion_financiera(request.user, "configurar_cobros", obj.caso.institucion_id, sensible=obj.evaluacion.get("sensible", True)))

    def get_paciente_documento(self, obj) -> str:
        ciudadano = obj.hecho.ciudadano if obj.hecho_id else obj.caso.ciudadano
        return ciudadano.documento if ciudadano else ""

    def get_puede_completar(self, obj) -> bool:
        from apps.finanzas.permisos import tiene_concesion_financiera
        request = self.context.get("request")
        distribucion = getattr(obj, "distribucion", None)
        return bool(request and distribucion and distribucion.estado in ["arancel_pendiente", "evaluacion_pendiente"] and tiene_concesion_financiera(request.user, "resolver_cobertura", obj.caso.institucion_id, obj.hecho.area_origen_id, sensible=obj.evaluacion.get("sensible", True)))

    def get_caso_titulo(self, obj) -> str:
        return f"Caso {obj.caso_id}"

    def get_puede_liberar(self, obj) -> bool:
        from django.core.exceptions import PermissionDenied
        from .permisos import requerir_caso
        request = self.context.get("request")
        if not request or obj.estado != "reservada":
            return False
        try:
            requerir_caso(request.user, obj.caso, certificar=True)
        except PermissionDenied:
            return False
        return True

    def get_puede_resolver(self, obj) -> bool:
        from apps.finanzas.permisos import tiene_concesion_financiera
        request = self.context.get("request")
        distribucion = getattr(obj, "distribucion", None)
        return bool(request and distribucion and distribucion.estado in ("pendiente", "autorizacion_pendiente") and tiene_concesion_financiera(request.user, "resolver_cobertura", obj.caso.institucion_id, obj.hecho.area_origen_id, sensible=obj.evaluacion.get("sensible", True)))

    def get_antigua(self, obj) -> bool:
        from datetime import timedelta
        from django.utils import timezone
        dias = models.ConfiguracionHospital.objects.filter(institucion=obj.caso.institucion).values_list("dias_reserva_antigua", flat=True).first() or 7
        return obj.estado == "reservada" and obj.creado <= timezone.now()-timedelta(days=dias)

    def get_distribucion(self, obj) -> dict | None:
        distribucion = getattr(obj, "distribucion", None)
        if not distribucion:
            return None
        return {"id": distribucion.pk, "estado": distribucion.estado, "importe_financiador": str(distribucion.importe_financiador), "importe_paciente": str(distribucion.importe_paciente), "obligacion_financiador": distribucion.obligacion_financiador_id, "obligacion_paciente": distribucion.obligacion_paciente_id}
