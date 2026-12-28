"""Donaciones: categoría aparte con valor de referencia (#39). Nunca son gasto."""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.accounts.models import Membresia, Usuario
from .models import ConcesionFinanciera, Donacion, Gasto, ObligacionFinanciera, RepartoGasto
from .procesamiento import procesar_siguiente, solicitar_reparto
from . import test_reportes


class DonacionesTests(APITestCase):
    setUp = test_reportes.ReportesFinanzasTests.setUp
    gasto = test_reportes.ReportesFinanzasTests.gasto
    URL = "/api/reportes-finanzas/donaciones/"

    def donar(self, valor="5000.00", **extra):
        datos = {
            "institucion": self.institucion.pk, "area": self.area.pk, "periodo_economico": str(self.mes),
            "valor_referencia": valor, "donante": "Fundación Vecinos", "descripcion": "Camilla ortopédica", **extra,
        }
        return self.client.post(self.URL, datos, format="json")

    def test_registra_donacion_con_valor_de_referencia_y_donante(self):
        r = self.donar()
        self.assertEqual(r.status_code, 201, r.data)
        d = Donacion.objects.get()
        self.assertEqual((d.valor_referencia, d.donante, d.registrado_por), (Decimal("5000.00"), "Fundación Vecinos", self.usuario))
        self.assertEqual(r.data["valor_referencia"], "5000.00")

    def test_valida_valor_de_referencia_donante_y_periodo(self):
        for valor in ("0", "-1", "abc"):
            self.assertEqual(self.donar(valor).status_code, 400, valor)
        self.assertEqual(self.donar(donante="  ").status_code, 400)
        self.assertEqual(self.donar(periodo_economico=str(self.mes.replace(day=2))).status_code, 400)
        self.assertEqual(Donacion.objects.count(), 0)
        with self.assertRaises(ValidationError):
            Donacion.objects.create(institucion=self.institucion, periodo_economico=self.mes, valor_referencia=Decimal("0"), donante="X")

    def test_valor_desconocido_se_declara_y_nunca_se_informa_como_cero(self):
        self.donar("100.00")
        r = self.donar(None, descripcion="Mobiliario usado")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertIsNone(r.data["valor_referencia"])
        d = self.consultar().data["donaciones"]
        self.assertEqual((d["total"], d["cantidad"], d["sin_valor"]), ("100.00", 2, 1))
        listado = self.client.get(self.URL, self.parametros).data
        self.assertEqual([f["valor_referencia"] for f in listado["resultados"]], ["100.00", None])
        self.assertEqual(listado["resumen"]["sin_valor"], 1)
        comparativa = self.client.get("/api/reportes-finanzas/comparativa/", self.parametros).data
        self.assertEqual((comparativa["actual"]["donaciones"]["sin_valor"], comparativa["anterior"]["donaciones"]["sin_valor"]), (1, 0))

    def test_si_ninguna_tiene_valor_conocido_no_hay_total(self):
        self.donar(None)
        d = self.consultar().data["donaciones"]
        self.assertEqual((d["total"], d["cantidad"], d["sin_valor"]), (None, 1, 1))

    def test_omitir_el_valor_no_equivale_a_declararlo_desconocido(self):
        datos = {"institucion": self.institucion.pk, "periodo_economico": str(self.mes), "donante": "Fundación Vecinos"}
        for extra in ({}, {"valor_referencia": ""}):
            r = self.client.post(self.URL, {**datos, **extra}, format="json")
            self.assertEqual(r.status_code, 400, r.data)
            self.assertIn("valor_referencia", r.data)
        self.assertEqual(Donacion.objects.count(), 0)

    def test_exige_permiso_de_registrar_gastos(self):
        sin = Usuario.objects.create_user("sin@demo.local", "x")
        m = Membresia.objects.create(usuario=sin, institucion=self.institucion, rol=Membresia.Rol.ADMINISTRATIVO)
        c = ConcesionFinanciera.objects.create(membresia=m, accion=ConcesionFinanciera.Accion.VER_GASTOS)
        c.areas.add(self.area)
        self.client.force_authenticate(sin)
        self.assertEqual(self.donar().status_code, 403)
        self.assertEqual(Donacion.objects.count(), 0)

    def test_no_suma_en_gasto_aprobado_ni_por_aprobar_y_se_informa_aparte(self):
        self.gasto("100.00")
        self.donar("5000.00")
        self.donar("250.50", area=None)
        r = self.consultar()
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["aprobados"], "100.00")
        self.assertEqual(r.data["pendientes_aprobacion"], "0.00")
        self.assertEqual(r.data["cantidad_registros"], 1)
        self.assertEqual(r.data["donaciones"]["total"], "5250.50")
        self.assertEqual(r.data["donaciones"]["cantidad"], 2)
        self.assertIn("no es gasto", r.data["donaciones"]["nota"].lower())

    def test_resumen_respeta_filtro_de_area(self):
        self.donar("10.00")
        self.donar("20.00", area=self.otra.pk)
        r = self.consultar(area=self.area.pk)
        self.assertEqual(r.data["donaciones"]["total"], "10.00")

    def test_comparativa_informa_donaciones_por_mes_sin_tocar_gasto(self):
        self.gasto("100.00")
        self.donar("700.00")
        r = self.client.get("/api/reportes-finanzas/comparativa/", self.parametros)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["actual"]["donaciones"]["total"], "700.00")
        self.assertEqual(r.data["anterior"]["donaciones"]["total"], "0.00")
        self.assertEqual(r.data["actual"]["aprobados"], "100.00")
        self.assertTrue(all("donaciones" in m for m in r.data["serie"]))

    def test_no_genera_reparto_ni_obligacion_y_no_altera_el_reparto_del_gasto(self):
        gasto = self.gasto("100.00")
        solicitar_reparto(gasto.pk)
        self.donar("9999.00")
        procesar_siguiente()
        self.assertEqual(RepartoGasto.objects.exclude(gasto=gasto).count(), 0)
        self.assertEqual(ObligacionFinanciera.objects.count(), 0)
        r = self.consultar()
        self.assertEqual(r.data["sin_distribuir"], "100.00")
        self.assertEqual(Gasto.objects.count(), 1)

    def test_gasto_regular_sin_donaciones_conserva_su_resumen(self):
        self.gasto("100.01")
        r = self.consultar()
        self.assertEqual((r.data["aprobados"], r.data["cantidad_registros"]), ("100.01", 1))
        self.assertEqual((r.data["donaciones"]["total"], r.data["donaciones"]["cantidad"]), ("0.00", 0))

    def test_listado_de_donaciones_del_periodo(self):
        self.donar("10.00")
        r = self.client.get(self.URL, self.parametros)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([d["valor_referencia"] for d in r.data["resultados"]], ["10.00"])

    def test_no_se_edita_ni_elimina(self):
        self.donar("10.00")
        d = Donacion.objects.get()
        d.donante = "Otro"
        with self.assertRaises(ValidationError):
            d.save()
        with self.assertRaises(ValidationError):
            d.delete()

    def consultar(self, **filtros):
        return self.client.get("/api/reportes-finanzas/", {**self.parametros, **filtros})
