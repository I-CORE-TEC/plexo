"""Reglas transaccionales de cotización, selección y emisión."""
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.simulacion.contexto import autor_real
from . import models as m
from .compras import registrar_evento
from .permisos import plataforma, puede_consultar_prescripciones, requerir_financiador


RUBRO_PRODUCTO = {
    m.TipoProductoCompra.MEDICAMENTO: m.Proveedor.Rubro.MEDICAMENTOS,
    m.TipoProductoCompra.PROTESIS: m.Proveedor.Rubro.PROTESIS,
    m.TipoProductoCompra.ORTESIS: m.Proveedor.Rubro.ORTESIS,
}


def perfil_compras(usuario, org):
    if plataforma(usuario) or autor_real(usuario) != usuario:
        return ""
    return m.MembresiaFinanciador.objects.filter(
        financiador=org, financiador__activo=True, usuario=usuario, usuario__is_active=True,
        activo=True, rol__in=["operador", "admin"],
    ).values_list("perfil_compras", flat=True).first() or ""


def requerir_perfil(usuario, org, *perfiles):
    requerir_financiador(usuario, org.pk, escritura=True)
    if perfil_compras(usuario, org) not in perfiles:
        raise PermissionDenied("Esta acción requiere una designación específica de Compras o Gerencia.")


def proveedores_elegibles(org, caso):
    rubro = RUBRO_PRODUCTO[caso.pedido.tipo_producto]
    # La pertenencia a un arreglo JSON no tiene el mismo lookup en SQLite y PostgreSQL.
    return {
        proveedor.pk: proveedor for proveedor in m.Proveedor.objects.filter(financiador=org, activo=True)
        if rubro in proveedor.rubros
    }


def parametros(org):
    return m.ParametrosCompras.objects.filter(financiador=org).first() or m.ParametrosCompras(financiador=org)


def seleccion_abierta(caso):
    return caso.selecciones.filter(estado__in=[m.SeleccionCompra.Estado.PENDIENTE, m.SeleccionCompra.Estado.HABILITADA]).first()


def cambiar_estado(caso, usuario, estado, accion, motivo=""):
    anterior = caso.estado
    if anterior != estado:
        caso.estado = estado
        caso.save(update_fields=["estado"])
    registrar_evento(caso, usuario, anterior, motivo, accion=accion)


def exigir_estado(caso, estado):
    if caso.estado != estado:
        raise ValidationError("El estado del caso cambió. Actualizá la ficha antes de continuar.")


def presupuestos_elegibles(org, caso):
    return caso.presupuestos.filter(proveedor_id__in=proveedores_elegibles(org, caso))


def puede_decidir(usuario, seleccion):
    return usuario.pk not in (seleccion.elegida_por_id, seleccion.presupuesto.cargado_por_id, seleccion.preparada_por_id)


def modal_pago(modalidad, plazo_pago):
    if modalidad == m.Proveedor.Modalidad.CUENTA_CORRIENTE:
        if not plazo_pago or plazo_pago > 32767:
            raise ValidationError("Indicá un plazo de pago válido para cuenta corriente.")
        return plazo_pago
    return None


def cargar_presupuesto(org, caso, usuario, datos, carga):
    requerir_perfil(usuario, org, m.PerfilCompras.OPERADOR, m.PerfilCompras.JEFE)
    exigir_estado(caso, m.CasoCompra.Estado.POR_COTIZAR)
    if seleccion_abierta(caso):
        raise ValidationError("La selección ya está cerrada para emitir una orden.")
    if datos["proveedor_id"] not in proveedores_elegibles(org, caso):
        raise ValidationError("Elegí un proveedor activo del rubro de este caso.")
    datos["plazo_pago"] = modal_pago(datos["modalidad"], datos.get("plazo_pago"))
    obj = m.PresupuestoCompra.objects.create(caso=caso, cargado_por=usuario, **datos, **carga.guardar())
    registrar_evento(caso, usuario, caso.estado, accion="presupuesto_cargado")
    return obj


def presupuesto_directo(org, caso, usuario, proveedor_id, total, plazo_entrega, modalidad, plazo_pago):
    if proveedor_id not in proveedores_elegibles(org, caso):
        raise ValidationError("Elegí un proveedor activo del rubro de este caso.")
    return m.PresupuestoCompra.objects.create(
        caso=caso, proveedor_id=proveedor_id, total=total, plazo_entrega=plazo_entrega, modalidad=modalidad,
        plazo_pago=modal_pago(modalidad, plazo_pago), documento_ruta="", directo=True, cargado_por=usuario,
    )


def elegir_presupuesto(org, caso, usuario, motivo_eleccion, motivo_eleccion_detalle="", presupuesto_id=None,
                       proveedor_id=None, total=None, plazo_entrega=None, modalidad=None, plazo_pago=None,
                       motivo_excepcion="", motivo_otro_precio=""):
    requerir_perfil(usuario, org, m.PerfilCompras.JEFE)
    exigir_estado(caso, m.CasoCompra.Estado.POR_COTIZAR)
    if seleccion_abierta(caso):
        raise ValidationError("El caso ya tiene un presupuesto elegido.")
    if motivo_eleccion == m.MotivoEleccionCompra.OTRO and not motivo_eleccion_detalle.strip():
        raise ValidationError("Detallá el motivo de elección.")
    elegibles = presupuestos_elegibles(org, caso)
    if (presupuesto_id is None) == (proveedor_id is None):
        raise ValidationError("Elegí un presupuesto cargado o un proveedor, pero no ambos.")
    if proveedor_id is not None:
        # Un directo previo (p. ej. rechazado por Gerencia) no bloquea: solo los presupuestos cargados.
        if elegibles.filter(directo=False).exists():
            raise ValidationError("El caso ya tiene presupuestos cargados: elegí uno de ellos.")
        elegido = presupuesto_directo(org, caso, usuario, proveedor_id, total, plazo_entrega, modalidad, plazo_pago)
        elegibles = presupuestos_elegibles(org, caso)
    else:
        elegido = elegibles.filter(pk=presupuesto_id).first()
        if elegido is None:
            raise ValidationError("El presupuesto debe ser de este caso y de un proveedor activo del rubro.")
    config = parametros(org)
    cantidad = elegibles.filter(directo=False).order_by().values("proveedor_id").distinct().count() if presupuesto_id else 0
    excepcion_requerida = cantidad < config.minimo_presupuestos and not (caso.pedido.urgente or caso.pedido.amparo_limite)
    if excepcion_requerida and not motivo_excepcion:
        raise ValidationError("Indicá un motivo para seguir con menos presupuestos que el mínimo.")
    if motivo_excepcion and motivo_excepcion not in config.motivos_excepcion:
        raise ValidationError("Elegí un motivo de excepción configurado para este financiador.")
    # Informativo: ya no deriva a Gerencia; solo Auditoría decide el pase (#381).
    por_precio = elegido.total > elegibles.first().total
    requiere = caso.requiere_gerencia
    seleccion = m.SeleccionCompra.objects.create(
        caso=caso, presupuesto=elegido, elegida_por=usuario, motivo_excepcion=motivo_excepcion,
        motivo_otro_precio=motivo_otro_precio, motivo_eleccion=motivo_eleccion,
        motivo_eleccion_detalle=motivo_eleccion_detalle.strip(), requiere_por_precio=por_precio,
        requiere_por_monto=False, requiere_por_auditoria=requiere,
        estado=m.SeleccionCompra.Estado.PENDIENTE if requiere else m.SeleccionCompra.Estado.HABILITADA,
    )
    estado = m.CasoCompra.Estado.EN_APROBACION if requiere else caso.estado
    etiqueta = m.MotivoEleccionCompra(motivo_eleccion).label
    detalle = f"{etiqueta}: {seleccion.motivo_eleccion_detalle}" if seleccion.motivo_eleccion_detalle else etiqueta
    cambiar_estado(caso, usuario, estado, "presupuesto_elegido", " · ".join(filter(None, [detalle, motivo_excepcion]))[:500])
    return seleccion


def marcar_gerencia(org, caso, usuario, requiere_gerencia, motivo=""):
    if not puede_consultar_prescripciones(usuario, org.pk):
        raise PermissionDenied("La marca de Gerencia requiere designación de Auditoría Médica.")
    exigir_estado(caso, m.CasoCompra.Estado.POR_COTIZAR)
    if seleccion_abierta(caso):
        raise ValidationError("El caso ya tiene un proveedor elegido: retirá la selección antes de cambiar la marca.")
    if caso.requiere_gerencia != requiere_gerencia:
        caso.requiere_gerencia = requiere_gerencia
        caso.save(update_fields=["requiere_gerencia"])
        registrar_evento(caso, usuario, caso.estado, motivo, accion="gerencia_marcada" if requiere_gerencia else "gerencia_desmarcada")
    return caso


def decidir_seleccion(org, caso, usuario, seleccion_id, aprobar, motivo):
    requerir_perfil(usuario, org, m.PerfilCompras.GERENCIA)
    exigir_estado(caso, m.CasoCompra.Estado.EN_APROBACION)
    seleccion = seleccion_abierta(caso)
    if not seleccion or seleccion.pk != seleccion_id or seleccion.estado != m.SeleccionCompra.Estado.PENDIENTE:
        raise ValidationError("La selección cambió. Actualizá la ficha.")
    if not puede_decidir(usuario, seleccion):
        raise PermissionDenied("Quien preparó el presupuesto elegido o seleccionó al proveedor no puede decidir la aprobación.")
    if aprobar and seleccion.presupuesto.proveedor_id not in proveedores_elegibles(org, caso):
        raise ValidationError("El proveedor dejó de estar habilitado. Rechazá la selección para volver a cotizar.")
    seleccion.estado = m.SeleccionCompra.Estado.HABILITADA if aprobar else m.SeleccionCompra.Estado.RECHAZADA
    seleccion.decidida_por = usuario
    seleccion.motivo_decision = motivo
    seleccion.decidido_en = timezone.now()
    seleccion.save(update_fields=["estado", "decidida_por", "motivo_decision", "decidido_en"])
    cambiar_estado(caso, usuario, m.CasoCompra.Estado.POR_COTIZAR,
                   "gerencia_aprobo" if aprobar else "gerencia_rechazo", motivo)
    return seleccion


def preparar_orden(org, caso, usuario, seleccion_id, modalidad, plazo_pago=None, punto_id=None, entrega=""):
    requerir_perfil(usuario, org, m.PerfilCompras.OPERADOR, m.PerfilCompras.JEFE)
    seleccion = seleccion_abierta(caso)
    if not seleccion or seleccion.pk != seleccion_id:
        raise ValidationError("Elegí un presupuesto antes de preparar la orden.")
    if seleccion.decidida_por_id == usuario.pk:
        raise PermissionDenied("Quien aprobó la selección no puede preparar la orden.")
    if seleccion.preparada_por_id and seleccion.preparada_por_id != usuario.pk:
        raise PermissionDenied("La preparación ya fue iniciada por otra persona de Compras.")
    proveedor = proveedores_elegibles(org, caso).get(seleccion.presupuesto.proveedor_id)
    if not proveedor:
        raise ValidationError("El proveedor dejó de estar habilitado para este rubro.")
    validar_lugar(proveedor, punto_id, entrega)
    seleccion.preparacion = {"modalidad": modalidad, "plazo_pago": modal_pago(modalidad, plazo_pago),
                             "punto_id": punto_id, "entrega": entrega}
    seleccion.preparada_por = usuario
    seleccion.save(update_fields=["preparacion", "preparada_por"])
    registrar_evento(caso, usuario, caso.estado, accion="orden_preparada")
    return seleccion


def validar_lugar(proveedor, punto_id, entrega):
    punto = proveedor.puntos_retiro.filter(pk=punto_id, activo=True).first() if punto_id else None
    if punto_id and punto is None:
        raise ValidationError("Elegí un punto de retiro activo del proveedor.")
    lugar = f"{punto.nombre} · {punto.direccion}" if punto else entrega
    if not lugar:
        raise ValidationError("Indicá el lugar de entrega.")
    if len(lugar) > 420:
        raise ValidationError("El lugar de entrega supera el máximo permitido.")
    return punto, lugar


def emitir_orden(org, caso, usuario, seleccion_id, modalidad, plazo_pago=None, punto_id=None, entrega=""):
    requerir_perfil(usuario, org, m.PerfilCompras.JEFE)
    anterior = caso.ordenes.filter(anulada_en__isnull=True, seleccion_id=seleccion_id).first()
    if anterior:
        mismo_destino = punto_id == anterior.punto_retiro_id and (punto_id or entrega == anterior.entrega)
        if anterior.modalidad == modalidad and anterior.plazo_pago == modal_pago(modalidad, plazo_pago) and mismo_destino:
            return anterior
        raise ValidationError("La orden ya fue emitida con otros datos. Actualizá la ficha.")
    exigir_estado(caso, m.CasoCompra.Estado.POR_COTIZAR)
    seleccion = seleccion_abierta(caso)
    if not seleccion or seleccion.pk != seleccion_id or seleccion.estado != m.SeleccionCompra.Estado.HABILITADA:
        raise ValidationError("Elegí un presupuesto y completá la aprobación antes de emitir.")
    presupuesto = seleccion.presupuesto
    proveedor = proveedores_elegibles(org, caso).get(presupuesto.proveedor_id)
    if proveedor is None:
        raise ValidationError("El proveedor dejó de estar activo para este rubro.")
    punto, lugar = validar_lugar(proveedor, punto_id, entrega)
    plazo_pago = modal_pago(modalidad, plazo_pago)
    fecha = timezone.localdate()
    secuencia, _ = m.SecuenciaOrdenCompra.objects.get_or_create(financiador=org, anio=fecha.year)
    secuencia.ultimo += 1
    secuencia.save(update_fields=["ultimo"])
    pedido = caso.pedido
    solicitud = pedido.solicitud
    snapshot = {
        "financiador": org.nombre, "proveedor": proveedor.razon_social, "cuit": proveedor.cuit, "correo": proveedor.correo_ordenes,
        "afiliado": solicitud.afiliado.nombre, "afiliado_numero": solicitud.afiliado.numero,
        "producto": f"{pedido.droga} · {pedido.nombre_comercial}" if pedido.droga else pedido.descripcion_tecnica,
        "cantidad": caso.cantidad, "precio_unitario": str((presupuesto.total / caso.cantidad).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)),
        "recupero": pedido.tiene_recupero, "autorizacion": solicitud.pk, "emitida_por": usuario.nombre_completo,
    }
    orden = m.OrdenCompra.objects.create(
        caso=caso, financiador=org, seleccion=seleccion, proveedor=proveedor, punto_retiro=punto,
        numero=f"OC-{fecha.year}-{secuencia.ultimo:04d}", fecha=fecha, total=presupuesto.total,
        modalidad=modalidad, plazo_pago=plazo_pago, entrega=lugar, datos_emitidos=snapshot, emitida_por=usuario,
    )
    seleccion.estado = m.SeleccionCompra.Estado.CONSUMIDA
    seleccion.save(update_fields=["estado"])
    cambiar_estado(caso, usuario, m.CasoCompra.Estado.ORDEN_EMITIDA, "orden_emitida", orden.numero)
    return orden


def anular_orden(org, caso, usuario, orden_id, motivo):
    requerir_perfil(usuario, org, m.PerfilCompras.JEFE)
    orden = caso.ordenes.filter(pk=orden_id).first()
    if not orden:
        raise ValidationError("La orden no pertenece a este caso.")
    if orden.anulada_en and orden.motivo_anulacion == motivo:
        return orden
    exigir_estado(caso, m.CasoCompra.Estado.ORDEN_EMITIDA)
    if orden.anulada_en:
        raise ValidationError("La orden ya fue anulada.")
    orden.anulada_en = timezone.now()
    orden.anulada_por = usuario
    orden.motivo_anulacion = motivo
    orden.save(update_fields=["anulada_en", "anulada_por", "motivo_anulacion"])
    cambiar_estado(caso, usuario, m.CasoCompra.Estado.POR_COTIZAR, "orden_anulada", motivo)
    return orden


@transaction.atomic
def bloquear_operacion(org, queryset, pk, operar):
    # Este orden de locks también serializa parámetros, designaciones, bajas de
    # proveedores y numeración anual por financiador.
    from django.shortcuts import get_object_or_404

    m.Financiador.objects.select_for_update().get(pk=org.pk)
    caso = get_object_or_404(queryset.select_for_update(of=("self",)), pk=pk)
    return operar(caso)


def retirar_seleccion(org, caso, usuario, seleccion_id, motivo):
    requerir_perfil(usuario, org, m.PerfilCompras.JEFE)
    seleccion = seleccion_abierta(caso)
    if seleccion is None or seleccion.pk != seleccion_id:
        raise ValidationError("La selección cambió. Actualizá la ficha.")
    seleccion.estado = m.SeleccionCompra.Estado.RETIRADA
    seleccion.save(update_fields=["estado"])
    cambiar_estado(caso, usuario, m.CasoCompra.Estado.POR_COTIZAR, "seleccion_retirada", motivo)
    return seleccion
