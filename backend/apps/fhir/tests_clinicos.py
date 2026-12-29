"""Recursos clínicos y profesionales de la fachada FHIR (#514 a #517)."""
import json
from datetime import date
from decimal import Decimal

from django.utils import timezone

from apps.accounts.models import LegajoProfesional, Membresia, Usuario
from apps.auditoria.models import AccesoClinico
from apps.imagenes.models import ReferenciaDicom
from apps.laboratorio.models import CodigoLoinc, InformeLaboratorio, PrestadorLaboratorio, ResultadoLaboratorio
from apps.registros.models import Ciudadano, Estudio, HistoriaClinica

from . import recursos
from .clinicos import RECURSOS
from .test_perfil_ar import (
    ORGANIZATION, ORGANIZATION_CON_CUIT, PATIENT, PATIENT_CON_CODIGO, PATIENT_SIN_DOCUMENTO, PRACTITIONER,
    apartamientos, validar_r4,
)
from .tests import FhirTestCase

R = ResultadoLaboratorio
UID = "1.2.826.0.1.3680043.8.498.1"
CLINICOS = [t for t, r in RECURSOS.items() if r.historia is not None]


class ClinicosTestCase(FhirTestCase):
    def setUp(self):
        super().setUp()
        self.paciente.refresh_from_db()
        self.hc = HistoriaClinica.objects.create(
            ciudadano=self.paciente, condiciones="Hipertensión, diabetes tipo 2",
            antecedentes_por=self.user, antecedentes_at=timezone.now())
        self.pedido = Estudio.objects.create(historia=self.hc, tipo="Ecografía", fecha=date(2026, 8, 1), autor="Ana Ruiz")
        self.lab = Estudio.objects.create(
            historia=self.hc, tipo="Laboratorio", fecha=date(2026, 8, 2), realizado=True, autor="Ana Ruiz")
        self.glucosa = CodigoLoinc.objects.create(
            codigo="2345-7", version="2.83", nombre="Glucose [Mass/volume] in Serum or Plasma", estado="ACTIVE")
        self.resultado = self.crear(valor_numerico=Decimal("126.5"), unidad="mg/dL", rango_minimo=70, rango_maximo=110)
        self.imagen = ReferenciaDicom.objects.create(
            estudio=self.pedido, study_uid=UID, modalidad="CT\\SR", descripcion="TC", fecha=date(2026, 8, 1),
            estado="confirmada", asociada_por=self.user)
        self.admin = Usuario.objects.create_user("adm@test.local", "x", nombre="Eva", apellido="Paz")
        Membresia.objects.create(usuario=self.admin, institucion=self.inst, rol="admin", activo=True)
        LegajoProfesional.objects.create(usuario=self.user, matricula="MN 1234", especialidad="Clínica médica")
        # Un paciente de otra institución con lo mismo.
        hc = HistoriaClinica.objects.create(ciudadano=self.ajeno, condiciones="Asma")
        ajeno = Estudio.objects.create(historia=hc, tipo="Ajeno", fecha=date(2026, 8, 1))
        self.ajenos = {
            "Condition": hc.pk, "ServiceRequest": ajeno.pk, "DiagnosticReport": ajeno.pk,
            "Observation": R.objects.create(estudio=ajeno, analisis="Ajeno", valor_texto="x").pk,
            "ImagingStudy": ReferenciaDicom.objects.create(
                estudio=ajeno, study_uid=f"{UID}.9", estado="confirmada", asociada_por=self.user).pk,
        }

    def crear(self, **datos):
        return R.objects.create(**{"estudio": self.lab, "analisis": "Glucemia", "loinc": self.glucosa, **datos})

    def confirmar(self, r):
        r.confirmar(self.user, "MN 1234")
        r.save()

    def buscar(self, consulta):
        r, d = self.get(f"/fhir/{consulta}")
        self.assertEqual(r.status_code, 200, d)
        return [e["resource"] for e in d["entry"] if e["search"]["mode"] == "match"], d

    def uno(self, tipo, pk):
        r, d = self.get(f"/fhir/{tipo}/{pk}")
        self.assertEqual(r.status_code, 200, d)
        return d

    propios = property(lambda self: {
        "Condition": self.hc.pk, "ServiceRequest": self.pedido.pk, "DiagnosticReport": self.lab.pk,
        "Observation": self.resultado.pk, "ImagingStudy": self.imagen.pk})


class ConformidadTests(ClinicosTestCase):
    def test_todo_lo_que_se_emite_es_r4_valido(self):
        self.crear(valor_texto="Negativo", loinc=None)
        self.crear(valor_numerico=Decimal("5"), comparador="<")
        self.crear(valor_numerico=Decimal("5"), estado="anulado")
        Ciudadano.objects.create(institucion=self.inst, nombre="", apellido="")
        for tipo in ("Patient", "Encounter", "Organization", *CLINICOS):
            encontrados, sobre = self.buscar(tipo)
            self.assertTrue(encontrados, tipo)
            with self.subTest(tipo=tipo):
                validar_r4(sobre)
            for recurso in encontrados:
                with self.subTest(tipo=tipo, id=recurso["id"]):
                    validar_r4(recurso)
        validar_r4(self.get("/fhir/metadata")[1])

    def test_patient_se_aparta_de_core_ar_solo_en_lo_documentado(self):
        self.assertEqual(apartamientos(recursos.patient(self.paciente)), PATIENT)
        self.paciente.codigo = "CIU-1"
        self.assertEqual(apartamientos(recursos.patient(self.paciente)), PATIENT_CON_CODIGO)
        self.paciente.codigo = self.paciente.documento = ""
        self.assertEqual(apartamientos(recursos.patient(self.paciente)), PATIENT_SIN_DOCUMENTO)

    def test_organization_se_aparta_de_core_ar_solo_en_lo_documentado(self):
        self.assertEqual(apartamientos(recursos.organization(self.inst)), ORGANIZATION_CON_CUIT)
        self.assertEqual(apartamientos(recursos.organization(self.otra)), ORGANIZATION)

    def test_practitioner_se_aparta_de_core_ar_solo_en_lo_documentado(self):
        self.client.force_authenticate(self.admin)
        [profesional], sobre = self.buscar("Practitioner")
        validar_r4(sobre)
        self.assertEqual(apartamientos(profesional), PRACTITIONER)

    def test_no_se_declara_un_perfil_que_no_se_cumple(self):
        self.assertNotIn("meta", recursos.patient(self.paciente))


class PermisosTests(ClinicosTestCase):
    def test_lo_de_otra_institucion_no_se_ve_ni_se_confirma(self):
        for tipo, pk in self.ajenos.items():
            with self.subTest(tipo=tipo):
                self.assertEqual(self.get(f"/fhir/{tipo}/{pk}")[0].status_code, 404)
                self.assertNotIn(str(pk), [r["id"] for r in self.buscar(tipo)[0]])
                self.assertEqual(self.buscar(f"{tipo}?patient={self.ajeno.pk}")[1]["total"], 0)

    def test_sin_la_capacidad_da_403(self):
        # El administrativo admite pacientes pero no ve la historia clínica.
        Membresia.objects.filter(usuario=self.user).update(rol="administrativo")
        self.client.force_authenticate(Usuario.objects.get(pk=self.user.pk))
        for tipo, pk in {**self.propios, "Practitioner": self.user.pk}.items():
            with self.subTest(tipo=tipo):
                self.assertEqual(self.get(f"/fhir/{tipo}/{pk}")[0].status_code, 403)
                self.assertEqual(self.get(f"/fhir/{tipo}")[0].status_code, 403)

    def test_la_capacidad_en_una_institucion_no_alcanza_a_otra(self):
        # Médico en una y administrativo en la otra: ve la historia sólo de la primera.
        Membresia.objects.create(usuario=self.user, institucion=self.otra, rol="administrativo", activo=True)
        self.client.force_authenticate(Usuario.objects.get(pk=self.user.pk))
        for tipo, pk in self.ajenos.items():
            with self.subTest(tipo=tipo):
                self.assertEqual(self.get(f"/fhir/{tipo}/{pk}")[0].status_code, 404)

    def test_no_se_escribe_y_el_rechazo_viene_en_fhir(self):
        for tipo, pk in self.propios.items():
            for r in (self.client.post(f"/fhir/{tipo}", {}, format="json"), self.client.delete(f"/fhir/{tipo}/{pk}")):
                self.assertEqual(r.status_code, 405)
                self.assertEqual(json.loads(r.content)["resourceType"], "OperationOutcome")

    def test_sin_credenciales_no_se_lee_nada(self):
        self.client.force_authenticate(None)
        for tipo, pk in self.propios.items():
            self.assertEqual(self.get(f"/fhir/{tipo}/{pk}")[0].status_code, 401)

    def test_el_medico_no_lista_profesionales_igual_que_en_la_api(self):
        self.assertEqual(self.get("/fhir/Practitioner")[0].status_code, 403)

    def test_solo_profesionales_activos_con_matricula_de_la_institucion(self):
        def otro(correo, inst, matricula, activo=True):
            u = Usuario.objects.create_user(correo, "x", nombre="N", apellido=correo)
            Membresia.objects.create(usuario=u, institucion=inst, rol="medico", activo=activo)
            LegajoProfesional.objects.create(usuario=u, matricula=matricula)
        otro("sur@test.local", self.otra, "MN 9")
        otro("baja@test.local", self.inst, "MN 8", activo=False)
        otro("sin@test.local", self.inst, "  ")
        self.client.force_authenticate(self.admin)
        self.assertEqual([r["id"] for r in self.buscar("Practitioner")[0]], [str(self.user.pk)])
        self.assertEqual(self.buscar("Practitioner?identifier=MN 1234")[1]["total"], 1)
        self.assertEqual(self.buscar("Practitioner?identifier=http://otro|MN 1234")[1]["total"], 0)
        self.assertEqual(self.buscar("Practitioner?family=ruiz")[1]["total"], 1)


class AuditoriaTests(ClinicosTestCase):
    def test_leer_deja_registro_a_nombre_del_paciente(self):
        for tipo, pk in self.propios.items():
            AccesoClinico.objects.all().delete()
            self.uno(tipo, pk)
            [acceso] = AccesoClinico.objects.all()
            self.assertEqual((acceso.ciudadano, acceso.tipo, acceso.recurso, acceso.institucion_id),
                             (self.paciente, "detalle", RECURSOS[tipo].modelo, self.inst.pk))

    def test_buscar_por_paciente_queda_a_su_nombre_aunque_no_haya_nada(self):
        solo = Ciudadano.objects.create(institucion=self.inst, nombre="Sin", apellido="Historia")
        for tipo in CLINICOS:
            AccesoClinico.objects.all().delete()
            self.assertEqual(self.buscar(f"{tipo}?patient={solo.pk}")[1]["total"], 0)
            self.assertEqual(AccesoClinico.objects.get().ciudadano, solo)

    def test_un_listado_de_dos_instituciones_queda_en_las_dos(self):
        Membresia.objects.create(usuario=self.user, institucion=self.otra, rol="medico", activo=True)
        self.client.force_authenticate(Usuario.objects.get(pk=self.user.pk))
        for tipo in CLINICOS:
            AccesoClinico.objects.all().delete()
            self.buscar(tipo)
            self.assertEqual(set(AccesoClinico.objects.values_list("institucion_id", flat=True)),
                             {self.inst.pk, self.otra.pk}, tipo)


class BusquedaTests(ClinicosTestCase):
    def test_por_paciente_en_todas_las_formas_y_400_si_no_se_entiende(self):
        for tipo in CLINICOS:
            for forma in (self.paciente.pk, f"Patient/{self.paciente.pk}", f"http://x/fhir/Patient/{self.paciente.pk}"):
                self.assertGreaterEqual(self.buscar(f"{tipo}?patient={forma}")[1]["total"], 1)
            for mala in ("abc", "²", "Practitioner/1", "urn:uuid:9"):
                self.assertEqual(self.get(f"/fhir/{tipo}?patient={mala}")[0].status_code, 400, mala)

    def test_un_id_sin_forma_da_404_en_fhir(self):
        for tipo in RECURSOS:
            for pk in ("abc", "²", "9" * 30):
                r, d = self.get(f"/fhir/{tipo}/{pk}")
                self.assertIn(r.status_code, (403, 404))
                self.assertEqual(d["resourceType"], "OperationOutcome")

    def test_pagina_sin_repetir_ni_saltear(self):
        for n in range(4):
            self.crear(valor_numerico=n)
        vistos, url = [], "/fhir/Observation?_count=2"
        while url:
            _, d = self.get(url)
            self.assertEqual(d["total"], 5)
            vistos += [e["resource"]["id"] for e in d["entry"]]
            url = next((e["url"] for e in d["link"] if e["relation"] == "next"), None)
        self.assertEqual((len(vistos), len(set(vistos))), (5, 5))

    def test_las_consultas_no_crecen_con_las_filas(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        def contar():
            cuenta = {}
            for tipo in CLINICOS:
                with CaptureQueriesContext(connection) as consultas:
                    self.buscar(tipo)
                cuenta[tipo] = len(consultas)
            return cuenta

        antes = contar()
        prestador = PrestadorLaboratorio.objects.create(nombre="Lab", credencial_hash="h")
        for n in range(6):
            persona = Ciudadano.objects.create(institucion=self.inst, nombre="P", apellido=str(n), documento=f"3000{n}")
            hc = HistoriaClinica.objects.create(ciudadano=persona, condiciones="Asma", antecedentes_por=self.user)
            e = Estudio.objects.create(historia=hc, tipo="L", fecha=date(2026, 8, 3))
            if n % 2:
                InformeLaboratorio.objects.create(estudio=e, prestador=prestador, institucion=self.inst, numero=str(n))
            viejo = self.crear(estudio=e, valor_numerico=1, autor=self.user)
            self.crear(estudio=e, valor_numerico=2, corrige=viejo)
            ReferenciaDicom.objects.create(
                estudio=e, study_uid=f"{UID}.{n}", estado="confirmada", asociada_por=self.user)
        self.assertEqual(contar(), antes)

    def test_observation_se_busca_por_codigo(self):
        self.crear(loinc=None, valor_texto="x")
        self.assertEqual(self.buscar("Observation?code=http://loinc.org|2345-7")[1]["total"], 1)
        self.assertEqual(self.buscar("Observation?code=2345-7,9-9")[1]["total"], 1)
        self.assertEqual(self.buscar("Observation?code=http://snomed.info/sct|2345-7")[1]["total"], 0)

    def test_un_parametro_que_no_se_aplica_se_avisa(self):
        _, d = self.buscar("Observation?date=ge2099-01-01")
        self.assertIn("date", d["entry"][-1]["resource"]["issue"][0]["diagnostics"])


class ContenidoTests(ClinicosTestCase):
    def test_condition_es_texto_sin_codigo(self):
        d = self.uno("Condition", self.hc.pk)
        self.assertEqual(d["code"], {"text": "Hipertensión, diabetes tipo 2"})
        self.assertNotIn("clinicalStatus", d)

    def test_decir_que_no_hay_antecedentes_no_es_una_condicion(self):
        for texto in ("", "Ninguna", "no refiere.", "Sin antecedentes patológicos", "Niega", "-", "S/D"):
            HistoriaClinica.objects.filter(pk=self.hc.pk).update(condiciones=texto)
            with self.subTest(texto=texto):
                self.assertEqual(self.buscar("Condition")[1]["total"], 0)
        # Ante la duda, se emite.
        for texto in ("No tiene diabetes, sí asma", "Sin antecedentes de alergia; HTA", "Nódulo"):
            HistoriaClinica.objects.filter(pk=self.hc.pk).update(condiciones=texto)
            with self.subTest(texto=texto):
                self.assertEqual(self.buscar("Condition")[1]["total"], 1)

    def test_service_request_segun_se_haya_realizado(self):
        d = self.uno("ServiceRequest", self.pedido.pk)
        self.assertEqual((d["status"], d["authoredOn"], d["requester"]["display"]), ("active", "2026-08-01", "Ana Ruiz"))
        self.assertEqual(d["code"], {"text": "Ecografía"})
        d = self.uno("ServiceRequest", self.lab.pk)
        self.assertEqual((d["status"], d["occurrenceDateTime"]), ("completed", "2026-08-02"))
        self.assertEqual(self.buscar("ServiceRequest?status=active")[1]["total"], 1)
        self.assertEqual(self.buscar("ServiceRequest?status=revoked")[1]["total"], 0)

    def test_un_informe_externo_no_es_un_pedido(self):
        p = PrestadorLaboratorio.objects.create(nombre="Laboratorio Sur", credencial_hash="h")
        InformeLaboratorio.objects.create(estudio=self.lab, prestador=p, institucion=self.inst, numero="A-1", nota="Hemólisis")
        self.assertEqual(self.get(f"/fhir/ServiceRequest/{self.lab.pk}")[0].status_code, 404)
        d = self.uno("DiagnosticReport", self.lab.pk)
        self.assertNotIn("basedOn", d)
        self.assertEqual((d["performer"], d["conclusion"]), ([{"display": "Laboratorio Sur"}], "Hemólisis"))
        self.assertNotIn("basedOn", self.uno("Observation", self.resultado.pk))

    def test_observation_con_valor_rango_y_codigo(self):
        d = self.uno("Observation", self.resultado.pk)
        self.assertEqual(d["valueQuantity"], {"value": 126.5, "unit": "mg/dL"})
        self.assertEqual(d["referenceRange"], [{"low": {"value": 70, "unit": "mg/dL"}, "high": {"value": 110, "unit": "mg/dL"}}])
        self.assertEqual(d["interpretation"][0]["coding"][0]["code"], "H")
        self.assertEqual(d["code"]["coding"][0]["code"], "2345-7")
        self.assertEqual(d["status"], "preliminary")
        self.confirmar(self.resultado)
        self.assertEqual(self.uno("Observation", self.resultado.pk)["status"], "final")

    def test_un_valor_critico_no_sale_como_alto(self):
        for bandera in ("HH", "LL", "AA"):
            d = self.uno("Observation", self.crear(bandera=bandera, valor_numerico="9").pk)
            self.assertEqual(d["interpretation"][0]["coding"][0]["code"], bandera)

    def test_sin_codigo_asignado_no_se_inventa_uno(self):
        d = self.uno("Observation", self.crear(loinc=None, valor_texto="Negativo").pk)
        self.assertEqual((d["code"], d["valueString"]), ({"text": "Glucemia"}, "Negativo"))
        self.assertNotIn("interpretation", d)

    def test_una_correccion_da_de_baja_el_valor_viejo(self):
        self.confirmar(self.resultado)
        self.assertEqual(self.uno("DiagnosticReport", self.lab.pk)["status"], "final")
        nuevo = self.crear(valor_numerico=100, corrige=self.resultado)
        self.assertEqual(self.uno("Observation", self.resultado.pk)["status"], "entered-in-error")
        d = self.uno("DiagnosticReport", self.lab.pk)
        self.assertEqual((d["status"], [r["reference"] for r in d["result"]]), ("partial", [f"Observation/{nuevo.pk}"]))
        self.confirmar(nuevo)
        self.assertEqual(self.uno("Observation", nuevo.pk)["status"], "corrected")
        self.assertEqual(self.uno("DiagnosticReport", self.lab.pk)["status"], "corrected")

    def test_un_informe_con_todo_anulado_no_queda_como_valido(self):
        R.objects.filter(pk=self.resultado.pk).update(estado="anulado")
        d = self.uno("DiagnosticReport", self.lab.pk)
        self.assertEqual(d["status"], "entered-in-error")
        self.assertNotIn("result", d)

    def test_imaging_study_no_dice_donde_estan_las_imagenes(self):
        with self.settings(IMAGENES_PACS_URL="http://pacs-interno:8042/dicom-web", IMAGENES_VISOR_URL="https://visor.test"):
            r, d = self.get(f"/fhir/ImagingStudy/{self.imagen.pk}")
        self.assertEqual(d["identifier"][0]["value"], f"urn:oid:{UID}")
        self.assertEqual([m["code"] for m in d["modality"]], ["CT", "SR"])
        self.assertNotIn("endpoint", d)
        self.assertNotIn("pacs-interno", json.dumps(d))
        self.assertNotIn("visor.test", json.dumps(d))

    def test_las_imagenes_sin_confirmar_no_salen(self):
        for estado in ("revision", "rechazada"):
            ReferenciaDicom.objects.filter(pk=self.imagen.pk).update(estado=estado)
            self.assertEqual(self.get(f"/fhir/ImagingStudy/{self.imagen.pk}")[0].status_code, 404)
            self.assertEqual(self.buscar("ImagingStudy")[1]["total"], 0)
