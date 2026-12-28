"""Creación del pedido de Compras al aprobar una autorización (en un paso o al cerrar, #389)."""
from contextlib import contextmanager
import logging
from uuid import uuid4

from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone
from rest_framework import serializers
from rest_framework.response import Response

from apps.common import _sha256_archivo, _tipo_archivo, _validar_archivo_clinico
from apps.simulacion.contexto import autor_real
from . import models as m
from .permisos import puede_consultar_prescripciones

log = logging.getLogger(__name__)


class PeriodoCompraSerializer(serializers.Serializer):
    fecha_retiro = serializers.DateField()
    cantidad = serializers.IntegerField(min_value=1, max_value=100000)


class PedidoCompraSerializer(serializers.Serializer):
    tipo_producto = serializers.ChoiceField(choices=m.TipoProductoCompra.choices)
    droga = serializers.CharField(max_length=160, required=False, allow_blank=True, default="")
    nombre_comercial = serializers.CharField(max_length=160, required=False, allow_blank=True, default="")
    descripcion_tecnica = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
    tiene_recupero = serializers.BooleanField()
    resolucion_recupero = serializers.CharField(max_length=160, required=False, allow_blank=True, default="")
    cuir = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    matricula_numero = serializers.CharField(max_length=40)
    matricula_tipo = serializers.ChoiceField(choices=["nacional", "provincial"])
    matricula_provincia = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    diagnostico_sistema = serializers.ChoiceField(choices=["CIE-10", "SNOMED CT"], required=False, allow_blank=True, default="")
    diagnostico_codigo = serializers.CharField(max_length=40, required=False, allow_blank=True, default="")
    diagnostico_descripcion = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    urgente = serializers.BooleanField(required=False, default=False)
    amparo_limite = serializers.DateField(required=False, allow_null=True, default=None)
    requiere_gerencia = serializers.BooleanField(required=False, default=False)
    periodos = PeriodoCompraSerializer(required=False, many=True, allow_empty=False, max_length=60)


def validar_pdf(archivo):
    if _tipo_archivo(archivo) != "application/pdf":
        raise serializers.ValidationError("Adjuntá un PDF.")
    validacion = _validar_archivo_clinico(archivo, archivo.name)
    if isinstance(validacion, Response):
        raise serializers.ValidationError(str(validacion.data["detail"]))
    return archivo


class ArchivosCompra:
    def __init__(self, archivos):
        self.archivos = archivos
        self.guardados = []
        self.huella = {campo: _sha256_archivo(archivo) for campo, archivo in archivos.items()}

    def guardar(self):
        from .prescripciones_autorizacion import almacenamiento
        if not self.archivos:
            return {}
        storage = almacenamiento()
        rutas = {}
        for campo, archivo in self.archivos.items():
            archivo.seek(0)
            ruta = storage.save(f"compras/{uuid4().hex}.pdf", archivo)
            self.guardados.append((storage, ruta))
            rutas[campo] = ruta
        return rutas

    def limpiar(self):
        for storage, ruta in self.guardados:
            try:
                storage.delete(ruta)
            except Exception:
                log.error("No se pudo limpiar un PDF de Compras de una operación fallida.")


@contextmanager
def archivos_compra(archivos):
    carga = ArchivosCompra(archivos)
    try:
        yield carga
    except Exception:
        carga.limpiar()
        raise


def validar_pedido(obj, usuario, datos, archivos, desde, hasta, cantidad):
    if not puede_consultar_prescripciones(usuario, obj.financiador_id):
        raise PermissionDenied("La aprobación de un pedido de compra requiere designación de Auditoría Médica.")
    entrada = PedidoCompraSerializer(data=datos)
    if not entrada.is_valid():
        raise ValidationError({"compra": str(entrada.errors)})
    validado = dict(entrada.validated_data)
    periodos = validado.pop("periodos", [{"fecha_retiro": desde, "cantidad": cantidad}])
    tipo = validado["tipo_producto"]
    clasificado = obj.comun.tipo_producto_compra
    if clasificado and tipo != clasificado:
        raise ValidationError("El producto debe coincidir con el tipo configurado para la prestación.")
    if tipo == m.TipoProductoCompra.MEDICAMENTO:
        if not validado["droga"] or not validado["nombre_comercial"]:
            raise ValidationError("Indicá la droga y el nombre comercial del medicamento.")
        validado["descripcion_tecnica"] = ""
    else:
        if not validado["descripcion_tecnica"]:
            raise ValidationError("Indicá la descripción técnica del producto.")
        validado["droga"] = validado["nombre_comercial"] = ""
    if validado["tiene_recupero"] and not validado["resolucion_recupero"]:
        raise ValidationError("Indicá la resolución aplicada al recupero.")
    if not validado["tiene_recupero"]:
        validado["resolucion_recupero"] = ""
    if validado["matricula_tipo"] == "provincial" and not validado["matricula_provincia"]:
        raise ValidationError("Indicá la provincia de la matrícula.")
    if validado["diagnostico_codigo"] and not validado["diagnostico_sistema"]:
        raise ValidationError("Elegí el sistema de codificación del diagnóstico.")
    if validado["diagnostico_sistema"] and not validado["diagnostico_codigo"]:
        raise ValidationError("Ingresá el código de diagnóstico.")
    if obj.amparo_limite:
        if "oficio_ruta" in archivos or validado["amparo_limite"] not in (None, obj.amparo_limite):
            raise ValidationError("El oficio y la fecha límite ya se registraron al recibir la solicitud.")
        validado["amparo_limite"] = obj.amparo_limite
    elif bool(validado["amparo_limite"]) != ("oficio_ruta" in archivos):
        raise ValidationError("El amparo requiere fecha límite y oficio en PDF.")
    if not validado["cuir"] and "receta_papel_ruta" not in archivos:
        existe_pdf = m.PrescripcionAutorizacion.objects.filter(solicitud=obj, content_type="application/pdf").exists()
        if not existe_pdf:
            raise ValidationError("Indicá el CUIR de la receta electrónica o adjuntá la receta en PDF.")
    fechas = [p["fecha_retiro"] for p in periodos]
    if fechas != sorted(set(fechas)) or any(not desde <= fecha <= hasta for fecha in fechas):
        raise ValidationError("Ingresá fechas de retiro diferentes, en orden y dentro de la vigencia.")
    if sum(p["cantidad"] for p in periodos) != cantidad:
        raise ValidationError("Las cantidades de los períodos deben sumar la cantidad autorizada.")
    return validado, periodos


def crear_casos(obj, usuario, pedido, periodos, carga=None, rutas=None):
    pedido = dict(pedido)
    requiere_gerencia = pedido.pop("requiere_gerencia", False)
    rutas = dict(rutas) if rutas is not None else (carga.guardar() if carga else {})
    if obj.amparo_oficio_ruta:
        rutas["oficio_ruta"] = obj.amparo_oficio_ruta
    pedido = m.PedidoCompraAutorizado.objects.create(
        solicitud=obj, **{**pedido, "urgente": obj.urgente or pedido["urgente"]}, **rutas,
    )
    for numero, periodo in enumerate(periodos, 1):
        caso = m.CasoCompra.objects.create(pedido=pedido, periodo=numero, requiere_gerencia=requiere_gerencia, **periodo)
        registrar_evento(caso, usuario, "")
        if pedido.tiene_recupero:
            m.LegajoSurge.objects.create(caso=caso, cronico=len(periodos) > 1)


def pedido_para_dictamen(pedido, periodos, carga):
    """Pedido validado de Auditoría Médica, en JSON, para crear los casos al cerrar (#389).

    Los PDF se guardan ahora: la clave de reintento ya fija sus huellas y el cierre
    sólo necesita sus rutas.
    """
    return {
        "pedido": {campo: valor.isoformat() if hasattr(valor, "isoformat") else valor for campo, valor in pedido.items()},
        "periodos": [{"fecha_retiro": p["fecha_retiro"].isoformat(), "cantidad": p["cantidad"]} for p in periodos],
        "rutas": carga.guardar() if carga else {},
    }


def crear_casos_dictaminados(obj, usuario, compra):
    """Cierre administrativo de un medicamento, prótesis u órtesis autorizado (#389, R18)."""
    from datetime import date
    pedido = dict(compra["pedido"])
    if pedido.get("amparo_limite"):
        pedido["amparo_limite"] = date.fromisoformat(pedido["amparo_limite"])
    periodos = [{"fecha_retiro": date.fromisoformat(p["fecha_retiro"]), "cantidad": p["cantidad"]} for p in compra["periodos"]]
    crear_casos(obj, usuario, pedido, periodos, rutas=compra.get("rutas", {}))


def registrar_evento(caso, usuario, anterior, motivo="", *, accion=""):
    return m.EventoCasoCompra.objects.create(
        caso=caso, usuario=autor_real(usuario), anterior=anterior, nuevo=caso.estado, motivo=motivo, accion=accion,
    )


def dias_amparo(pedido):
    return (pedido.amparo_limite - timezone.localdate()).days if pedido.amparo_limite else None
