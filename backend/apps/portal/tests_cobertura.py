"""
Portal del paciente (#185): autorizaciones y copagos dentro de «Mi cobertura».

Sólo lo propio: el afiliado tiene que ser uno de los que ya se le muestran a la
cuenta, y el registro de la institución (ciudadano o caso) no puede ser de otra
persona. Nunca se devuelven justificación, evidencia, número externo ni el caso.
"""
import json
from datetime import date
from decimal import Decimal

from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.accounts.models import Usuario
from apps.casos.models import Caso
from apps.financiadores.models import (
    AfiliacionCaso, Afiliado, Convenio, Financiador, Plan, PrestacionComun,
    ReservaCobertura, SolicitudAutorizacion, VinculoCiudadano,
)
from apps.finanzas.models import Prestacion
from apps.flujos.models import Flujo, VersionFlujo
from apps.instituciones.models import Institucion

from .tests_red import RedBase

PROHIBIDAS = ("justificacion", "evidencia", "numero_externo", "caso", "nodo", "creado_por", "resuelto_por")


class AutorizacionesYCopagosTests(RedBase):
    def setUp(self):
        super().setUp()
        self.staff = Usuario.objects.create_user("adm@test.local", "x", nombre="Diego")
        self.financiador = Financiador.objects.create(nombre="Mutual Norte", tipo="mutual")
        plan = Plan.objects.create(financiador=self.financiador, codigo="P1", nombre="Plan 210")
        self.afiliado = Afiliado.objects.create(
            financiador=self.financiador, numero="A-77", documento="34521521", nombre="Sosa Martina",
            plan=plan, desde=date(2025, 1, 1),
        )
        self.convenio = Convenio.objects.create(
            institucion=self.central, financiador=self.financiador, creado_por=self.staff,
        )
        self.comun = PrestacionComun.objects.create(codigo="CONS", nombre="Consulta clínica")
        self.prestacion = Prestacion.objects.create(
            institucion=self.central, codigo="CONS-H", nombre="Consulta interna",
        )

    def caso(self, ciudadano=None):
        flujo = Flujo.objects.create(institucion=self.central, titulo="F")
        version = VersionFlujo.objects.create(flujo=flujo, numero=Flujo.objects.count())
        return Caso.objects.create(institucion=self.central, version=version, ciudadano=ciudadano)

    def solicitud(self, afiliado=None, estado="aprobada", **extra):
        datos = dict(
            origen="manual", institucion=self.central, financiador=self.financiador, convenio=self.convenio,
            afiliado=afiliado or self.afiliado, comun=self.comun, cantidad_solicitada=3,
            justificacion="Dato interno", evidencia="Acta interna", numero_externo="EXT-9",
            creado_por=self.staff, estado=estado,
        )
        if estado == "aprobada":
            datos.update(cantidad_aprobada=1, vigencia_desde=date(2026, 9, 1), vigencia_hasta=date(2026, 12, 1))
        datos.update(extra)
        return SolicitudAutorizacion.objects.create(**datos)

    def reserva(self, caso, afiliado=None, importe="2000.00", aceptado=None, estado="reservada"):
        afiliacion = AfiliacionCaso.objects.create(caso=caso, afiliado=afiliado or self.afiliado)
        return ReservaCobertura.objects.create(
            caso=caso, afiliacion=afiliacion, afiliado=afiliado or self.afiliado,
            prestacion=self.prestacion, comun=self.comun, fecha=date(2026, 9, 10), cantidad=1,
            estado=estado, evaluacion={"importe_paciente": importe},
            aceptacion={"importe": aceptado} if aceptado else {},
        )

    def cobertura(self):
        r = self.get("cobertura/")
        self.assertEqual(r.status_code, 200, r.data)
        return r.data["coberturas"][0]

    def test_ve_sus_autorizaciones_y_el_motivo_solo_si_fue_rechazada(self):
        ok = self.solicitud(
            cantidad_aprobada=2, motivo_resolucion="No debería salir",
        )
        no = self.solicitud(estado="rechazada", motivo_resolucion="Falta orden médica")
        c = self.cobertura()
        por_id = {a["id"]: a for a in c["autorizaciones"]}
        self.assertEqual(set(por_id), {ok.id, no.id})
        self.assertEqual(por_id[ok.id]["estado"], "aprobada")
        self.assertEqual(por_id[ok.id]["estado_display"], "Aprobada")
        self.assertEqual(por_id[ok.id]["prestacion"], "Consulta clínica")
        self.assertEqual((por_id[ok.id]["cantidad_solicitada"], por_id[ok.id]["cantidad_aprobada"]), (3, 2))
        self.assertEqual(por_id[ok.id]["vigencia_desde"], date(2026, 9, 1))
        self.assertEqual(por_id[ok.id]["vigencia_hasta"], date(2026, 12, 1))
        self.assertNotIn("motivo", por_id[ok.id])
        self.assertEqual(por_id[no.id]["motivo"], "Falta orden médica")

    def test_ve_sus_copagos_con_reservado_y_aceptado(self):
        con = self.reserva(self.caso(self.en_central), importe="2000.00", aceptado="2000.00")
        sin = self.reserva(self.caso(None), importe="500.00")
        c = self.cobertura()
        por_id = {x["id"]: x for x in c["copagos"]}
        self.assertEqual(set(por_id), {con.id, sin.id})
        self.assertEqual(por_id[con.id]["prestacion"], "Consulta clínica")
        self.assertEqual(Decimal(por_id[con.id]["importe_reservado"]), Decimal("2000.00"))
        self.assertEqual(Decimal(por_id[con.id]["importe_aceptado"]), Decimal("2000.00"))
        self.assertIsNone(por_id[sin.id]["importe_aceptado"])
        self.assertEqual(por_id[con.id]["estado_display"], "Reservada")
        self.assertEqual(por_id[con.id]["institucion"], "Hospital Central")
        self.assertEqual(por_id[con.id]["fecha"], date(2026, 9, 10))

    def test_sin_copago_no_aparece_la_reserva(self):
        self.reserva(self.caso(None), importe="0.00")
        self.assertEqual(self.cobertura()["copagos"], [])

    def test_no_ve_lo_de_otra_persona(self):
        otro = Afiliado.objects.create(
            financiador=self.financiador, numero="B-1", documento="30111222", nombre="Otro", desde=date(2025, 1, 1),
        )
        self.solicitud(afiliado=otro)
        self.reserva(self.caso(self.otra), afiliado=otro)
        c = self.cobertura()
        self.assertEqual((c["autorizaciones"], c["copagos"]), ([], []))
        self.assertEqual([x["id"] for x in self.get("cobertura/").data["coberturas"]], [self.afiliado.id])

    def test_no_ve_lo_atado_a_un_ciudadano_descartado_ni_a_uno_ajeno(self):
        sur = Institucion.objects.create(nombre="Hospital Sur")
        cruzado = self.ciudadano(sur, "34521521", date(1950, 1, 1))
        propia = self.solicitud(ciudadano=self.en_central)
        self.solicitud(ciudadano=cruzado)
        self.solicitud(ciudadano=self.otra)
        propia_r = self.reserva(self.caso(self.en_norte))
        self.reserva(self.caso(cruzado))
        self.reserva(self.caso(self.otra))
        c = self.cobertura()
        self.assertEqual([a["id"] for a in c["autorizaciones"]], [propia.id])
        self.assertEqual([x["id"] for x in c["copagos"]], [propia_r.id])

    def test_no_expone_campos_internos(self):
        self.solicitud(
            ciudadano=self.en_central, estado="rechazada", motivo_resolucion="x",
        )
        self.reserva(self.caso(self.en_central))
        texto = json.dumps(self.get("cobertura/").data, default=str)
        for clave in PROHIBIDAS:
            self.assertNotIn(f'"{clave}"', texto)
        for valor in ("Dato interno", "Acta interna", "EXT-9", "Consulta interna"):
            self.assertNotIn(valor, texto)

    def test_ordena_las_mas_nuevas_primero_y_limita(self):
        ids = [self.solicitud().id for _ in range(25)]
        lista = self.cobertura()["autorizaciones"]
        self.assertEqual(len(lista), 20)
        self.assertEqual([a["id"] for a in lista], ids[::-1][:20])

    def test_cantidad_de_consultas_acotada(self):
        for _ in range(3):
            self.solicitud(ciudadano=self.en_central)
            self.reserva(self.caso(self.en_central))
        with CaptureQueriesContext(connection) as q:
            self.get("cobertura/")
        base = len(q)
        for _ in range(4):
            self.solicitud(ciudadano=self.en_central)
            self.reserva(self.caso(self.en_central))
        with CaptureQueriesContext(connection) as q:
            self.get("cobertura/")
        self.assertEqual(len(q), base)

    def test_la_cobertura_sin_registros_trae_listas_vacias(self):
        c = self.cobertura()
        self.assertEqual((c["autorizaciones"], c["copagos"]), ([], []))

    def test_un_vinculo_confirma_y_no_cambia_lo_que_se_ve(self):
        VinculoCiudadano.objects.create(afiliado=self.afiliado, ciudadano=self.en_norte, verificado_por=self.staff)
        self.solicitud()
        c = self.cobertura()
        self.assertTrue(c["confirmada"])
        self.assertEqual(len(c["autorizaciones"]), 1)
