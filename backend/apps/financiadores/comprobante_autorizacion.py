"""Emisión del comprobante de autorización o de la nota de negativa (#387, F3, P4, R14–R16).

Al cerrar una solicitud (aprobada o rechazada, por `resolver` o por el cierre
del circuito), `emitir` guarda una copia de los datos impresos y, si la
solicitud viene de un ticket, deja el PDF en el ticket del afiliado y lo envía
por correo si el afiliado tiene uno.

- Autorización: número AUT-AAAA-NNNN correlativo por financiador y año de
  emisión, bajo bloqueo de la secuencia.
- Negativa: sin número. Lleva sólo el motivo administrativo (el de la lista de
  rechazo o, si no hay, el motivo del cierre). Nunca el texto libre del
  dictamen, el diagnóstico, el médico ni la indicación.
- Autorizar no es atender, facturar ni pagar (R16): el comprobante habilita al
  prestador; Liquidaciones lo consulta en `emitidas/`.
- Una falla al publicar en el ticket o al enviar el correo no revierte el
  cierre: queda en el log.
"""
import logging
from decimal import Decimal
from textwrap import wrap
from types import SimpleNamespace

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.mail import EmailMessage
from django.db import transaction
from django.utils import timezone

from apps.documentos_pdf import pdf_una_pagina
from . import models as m
from .cobertura import regla_aplicable

log = logging.getLogger(__name__)
ADMINISTRATIVA = "Auditoría Administrativa"


def _fecha(valor):
    return valor.strftime("%d/%m/%Y") if valor else "—"


def _iso(valor):
    from datetime import date
    return date.fromisoformat(valor) if valor else None


def fecha_solicitud(obj):
    """R15: la fecha de la solicitud es la del pedido de Mesa de Entradas cuando existe."""
    return obj.pedido.fecha_solicitud if obj.pedido_id else timezone.localdate(obj.creado)


def _persona(usuario):
    return usuario.nombre_completo if usuario else "Sistema"


def _afiliado(afiliado):
    return {"nombre": afiliado.nombre, "documento": afiliado.documento, "numero": afiliado.numero,
            "plan": afiliado.plan.nombre if afiliado.plan_id else ""}


def _coseguro(obj, fecha):
    regla = regla_aplicable(SimpleNamespace(afiliado=obj.afiliado, plan_id=obj.afiliado.plan_id), obj.comun, fecha, timezone.now())
    if not regla:
        return "Según el plan del afiliado"
    cargo = Decimal("100") - regla.porcentaje
    if cargo <= 0:
        return "No corresponde"
    return f"{cargo.normalize():f}% a cargo del afiliado"


def _ultimo_dictamen(obj, decision):
    return obj.dictamenes.filter(decision=decision).select_related("usuario").order_by("-pk").first()


def _observaciones(obj, dictamen):
    """Las escribe Auditoría Administrativa (motivo del cierre o evidencia del paso único).

    El texto del dictamen profesional puede ser clínico: no llega al afiliado ni al prestador.
    """
    return obj.motivo_resolucion if dictamen else obj.evidencia


def _datos(obj, usuario):
    solicitada = fecha_solicitud(obj)
    cierre = timezone.localtime(obj.resuelto_en or timezone.now())
    base = {
        "financiador": obj.financiador.nombre, "solicitud": obj.pk, "fecha_solicitud": str(solicitada),
        "fecha": str(cierre.date()), "afiliado": _afiliado(obj.afiliado),
        "cerro": {"nombre": _persona(usuario), "area": ADMINISTRATIVA, "fecha_hora": cierre.strftime("%d/%m/%Y %H:%M")},
    }
    if obj.estado == "aprobada":
        dictamen = _ultimo_dictamen(obj, "autorizar")
        autorizo = ({"nombre": _persona(dictamen.usuario), "area": dictamen.get_area_display()} if dictamen
                    else {"nombre": _persona(usuario), "area": ADMINISTRATIVA})
        return {**base, "prestaciones": [{"codigo": obj.comun.codigo, "nombre": obj.comun.nombre, "cantidad": obj.cantidad_aprobada}],
                "prestador": {"nombre": obj.institucion.nombre, "direccion": obj.institucion.direccion},
                "coseguro": _coseguro(obj, solicitada), "vigencia_desde": str(obj.vigencia_desde),
                "vigencia_hasta": str(obj.vigencia_hasta), "observaciones": _observaciones(obj, dictamen),
                "autorizo": autorizo}
    dictamen = _ultimo_dictamen(obj, "rechazar")
    motivo = (dictamen.motivo_rechazo if dictamen and dictamen.motivo_rechazo else obj.motivo_resolucion)
    return {**base, "prestaciones": [{"codigo": obj.comun.codigo, "nombre": obj.comun.nombre, "cantidad": obj.cantidad_solicitada}],
            "motivo": motivo}


def _numero(financiador, anio):
    secuencia, _ = m.SecuenciaComprobanteAutorizacion.objects.get_or_create(financiador=financiador, anio=anio)
    secuencia = m.SecuenciaComprobanteAutorizacion.objects.select_for_update().get(pk=secuencia.pk)
    secuencia.ultimo += 1
    secuencia.save(update_fields=["ultimo"])
    return f"AUT-{anio}-{secuencia.ultimo:04d}"


def lineas(comprobante):
    d = comprobante.datos
    a = d["afiliado"]
    afiliado = f"Afiliado: {a['nombre']} · Documento {a['documento'] or '—'} · N.º {a['numero']}" + (f" · Plan: {a['plan']}" if a["plan"] else "")
    prestaciones = [f"Prestación: {p['codigo']} · {p['nombre']} · Cantidad autorizada: {p['cantidad']}" for p in d["prestaciones"]]
    cerro = f"Cerró: {d['cerro']['nombre']} ({d['cerro']['area']}) · {d['cerro']['fecha_hora']}"
    if comprobante.tipo == m.ComprobanteAutorizacion.Tipo.AUTORIZACION:
        prestador = d["prestador"]
        filas = [
            f"Autorización de prestación {comprobante.numero}", d["financiador"],
            f"Solicitada: {_fecha(_iso(d['fecha_solicitud']))} · Autorizada: {_fecha(_iso(d['fecha']))}",
            afiliado, *prestaciones,
            f"Prestador: {prestador['nombre']}" + (f" · {prestador['direccion']}" if prestador["direccion"] else ""),
            f"Coseguro: {d['coseguro']}",
            f"Vigencia: {_fecha(_iso(d['vigencia_desde']))} al {_fecha(_iso(d['vigencia_hasta']))}",
            f"Observaciones: {d['observaciones'] or '—'}",
            f"Autorizó: {d['autorizo']['nombre']} ({d['autorizo']['area']})", cerro,
            "Presentá este comprobante ante el prestador dentro de la vigencia. Autorizar no implica atención, facturación ni pago.",
        ]
    else:
        filas = [
            "Nota de negativa", d["financiador"],
            f"Solicitud {d['solicitud']} · Solicitada: {_fecha(_iso(d['fecha_solicitud']))} · Fecha: {_fecha(_iso(d['fecha']))}",
            afiliado, *[f"Prestación solicitada: {p['codigo']} · {p['nombre']}" for p in d["prestaciones"]],
            f"Motivo: {d['motivo']}", cerro,
            "Ante cualquier consulta, comunicate con Mesa de Entradas.",
        ]
    return [(15 if i == 0 else 10, parte.encode("cp1252", errors="replace").decode("cp1252"))
            for i, linea in enumerate(filas) for parte in wrap(linea, width=88)]


def nombre_archivo(comprobante):
    return f"{comprobante.numero}.pdf" if comprobante.numero else f"negativa-solicitud-{comprobante.solicitud_id}.pdf"


def pdf(comprobante):
    return pdf_una_pagina(lineas(comprobante))


def resumen(comprobante):
    """Texto para el ticket y el correo: sin datos clínicos."""
    d = comprobante.datos
    prestacion = d["prestaciones"][0]["nombre"]
    if comprobante.numero:
        return (f"Autorización {comprobante.numero} emitida para {prestacion}. Prestador: {d['prestador']['nombre']}. "
                f"Vigencia hasta el {_fecha(_iso(d['vigencia_hasta']))}. El comprobante está adjunto.")
    return f"Nota de negativa de la solicitud de {prestacion}. Motivo: {d['motivo']}. La nota está adjunta."


def _publicar_en_ticket(comprobante, ticket, usuario, contenido):
    from apps.ticketera import adjuntos, motor
    descriptores = []
    try:
        with transaction.atomic():
            archivo = SimpleUploadedFile(nombre_archivo(comprobante), contenido, content_type="application/pdf")
            descriptores = adjuntos.guardar(ticket, [archivo])
            motor._comentario(ticket, usuario, resumen(comprobante), adjuntos=descriptores)
    except Exception:  # noqa: BLE001 - la publicación no revierte el cierre
        adjuntos.borrar(descriptores)
        log.exception("autorizaciones: no se pudo publicar el comprobante %s en el ticket", comprobante.pk)


def _enviar_correo(comprobante_id, destino):
    """Corre después del commit: ningún error puede cambiar la respuesta del cierre ya guardado."""
    try:
        comprobante = m.ComprobanteAutorizacion.objects.get(pk=comprobante_id)
        asunto = (f"{comprobante.datos['financiador']}: autorización {comprobante.numero}" if comprobante.numero
                  else f"{comprobante.datos['financiador']}: nota de negativa")
        correo = EmailMessage(asunto, resumen(comprobante), settings.DEFAULT_FROM_EMAIL, [destino])
        correo.attach(nombre_archivo(comprobante), pdf(comprobante), "application/pdf")
        correo.send(fail_silently=False)
    except Exception as exc:  # noqa: BLE001
        log.error("autorizaciones: no se pudo enviar el comprobante %s (%s)", comprobante_id, type(exc).__name__)


def emitir(solicitud, usuario):
    """Emite una vez por solicitud cerrada; el llamador ya está en transaction.atomic."""
    if solicitud.estado not in ("aprobada", "rechazada") or m.ComprobanteAutorizacion.objects.filter(solicitud=solicitud).exists():
        return None
    datos = _datos(solicitud, usuario)
    if solicitud.estado == "aprobada":
        tipo, numero = m.ComprobanteAutorizacion.Tipo.AUTORIZACION, _numero(solicitud.financiador, timezone.localdate().year)
    else:
        tipo, numero = m.ComprobanteAutorizacion.Tipo.NEGATIVA, ""
    comprobante = m.ComprobanteAutorizacion.objects.create(
        solicitud=solicitud, financiador=solicitud.financiador, tipo=tipo, numero=numero, datos=datos, emitido_por=usuario)
    ticket = solicitud.pedido.ticket if solicitud.pedido_id else None
    if ticket:
        _publicar_en_ticket(comprobante, ticket, usuario, pdf(comprobante))
        destino = solicitud.afiliado.email
        if destino:
            transaction.on_commit(lambda: _enviar_correo(comprobante.pk, destino))
    return comprobante
