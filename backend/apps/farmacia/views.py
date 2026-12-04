from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, PermissionDenied
from rest_framework.response import Response

from apps.casos.models import Caso
from apps.common import BaseModelViewSet, capacidades_de, instituciones_sin_identificar, sin_filas_sin_identificar
from apps.instituciones.models import Institucion

from . import motor, operaciones
from .models import Deposito, Existencia, Insumo, Lote, Movimiento, Pedido
from .serializers import (
    DepositoSerializer, ExistenciaSerializer, InsumoSerializer, LoteSerializer,
    MovimientoSerializer, PedidoSerializer,
)


class DatoInvalido(APIException):
    """Un id del cuerpo que no resuelve. 400 con el texto, no un 500 ni un 201."""

    status_code = status.HTTP_400_BAD_REQUEST


class PedidoNoEliminable(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "Los pedidos se conservan. Para cerrar el saldo pendiente, rechazá el pedido."


# Ruta ORM de cada modelo hacia su institución. Los ids que llegan en el cuerpo se
# resuelven contra ella: el queryset del viewset scopea la LECTURA, pero estas
# acciones traían los objetos con un `filter(pk=...)` pelado, y con eso alguien de
# un hospital podía mover el stock de otro mandando los ids.
_RUTA_INSTITUCION = {
    Caso: "institucion_id",
    Deposito: "institucion_id",
    Institucion: "id",
    Insumo: "institucion_id",
    Lote: "insumo__institucion_id",
}


def _instituciones(user):
    """Las instituciones donde el usuario actúa. None = superusuario, ve todas."""
    if user.is_superuser:
        return None
    return list(user.membresias.filter(activo=True).values_list("institucion_id", flat=True))


def _obj(modelo, valor, instituciones=None, nombre=""):
    """
    El objeto de ese id, o None si no vino ninguno.

    Un id que vino y no resuelve corta con 400 en vez de devolver None: son cosas
    distintas y confundirlas hacía que un consumo con un caso inexistente se
    registrara con 201 y sin paciente —la imputación al paciente se perdía sin
    que nadie se enterara hasta el día del retiro de lote—, y que un lote
    inventado se descontara por FEFO de otra partida.
    """
    if valor in (None, ""):
        return None
    qs = modelo.objects.all()
    if instituciones is not None:
        qs = qs.filter(**{f"{_RUTA_INSTITUCION[modelo]}__in": instituciones})
    try:
        obj = qs.filter(pk=valor).first()
    except (ValidationError, TypeError, ValueError):
        # Un id no numérico reventaba con un 500; es un pedido mal armado.
        obj = None
    if obj is None:
        raise DatoInvalido(
            f"No existe {nombre or modelo._meta.verbose_name} con id «{valor}» "
            f"en tu institución."
        )
    return obj


class InsumoViewSet(BaseModelViewSet):
    """
    Catálogo de la institución: sólo lo que realmente se usa. Un catálogo
    enorme sin stock hace que buscar sea inútil.
    """

    queryset = Insumo.objects.all()
    serializer_class = InsumoSerializer
    capacidad_requerida = "config_institucional"
    institucion_path = "institucion"
    filter_fields = ("institucion", "tipo", "activo", "controlado")
    search_fields = ("nombre", "generico", "codigo")
    ordering_fields = ("nombre", "stock_minimo")
    nombre_csv = "insumos"
    columnas_csv = [
        ("codigo", "Código"),
        ("nombre", "Insumo"),
        ("generico", "Genérico"),
        ("presentacion", "Presentación"),
        ("tipo_display", "Tipo"),
        ("unidad", "Unidad"),
        ("stock_minimo", "Mínimo"),
        ("total", "Stock total"),
    ]

    def get_queryset(self):
        return super().get_queryset().select_related("costo_promedio").annotate(total=Sum("existencias__cantidad"))


class DepositoViewSet(BaseModelViewSet):
    queryset = Deposito.objects.select_related("area")
    serializer_class = DepositoSerializer
    capacidad_requerida = "config_institucional"
    institucion_path = "institucion"
    filter_fields = ("institucion", "area", "central", "activo")


    def perform_destroy(self, instance):
        try:
            with transaction.atomic():
                deposito = get_object_or_404(Deposito.objects.select_for_update(), pk=instance.pk)
                deposito.delete()
        except ProtectedError:
            error = APIException("El depósito tiene pedidos o movimientos protegidos y debe conservarse.")
            error.status_code = status.HTTP_409_CONFLICT
            raise error from None


class LoteViewSet(BaseModelViewSet):
    """Las partidas. Se cargan al recibir mercadería, así que es `trabajo`."""

    queryset = Lote.objects.select_related("insumo")
    serializer_class = LoteSerializer
    capacidad_requerida = "farmacia_stock"
    institucion_path = "insumo__institucion"
    filter_fields = ("insumo", "insumo__institucion")
    search_fields = ("numero",)


class ExistenciaViewSet(BaseModelViewSet):
    """
    El stock. Sólo lectura: se mueve con los movimientos, y poder escribirlo
    rompería lo único que el módulo garantiza —que el número se explique por su
    historial—.
    """

    queryset = Existencia.objects.select_related("deposito", "insumo", "lote")
    serializer_class = ExistenciaSerializer
    capacidad_requerida = "farmacia_stock"
    institucion_path = "deposito__institucion"
    filter_fields = ("deposito", "deposito__institucion", "insumo", "lote")
    search_fields = ("insumo__nombre", "insumo__generico", "lote__numero")
    # `deposito__nombre` está para que la pantalla pueda pedir las filas
    # agrupables juntas: agrupa por (depósito, insumo) en el cliente y, si el
    # orden interpola depósitos, un mismo grupo queda partido entre dos páginas
    # y su total sale menor al real (y se pinta rojo sin faltar).
    ordering_fields = ("cantidad", "insumo__nombre", "deposito__nombre")
    http_method_names = ["get", "head", "options"]
    nombre_csv = "stock"
    columnas_csv = [
        ("insumo_nombre", "Insumo"),
        ("deposito_nombre", "Depósito"),
        ("lote_numero", "Lote"),
        ("vencimiento", "Vence"),
        ("cantidad", "Cantidad"),
        ("unidad", "Unidad"),
        ("stock_minimo", "Mínimo"),
    ]


class MovimientoViewSet(BaseModelViewSet):
    """
    El historial y la forma de operar el stock.

    Los movimientos no se crean por POST directo: cada tipo tiene su acción,
    porque cada uno mueve el stock de forma distinta y validarlo en el
    serializer duplicaría el motor.
    """

    queryset = Movimiento.objects.select_related(
        "insumo", "lote", "origen", "destino", "caso__ciudadano", "autor"
    )
    serializer_class = MovimientoSerializer
    capacidad_requerida = "farmacia_stock"
    institucion_path = "insumo__institucion"
    filter_fields = ("tipo", "insumo", "lote", "origen", "destino", "caso", "insumo__institucion")
    search_fields = ("insumo__nombre", "lote__numero", "motivo")
    ordering_fields = ("fecha", "cantidad")
    http_method_names = ["get", "head", "options", "post"]
    nombre_csv = "movimientos"
    columnas_csv = [
        ("fecha", "Fecha"),
        ("tipo_display", "Tipo"),
        ("insumo_nombre", "Insumo"),
        ("lote_numero", "Lote"),
        ("cantidad", "Cantidad"),
        ("origen_nombre", "Origen"),
        ("destino_nombre", "Destino"),
        ("paciente", "Paciente"),
        # El libro de controlados se arma con esta exportación: sin la columna
        # hay que ir insumo por insumo a ver cuál lo era.
        ("controlado", "Controlado"),
        ("motivo", "Motivo"),
        ("autor_nombre", "Registró"),
    ]

    def get_queryset(self):
        qs = super().get_queryset()
        dep = self.request.query_params.get("deposito")
        if dep and str(dep).isdigit():
            # «Los movimientos de este depósito» son los que entraron y los que
            # salieron; `origen` solo esconde las reposiciones que llegaron.
            # Filtrar acá y no en el navegador: sobre la página traída, elegir un
            # depósito mostraba «Sin movimientos» habiendo veinte más atrás.
            qs = qs.filter(Q(origen_id=dep) | Q(destino_id=dep))
        params = self.request.query_params
        if params.get("caso") not in (None, "") or params.get("search") not in (None, ""):
            # Ni el filtro por caso ni la búsqueda (que mira el motivo, texto
            # libre) sirven para sondear consumos donde se lee sin identificar.
            qs = sin_filas_sin_identificar(qs, self.request.user, "insumo__institucion")
        return qs

    def create(self, request, *args, **kwargs):
        return Response(
            {"detail": "Usá las acciones (`ingreso`, `consumo`, `transferencia`, "
                       "`ajuste`, `baja`): cada tipo mueve el stock distinto."},
            status=status.HTTP_405_METHOD_NOT_ALLOWED,
        )

    def _comun(self, request):
        insts = _instituciones(request.user)
        return (
            _obj(Insumo, request.data.get("insumo"), insts, "el insumo"),
            _obj(Lote, request.data.get("lote"), insts, "el lote"),
            (request.data.get("motivo") or "").strip(),
        )

    def _deposito(self, request, clave="deposito"):
        return _obj(Deposito, request.data.get(clave), _instituciones(request.user),
                    f"el depósito «{clave}»")

    def _autorizar(self, request, insumo, *depositos):
        """
        Capacidad del usuario EN la institución del insumo, y depósitos de esa
        misma institución.

        `check_object_permissions` no sirve para estas acciones: el
        `institucion_path` del viewset describe un Movimiento
        («insumo__institucion») y acá se le pasaba un Insumo, así que la ruta se
        cortaba, la institución salía None y el permiso degradaba a «¿tiene
        trabajo en algún lado?». Con eso una enfermera de un hospital movía el
        stock de otro y el hospital víctima sólo veía que el número no coincidía
        con el estante.
        """
        for d in depositos:
            if d is not None and d.institucion_id != insumo.institucion_id:
                raise PermissionDenied("El depósito y el insumo son de instituciones distintas.")
        if request.user.is_superuser:
            return
        if self.capacidad_requerida not in capacidades_de(request.user, insumo.institucion_id):
            raise PermissionDenied("No tenés permiso para mover el stock de esta institución.")

    def _cantidad(self, request, clave="cantidad"):
        try:
            return int(request.data.get(clave))
        except (TypeError, ValueError):
            return None

    def _operar(self, request, tipo, insumo, solicitud, mover):
        """Mueve stock una sola vez por clave de operación (#172, AUD-053)."""
        clave = operaciones.clave_de(request.data)

        def operar():
            movs = mover()
            if movs is None:
                return {"movimientos": [], "lista": False}
            lista = isinstance(movs, list)
            return {"movimientos": [m.pk for m in (movs if lista else [movs])], "lista": lista}

        try:
            resultado, repetida = operaciones.ejecutar(
                institucion_id=insumo.institucion_id, clave=clave, tipo=tipo,
                solicitud=solicitud, autor=request.user, operar=operar,
            )
        except motor.ErrorStock as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        if not resultado["movimientos"]:
            # No es un error: el recuento coincidió. Decirlo evita que la
            # pantalla muestre «listo» y la persona busque un movimiento que no
            # existe.
            respuesta = Response({"detail": "El recuento coincide con el sistema: no hubo ajuste."})
        else:
            movs = list(self.queryset.filter(pk__in=resultado["movimientos"]).order_by("pk"))
            datos = self.get_serializer(movs, many=True).data if resultado["lista"] else \
                self.get_serializer(movs[0]).data
            respuesta = Response(datos, status=status.HTTP_201_CREATED)
        if repetida:
            respuesta["X-Operacion-Repetida"] = "1"
        return respuesta

    @staticmethod
    def _solicitud(**campos):
        return {nombre: (valor.pk if hasattr(valor, "pk") else valor) for nombre, valor in campos.items()}

    @action(detail=False, methods=["post"])
    def ingreso(self, request):
        """Entra stock: {"deposito", "insumo", "cantidad", "lote", "motivo", "costo_unitario"?, "motivo_costo_cero"?}."""
        deposito = self._deposito(request)
        insumo, lote, motivo = self._comun(request)
        cantidad = self._cantidad(request)
        if not (deposito and insumo and cantidad):
            return Response({"detail": "Faltan depósito, insumo o cantidad."},
                            status=status.HTTP_400_BAD_REQUEST)
        self._autorizar(request, insumo, deposito)
        # Precio unitario opcional (#9). Va en la solicitud sólo si se informó,
        # para que un reintento con la clave y el mismo contenido siga siendo el mismo.
        costo = request.data.get("costo_unitario")
        motivo_cero = (request.data.get("motivo_costo_cero") or "").strip()
        extra = {}
        if costo not in (None, ""):
            extra = {"costo_unitario": str(costo).strip(), "motivo_costo_cero": motivo_cero}
        return self._operar(
            request, "ingreso", insumo,
            self._solicitud(deposito=deposito, insumo=insumo, lote=lote, cantidad=cantidad, motivo=motivo, **extra),
            lambda: motor.ingresar(deposito, insumo, cantidad, lote=lote, autor=request.user, motivo=motivo,
                                   costo_unitario=costo, motivo_costo_cero=motivo_cero),
        )

    @action(detail=False, methods=["post"])
    def consumo(self, request):
        """Se usó en un paciente: {"deposito", "insumo", "cantidad", "caso", "lote"}."""
        deposito = self._deposito(request)
        insumo, lote, motivo = self._comun(request)
        cantidad = self._cantidad(request)
        caso = _obj(Caso, request.data.get("caso"), _instituciones(request.user), "el caso")
        if not (deposito and insumo and cantidad):
            return Response({"detail": "Faltan depósito, insumo o cantidad."},
                            status=status.HTTP_400_BAD_REQUEST)
        self._autorizar(request, insumo, deposito)
        if caso is not None and caso.institucion_id != insumo.institucion_id:
            raise PermissionDenied("Ese caso es de otra institución.")
        return self._operar(
            request, "consumo", insumo,
            self._solicitud(deposito=deposito, insumo=insumo, lote=lote, cantidad=cantidad,
                            caso=caso, motivo=motivo),
            lambda: motor.consumir(deposito, insumo, cantidad, caso=caso, autor=request.user,
                                   lote=lote, motivo=motivo),
        )

    @action(detail=False, methods=["post"])
    def transferencia(self, request):
        """Mueve entre depósitos: {"origen", "destino", "insumo", "cantidad", "lote"}."""
        origen = self._deposito(request, "origen")
        destino = self._deposito(request, "destino")
        insumo, lote, motivo = self._comun(request)
        cantidad = self._cantidad(request)
        if not (origen and destino and insumo and cantidad):
            return Response({"detail": "Faltan origen, destino, insumo o cantidad."},
                            status=status.HTTP_400_BAD_REQUEST)
        self._autorizar(request, insumo, origen, destino)
        return self._operar(
            request, "transferencia", insumo,
            self._solicitud(origen=origen, destino=destino, insumo=insumo, lote=lote,
                            cantidad=cantidad, motivo=motivo),
            lambda: motor.transferir(origen, destino, insumo, cantidad, autor=request.user,
                                     lote=lote, motivo=motivo),
        )

    @action(detail=False, methods=["post"])
    def ajuste(self, request):
        """Inventario: {"deposito", "insumo", "contado", "lote", "motivo"}."""
        deposito = self._deposito(request)
        insumo, lote, motivo = self._comun(request)
        contado = self._cantidad(request, "contado")
        if not (deposito and insumo) or contado is None:
            return Response({"detail": "Faltan depósito, insumo o lo contado."},
                            status=status.HTTP_400_BAD_REQUEST)
        self._autorizar(request, insumo, deposito)
        return self._operar(
            request, "ajuste", insumo,
            self._solicitud(deposito=deposito, insumo=insumo, lote=lote, contado=contado, motivo=motivo),
            lambda: motor.ajustar(deposito, insumo, contado, lote=lote, autor=request.user, motivo=motivo),
        )

    @action(detail=False, methods=["post"])
    def baja(self, request):
        """Vencido, roto, extraviado: {"deposito", "insumo", "cantidad", "lote", "motivo"}."""
        deposito = self._deposito(request)
        insumo, lote, motivo = self._comun(request)
        cantidad = self._cantidad(request)
        if not (deposito and insumo and cantidad):
            return Response({"detail": "Faltan depósito, insumo o cantidad."},
                            status=status.HTTP_400_BAD_REQUEST)
        self._autorizar(request, insumo, deposito)
        return self._operar(
            request, "baja", insumo,
            self._solicitud(deposito=deposito, insumo=insumo, lote=lote, cantidad=cantidad, motivo=motivo),
            lambda: motor.dar_de_baja(deposito, insumo, cantidad, lote=lote, autor=request.user,
                                      motivo=motivo),
        )

    @action(detail=False, methods=["get"], url_path="trazar-lote")
    def trazar_lote(self, request):
        """
        A quién le tocó un lote: `?lote=<id>`.

        Es la respuesta a un retiro de ANMAT, y la razón por la que el consumo
        se imputa al caso.
        """
        lote = _obj(Lote, request.query_params.get("lote"), _instituciones(request.user), "el lote")
        if lote is None:
            return Response({"detail": "Falta el lote."}, status=status.HTTP_400_BAD_REQUEST)
        movs = motor.trazar_lote(lote)
        # Con sólo `reportes` en la institución del lote, el retiro se cuenta
        # sin nombrar a quién le tocó (AUD-039 P1).
        identifica = lote.insumo.institucion_id not in instituciones_sin_identificar(request.user)
        return Response({
            "identifica_paciente": identifica,
            "lote": {"id": lote.id, "numero": lote.numero, "insumo": str(lote.insumo),
                     "vencimiento": lote.vencimiento},
            "pacientes": [{
                "caso": m.caso_id if identifica else None,
                "paciente": f"{m.caso.ciudadano.nombre} {m.caso.ciudadano.apellido}".strip()
                if identifica and m.caso.ciudadano_id else None,
                "cantidad": m.cantidad,
                "fecha": m.fecha,
                "deposito": m.origen.nombre if m.origen_id else None,
            } for m in movs],
        })


class PedidoViewSet(BaseModelViewSet):
    queryset = Pedido.objects.select_related("origen", "destino").prefetch_related("lineas__insumo")
    serializer_class = PedidoSerializer
    capacidad_requerida = "farmacia_stock"
    institucion_path = "origen__institucion"
    filter_fields = ("origen", "destino", "estado", "urgente", "origen__institucion")
    ordering_fields = ("creado", "urgente")

    @transaction.atomic
    def perform_update(self, serializer):
        # El serializer validó una copia anterior al bloqueo. Guardar esa copia
        # completa puede restaurar el estado previo a una entrega concurrente.
        pedido = get_object_or_404(Pedido.objects.select_for_update(), pk=serializer.instance.pk)
        serializer.instance = pedido
        serializer.save()

    def perform_destroy(self, instance):
        # No existe un estado borrador: también se conserva el pedido pendiente.
        # Las limpiezas ORM privilegiadas de escenarios sintéticos son aparte.
        raise PedidoNoEliminable()

    @action(detail=True, methods=["post"])
    def preparar(self, request, pk=None):
        """
        Picking/preparacion: valida que el destino pueda cubrir lo pendiente y
        marca el pedido como listo para despacho. No mueve stock; eso lo hace
        `entregar`.
        """
        pedido = self.get_object()
        try:
            pedido = motor.preparar_pedido(pedido, autor=request.user)
        except motor.ErrorStock as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(pedido).data)

    @action(detail=True, methods=["post"])
    def entregar(self, request, pk=None):
        """
        Entrega: {"entregas": {"<linea_id>": cantidad}}.

        Se puede entregar de menos —es lo normal cuando falta stock— y lo que
        quedó sin cubrir queda visible en la línea.
        """
        pedido = self.get_object()
        entregas = request.data.get("entregas") or {}
        if not isinstance(entregas, dict):
            return Response({"detail": "`entregas` debe ser {línea: cantidad}."}, status=status.HTTP_400_BAD_REQUEST)
        clave = operaciones.clave_de(request.data)
        # Repetir la misma entrega con la misma clave no vuelve a mover stock
        # (#172, AUD-053); una entrega parcial nueva lleva una clave nueva.
        solicitud = {"pedido": pedido.pk, "entregas": {str(k): v for k, v in sorted(entregas.items(), key=lambda kv: str(kv[0]))}}
        try:
            _, repetida = operaciones.ejecutar(
                institucion_id=pedido.origen.institucion_id, clave=clave, tipo="entrega_pedido",
                solicitud=solicitud, autor=request.user,
                operar=lambda: {"pedido": motor.entregar_pedido(pedido, entregas, autor=request.user).pk},
            )
        except motor.ErrorStock as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        respuesta = Response(self.get_serializer(Pedido.objects.get(pk=pedido.pk)).data)
        if repetida:
            respuesta["X-Operacion-Repetida"] = "1"
        return respuesta

    @action(detail=True, methods=["post"])
    def rechazar(self, request, pk=None):
        pedido = self.get_object()
        try:
            pedido = motor.rechazar_pedido(
                pedido, motivo=request.data.get("motivo") or "", autor=request.user,
            )
        except motor.ErrorStock as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(pedido).data)

    @action(detail=False, methods=["get"])
    def alertas(self, request):
        """
        Lo que falta y lo que vence: `?institucion=<id>&deposito=<id>&dias=60`.

        Las dos juntas porque son la misma pregunta operativa —qué tengo que
        resolver hoy— y separarlas obliga a mirar dos pantallas.
        """
        insts = _instituciones(request.user)
        inst = _obj(Institucion, request.query_params.get("institucion"), insts, "la institución")
        if inst is None:
            inst = Institucion.objects.filter(
                id__in=request.user.membresias.filter(activo=True).values("institucion")
            ).first()
        if inst is None:
            return Response({"faltantes": [], "por_vencer": []})
        deposito = _obj(Deposito, request.query_params.get("deposito"), insts, "el depósito")
        try:
            dias = int(request.query_params.get("dias", 60))
        except ValueError:
            dias = 60

        faltantes = [{
            "deposito": f["deposito"].nombre,
            "deposito_id": f["deposito"].id,
            "insumo": str(f["insumo"]),
            "insumo_id": f["insumo"].id,
            "cantidad": f["cantidad"],
            # Lo vencido no cuenta como stock pero tampoco es lo mismo que no
            # tener: «0 de 20 · 59 vencidas» dice que hay algo que dar de baja.
            "vencida": f["vencida"],
            "minimo": f["insumo"].stock_minimo,
            "unidad": f["insumo"].unidad,
            "controlado": f["insumo"].controlado,
        } for f in motor.bajo_minimo(inst, deposito)]

        # Los ids no son decoración: lo único que hay que hacer con un lote
        # vencido es darlo de baja, y sin ellos el renglón no se puede enlazar a
        # esa acción. Sin eso hay que memorizar insumo, depósito y lote, ir a
        # Stock y buscarlos, que es la fricción por la que la ampolla vencida
        # sigue en el botiquín.
        vencen = [{
            "deposito": v["existencia"].deposito.nombre,
            "deposito_id": v["existencia"].deposito_id,
            "insumo": str(v["existencia"].insumo),
            "insumo_id": v["existencia"].insumo_id,
            "unidad": v["existencia"].insumo.unidad,
            "controlado": v["existencia"].insumo.controlado,
            "lote": v["existencia"].lote.numero,
            "lote_id": v["existencia"].lote_id,
            "vencimiento": v["existencia"].lote.vencimiento,
            "cantidad": v["existencia"].cantidad,
            "dias": v["dias"],
            "vencido": v["vencido"],
        } for v in motor.por_vencer(inst, dias=dias, deposito=deposito)]

        return Response({"faltantes": faltantes, "por_vencer": vencen})
