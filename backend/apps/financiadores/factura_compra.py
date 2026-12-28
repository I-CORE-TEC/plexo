"""Documentos, control de compra y pase a Tesorería."""
from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from . import entrega_compra, models as m
from .compras import registrar_evento
from .ordenes_compra import cambiar_estado, requerir_perfil
from .permisos import requerir_financiador
from .proveedores import puede_tesoreria

ESTADO = m.CasoCompra.Estado
MODALIDAD = m.Proveedor.Modalidad
DECISION = m.RevisionFacturaProveedorCompra.Decision


def exigir_orden(caso):
    orden = entrega_compra.orden_vigente(caso)
    if not orden:
        raise ValidationError("El caso necesita una orden de compra vigente.")
    return orden


def factura_vigente(orden):
    if not orden:
        return None
    return orden.facturas_proveedor.filter(rechazada_en__isnull=True).select_related("pago").first()


def validar_trazabilidad(datos, medicamento, *, declaracion_obligatoria=True):
    trazable = datos.get("trazable")
    filas = datos.get("trazabilidad") or []
    if medicamento and declaracion_obligatoria and trazable is None:
        raise ValidationError("Indicá si el medicamento requiere trazabilidad.")
    if filas and (not medicamento or not trazable or len(filas) != datos["cantidad"]):
        raise ValidationError("Registrá GTIN y serie para cada unidad del medicamento trazable.")
    if len({(fila["gtin"], fila["serie"]) for fila in filas}) != len(filas):
        raise ValidationError("Hay números de serie repetidos para el mismo GTIN.")
    datos["trazable"] = bool(trazable) and medicamento


def estado_base(orden):
    if hasattr(orden, "remito"):
        return ESTADO.ENTREGADO
    entrega = entrega_compra.entrega_vigente(orden)
    if not entrega:
        return ESTADO.ORDEN_EMITIDA
    return ESTADO.PARA_RETIRAR if entrega.aviso_publicado_en else ESTADO.ESPERANDO_PAGO


def vence_factura(factura):
    return factura.fecha + timedelta(days=factura.orden.plazo_pago or 0)


def control_factura(factura, remito=None):
    orden = factura.orden
    if remito is None:
        remito = getattr(orden, "remito", None)
    snapshot = orden.datos_emitidos
    def normas(valor):
        return " ".join(str(valor).casefold().split())

    def fila(clave, esperado, facturado, recibido=None, delta=None):
        coincide = normas(esperado) == normas(facturado) and (recibido is None or normas(esperado) == normas(recibido))
        return {"campo": clave, "orden": str(esperado), "remito": None if recibido is None else str(recibido),
                "factura": str(facturado), "coincide": coincide, "diferencia_importe": str(delta) if delta is not None else None}
    filas = [
        fila("proveedor", snapshot["cuit"], factura.cuit_proveedor, remito.cuit_proveedor if remito else None),
        fila("producto", snapshot["producto"], factura.producto, remito.producto if remito else None),
        fila("cantidad", snapshot["cantidad"], factura.cantidad, remito.cantidad if remito else None),
        fila("total", orden.total, factura.importe, delta=factura.importe - orden.total),
    ]
    advertencias = []
    pedido = orden.caso.pedido
    if pedido.tiene_recupero:
        afiliado = pedido.solicitud.afiliado
        documento = factura.identificacion_afiliado.replace("-", "").replace(" ", "")
        if documento not in {afiliado.documento.replace("-", "").replace(" ", ""),
                              afiliado.numero.replace("-", "").replace(" ", "")} or not documento:
            advertencias.append("La factura no identifica al afiliado del caso con documento o número de afiliación.")
        trazable = factura.trazable or bool(remito and remito.trazable)
        if trazable and not (factura.trazabilidad or (remito and remito.trazabilidad)):
            advertencias.append("Faltan GTIN y serie en la factura o el remito del medicamento trazable.")
    return {"filas": filas, "advertencias": advertencias, "remito_pendiente": remito is None}


def requiere_revision(control):
    return any(not f["coincide"] for f in control["filas"]) or bool(control["advertencias"])


def aceptada(factura, control):
    ultima = factura.revisiones.first()
    return bool(ultima and ultima.decision == DECISION.ACEPTAR and ultima.control == control)


def cargar_remito(org, caso, usuario, *, carga, **datos):
    requerir_perfil(usuario, org, m.PerfilCompras.OPERADOR, m.PerfilCompras.JEFE)
    orden = exigir_orden(caso)
    if hasattr(orden, "remito"):
        raise ValidationError("La orden ya tiene un remito firmado.")
    entrega = entrega_compra.entrega_vigente(orden)
    if caso.estado != ESTADO.PARA_RETIRAR or not entrega or not entrega.retiro_desde:
        raise ValidationError("El retiro debe estar habilitado antes de registrar la entrega.")
    if not entrega.retiro_desde <= datos["fecha"] <= min(timezone.localdate(), entrega.vence):
        raise ValidationError("La fecha de entrega debe estar dentro de la autorización vigente.")
    producto = caso.pedido.tipo_producto
    implantable = datos.get("implantable")
    if producto == m.TipoProductoCompra.PROTESIS and implantable is None:
        raise ValidationError("Indicá si la prótesis es implantable.")
    if bool(implantable) != ("certificado_ruta" in carga.huella) or (implantable and producto != m.TipoProductoCompra.PROTESIS):
        raise ValidationError("El certificado de implante es obligatorio para prótesis implantables.")
    datos["implantable"] = bool(implantable)
    validar_trazabilidad(datos, producto == m.TipoProductoCompra.MEDICAMENTO)
    factura = factura_vigente(orden)
    if factura and factura.trazable and not datos["trazable"]:
        raise ValidationError("La factura declara un medicamento trazable. Registrá la entrega con esa condición.")
    if datos["trazable"] and not datos["trazabilidad"] and not (factura and factura.trazabilidad):
        raise ValidationError("El medicamento trazable necesita GTIN y serie por unidad en la factura o en el remito.")
    remito = m.RemitoCompra.objects.create(orden=orden, entrega=entrega, registrado_por=usuario, **datos, **carga.guardar())
    control = control_factura(factura, remito) if factura else None
    if control and requiere_revision(control) and not aceptada(factura, control):
        estado = ESTADO.FACTURA_OBSERVADA
    elif factura and hasattr(factura, "pago"):
        estado = ESTADO.PAGADO
    else:
        estado = ESTADO.ENTREGADO
    cambiar_estado(caso, usuario, estado, "remito_registrado", remito.numero)
    return remito


def cargar_factura(org, caso, usuario, *, carga, **datos):
    requerir_perfil(usuario, org, m.PerfilCompras.OPERADOR, m.PerfilCompras.JEFE)
    orden = exigir_orden(caso)
    if factura_vigente(orden):
        raise ValidationError("Ya hay una factura activa para esta orden.")
    remito = getattr(orden, "remito", None)
    if not remito and orden.modalidad != MODALIDAD.ANTICIPADO:
        raise ValidationError("La cuenta corriente requiere registrar el remito antes de cargar la factura.")
    if caso.estado not in (ESTADO.ORDEN_EMITIDA, ESTADO.ESPERANDO_PAGO, ESTADO.PARA_RETIRAR,
                            ESTADO.ENTREGADO, ESTADO.FACTURA_OBSERVADA):
        raise ValidationError("El caso no está disponible para registrar facturas.")
    if datos["fecha"] > timezone.localdate():
        raise ValidationError("La fecha de factura no puede ser futura.")
    validar_trazabilidad(datos, caso.pedido.tipo_producto == m.TipoProductoCompra.MEDICAMENTO)
    if remito and remito.trazable and not datos["trazable"]:
        raise ValidationError("El remito declara un medicamento trazable.")
    factura = m.FacturaProveedorCompra.objects.create(
        orden=orden, financiador=org, cargada_por=usuario, **datos, **carga.guardar(),
    )
    control = control_factura(factura, remito)
    estado = ESTADO.FACTURA_OBSERVADA if requiere_revision(control) else caso.estado
    cambiar_estado(caso, usuario, estado, "factura_proveedor_cargada", factura.referencia())
    return factura


def exigir_factura(orden, factura_id):
    factura = factura_vigente(orden)
    if not factura or factura.pk != factura_id:
        raise ValidationError("La factura activa cambió. Actualizá la ficha.")
    return factura


def revisar_factura(org, caso, usuario, factura_id, decision, motivo):
    requerir_perfil(usuario, org, m.PerfilCompras.JEFE)
    orden = exigir_orden(caso)
    factura = exigir_factura(orden, factura_id)
    control = control_factura(factura)
    if caso.estado != ESTADO.FACTURA_OBSERVADA or not requiere_revision(control):
        raise ValidationError("La factura no tiene observaciones pendientes.")
    if decision == DECISION.RECHAZAR and hasattr(factura, "pago"):
        raise ValidationError("La factura pagada debe conservarse. Pedí una nota de crédito o registrá la aceptación.")
    revision = m.RevisionFacturaProveedorCompra.objects.create(factura=factura, decision=decision, motivo=motivo,
                                                                control=control, usuario=usuario)
    if decision == DECISION.RECHAZAR:
        factura.rechazada_en = timezone.now()
        factura.save(update_fields=["rechazada_en"])
    estado = estado_base(orden)
    if decision == DECISION.NOTA_CREDITO:
        estado = ESTADO.FACTURA_OBSERVADA
    elif hasattr(factura, "pago"):
        estado = ESTADO.PAGADO
    cambiar_estado(caso, usuario, estado, "factura_" + decision, motivo)
    return revision


def enviar_a_pago(org, caso, usuario, factura_id):
    requerir_perfil(usuario, org, m.PerfilCompras.JEFE)
    orden = exigir_orden(caso)
    factura = exigir_factura(orden, factura_id)
    if factura.cargada_por_id == usuario.pk:
        raise PermissionDenied("Quien cargó la factura no puede enviarla a Tesorería.")
    if factura.enviada_en:
        return factura
    if caso.estado not in (ESTADO.ORDEN_EMITIDA, ESTADO.ESPERANDO_PAGO, ESTADO.PARA_RETIRAR, ESTADO.ENTREGADO):
        raise ValidationError("El caso debe contar con una factura sin observaciones pendientes.")
    control = control_factura(factura)
    if requiere_revision(control) and not aceptada(factura, control):
        raise ValidationError("Resolvé las diferencias y advertencias antes de enviar a pago.")
    if control["remito_pendiente"] and orden.modalidad != MODALIDAD.ANTICIPADO:
        raise ValidationError("Falta el remito firmado.")
    factura.enviada_en, factura.enviada_por = timezone.now(), usuario
    factura.save(update_fields=["enviada_en", "enviada_por"])
    cambiar_estado(caso, usuario, ESTADO.ENVIADO_A_PAGO, "factura_enviada_a_pago", factura.referencia())
    return factura


def registrar_pago(org, caso, usuario, factura_id, fecha, numero_orden_pago, carga):
    requerir_financiador(usuario, org.pk, escritura=True)
    if not puede_tesoreria(usuario, org.pk):
        raise PermissionDenied("Solo Tesorería puede registrar la constancia de pago.")
    orden = exigir_orden(caso)
    factura = exigir_factura(orden, factura_id)
    huella = carga.huella["comprobante_ruta"]
    anterior = getattr(factura, "pago", None)
    if anterior:
        if (anterior.fecha, anterior.numero_orden_pago, anterior.comprobante_sha256) == (fecha, numero_orden_pago, huella):
            return anterior
        raise ValidationError("La factura ya tiene otra constancia de pago.")
    if caso.estado != ESTADO.ENVIADO_A_PAGO or not factura.enviada_en:
        raise ValidationError("La factura no está pendiente de pago en Tesorería.")
    if not max(orden.fecha, factura.fecha) <= fecha <= timezone.localdate():
        raise ValidationError("Ingresá una fecha de pago realizada a partir de la orden y la factura.")
    pago = m.PagoFacturaProveedorCompra.objects.create(
        factura=factura, financiador=org, fecha=fecha, numero_orden_pago=numero_orden_pago,
        registrado_por=usuario, comprobante_sha256=huella, **carga.guardar(),
    )
    cambiar_estado(caso, usuario, ESTADO.PAGADO, "pago_proveedor_registrado", numero_orden_pago)
    if orden.modalidad == MODALIDAD.ANTICIPADO and not hasattr(orden, "remito"):
        orden.pago_anticipado_fecha, orden.pago_anticipado_por = fecha, usuario
        orden.save(update_fields=["pago_anticipado_fecha", "pago_anticipado_por"])
        entrega = entrega_compra.entrega_vigente(orden)
        if entrega:
            entrega_compra.poner_para_retirar(entrega, usuario)
        else:
            cambiar_estado(caso, usuario, ESTADO.ORDEN_EMITIDA, "entrega_pendiente_tras_pago")
    return pago
