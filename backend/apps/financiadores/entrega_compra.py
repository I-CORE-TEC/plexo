"""Autorización vigente, pago anticipado y avisos durables del retiro."""
from datetime import timedelta
from textwrap import wrap

from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from apps.accounts import correo_outbox
from apps.documentos_pdf import pdf_una_pagina
from . import models as m
from .ordenes_compra import cambiar_estado, parametros, perfil_compras, requerir_perfil
from .permisos import requerir_financiador
from .proveedores import puede_tesoreria
from .compras import registrar_evento


def orden_vigente(caso):
    return caso.ordenes.filter(anulada_en__isnull=True).first()


def entrega_vigente(orden):
    if orden is None:
        return None
    return orden.autorizaciones_entrega.filter(cerrada_en__isnull=True).select_related(
        "correo_proveedor", "correo_afiliado", "tarea_aviso__avisado_por",
    ).first()


def vencida(entrega):
    return entrega.vence < timezone.localdate()


def poner_para_retirar(entrega, usuario):
    if entrega.aviso_publicado_en or entrega.cerrada_en or vencida(entrega):
        return
    orden = entrega.orden
    if orden.modalidad == m.Proveedor.Modalidad.ANTICIPADO and not orden.pago_anticipado_fecha:
        return
    caso = orden.caso
    fecha_retiro = max(caso.fecha_retiro, entrega.fecha, orden.pago_anticipado_fecha or entrega.fecha)
    if fecha_retiro > entrega.vence:
        raise ValidationError("La fecha prevista de retiro es posterior al vencimiento de la autorización.")
    entrega.retiro_desde = fecha_retiro
    entrega.aviso_publicado_en = timezone.now()
    entrega.correo_proveedor = correo_outbox.encolar_entrega("entrega-proveedor", entrega.pk, entrega.vence)
    entrega.datos_emitidos["correo_afiliado"] = caso.pedido.solicitud.afiliado.email
    if entrega.datos_emitidos["correo_afiliado"] and parametros(entrega.financiador).aviso_entrega_email:
        entrega.correo_afiliado = correo_outbox.encolar_entrega("entrega-afiliado", entrega.pk, entrega.vence)
    else:
        m.TareaAvisoEntregaCompra.objects.create(entrega=entrega)
    entrega.save(update_fields=["retiro_desde", "aviso_publicado_en", "correo_proveedor", "correo_afiliado", "datos_emitidos"])
    cambiar_estado(caso, usuario, m.CasoCompra.Estado.PARA_RETIRAR, "entrega_enviada", entrega.numero)


def emitir_entrega(org, caso, usuario, orden_id, anterior_id=None):
    requerir_perfil(usuario, org, m.PerfilCompras.JEFE)
    orden = orden_vigente(caso)
    if orden is None or orden.pk != orden_id:
        raise ValidationError("La orden vigente cambió. Actualizá la ficha.")
    actual = entrega_vigente(orden)
    if actual and (actual.anterior_id == anterior_id):
        return actual
    if anterior_id is None:
        if actual or caso.estado != m.CasoCompra.Estado.ORDEN_EMITIDA:
            raise ValidationError("El caso requiere una orden emitida y una autorización pendiente.")
    elif (actual is None or actual.pk != anterior_id or not vencida(actual)
          or caso.estado not in (m.CasoCompra.Estado.PARA_RETIRAR, m.CasoCompra.Estado.ESPERANDO_PAGO)):
        raise ValidationError("Solo se puede renovar una autorización vencida sin retiro.")
    hoy = timezone.localdate()
    vence = hoy + timedelta(days=parametros(org).vigencia_entrega_dias)
    if caso.fecha_retiro > vence:
        raise ValidationError("El retiro previsto supera la vigencia configurada. Emití la autorización más cerca de esa fecha.")
    afiliado = caso.pedido.solicitud.afiliado
    snapshot = {
        "afiliado": afiliado.nombre, "documento": afiliado.documento, "numero_afiliado": afiliado.numero,
        "plan": afiliado.plan.nombre if afiliado.plan_id else "", "correo_afiliado": afiliado.email,
        "producto": orden.datos_emitidos["producto"], "cantidad": caso.cantidad,
        "droga": caso.pedido.droga, "nombre_comercial": caso.pedido.nombre_comercial,
        "proveedor": orden.datos_emitidos["proveedor"], "correo_proveedor": orden.datos_emitidos["correo"],
        "lugar": orden.entrega, "firma": usuario.nombre_completo, "cargo": "Jefatura de Compras",
    }
    if actual:
        actual.cerrada_en = timezone.now()
        actual.save(update_fields=["cerrada_en"])
    secuencia, _ = m.SecuenciaEntregaCompra.objects.get_or_create(financiador=org, anio=hoy.year)
    secuencia.ultimo += 1
    secuencia.save(update_fields=["ultimo"])
    entrega = m.AutorizacionEntregaCompra.objects.create(
        orden=orden, financiador=org, anterior=actual, numero=f"AE-{hoy.year}-{secuencia.ultimo:04d}",
        fecha=hoy, vence=vence, emitida_por=usuario, datos_emitidos=snapshot,
    )
    registrar_evento(caso, usuario, caso.estado, entrega.numero, accion="entrega_renovada" if actual else "entrega_emitida")
    if orden.modalidad == m.Proveedor.Modalidad.ANTICIPADO and not orden.pago_anticipado_fecha:
        cambiar_estado(caso, usuario, m.CasoCompra.Estado.ESPERANDO_PAGO, "entrega_espera_pago", entrega.numero)
    else:
        poner_para_retirar(entrega, usuario)
    return entrega


def informar_pago(org, caso, usuario, orden_id, fecha):
    requerir_financiador(usuario, org.pk, escritura=True)
    if not puede_tesoreria(usuario, org.pk):
        raise PermissionDenied("Solo Tesorería puede informar el pago anticipado.")
    orden = orden_vigente(caso)
    entrega = entrega_vigente(orden)
    if orden is None or orden.pk != orden_id or orden.modalidad != m.Proveedor.Modalidad.ANTICIPADO:
        raise ValidationError("El caso no tiene una orden vigente de pago anticipado.")
    if orden.pago_anticipado_fecha:
        if orden.pago_anticipado_fecha == fecha and entrega:
            return entrega
        raise ValidationError("Ya se informó la fecha del pago anticipado.")
    if entrega is None or caso.estado != m.CasoCompra.Estado.ESPERANDO_PAGO:
        raise ValidationError("El caso no está esperando un pago anticipado.")
    if not orden.fecha <= fecha <= timezone.localdate():
        raise ValidationError("La fecha debe corresponder a un pago realizado desde la emisión de la orden.")
    orden.pago_anticipado_fecha, orden.pago_anticipado_por = fecha, usuario
    orden.save(update_fields=["pago_anticipado_fecha", "pago_anticipado_por"])
    registrar_evento(caso, usuario, caso.estado, fecha.isoformat(), accion="pago_anticipado_informado")
    poner_para_retirar(entrega, usuario)
    return entrega


def registrar_aviso_manual(org, caso, usuario, entrega_id, medio):
    requerir_financiador(usuario, org.pk, escritura=True)
    if perfil_compras(usuario, org) not in (m.PerfilCompras.JEFE, m.PerfilCompras.OPERADOR):
        raise PermissionDenied("Solo Compras puede registrar el aviso al afiliado.")
    entrega = entrega_vigente(orden_vigente(caso))
    if not entrega or entrega.pk != entrega_id or vencida(entrega) or caso.estado != m.CasoCompra.Estado.PARA_RETIRAR:
        raise ValidationError("El caso no tiene una autorización vigente disponible para retirar.")
    tarea = getattr(entrega, "tarea_aviso", None)
    if not tarea:
        raise ValidationError("La autorización no tiene una tarea de aviso manual.")
    if tarea.avisado_en:
        if tarea.medio == medio:
            return entrega
        raise ValidationError("El aviso ya fue registrado.")
    tarea.avisado_en, tarea.avisado_por, tarea.medio = timezone.now(), usuario, medio
    tarea.save(update_fields=["avisado_en", "avisado_por", "medio"])
    registrar_evento(caso, usuario, caso.estado, tarea.get_medio_display(), accion="afiliado_avisado")
    return entrega


def cerrar_entrega_vencida(caso, usuario, motivo):
    """Cierra documento y orden de un caso que quedó sin retiro."""
    orden = orden_vigente(caso)
    entrega = entrega_vigente(orden)
    if not entrega or not vencida(entrega) or caso.estado not in (
        m.CasoCompra.Estado.ESPERANDO_PAGO, m.CasoCompra.Estado.PARA_RETIRAR,
    ):
        return False
    entrega.cerrada_en = timezone.now()
    entrega.save(update_fields=["cerrada_en"])
    orden.anulada_en, orden.anulada_por, orden.motivo_anulacion = entrega.cerrada_en, usuario, motivo
    orden.save(update_fields=["anulada_en", "anulada_por", "motivo_anulacion"])
    return True


def documento_entrega(entrega):
    item = entrega.datos_emitidos
    orden = entrega.orden
    producto = (f"Droga: {item['droga']} · Nombre comercial: {item['nombre_comercial']}"
                if item.get("droga") else f"Producto: {item['producto']}")
    lineas = [
        f"Autorización de entrega {entrega.numero}",
        f"{orden.datos_emitidos['financiador']} · Fecha {entrega.fecha:%d/%m/%Y} · Orden {orden.numero}",
        f"Afiliado: {item['afiliado']} · Documento: {item['documento']}",
        f"Número: {item['numero_afiliado']} · Plan: {item['plan'] or 'Sin plan informado'}",
        f"{producto} · Cantidad: {item['cantidad']}",
        f"Proveedor: {item['proveedor']}",
        f"Lugar de retiro: {item['lugar']}",
        f"Forma de pago: {orden.get_modalidad_display()}" + (f" · {orden.plazo_pago} días" if orden.plazo_pago else ""),
        f"Vigencia hasta el {entrega.vence:%d/%m/%Y}",
        f"Firma: {item['firma']} · {item['cargo']}",
    ]
    if entrega.retiro_desde:
        lineas.insert(8, f"Retiro desde el {entrega.retiro_desde:%d/%m/%Y}")
    else:
        lineas.insert(8, "Retiro pendiente de habilitación")
    if entrega.cerrada_en:
        lineas.insert(1, "AUTORIZACIÓN CERRADA")
    return pdf_una_pagina([
        (15 if i == 0 else 10, parte.encode("cp1252", errors="replace").decode("cp1252"))
        for i, linea in enumerate(lineas) for parte in wrap(linea, width=88)
    ])


def procesar_correo_entrega(tipo, entrega_id, enviar):
    """Resolver destinatario y documento al consumir, sin guardar PII en el outbox."""
    if tipo not in correo_outbox.TIPOS_ENTREGA:
        return "descartado"
    entrega = m.AutorizacionEntregaCompra.objects.select_related(
        "orden__caso__pedido__solicitud__afiliado",
    ).filter(pk=entrega_id, cerrada_en__isnull=True, orden__anulada_en__isnull=True,
            aviso_publicado_en__isnull=False, financiador__activo=True).first()
    if not entrega or vencida(entrega):
        return "descartado"
    item = entrega.datos_emitidos
    if tipo == "entrega-proveedor":
        return enviar(item["correo_proveedor"], f"Autorización de entrega {entrega.numero}",
                      "Adjuntamos la autorización de entrega emitida por Compras.",
                      adjunto=(f"{entrega.numero}.pdf", documento_entrega(entrega), "application/pdf"))
    afiliado = entrega.orden.caso.pedido.solicitud.afiliado
    if not item["correo_afiliado"] or item["correo_afiliado"] != afiliado.email:
        m.TareaAvisoEntregaCompra.objects.get_or_create(entrega=entrega)
        return "descartado"
    return enviar(afiliado.email, "Tu pedido está disponible para retirar",
                  f"Producto: {item['producto']}\nLugar de retiro: {item['lugar']}\n"
                  f"Podés retirarlo desde el {entrega.retiro_desde:%d/%m/%Y} hasta el {entrega.vence:%d/%m/%Y}.")
