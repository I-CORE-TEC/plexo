"""
Recursos FHIR R4 de la historia clínica y del equipo profesional (#514 a #517).

La guía argentina CORE-AR 0.5.0 perfila Practitioner. Para Condition,
ServiceRequest, Observation, DiagnosticReport e ImagingStudy no trae perfil: se
emite R4 base. Lo que PLEXO no guarda se omite; nunca se completa.
"""
from django.utils import timezone

from .recursos import SISTEMA_LOCAL

LOINC = "http://loinc.org"
_V2 = "http://terminology.hl7.org/CodeSystem/v2-"
_INTERPRETACION = "http://terminology.hl7.org/CodeSystem/v3-ObservationInterpretation"
_INTERPRETACIONES = {"alto": ("H", "High"), "bajo": ("L", "Low"), "alterado": ("A", "Abnormal"), "": ("N", "Normal")}
# «Crítico» se informa sólo si lo marcó el laboratorio (ver `ResultadoLaboratorio.critico`).
_CRITICAS = {"HH": ("HH", "Critical high"), "LL": ("LL", "Critical low"), "AA": ("AA", "Critical abnormal")}


def _instante(dt):
    return timezone.localtime(dt).isoformat() if dt else None


def _limpio(valor):
    """Sin nulos, textos vacíos ni listas vacías: en FHIR no son válidos."""
    if isinstance(valor, dict):
        return {k: v for k, v in ((k, _limpio(v)) for k, v in valor.items()) if v not in (None, "", [], {})}
    if isinstance(valor, list):
        return [v for v in (_limpio(v) for v in valor) if v not in (None, "", [], {})]
    return valor


def _paciente(historia):
    return {"reference": f"Patient/{historia.ciudadano_id}"}


def _numero(decimal):
    """FHIR pide un número JSON, no un texto."""
    return int(decimal) if decimal == decimal.to_integral_value() else float(decimal)


# --------------------------------------------------------------------------- #
# Practitioner
# --------------------------------------------------------------------------- #
def practitioner(usuario) -> dict:
    """
    CORE-AR pide además el DNI y el identificador de REFEPS. PLEXO no los tiene.
    La matrícula va bajo un sistema propio: su texto no dice qué colegio la dio.
    """
    legajo = usuario.legajo
    matricula = legajo.matricula.strip()
    return _limpio({
        "resourceType": "Practitioner",
        "id": str(usuario.pk),
        "identifier": [{
            # Sin código: el de la tabla HL7 0203 es sólo para médicos, y acá hay otras profesiones.
            "type": {"text": "Matrícula profesional"},
            "system": f"{SISTEMA_LOCAL}:matricula", "value": matricula,
        }],
        "active": True,
        "name": [{"use": "official", "family": usuario.apellido, "given": [usuario.nombre],
                  "text": usuario.nombre_completo}],
        "qualification": [{
            "identifier": [{"system": f"{SISTEMA_LOCAL}:matricula", "value": matricula}],
            "code": {"text": legajo.especialidad.strip() or "Matrícula profesional"},
        }],
    })


# --------------------------------------------------------------------------- #
# Condition y ServiceRequest
# --------------------------------------------------------------------------- #
def condition(historia) -> dict:
    """
    Los antecedentes, como los escribió el equipo. Es UN texto por historia: no
    se parte en diagnósticos ni se codifica, y no se afirma si siguen activos.
    """
    autor = historia.antecedentes_por
    return _limpio({
        "resourceType": "Condition",
        "id": str(historia.pk),
        "identifier": [{"system": f"{SISTEMA_LOCAL}:antecedentes", "value": str(historia.pk)}],
        "code": {"text": historia.condiciones.strip()},
        "subject": _paciente(historia),
        "recordedDate": _instante(historia.antecedentes_at),
        "recorder": {"display": autor.nombre_completo} if autor else None,
    })


def service_request(estudio) -> dict:
    fecha = estudio.fecha.isoformat()
    return _limpio({
        "resourceType": "ServiceRequest",
        "id": str(estudio.pk),
        "identifier": [{"system": f"{SISTEMA_LOCAL}:estudio", "value": str(estudio.pk)}],
        "status": "completed" if estudio.realizado else "active",
        "intent": "order",
        "code": {"text": estudio.tipo},
        "subject": _paciente(estudio.historia),
        # PLEXO guarda una sola fecha: la del pedido, y al realizarse la del estudio.
        ("occurrenceDateTime" if estudio.realizado else "authoredOn"): fecha,
        "requester": {"display": estudio.autor},
    })


def _pedido(estudio):
    """El pedido de origen, si el estudio nació en PLEXO."""
    return None if hasattr(estudio, "informe_laboratorio") else [{"reference": f"ServiceRequest/{estudio.pk}"}]


# --------------------------------------------------------------------------- #
# Laboratorio
# --------------------------------------------------------------------------- #
def _reemplazado(resultado):
    return hasattr(resultado, "corregido_por")


def _estado_observation(r):
    # Un valor corregido o anulado sigue respondiendo por su id: quien ya lo
    # copió tiene que poder enterarse de que no vale más.
    if r.estado == r.Estado.ANULADO or _reemplazado(r):
        return "entered-in-error"
    if r.estado == r.Estado.PRELIMINAR:
        return "preliminary"
    return "corrected" if r.corrige_id else "final"


def _responsable(estudio, autor=None):
    informe = getattr(estudio, "informe_laboratorio", None)
    if informe:
        return [{"display": informe.prestador.nombre}]
    return [{"display": autor.nombre_completo}] if autor else None


def observation(r) -> dict:
    estudio = r.estudio
    recurso = {
        "resourceType": "Observation",
        "id": str(r.pk),
        "identifier": [{"system": f"{SISTEMA_LOCAL}:resultado", "value": str(r.pk)}],
        "basedOn": _pedido(estudio),
        "status": _estado_observation(r),
        "category": [{"coding": [{
            "system": "http://terminology.hl7.org/CodeSystem/observation-category",
            "code": "laboratory", "display": "Laboratory"}]}],
        "code": {
            "coding": [{"system": LOINC, "code": r.loinc.codigo, "display": r.loinc.nombre}] if r.loinc else None,
            "text": r.analisis,
        },
        "subject": _paciente(estudio.historia),
        "effectiveDateTime": _instante(r.fecha_muestra) or estudio.fecha.isoformat(),
        "issued": _instante(r.confirmado_at),
        "performer": _responsable(estudio, r.autor),
        "note": [{"text": t} for t in (
            r.nota, f"Corrige el resultado Observation/{r.corrige_id}." if r.corrige_id else "") if t],
    }
    if r.valor_numerico is not None:
        # Sin `system` UCUM: la unidad es la que escribió el laboratorio.
        recurso["valueQuantity"] = {
            "value": _numero(r.valor_numerico), "comparator": r.comparador, "unit": r.unidad}
    else:
        recurso["valueString"] = r.valor_texto
    desvio = r.fuera_de_rango
    if desvio is not None:
        codigo, nombre = _CRITICAS.get(r.bandera.strip().upper()) or _INTERPRETACIONES[desvio]
        recurso["interpretation"] = [{"coding": [{"system": _INTERPRETACION, "code": codigo, "display": nombre}]}]
    limite = lambda v: None if v is None else {"value": _numero(v), "unit": r.unidad}  # noqa: E731
    recurso["referenceRange"] = [{
        "low": limite(r.rango_minimo), "high": limite(r.rango_maximo), "text": r.rango_texto}]
    return _limpio(recurso)


def diagnostic_report(estudio) -> dict:
    """El informe de un estudio con resultados. `estudio.resultados` viene precargado."""
    vigentes = [r for r in estudio.resultados.all()
                if r.estado != r.Estado.ANULADO and not _reemplazado(r)]
    confirmados = bool(vigentes) and all(r.estado == r.Estado.CONFIRMADO for r in vigentes)
    if not vigentes:
        estado = "entered-in-error"
    elif not confirmados:
        # `partial` admite datos sin verificar; `preliminary` exige verificados.
        estado = "partial"
    else:
        estado = "corrected" if any(r.corrige_id for r in vigentes) else "final"
    informe = getattr(estudio, "informe_laboratorio", None)
    identificadores = [{"system": f"{SISTEMA_LOCAL}:estudio", "value": str(estudio.pk)}]
    if informe:
        identificadores.append({
            "system": f"{SISTEMA_LOCAL}:laboratorio:{informe.prestador_id}:informe", "value": informe.numero})
    return _limpio({
        "resourceType": "DiagnosticReport",
        "id": str(estudio.pk),
        "identifier": identificadores,
        "basedOn": _pedido(estudio),
        "status": estado,
        "category": [{"coding": [{"system": f"{_V2}0074", "code": "LAB", "display": "Laboratory"}]}],
        "code": {"text": estudio.tipo},
        "subject": _paciente(estudio.historia),
        "effectiveDateTime": estudio.fecha.isoformat(),
        "issued": _instante(max(r.confirmado_at for r in vigentes)) if confirmados else None,
        "performer": _responsable(estudio),
        "result": [{"reference": f"Observation/{r.pk}", "display": r.analisis} for r in vigentes],
        "conclusion": informe.nota if informe else None,
    })


# --------------------------------------------------------------------------- #
# Imágenes
# --------------------------------------------------------------------------- #
def imaging_study(referencia) -> dict:
    """
    Que las imágenes existen y cuáles son. No dice dónde: la dirección del PACS
    es interna y al visor sólo se entra desde la historia clínica.
    """
    return _limpio({
        "resourceType": "ImagingStudy",
        "id": str(referencia.pk),
        "identifier": [{"system": "urn:dicom:uid", "value": f"urn:oid:{referencia.study_uid}"}],
        "status": "available",
        "modality": [
            {"system": "http://dicom.nema.org/resources/ontology/DCM", "code": m}
            for m in referencia.modalidad.replace("\\", " ").replace(",", " ").split()],
        "subject": _paciente(referencia.estudio.historia),
        "started": referencia.fecha.isoformat() if referencia.fecha else None,
        "basedOn": _pedido(referencia.estudio),
        "description": referencia.descripcion,
    })
