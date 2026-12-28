"""Composición acotada de copias PDF del legajo SURGE."""
from io import BytesIO
from os import SEEK_END
from tempfile import SpooledTemporaryFile
from textwrap import wrap

from django.core.exceptions import ValidationError
from pypdf import PdfReader, PdfWriter
from pypdf.errors import PyPdfError

from apps.documentos_pdf import pdf_una_pagina
from .prescripciones_autorizacion import almacenamiento

MAX_BYTES = 60 * 1024 * 1024
MAX_PAGINAS = 300


def leer_pdf(archivo, titulo):
    try:
        lector = PdfReader(archivo)
        if lector.is_encrypted or not 0 < len(lector.pages) <= MAX_PAGINAS:
            raise ValidationError(f"«{titulo}» debe ser un PDF legible, sin contraseña y de hasta {MAX_PAGINAS} páginas.")
        return lector
    except (PyPdfError, ValueError, OSError, RecursionError, KeyError, IndexError, TypeError) as exc:
        raise ValidationError(f"«{titulo}» no se pudo leer como PDF.") from exc


def portada(estado):
    pedido = estado.pedido
    matricula = " · ".join(filter(None, (pedido.matricula_numero, pedido.matricula_tipo, pedido.matricula_provincia)))
    diagnostico = " · ".join(filter(None, (pedido.diagnostico_sistema, pedido.diagnostico_codigo, pedido.diagnostico_descripcion)))
    return paginas_texto([
        "Legajo de recupero SURGE",
        f"{estado.org.nombre} · Caso CC-{estado.caso.pk:04d}",
        f"Afiliado: {estado.solicitud.afiliado.nombre} · {estado.solicitud.afiliado.numero}",
        f"Autorización {estado.solicitud.pk} · Resolución: {pedido.resolucion_recupero}",
        f"Matrícula del prescriptor: {matricula or 'Sin informar'}",
        f"CUIR: {pedido.cuir or 'Sin informar'}",
        f"Diagnóstico: {diagnostico or 'Sin informar'}",
        f"Fecha límite de presentación: {estado.vence:%d/%m/%Y}",
        f"Estado: {estado.legajo.Estado(estado.estado).label}",
        "Documentos en orden de checklist",
        *(f"{i}. {f.titulo}" for i, f in enumerate((f for f in estado.checklist if f.ruta or f.generado), 1)),
    ])


def paginas_texto(lineas):
    partes = [parte for linea in lineas for parte in wrap(str(linea), width=92)]
    for inicio in range(0, len(partes), 38):
        yield pdf_una_pagina([
            (10, parte.encode("cp1252", errors="replace").decode("cp1252"))
            for parte in partes[inicio:inicio + 38]
        ])


def componer_pdf(estado):
    writer = PdfWriter()
    salida = SpooledTemporaryFile(max_size=4 * 1024 * 1024, mode="w+b")
    acumulado = 0

    def agregar(lector, titulo):
        if len(writer.pages) + len(lector.pages) > MAX_PAGINAS:
            raise ValidationError(f"El legajo supera las {MAX_PAGINAS} páginas.")
        indice = len(writer.pages)
        for pagina in lector.pages:
            writer.add_page(pagina, excluded_keys=["/AA", "/Annots", "/B"])
        if titulo:
            writer.add_outline_item(titulo, indice)

    try:
        for pagina in portada(estado):
            agregar(leer_pdf(BytesIO(pagina), "Portada"), "")
        for item in estado.checklist:
            if item.generado:
                lineas = [item.titulo, *(f"GTIN {fila['gtin']} · Serie {fila['serie']}" for fila in item.generado)]
                for i, pagina in enumerate(paginas_texto(lineas)):
                    agregar(leer_pdf(BytesIO(pagina), item.titulo), item.titulo if i == 0 else "")
            elif item.ruta:
                try:
                    with almacenamiento().open(item.ruta, "rb") as archivo:
                        archivo.seek(0, SEEK_END)
                        acumulado += archivo.tell()
                        if acumulado > MAX_BYTES:
                            raise ValidationError("El legajo supera los 60 MB.")
                        archivo.seek(0)
                        agregar(leer_pdf(archivo, item.titulo), item.titulo)
                except FileNotFoundError as exc:
                    raise ValidationError(f"El archivo «{item.titulo}» no está disponible.") from exc
        writer.write(salida)
        salida.seek(0)
        return salida
    except Exception:
        salida.close()
        raise
    finally:
        writer.close()
