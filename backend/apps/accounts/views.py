from django.db import transaction
from django.db.models import Q
from apps.simulacion.perfiles import DOMINIO, es_cuenta_referencia
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.common import (
    BaseModelViewSet,
    _coerce,
    capacidades_por_institucion_de,
    roles_por_institucion_de,
    tiene_capacidad,
)

from .models import LegajoProfesional, Membresia, Usuario
from .credenciales import bloquear_destino_email, exigir_configuracion_correo, invitar_usuario, solicitar_recuperacion
from .serializers import (
    LegajoProfesionalSerializer,
    MembresiaSerializer,
    UsuarioSerializer,
    validar_rol_asignable,
)


class UsuarioViewSet(BaseModelViewSet):
    """
    Padrón de personas. **No es un directorio global**: cada institución ve sólo
    a las suyas.

    `Usuario` no tiene FK a institución (la pertenencia vive en `Membresia`), así
    que el scope no lo puede dar `institucion_path` y se arma acá a mano. Sin
    esto, el admin del Hospital A veía nombre y email del padrón completo de la
    plataforma —incluido el del Hospital B— y podía asignar a un área a alguien
    de otra institución. Un centro recién creado mostraba un desplegable lleno de
    gente ajena, que es lo que hizo aparecer el problema.

    El super admin de plataforma sí ve todo: administra el directorio en I-Core Salud
    Plataforma, que es donde se dan de alta las instituciones y sus admins.
    """

    queryset = Usuario.objects.all()
    serializer_class = UsuarioSerializer
    capacidad_requerida = ("config_institucional", "gobierno_plataforma")
    # `is_superuser` se filtra en el servidor porque el directorio lista sólo
    # candidatos a admin de institución. Excluirlos en el cliente descontaba de la
    # página ya paginada: el total quedaba mal y podían faltar usuarios reales.
    filter_fields = ("is_active", "is_staff", "is_superuser")
    search_fields = ["email", "nombre", "apellido"]
    ordering_fields = ["apellido", "nombre", "creado", "email"]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.method not in ("GET", "HEAD", "OPTIONS") and (
            getattr(request, "simulacion", None) is not None or es_cuenta_referencia(request.user)
        ):
            raise PermissionDenied("La identidad se administra fuera de una simulación.")

    def get_throttles(self):
        if self.action in ("create", "iniciar_recuperacion"):
            from .auth_views import limites_institucionales

            # Las acciones de detalle autorizan al resolver el objeto scopeado.
            destino = self.get_object().email if self.action == "iniciar_recuperacion" else None
            exigir_configuracion_correo()
            return limites_institucionales(destino=destino)
        return super().get_throttles()

    @staticmethod
    def _guardar_identidad_invitada(serializer):
        email = serializer.validated_data["email"]
        bloquear_destino_email(email)
        if Usuario.objects.filter(email__iexact=email).exists():
            raise ValidationError({"email": ["Ya existe una cuenta con ese email."]})
        return serializer.save()

    def _alcance_global(self):
        return self.request.user.is_superuser or tiene_capacidad(self.request.user, "gobierno_plataforma")

    def _instituciones_administradas(self):
        return [int(inst) for inst, caps in capacidades_por_institucion_de(self.request.user).items()
                if inst != "global" and "config_institucional" in caps]

    def get_queryset(self):
        qs = super().get_queryset()
        qs = qs.exclude(Q(email__iendswith=f"@{DOMINIO}") | Q(cuenta_referencia__isnull=False))
        user = self.request.user

        # `?institucion=<id>`: el padrón de esa institución (quien tenga allí una
        # membresía activa). Es lo que necesita cualquier selector de personas de
        # una pantalla de institución.
        inst = (self.request.query_params.get("institucion") or "").strip()
        rol = (self.request.query_params.get("rol") or "").strip()
        area = (self.request.query_params.get("areas") or "").strip()
        if inst.isdigit() and (not area or area.isdigit()):
            # Rol y área deben pertenecer a la MISMA membresía activa de esta
            # institución. Encadenar filtros permitiría combinar roles o áreas
            # de membresías distintas de una misma persona.
            membresia = {"membresias__institucion_id": int(inst), "membresias__activo": True}
            if rol:
                membresia["membresias__rol"] = rol
            if area:
                membresia["membresias__areas"] = int(area)
            qs = qs.filter(**membresia)
        elif rol or area:
            # Un filtro de membresía sin institución válida no puede ampliar el padrón.
            return qs.none()

        if user.is_authenticated and not user.is_superuser and not tiene_capacidad(user, "gobierno_plataforma"):
            # Decisión del dueño (tramo 4b, AUD-039 P2): "Solo administradores ven
            # la lista completa". El padrón de una institución lo lee quien la
            # administra (`config_institucional` ahí); el resto, sólo su propia
            # ficha. Uno mismo entra siempre: si no, quien no tiene membresía
            # activa no podría ni leer su propia ficha. Los selectores de personas
            # (áreas, legajos, directorio) son todos pantallas de administración.
            qs = qs.filter(
                Q(membresias__institucion_id__in=self._instituciones_administradas(),
                  membresias__activo=True)
                | Q(pk=user.pk)
            )

        if self.action in ("update", "partial_update", "destroy", "iniciar_recuperacion") and not self._alcance_global():
            qs = qs.filter(membresias__institucion_id__in=self._instituciones_administradas(),
                           membresias__activo=True)

        if self.request.query_params.get("con_matricula") == "true":
            qs = qs.filter(legajo__isnull=False).exclude(legajo__matricula="")

        # Las membresías son varias por persona: sin esto, quien tiene dos roles
        # sale repetido en la lista y descuadra el total de la paginación.
        return qs.distinct()

    def perform_create(self, serializer):
        """Crea la persona y, en el mismo commit, su membresía.

        Una persona sin membresía no pertenece a ninguna institución: con el
        padrón ya acotado, quien la creó no la vuelve a ver ni puede asignarle
        acceso. Era un callejón sin salida, así que el alta desde una institución
        exige decir en qué institución entra y con qué rol.
        """
        user = self.request.user
        datos = self.request.data
        inst = (str(datos.get("institucion") or "")).strip()
        rol = str(datos.get("rol") or Membresia.Rol.ADMINISTRATIVO).strip()

        if inst and not inst.isdigit():
            raise ValidationError({"institucion": ["Indicá una institución válida."]})
        if not inst:
            if self._alcance_global():
                with transaction.atomic():
                    usuario = self._guardar_identidad_invitada(serializer)
                    invitar_usuario(usuario, actor=user)
                return
            propias = self._instituciones_administradas()
            if len(propias) != 1:
                raise ValidationError({"institucion": ["Indicá en qué institución entra la persona."]})
            inst_id = propias[0]
        else:
            inst_id = int(inst)
            if (
                not user.is_superuser
                and not tiene_capacidad(user, "gobierno_plataforma")
                and inst_id not in self._instituciones_administradas()
            ):
                raise ValidationError({"institucion": ["No podés dar de alta personas en esa institución."]})

        if rol not in Membresia.Rol.values:
            raise ValidationError({"rol": [f"Rol inválido: {rol}."]})
        validar_rol_asignable(rol, user)

        from apps.instituciones.models import Institucion

        institucion = Institucion.objects.filter(pk=inst_id).first()
        if institucion is None:
            raise ValidationError({"institucion": ["La institución no existe."]})

        with transaction.atomic():
            usuario = self._guardar_identidad_invitada(serializer)
            Membresia.objects.create(usuario=usuario, institucion_id=inst_id, rol=rol)
            invitar_usuario(usuario, actor=user, institucion=institucion)

    def perform_update(self, serializer):
        """Nombre y apellido de una cuenta compartida son de su titular (#172).

        Si la persona tiene una pertenencia activa en otra institución (o una
        global), un admin institucional no cambia su identidad visible para
        todas. Sí el titular, el superusuario y el gobierno de plataforma.
        """
        usuario = serializer.instance
        cambios = [campo for campo in ("nombre", "apellido")
                   if campo in serializer.validated_data
                   and serializer.validated_data[campo] != getattr(usuario, campo)]
        if cambios and usuario.pk != self.request.user.pk and not self._alcance_global():
            compartida = usuario.membresias.filter(activo=True).exclude(
                institucion_id__in=self._instituciones_administradas(),
            ).exists()
            if compartida:
                raise PermissionDenied(
                    "La persona también pertenece a otra institución: su nombre y apellido "
                    "los cambia el titular o el gobierno de plataforma."
                )
        serializer.save()

    def perform_destroy(self, instance):
        if not self._alcance_global():
            raise PermissionDenied("La baja institucional se realiza sobre la membresía, no sobre la identidad global.")
        super().perform_destroy(instance)

    @action(detail=True, methods=["post"], url_path="iniciar-recuperacion")
    def iniciar_recuperacion(self, request, pk=None):
        usuario = self.get_object()
        if request.data:
            raise ValidationError({"detail": "La recuperación no admite cambiar el destinatario ni las credenciales."})
        from apps.instituciones.models import Institucion

        instituciones = usuario.membresias.filter(activo=True, institucion__isnull=False)
        if not self._alcance_global():
            instituciones = instituciones.filter(institucion_id__in=self._instituciones_administradas())
        inst_id = instituciones.order_by("institucion_id").values_list("institucion_id", flat=True).first()
        institucion = Institucion.objects.filter(pk=inst_id).first() if inst_id else None
        solicitar_recuperacion(usuario, actor=request.user, institucion=institucion)
        return Response({"detail": "Se solicitó la recuperación de acceso para el titular."}, status=202)

    @action(detail=False, methods=["get"])
    def me(self, request):
        """Datos del usuario autenticado.

        Durante una simulación son los de la cuenta de referencia, que es con la
        que el frontend arma menús y rutas; `simulacion` dice quién la usa.
        """
        data = self.get_serializer(request.user).data
        sesion = getattr(request, "simulacion", None)
        if sesion is not None:
            from apps.simulacion.perfiles import datos_de_sesion
            data["simulacion"] = datos_de_sesion(sesion)
        data["roles_por_institucion"] = roles_por_institucion_de(request.user)
        data["capacidades_por_institucion"] = capacidades_por_institucion_de(request.user)
        from apps.surge.permisos import puede_configurar_surge
        data["puede_configurar_surge"] = sesion is None and puede_configurar_surge(request.user)
        from apps.financiadores.models import MembresiaFinanciador
        data["financiadores"] = [
            {"id": m.financiador_id, "nombre": m.financiador.nombre, "rol": m.rol,
             **({"perfil_surge": m.perfil_surge} if m.perfil_surge else {})}
            for m in MembresiaFinanciador.objects.filter(usuario=request.user, activo=True, financiador__activo=True).select_related("financiador")
        ]
        return Response(data)

    @action(detail=True, methods=["get"])
    def legajo(self, request, pk=None):
        """Dashboard del legajo profesional: métricas + actividad reciente."""
        from apps.casos.models import Caso, EventoCaso

        institucion = (request.query_params.get("institucion") or "").strip()
        if institucion and not institucion.isdigit():
            raise ValidationError({"institucion": ["Indicá una institución válida."]})
        alcance_global = request.user.is_superuser or tiene_capacidad(request.user, "gobierno_plataforma")
        propias = (
            [inst for inst in self.instituciones_del_usuario()
             if tiene_capacidad(request.user, "config_institucional", inst)]
            if not alcance_global else []
        )
        if institucion and not alcance_global and int(institucion) not in propias:
            raise PermissionDenied("No podés consultar el legajo de esa institución.")
        if not institucion and not alcance_global and not propias:
            raise PermissionDenied("El legajo requiere administración institucional.")

        user = self.get_object()
        if not alcance_global and not user.membresias.filter(
            institucion_id__in=propias, activo=True,
        ).exists():
            raise PermissionDenied("La persona no pertenece a una institución que administrás.")
        casos = Caso.objects.filter(asignado_a=user)
        eventos_qs = EventoCaso.objects.filter(autor=user)
        if institucion:
            casos = casos.filter(institucion_id=int(institucion))
            eventos_qs = eventos_qs.filter(caso__institucion_id=int(institucion))
        elif not alcance_global:
            casos = casos.filter(institucion_id__in=propias)
            eventos_qs = eventos_qs.filter(caso__institucion_id__in=propias)
        atendidos = casos.filter(estado__in=[Caso.Estado.ATENDIDO, Caso.Estado.CERRADO]).count()
        pacientes = casos.exclude(ciudadano=None).values("ciudadano").distinct().count()
        eventos_qs = eventos_qs.select_related("caso", "caso__ciudadano")
        atenciones = eventos_qs.filter(titulo__icontains="Atención").count()
        llamados_fila = eventos_qs.filter(titulo__icontains="Llamado desde la fila").count()
        recientes = list(eventos_qs.order_by("-fecha")[:10])
        actividad = [{
            "fecha": e.fecha,
            "paciente": (f"{e.caso.ciudadano.nombre} {e.caso.ciudadano.apellido}".strip()
                         if e.caso and e.caso.ciudadano_id else None),
            "accion": e.titulo,
            "caso": e.caso_id,
        } for e in recientes]
        legajo = getattr(user, "legajo", None)
        return Response({
            "usuario": {
                "id": user.id, "nombre": user.nombre_completo, "email": user.email,
                "especialidad": legajo.especialidad if legajo else "",
                "matricula": legajo.matricula if legajo else "",
            },
            "casos_atendidos": atendidos,
            "pacientes_vistos": pacientes,
            "atenciones": atenciones,
            "llamados_fila": llamados_fila,
            "ultima_actividad": recientes[0].fecha if recientes else None,
            "actividad": actividad,
        })


class MembresiaViewSet(BaseModelViewSet):
    queryset = Membresia.objects.select_related("usuario", "institucion").prefetch_related("areas")
    serializer_class = MembresiaSerializer
    capacidad_requerida = ("config_institucional", "gobierno_plataforma")
    institucion_path = "institucion"
    # `areas` filtra por la M2M: `?areas=3` devuelve el staff de esa área, que es
    # lo que necesita el selector de «reasignar» sin traerse todas las membresías.
    filter_fields = ("usuario", "institucion", "rol", "activo", "areas")
    search_fields = ("usuario__nombre", "usuario__apellido", "usuario__email")
    ordering_fields = ("usuario__apellido", "rol", "creado")

    def get_queryset(self):
        qs = self.queryset
        user = self.request.user
        # La cuenta efectiva necesita consultar sus propias áreas para operar.
        # Esa introspección de lectura no habilita la gestión de cuentas técnicas.
        propia = (self.action == "list" and es_cuenta_referencia(user)
                  and self.request.query_params.get("usuario") == str(user.pk))
        if propia:
            qs = qs.filter(usuario=user)
        else:
            qs = qs.exclude(Q(usuario__email__iendswith=f"@{DOMINIO}") | Q(usuario__cuenta_referencia__isnull=False))
        if user.is_authenticated and not user.is_superuser and not tiene_capacidad(user, "gobierno_plataforma"):
            qs = qs.filter(institucion__in=self.instituciones_del_usuario())
        for field in self.filter_fields:
            value = self.request.query_params.get(field)
            if value not in (None, ""):
                qs = qs.filter(**{field: _coerce(value)})
        return qs


class LegajoProfesionalViewSet(BaseModelViewSet):
    """
    El legajo va con la persona: mismo límite que el padrón.

    Trae especialidad y matrícula —dato profesional identificable— y es
    escribible. Sin scope, el admin de una institución podía leer y pisar la
    matrícula de un médico de otra.
    """

    queryset = LegajoProfesional.objects.select_related("usuario")
    serializer_class = LegajoProfesionalSerializer
    capacidad_requerida = "config_institucional"
    protege_lectura = True
    filter_fields = ("usuario",)

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if user.is_authenticated and not user.is_superuser:
            administradas = [inst for inst in self.instituciones_del_usuario()
                             if tiene_capacidad(user, "config_institucional", inst)]
            qs = qs.filter(usuario__membresias__institucion_id__in=administradas,
                           usuario__membresias__activo=True).distinct()
        return qs

    def perform_create(self, serializer):
        self._verificar_persona(serializer)
        self._exigir_todas_sus_instituciones(serializer.validated_data.get("usuario"))
        serializer.save()

    def perform_update(self, serializer):
        # El objeto ya está acotado por el queryset, pero `usuario` es escribible:
        # sin este chequeo se podía mover el legajo a una persona de otro centro.
        self._verificar_persona(serializer)
        self._exigir_todas_sus_instituciones(serializer.instance.usuario)
        self._exigir_todas_sus_instituciones(serializer.validated_data.get("usuario"))
        serializer.save()

    def perform_destroy(self, instance):
        self._exigir_todas_sus_instituciones(instance.usuario)
        instance.delete()

    def _exigir_todas_sus_instituciones(self, persona):
        """El legajo de una persona compartida lo edita el superusuario o quien
        administra TODAS sus instituciones (tramo 4b, AUD-039 P3).

        Decisión del dueño: "Solo puede editarlo un superusuario o ambas
        instituciones". Matrícula y especialidad son de la persona, no de una
        institución: el admin de A solo no las cambia para B. «Ambas
        instituciones» se lee como: quien edita tiene `config_institucional` en
        cada institución donde la persona tiene una membresía activa (una
        membresía global también cuenta como «otra»). El gobierno de plataforma
        también puede, igual que con nombre y apellido.
        """
        user = self.request.user
        if persona is None or user.is_superuser or tiene_capacidad(user, "gobierno_plataforma"):
            return
        administradas = {inst for inst in self.instituciones_del_usuario()
                         if tiene_capacidad(user, "config_institucional", inst)}
        otras = persona.membresias.filter(activo=True).exclude(institucion_id__in=administradas)
        if otras.exists():
            raise PermissionDenied(
                "La persona también pertenece a otra institución: su matrícula y especialidad "
                "las cambia el superusuario o quien administra todas sus instituciones."
            )

    def _verificar_persona(self, serializer):
        user = self.request.user
        usuario = serializer.validated_data.get("usuario")
        if not usuario or user.is_superuser:
            return
        propias = {inst for inst in self.instituciones_del_usuario()
                   if tiene_capacidad(user, "config_institucional", inst)}
        suyas = set(usuario.membresias.filter(activo=True).values_list("institucion_id", flat=True))
        if not propias & suyas:
            raise ValidationError({"usuario": ["Esa persona no pertenece a tu institución."]})
