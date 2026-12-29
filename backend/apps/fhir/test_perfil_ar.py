"""
Conformidad con la guía argentina CORE-AR 0.5.0 y con FHIR R4 base (#514).

Dos controles: `fhir.resources` valida estructura y tipos de R4, y
`apartamientos` contrasta con el perfil argentino. Lo que PLEXO no cumple está
escrito acá, uno por uno: si aparece otro —o si se resuelve alguno— el test
falla y hay que actualizar la matriz de docs/funcionalidades/interoperabilidad-fhir.
"""
import json
from pathlib import Path

from django.test import SimpleTestCase
from fhir.resources.R4B import get_fhir_model_class

GUIA = json.loads((Path(__file__).parent / "perfiles" / "ar-fhir-core-0.5.0.json").read_text())

PATIENT = {
    "Patient.name:NombreLegal.family.extension: mínimo 1, hay 0",
    "Patient.name:NombreLegal.family.extension:FathersLastName: mínimo 1, hay 0",
}
# El código de paciente propio (`:ciu`) no entra en los dos identificadores que admite la guía.
PATIENT_CON_CODIGO = PATIENT | {"Patient.identifier: un elemento no es de ninguno de los tipos admitidos"}
PATIENT_SIN_DOCUMENTO = PATIENT | {
    "Patient.identifier: mínimo 2, hay 1", "Patient.identifier:DocumentoUnico: mínimo 1, hay 0"}
PRACTITIONER = {
    "Practitioner.identifier: mínimo 2, hay 1",
    "Practitioner.identifier:DocumentoUnico: mínimo 1, hay 0",
    "Practitioner.identifier:REFEPSid: mínimo 1, hay 0",
}
ORGANIZATION = {"Organization.identifier:REFESid: mínimo 1, hay 0"}
# La guía admite un solo identificador, y PLEXO emite el suyo y el CUIT.
ORGANIZATION_CON_CUIT = ORGANIZATION | {"Organization.identifier: máximo 1, hay 2"}


def _arbol(tipo):
    raiz = {"regla": {}, "hijos": {}, "tipos": {}}
    for regla in GUIA["perfiles"][tipo]["elementos"]:
        nodo = raiz
        for paso in regla["id"].split(".")[1:]:
            nombre, _, corte = paso.partition(":")
            nodo = nodo["hijos"].setdefault(nombre, {"regla": {}, "hijos": {}, "tipos": {}})
            if corte:
                nodo = nodo["tipos"].setdefault(corte, {"regla": {}, "hijos": {}, "tipos": {}})
        nodo["regla"] = regla
    return raiz


def _fijo(regla):
    return next((v for k, v in regla.items() if k.startswith(("fixed", "pattern"))), None)


def _contiene(valor, patron):
    if isinstance(patron, dict):
        return isinstance(valor, dict) and all(_contiene(valor.get(k), v) for k, v in patron.items())
    if isinstance(patron, list):
        return isinstance(valor, list) and all(any(_contiene(v, p) for v in valor) for p in patron)
    return valor == patron


def _es_del_tipo(valor, nodo, ruta):
    if ruta == "url":
        esperado = nodo["regla"]["type"][0]["profile"][0]
    else:
        esperado = _fijo(nodo["hijos"][ruta]["regla"])
    return isinstance(valor, dict) and valor.get(ruta) == esperado


def _revisar(nodo, valor, donde):
    fallas = []
    for nombre, hijo in nodo["hijos"].items():
        aqui = f"{donde}.{nombre}"
        crudo = valor.get(nombre) if isinstance(valor, dict) else None
        valores = crudo if isinstance(crudo, list) else [] if crudo is None else [crudo]
        fallas += _cantidad(hijo["regla"], valores, aqui)
        for v in valores:
            fijo = _fijo(hijo["regla"])
            if fijo is not None and not _contiene(v, fijo):
                fallas.append(f"{aqui}: tiene que ser {fijo!r}")
            fallas += _revisar(hijo, v, aqui)
        if not hijo["tipos"]:
            continue
        corte = hijo["regla"]["slicing"]
        ruta, sin_tipo = corte["discriminator"][0]["path"], list(valores)
        for tipo, sub in hijo["tipos"].items():
            propios = [v for v in valores if _es_del_tipo(v, sub, ruta)]
            sin_tipo = [v for v in sin_tipo if v not in propios]
            fallas += _cantidad(sub["regla"], propios, f"{aqui}:{tipo}")
            for v in propios:
                fallas += _revisar(sub, v, f"{aqui}:{tipo}")
        if corte["rules"] == "closed" and sin_tipo:
            fallas.append(f"{aqui}: un elemento no es de ninguno de los tipos admitidos")
    return fallas


def _cantidad(regla, valores, donde):
    fallas = []
    if len(valores) < (regla.get("min") or 0):
        fallas.append(f"{donde}: mínimo {regla['min']}, hay {len(valores)}")
    if regla.get("max") not in (None, "*") and len(valores) > int(regla["max"]):
        fallas.append(f"{donde}: máximo {regla['max']}, hay {len(valores)}")
    return fallas


def apartamientos(recurso):
    """En qué se aparta un recurso del perfil argentino de su tipo."""
    return set(_revisar(_arbol(recurso["resourceType"]), recurso, recurso["resourceType"]))


def validar_r4(recurso):
    """Levanta `ValidationError` si no es R4 válido. R4B sólo difiere en recursos que no se emiten."""
    get_fhir_model_class(recurso["resourceType"]).model_validate_json(json.dumps(recurso))


class ControlDelControlTests(SimpleTestCase):
    """El contraste tiene que aceptar uno bueno y encontrar lo que se rompe."""

    BUENO = {
        "resourceType": "Patient",
        "identifier": [
            {"use": "official", "system": "http://www.renaper.gob.ar/dni", "value": "1"},
            {"use": "usual", "system": "urn:x", "value": "2"}],
        "active": True,
        "name": [{"use": "official", "given": ["Ana"], "family": {"extension": [
            {"url": "http://hl7.org/fhir/StructureDefinition/humanname-fathers-family"}]}}],
    }

    def test_uno_conforme_no_tiene_apartamientos(self):
        self.assertEqual(apartamientos(self.BUENO), set())

    def test_encuentra_un_sistema_de_documento_equivocado(self):
        malo = json.loads(json.dumps(self.BUENO))
        malo["identifier"][0]["system"] = "http://otro"
        self.assertEqual(apartamientos(malo), {
            "Patient.identifier:DocumentoUnico.system: tiene que ser 'http://www.renaper.gob.ar/dni'"})

    def test_encuentra_un_identificador_que_la_guia_no_admite(self):
        malo = json.loads(json.dumps(self.BUENO))
        malo["identifier"].append({"use": "old", "value": "3"})
        self.assertIn("Patient.identifier: un elemento no es de ninguno de los tipos admitidos", apartamientos(malo))
