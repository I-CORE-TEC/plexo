"""Valores provisorios de Reintegros (#508).

OSTEL todavía no definió estas reglas (D1–D15 en `docs/REINTEGROS.md`). Están
juntas acá para poder cambiarlas sin tocar el circuito.
"""

# Clave → (nombre que lee la persona, ayuda, obligatorio al presentar). D1.
DOCUMENTOS = {
    "factura": ("Factura", "La que te dio el prestador.", True),
    "indicacion": ("Indicación médica", "El pedido o la receta del profesional.", True),
    "cbu": ("Certificado de CBU", "De la cuenta donde querés recibir el dinero.", True),
}
OTRO = "otro"
MAX_OTROS = 5
FORMATOS = {
    "application/pdf": {".pdf"},
    "image/jpeg": {".jpg", ".jpeg"},
    "image/png": {".png"},
    "image/webp": {".webp"},
}
LIMITE_MB = 10

# D8: el texto legal lo tiene que redactar y aprobar la obra social. La versión
# queda guardada en cada solicitud: cambiarla obliga a volver a aceptar.
TERMINOS_VERSION = "provisorio-1"
TERMINOS_PROVISORIOS = True
TERMINOS_TEXTO = (
    "Declaro que los datos y los documentos que presento son verdaderos y corresponden a una prestación que pagué. "
    "Autorizo a mi obra social a usarlos para evaluar este reintegro."
)

# De estos salen los datos fiscales que se auditan y se autorizan. Si llega uno
# nuevo, sus datos se cargan otra vez; después de auditar, además, el trámite
# vuelve a Auditoría administrativa.
DOCUMENTOS_FISCALES = {
    "factura": ("cuit_emisor", "punto_venta", "numero_comprobante", "cae", "importe_fiscal"),
    "cbu": ("cbu",),
}

# Documentos que necesita Liquidación. La indicación médica es información de salud.
DOCUMENTOS_LIQUIDACION = ("factura", "cbu")
