"""Documento de autorización: una copia fija de los datos autorizados."""
from django.utils import timezone

from apps.documentos_pdf import pdf_una_pagina


def _importe(valor):
    entero, decimales = f"{valor:,.2f}".split(".")
    return f"$ {entero.replace(',', '.')},{decimales}"


def datos_de(reintegro, usuario):
    return {
        "tramite": reintegro.numero,
        "financiador": reintegro.financiador.nombre,
        "afiliado": reintegro.afiliado_nombre,
        "numero_afiliado": reintegro.afiliado_numero,
        "documento": reintegro.afiliado_documento,
        "prestador": reintegro.prestador,
        "cuit_emisor": reintegro.cuit_emisor,
        "factura": f"{reintegro.punto_venta}-{reintegro.numero_comprobante}",
        "fecha_factura": reintegro.fecha_factura.strftime("%d/%m/%Y"),
        "cae": reintegro.cae,
        "importe": _importe(reintegro.importe_fiscal),
        "cbu": f"Terminado en {reintegro.cbu[-4:]}",
        "autorizado_por": usuario.nombre_completo,
    }


ETIQUETAS = [
    ("tramite", "Trámite"), ("afiliado", "Afiliado"), ("numero_afiliado", "Número de afiliado"), ("documento", "DNI"),
    ("prestador", "Prestador"), ("cuit_emisor", "CUIT del emisor"), ("factura", "Factura"),
    ("fecha_factura", "Fecha de la factura"), ("cae", "CAE"), ("importe", "Importe de la factura"),
    ("cbu", "CBU de destino"), ("autorizado_por", "Autorizado por"),
]


def pdf(autorizacion):
    datos = autorizacion.datos
    lineas = [
        (11, datos["financiador"]), (17, "Autorización de reintegro"), (11, ""),
        (11, f"Autorización: {autorizacion.numero}"),
        (11, f"Fecha de autorización: {timezone.localtime(autorizacion.creado):%d/%m/%Y}"),
        *((11, f"{etiqueta}: {datos[clave]}") for clave, etiqueta in ETIQUETAS),
        (11, "Importe reconocido: se define en Liquidación"), (11, ""),
        (9, "Este documento autoriza el reintegro. No acredita que el pago se haya hecho."),
    ]
    # La fuente del PDF es WinAnsi: un carácter fuera de rango no puede impedir la descarga.
    return pdf_una_pagina([(tam, texto[:95].encode("cp1252", "replace").decode("cp1252")) for tam, texto in lineas])
