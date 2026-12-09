"""Reparto por horas de internación: base proporcional a los minutos de cada caso."""
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models
from django.test import TestCase
from django.utils import timezone

from apps.casos.models import Caso
from apps.instituciones.models import Cama, EstadiaCama
from apps.registros.models import Ciudadano

from .models import ConceptoGasto, TrabajoReparto, HechoAtencionCosteable, ReglaRepartoActividad, RepartoGasto
from .reportes import resumir_gastos
from .models import Gasto
from .services import procesar_reparto_gasto, registrar_gasto, registrar_regla_reparto
from .test_cobros import CobrosSetup

MES = date(2026, 7, 1)


class RepartoHorasBase(CobrosSetup):
    def setUp(self):
        super().setUp()
        self.concepto = ConceptoGasto.objects.create(institucion=self.institucion, codigo="INT", nombre="Costos de internación")
        self.cama = Cama.objects.create(area=self.area, nombre="C1")
        self.inicio = timezone.make_aware(datetime(2026, 7, 10, 8, 0))
        self.seq = 0

    def regla(self, base=None, **extra):
        datos = {"base": base} if base else {}
        return registrar_regla_reparto(
            concepto=self.concepto, institucion=self.institucion, area=self.area,
            vigente_desde=MES, registrado_por=self.admin, **datos, **extra,
        )

    def caso_con(self, horas, atenciones=1):
        caso = Caso.objects.create(institucion=self.institucion, version=self.caso.version)
        if horas:
            EstadiaCama.objects.create(
                cama=self.cama, caso=caso, desde=self.inicio, hasta=self.inicio + timedelta(hours=horas),
            )
        for _ in range(atenciones):
            self.seq += 1
            HechoAtencionCosteable.objects.create(
                institucion=self.institucion, area=self.area, area_origen_id=self.area.pk,
                evento_origen_id=9000 + self.seq, caso=caso, caso_origen_id=caso.pk,
                nodo_origen_id=self.nodo.pk, ocurrida_en=self.inicio,
            )
        return caso

    def gasto(self, importe="1000.00"):
        return registrar_gasto(self.concepto, self.institucion, self.area, Decimal(importe), MES, self.admin)

    def importes(self, reparto):
        return {a.hecho.caso_origen_id: a.importe_centavos for a in reparto.atribuciones.select_related("hecho")}


class RepartoHorasTests(RepartoHorasBase, TestCase):
    def test_reparte_proporcional_a_las_horas_con_suma_exacta(self):
        self.regla("horas_internacion")
        a, b = self.caso_con(4), self.caso_con(8)
        reparto = procesar_reparto_gasto(self.gasto().pk)
        self.assertEqual(reparto.estado, RepartoGasto.Estado.DISTRIBUIDO)
        self.assertEqual(self.importes(reparto), {a.pk: 33333, b.pk: 66667})
        self.assertEqual(sum(self.importes(reparto).values()), 100000)
        self.assertEqual(reparto.minutos_base_total, 720)
        self.assertEqual(reparto.motivo_no_atribuido, "")

    def test_resto_de_centavos_es_determinista_por_mayor_resto_y_clave(self):
        self.regla("horas_internacion")
        casos = [self.caso_con(1) for _ in range(3)]
        reparto = procesar_reparto_gasto(self.gasto("100.00").pk)
        # 10000 / 3 = 3333,33: el centavo sobrante va al caso de menor clave.
        self.assertEqual(
            self.importes(reparto), {casos[0].pk: 3334, casos[1].pk: 3333, casos[2].pk: 3333},
        )

    def test_las_atribuciones_guardan_los_minutos_usados_como_base(self):
        self.regla("horas_internacion")
        a = self.caso_con(4)
        self.caso_con(8)
        reparto = procesar_reparto_gasto(self.gasto().pk)
        atribucion = reparto.atribuciones.get(hecho__caso_origen_id=a.pk)
        self.assertEqual(atribucion.minutos_base, 240)

    def test_caso_con_horas_y_sin_atencion_deja_su_parte_sin_distribuir_con_motivo(self):
        self.regla("horas_internacion")
        a = self.caso_con(4)
        self.caso_con(8, atenciones=0)
        reparto = procesar_reparto_gasto(self.gasto().pk)
        self.assertEqual(self.importes(reparto), {a.pk: 33333})
        self.assertEqual(reparto.motivo_no_atribuido, RepartoGasto.MotivoNoAtribuido.CASO_SIN_ATENCION)
        TrabajoReparto.objects.update(revision_procesada=models.F("revision"))
        resumen = resumir_gastos(Gasto.objects.all())
        # aprobado = distribuido + disponibilidad + sin distribuir
        self.assertEqual(resumen["distribuido"], "333.33")
        self.assertEqual(resumen["disponibilidad"], "0.00")
        self.assertEqual(resumen["sin_distribuir"], "666.67")

    def test_ningun_caso_con_atencion_queda_pendiente_con_motivo_visible(self):
        self.regla("horas_internacion")
        self.caso_con(4, atenciones=0)
        reparto = procesar_reparto_gasto(self.gasto().pk)
        self.assertEqual(reparto.estado, RepartoGasto.Estado.PENDIENTE)
        self.assertEqual(reparto.motivo, RepartoGasto.Motivo.SIN_ATENCIONES_PARA_ATRIBUIR)
        self.assertFalse(reparto.atribuciones.exists())

    def test_sin_horas_en_el_mes_todo_el_importe_queda_sin_atribuir_con_motivo(self):
        self.regla("horas_internacion")
        self.caso_con(0)  # atención sin estadía
        reparto = procesar_reparto_gasto(self.gasto().pk)
        self.assertEqual(reparto.estado, RepartoGasto.Estado.SIN_ACTIVIDAD)
        self.assertEqual(reparto.saldo_no_atribuido_centavos, 100000)
        self.assertEqual(reparto.motivo_no_atribuido, RepartoGasto.MotivoNoAtribuido.SIN_HORAS)
        self.assertFalse(reparto.atribuciones.exists())

    def test_regla_por_actividad_no_cambia_y_sigue_siendo_el_valor_por_defecto(self):
        regla = self.regla()
        self.assertEqual(regla.base, ReglaRepartoActividad.Base.ACTIVIDAD)
        a, b = self.caso_con(4), self.caso_con(8)
        reparto = procesar_reparto_gasto(self.gasto().pk)
        self.assertEqual(self.importes(reparto), {a.pk: 50000, b.pk: 50000})
        self.assertIsNone(reparto.minutos_base_total)
        self.assertEqual(reparto.motivo_no_atribuido, "")

    def test_la_base_horas_exige_area(self):
        with self.assertRaises(ValidationError):
            registrar_regla_reparto(
                concepto=self.concepto, institucion=self.institucion, area=None,
                vigente_desde=MES, registrado_por=self.admin, base="horas_internacion",
            )

    def test_la_huella_cambia_si_cambian_las_horas_y_es_idempotente_si_no(self):
        self.regla("horas_internacion")
        a = self.caso_con(4)
        self.caso_con(8)
        gasto = self.gasto()
        primero = procesar_reparto_gasto(gasto.pk)
        self.assertEqual(procesar_reparto_gasto(gasto.pk).pk, primero.pk)
        EstadiaCama.objects.filter(caso=a).update(hasta=self.inicio + timedelta(hours=8))
        segundo = procesar_reparto_gasto(gasto.pk)
        self.assertNotEqual(segundo.pk, primero.pk)
        self.assertEqual(segundo.version, 2)
        self.assertEqual(sum(self.importes(segundo).values()), 100000)


class RepartoHorasApiTests(RepartoHorasBase, TestCase):
    """La API expone la base de la regla y las horas usadas en cada reparto."""

    def test_crea_regla_por_horas_y_expone_horas_base_por_reparto_y_atribucion(self):
        from rest_framework.test import APIClient

        cliente = APIClient()
        cliente.force_authenticate(self.admin)
        respuesta = cliente.post("/api/reglas-reparto/", {
            "concepto": self.concepto.id, "institucion": self.institucion.id, "area": self.area.id,
            "vigente_desde": MES.isoformat(), "base": "horas_internacion",
        }, format="json")
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertEqual(respuesta.data["base"], "horas_internacion")
        self.assertEqual(respuesta.data["base_nombre"], "Horas de internación")
        a = self.caso_con(4)
        self.caso_con(8)
        reparto = procesar_reparto_gasto(self.gasto().pk)
        detalle = cliente.get(f"/api/repartos-gasto/{reparto.pk}/")
        self.assertEqual(detalle.status_code, 200, detalle.data)
        self.assertEqual(detalle.data["base"], "horas_internacion")
        self.assertEqual(detalle.data["horas_base"], "12.00")
        atribuciones = cliente.get(f"/api/repartos-gasto/{reparto.pk}/atribuciones/")
        self.assertEqual(atribuciones.status_code, 200, atribuciones.data)
        horas = sorted(fila["horas_base"] for fila in atribuciones.data["results"])
        self.assertEqual(horas, ["4.00", "8.00"])

    def test_regla_sin_base_sigue_siendo_por_actividad(self):
        from rest_framework.test import APIClient

        cliente = APIClient()
        cliente.force_authenticate(self.admin)
        respuesta = cliente.post("/api/reglas-reparto/", {
            "concepto": self.concepto.id, "institucion": self.institucion.id, "area": self.area.id,
            "vigente_desde": MES.isoformat(),
        }, format="json")
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertEqual(respuesta.data["base"], "actividad")
