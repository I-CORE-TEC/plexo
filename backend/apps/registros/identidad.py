"""
¿Los datos que trae otro sistema son de este paciente?

Lo usan los mensajes de laboratorio (HL7 v2) y los estudios por imágenes
(DICOM). Asociar un resultado a otra persona es el error más grave posible, así
que alcanza UNA diferencia para no asociar, y el documento solo no alcanza: un
dígito mal tipeado suele ser el documento de otra persona real.
"""
import re
import unicodedata

from .models import DOCUMENTOS_NN, normalizar_documento

# Códigos estables: se guardan y se muestran sin copiar los datos recibidos.
DISCREPANCIAS = {
    "sin_documento": "El dato recibido no trae el documento del paciente.",
    "documento": "El documento recibido no coincide con el de la ficha.",
    "apellido": "El apellido recibido no coincide con el de la ficha.",
    "nombre": "El nombre recibido no coincide con el de la ficha.",
    "nacimiento": "La fecha de nacimiento recibida no coincide con la de la ficha.",
    "sin_respaldo": "Sólo coincide el documento: no hay apellido ni fecha de nacimiento para comprobarlo.",
}


def _palabras(texto):
    sin_acentos = "".join(
        c for c in unicodedata.normalize("NFKD", str(texto or "")) if not unicodedata.combining(c))
    return set(re.findall(r"[a-z0-9]+", sin_acentos.lower()))


def discrepancias(ciudadano, *, documento="", apellido="", nombre="", nacimiento=None):
    """Lista de códigos de `DISCREPANCIAS`; vacía si los datos son de esta persona."""
    encontrado = []
    recibido = normalizar_documento(documento)
    if not recibido or recibido in DOCUMENTOS_NN:
        encontrado.append("sin_documento")
    elif recibido != normalizar_documento(ciudadano.documento):
        encontrado.append("documento")

    respaldos = 0
    for campo, valor, propio in (("apellido", apellido, ciudadano.apellido), ("nombre", nombre, ciudadano.nombre)):
        palabras, propias = _palabras(valor), _palabras(propio)
        if not palabras or not propias:
            continue
        # «PEREZ» y «PEREZ GOMEZ» son compatibles; «PEREZ» y «GOMEZ», no.
        if palabras <= propias or propias <= palabras:
            respaldos += campo == "apellido"
        else:
            encontrado.append(campo)
    if nacimiento and ciudadano.fecha_nacimiento:
        if nacimiento == ciudadano.fecha_nacimiento:
            respaldos += 1
        else:
            encontrado.append("nacimiento")
    if not encontrado and not respaldos:
        encontrado.append("sin_respaldo")
    return encontrado
