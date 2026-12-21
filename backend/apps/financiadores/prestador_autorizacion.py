"""Prestador sugerido y elección del prestador de una solicitud (#387, F3, P3, R13, D6).

La auditoría determina el prestador de las solicitudes que nacen sin él (origen
`ticket`, #384). PLEXO sugiere los prestadores con convenio vigente y arancel
vigente para la prestación:

1. Primero los de la zona del afiliado, después el resto («búsqueda ampliada»).
2. Dentro de cada grupo, por arancel de menor a mayor.

No hay coordenadas del afiliado ni geocodificación, así que la cercanía es la
zona (D6, a confirmar con OSTEL): la zona del afiliado es la zona del
financiador (#385) cuyo nombre coincide con su localidad o, si no, con su
partido. Sin zona del afiliado, la lista es completa y por arancel.

Elegir un prestador que no es el primero exige un motivo de la lista
`eleccion_prestador` (#385) u «Otro» con texto. Al elegir se completan
`institucion` y `convenio`; quedan en el historial la posición y el motivo.
"""
import unicodedata

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from apps.finanzas.models import Prestacion
from apps.instituciones.models import Institucion
from . import autorizaciones as a, models as m
from .auditoria_parametros import parametros
from .cobertura import arancel_aplicable
from .padron import RevisionObsoleta
from .permisos import AREA_DE_ETAPA, puede_actuar_area, puede_resolver_en_un_paso
from .vigencias import convenio_aplicable, convenios_vigentes

OTRO = "Otro"
PRIMERO = "Primer prestador sugerido"


def _normalizar(texto):
    texto = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    return " ".join(texto.lower().split())


def zona_afiliado(afiliado, zonas):
    """Zona del financiador que coincide con la localidad o, si no, con el partido del afiliado."""
    por_nombre = {_normalizar(zona): zona for zona in zonas}
    for dato in (afiliado.localidad, afiliado.partido):
        zona = por_nombre.get(_normalizar(dato))
        if zona:
            return zona
    return ""


def motivos_eleccion(financiador):
    return [*parametros(financiador).motivos.get("eleccion_prestador", []), OTRO]


def requerir_prestador_a_definir(solicitud):
    if solicitud.origen != "ticket":
        raise ValidationError("El prestador de esta solicitud lo define su origen.")


def _arancel(institucion_id, comun, convenio, ahora):
    """Menor arancel vigente entre las prestaciones del prestador vinculadas a la prestación común."""
    importes = []
    prestaciones = Prestacion.objects.filter(institucion_id=institucion_id, activo=True, vinculoprestacion__comun=comun)
    for prestacion in prestaciones:
        _, _, importe = arancel_aplicable(prestacion=prestacion, convenio=convenio, fecha=timezone.localdate(ahora), corte=ahora)
        if importe is not None:
            importes.append(importe)
    return min(importes) if importes else None


def prestadores_sugeridos(solicitud, ahora=None):
    requerir_prestador_a_definir(solicitud)
    ahora = ahora or timezone.now()
    financiador = solicitud.financiador
    zona = zona_afiliado(solicitud.afiliado, parametros(financiador).zonas)
    zonas = dict(m.ZonaPrestador.objects.filter(financiador=financiador).values_list("institucion_id", "zona"))
    ids = convenios_vigentes(ahora).filter(financiador=financiador).values_list("institucion_id", flat=True).distinct()
    filas = []
    for institucion in Institucion.objects.filter(pk__in=list(ids)).order_by("nombre", "pk"):
        convenio = convenio_aplicable(financiador.pk, institucion.pk, ahora)
        arancel = _arancel(institucion.pk, solicitud.comun, convenio, ahora) if convenio else None
        if arancel is None:
            continue
        zona_prestador = zonas.get(institucion.pk, "")
        filas.append({
            "institucion": institucion.pk, "nombre": institucion.nombre, "direccion": institucion.direccion,
            "zona": zona_prestador, "en_zona": bool(zona) and zona_prestador == zona,
            "convenio": convenio.pk, "arancel": f"{arancel:.2f}", "_arancel": arancel,
        })
    filas.sort(key=lambda fila: (not fila["en_zona"], fila["_arancel"], fila["nombre"], fila["institucion"]))
    for fila in filas:
        del fila["_arancel"]
    ampliada = bool(zona) and bool(filas) and not filas[0]["en_zona"]
    if not filas:
        aviso = "No hay prestadores con convenio y arancel vigente para esta prestación. Derivá la solicitud a Gerencia."
    elif ampliada:
        aviso = f"No hay prestadores con convenio en la zona {zona}: la búsqueda se amplió al resto de los prestadores."
    elif not zona:
        aviso = "El afiliado no tiene una zona reconocida en su domicilio: se muestran todos los prestadores por arancel."
    else:
        aviso = ""
    return {"zona_afiliado": zona, "sin_zona": not zona, "ampliada": ampliada, "aviso": aviso,
            "prestadores": filas, "eleccion_prestador": motivos_eleccion(financiador)}


def puede_elegir(usuario, solicitud):
    """Elige quien actúa en la etapa actual: el área profesional o Auditoría Administrativa."""
    area = AREA_DE_ETAPA.get(solicitud.etapa, solicitud.etapa)
    if area == "administrativa":
        return puede_resolver_en_un_paso(usuario, solicitud.financiador_id, solicitud)
    return puede_actuar_area(usuario, solicitud.financiador_id, area)


def requerir_elegir(usuario, solicitud):
    if not puede_elegir(usuario, solicitud):
        raise PermissionDenied("Elige el prestador quien tiene la designación del área que tiene la solicitud.")


def _motivo(financiador, posicion, motivo, texto):
    motivo, texto = " ".join(str(motivo or "").split()), " ".join(str(texto or "").split())
    if posicion == 1:
        return PRIMERO if not motivo else (f"{motivo}: {texto}" if texto else motivo)
    if not motivo:
        raise ValidationError({"motivo": "Indicá el motivo de elegir un prestador que no es el primero sugerido."})
    if motivo not in motivos_eleccion(financiador):
        raise ValidationError({"motivo": "Elegí un motivo de la lista."})
    if motivo == OTRO:
        if not texto:
            raise ValidationError({"texto": "Describí el motivo cuando elegís «Otro»."})
        return f"{OTRO}: {texto}"[:255]
    return (f"{motivo}: {texto}" if texto else motivo)[:255]


@transaction.atomic
def elegir_prestador(*, solicitud, usuario, revision, institucion, clave, motivo="", texto=""):
    clave = a._clave(clave)
    requerir_prestador_a_definir(solicitud)
    requerir_elegir(usuario, solicitud)
    obj = a.bloquear_solicitud(solicitud)
    requerir_elegir(usuario, obj)
    peticion = {"revision": revision, "institucion": institucion, "motivo": motivo or "", "texto": texto or ""}
    previo = a._reintento(clave, usuario, "elegir_prestador", peticion, obj)
    if previo:
        return previo
    if obj.revision != revision:
        raise RevisionObsoleta("La solicitud cambió. Actualizá la pantalla antes de continuar.")
    if obj.estado != "pendiente":
        raise ValidationError("Sólo se elige el prestador de una solicitud pendiente.")
    sugeridos = prestadores_sugeridos(obj)["prestadores"]
    posicion = next((i for i, fila in enumerate(sugeridos, 1) if fila["institucion"] == institucion), None)
    if posicion is None:
        raise ValidationError({"institucion": "Elegí un prestador de la lista sugerida."})
    texto_motivo = _motivo(obj.financiador, posicion, motivo, texto)
    obj.institucion_id, obj.convenio_id = institucion, sugeridos[posicion - 1]["convenio"]
    obj.revision += 1
    obj.save(update_fields=["institucion", "convenio", "revision", "actualizado"])
    a._evento(obj, usuario, clave, "elegir_prestador", obj.estado, texto_motivo, {**peticion, "posicion": posicion})
    return obj
