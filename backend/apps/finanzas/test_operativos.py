"""Tramo 4b (#9, #11): precio promedio ponderado y hechos costeables operativos.

Decisiones del dueño: valuación "Precio promedio ponderado" (no FIFO) y fuentes
costeables "Todas a la vez" (farmacia, estudios y traslados).
"""
from datetime import datetime, timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.accounts.models import Membresia, Usuario
from apps.casos.models import Caso
from apps.farmacia import motor
from apps.farmacia.models import CostoPromedioInsumo, Deposito, Insumo, Lote
from apps.flujos.models import Flujo, VersionFlujo
from apps.instituciones.models import Area, Institucion
from apps.red.models import Traslado
from apps.registros.models import Ciudadano, Estudio, HistoriaClinica

from .models import (
    CostoOperativo,
    DefinicionComponente,
    HechoAtencionCosteable,
    HechoCosteableOperativo,
    Prestacion,
    ValorComponente,
)
from .operativos import costear_pendientes_operativos

Fuente = HechoCosteableOperativo.Fuente


class OperativosBase(APITestCase):
    def setUp(self):
        self.admin = Usuario.objects.create_superuser("op@demo.local", "x", nombre="Op")
        self.inst = Institucion.objects.create(nombre="Hospital operativo")
        self.destino = Institucion.objects.create(nombre="Hospital destino")
        self.area = Area.objects.create(institucion=self.inst, nombre="Guardia")
        self.central = Deposito.objects.create(institucion=self.inst, nombre="Central", central=True)
        self.botiquin = Deposito.objects.create(institucion=self.inst, area=self.area, nombre="Botiquín")
        self.insumo = Insumo.objects.create(
            institucion=self.inst, nombre="Dipirona", presentacion="Ampolla 1 g", requiere_lote=False,
        )
        flujo = Flujo.objects.create(institucion=self.inst, area=self.area, titulo="Guardia")
        self.version = VersionFlujo.objects.create(flujo=flujo, numero=1)
        self.ciudadano = Ciudadano.objects.create(institucion=self.inst, nombre="Ana", apellido="T")
        self.caso = Caso.objects.create(
            institucion=self.inst, version=self.version, ciudadano=self.ciudadano, area_actual=self.area,
        )
        self.mes = timezone.localdate().replace(day=1)

    def valor(self, fuente, codigo, importe, desde=None):
        prestacion, _ = Prestacion.objects.get_or_create(institucion=self.inst, codigo=codigo, defaults={"nombre": codigo})
        componente = DefinicionComponente.objects.create(
            prestacion=prestacion, codigo=f"{codigo}-C", nombre=codigo, fuente=fuente,
        )
        return componente, ValorComponente.objects.create(
            componente=componente, importe=Decimal(importe),
            vigente_desde=desde or timezone.now() - timedelta(days=30),
        )


class PromedioPonderadoTests(OperativosBase):
    def test_promedio_tras_dos_ingresos_y_consumo_valuado_al_promedio(self):
        """100 a $10 y 300 a $20 -> promedio $17,5; consumir 4 = $70,00 con el costo unitario congelado."""
        motor.ingresar(self.central, self.insumo, 100, autor=self.admin, costo_unitario="10")
        motor.ingresar(self.central, self.insumo, 300, autor=self.admin, costo_unitario="20")
        self.assertEqual(CostoPromedioInsumo.objects.get(insumo=self.insumo).costo_unitario, Decimal("17.5000"))

        (mov,) = motor.consumir(self.central, self.insumo, 4, caso=self.caso, autor=self.admin)
        hecho = HechoCosteableOperativo.objects.get(fuente=Fuente.FARMACIA, origen_id=mov.pk)
        self.assertEqual(hecho.costo_unitario, Decimal("17.5000"))
        self.assertEqual(hecho.cantidad, 4)
        self.assertIsNone(hecho.area)  # la central no cuelga de un área
        self.assertEqual(hecho.caso_id, self.caso.pk)
        self.assertEqual(hecho.costo.importe, Decimal("70.00"))
        # Consumir no mueve el promedio.
        self.assertEqual(CostoPromedioInsumo.objects.get(insumo=self.insumo).costo_unitario, Decimal("17.5000"))
        # El consumo desde un botiquín de área queda imputado a esa área.
        motor.transferir(self.central, self.botiquin, self.insumo, 10, autor=self.admin)
        (mov2,) = motor.consumir(self.botiquin, self.insumo, 1, autor=self.admin, motivo="x")
        self.assertEqual(HechoCosteableOperativo.objects.get(origen_id=mov2.pk).area, self.area)

    def test_el_ingreso_pondera_por_el_stock_que_queda_tras_consumir(self):
        motor.ingresar(self.central, self.insumo, 100, autor=self.admin, costo_unitario="10")
        motor.consumir(self.central, self.insumo, 60, autor=self.admin, motivo="x")
        motor.ingresar(self.central, self.insumo, 60, autor=self.admin, costo_unitario="20")
        # (40 x 10 + 60 x 20) / 100 = 16
        self.assertEqual(CostoPromedioInsumo.objects.get(insumo=self.insumo).costo_unitario, Decimal("16.0000"))

    def test_el_promedio_se_redondea_una_vez_a_cuatro_decimales(self):
        motor.ingresar(self.central, self.insumo, 1, autor=self.admin, costo_unitario="10")
        motor.ingresar(self.central, self.insumo, 2, autor=self.admin, costo_unitario="10.0001")
        # (10 + 20.0002) / 3 = 10.00006666... -> 10.0001
        self.assertEqual(CostoPromedioInsumo.objects.get(insumo=self.insumo).costo_unitario, Decimal("10.0001"))

    def test_el_costo_cero_exige_motivo_y_no_se_redondea_en_silencio(self):
        with self.assertRaises(motor.ErrorStock):
            motor.ingresar(self.central, self.insumo, 5, autor=self.admin, costo_unitario="0")
        motor.ingresar(self.central, self.insumo, 5, autor=self.admin, costo_unitario="0", motivo_costo_cero="Donado")
        with self.assertRaises(motor.ErrorStock):
            motor.ingresar(self.central, self.insumo, 5, autor=self.admin, costo_unitario="1.23456")
        with self.assertRaises(motor.ErrorStock):
            motor.ingresar(self.central, self.insumo, 5, autor=self.admin, costo_unitario="-1")

    def test_consumo_sin_promedio_conocido_queda_sin_valor_y_no_se_revalua(self):
        motor.ingresar(self.central, self.insumo, 10, autor=self.admin)  # ingreso sin precio
        (mov,) = motor.consumir(self.central, self.insumo, 2, autor=self.admin, motivo="x")
        hecho = HechoCosteableOperativo.objects.get(fuente=Fuente.FARMACIA, origen_id=mov.pk)
        self.assertIsNone(hecho.costo_unitario)
        self.assertFalse(CostoOperativo.objects.filter(hecho=hecho).exists())  # nunca $0 implícito
        # Un ingreso con precio posterior no revalúa hacia atrás el consumo ya registrado.
        motor.ingresar(self.central, self.insumo, 10, autor=self.admin, costo_unitario="5")
        costear_pendientes_operativos()
        self.assertFalse(CostoOperativo.objects.filter(hecho=hecho).exists())

    def test_ingreso_sin_precio_no_cambia_el_promedio(self):
        motor.ingresar(self.central, self.insumo, 10, autor=self.admin, costo_unitario="8")
        motor.ingresar(self.central, self.insumo, 90, autor=self.admin)
        self.assertEqual(CostoPromedioInsumo.objects.get(insumo=self.insumo).costo_unitario, Decimal("8.0000"))

    def test_un_hecho_por_movimiento_y_el_origen_es_unico(self):
        motor.ingresar(self.central, self.insumo, 10, autor=self.admin, costo_unitario="8")
        (mov,) = motor.consumir(self.central, self.insumo, 2, autor=self.admin, motivo="x")
        hecho = HechoCosteableOperativo.objects.get(origen_id=mov.pk, fuente=Fuente.FARMACIA)
        with self.assertRaises(IntegrityError), transaction.atomic():
            HechoCosteableOperativo.objects.create(
                institucion=self.inst, fuente=Fuente.FARMACIA, origen_id=mov.pk, ocurrida_en=timezone.now(),
            )
        with self.assertRaises(Exception):
            hecho.cantidad = 99
            hecho.save()  # inmutable


class EstudiosYTrasladosTests(OperativosBase):
    def estudio(self, **kwargs):
        historia = HistoriaClinica.objects.get_or_create(ciudadano=self.ciudadano)[0]
        return Estudio.objects.create(historia=historia, tipo=kwargs.pop("tipo", "Radiografía"), fecha=self.mes, **kwargs)

    def test_un_estudio_realizado_genera_un_hecho_idempotente_costeado_por_catalogo(self):
        self.valor(DefinicionComponente.Fuente.ESTUDIO, "estudio", "1500.00")
        pendiente = self.estudio()  # sin realizar: no es costeable todavía
        self.assertFalse(HechoCosteableOperativo.objects.filter(fuente=Fuente.ESTUDIO).exists())
        pendiente.realizado = True
        pendiente.save()
        pendiente.save()  # reintento: el mismo origen no duplica
        hecho = HechoCosteableOperativo.objects.get(fuente=Fuente.ESTUDIO)
        self.assertEqual(hecho.origen_id, pendiente.pk)
        self.assertEqual(hecho.institucion, self.inst)
        self.assertEqual(hecho.costo.importe, Decimal("1500.00"))

    def test_el_tipo_de_estudio_elige_su_prestacion_y_sin_valor_se_recupera(self):
        self.valor(DefinicionComponente.Fuente.ESTUDIO, "estudio", "100.00")
        self.valor(DefinicionComponente.Fuente.ESTUDIO, "Ecografía", "900.00")
        eco = self.estudio(tipo="Ecografía", realizado=True)
        self.assertEqual(HechoCosteableOperativo.objects.get(origen_id=eco.pk).costo.importe, Decimal("900.00"))

        # Sin catálogo para otra institución: queda sin valor y no se inventa $0.
        otra = Institucion.objects.create(nombre="Otra")
        ciud = Ciudadano.objects.create(institucion=otra, nombre="Beto", apellido="T")
        e2 = Estudio.objects.create(
            historia=HistoriaClinica.objects.create(ciudadano=ciud), tipo="Radiografía", fecha=self.mes, realizado=True,
        )
        hecho = HechoCosteableOperativo.objects.get(origen_id=e2.pk, fuente=Fuente.ESTUDIO)
        self.assertFalse(CostoOperativo.objects.filter(hecho=hecho).exists())
        # Se carga el valor después y la recuperación lo costea con el valor vigente al hecho.
        prestacion = Prestacion.objects.create(institucion=otra, codigo="estudio", nombre="Estudio")
        comp = DefinicionComponente.objects.create(
            prestacion=prestacion, codigo="E", nombre="E", fuente=DefinicionComponente.Fuente.ESTUDIO,
        )
        ValorComponente.objects.create(componente=comp, importe=Decimal("250.00"), vigente_desde=hecho.ocurrida_en - timedelta(days=1))
        self.assertEqual(costear_pendientes_operativos(), (1, 1))
        self.assertEqual(hecho.costo.importe, Decimal("250.00"))

    def test_un_traslado_recibido_genera_un_hecho_idempotente(self):
        self.valor(DefinicionComponente.Fuente.TRASLADO, "traslado", "8000.00")
        t = Traslado.objects.create(
            origen=self.inst, destino=self.destino, caso_origen=self.caso, ciudadano=self.ciudadano,
        )
        self.assertFalse(HechoCosteableOperativo.objects.filter(fuente=Fuente.TRASLADO).exists())
        t.estado = Traslado.Estado.RECIBIDO
        t.llegada_at = timezone.now()
        t.save()
        t.save()
        hecho = HechoCosteableOperativo.objects.get(fuente=Fuente.TRASLADO)
        self.assertEqual((hecho.origen_id, hecho.institucion, hecho.area), (t.pk, self.inst, self.area))
        self.assertEqual(hecho.costo.importe, Decimal("8000.00"))


class ReporteOperativosTests(OperativosBase):
    def setUp(self):
        super().setUp()
        self.client.force_authenticate(self.admin)

    def test_el_reporte_muestra_cada_fuente_y_el_costo_unitario_de_farmacia(self):
        self.valor(DefinicionComponente.Fuente.ESTUDIO, "estudio", "1500.00")
        self.valor(DefinicionComponente.Fuente.TRASLADO, "traslado", "8000.00")
        motor.ingresar(self.central, self.insumo, 100, autor=self.admin, costo_unitario="10")
        motor.ingresar(self.central, self.insumo, 300, autor=self.admin, costo_unitario="20")
        motor.consumir(self.central, self.insumo, 4, caso=self.caso, autor=self.admin)
        Estudio.objects.create(
            historia=HistoriaClinica.objects.create(ciudadano=self.ciudadano), tipo="Radiografía",
            fecha=self.mes, realizado=True,
        )
        Traslado.objects.create(
            origen=self.inst, destino=self.destino, caso_origen=self.caso, ciudadano=self.ciudadano,
            estado=Traslado.Estado.RECIBIDO, llegada_at=timezone.now(),
        )
        # Un consumo de otro insumo sin promedio: sin valor, visible.
        otro = Insumo.objects.create(institucion=self.inst, nombre="Gasa", requiere_lote=False)
        motor.ingresar(self.central, otro, 10, autor=self.admin)
        motor.consumir(self.central, otro, 1, autor=self.admin, motivo="x")

        respuesta = self.client.get("/api/reportes-costos/", {
            "institucion": self.inst.pk, "periodo_economico": str(self.mes),
        })
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        datos = respuesta.json()
        fuentes = {f["fuente"]: f for f in datos["por_fuente"]}
        self.assertEqual(set(fuentes), {"atencion", "farmacia", "estudio", "traslado"})
        self.assertEqual((fuentes["farmacia"]["hechos"], fuentes["farmacia"]["sin_valor"], fuentes["farmacia"]["costo_conocido"]),
                         (2, 1, "70.00"))
        self.assertEqual(fuentes["estudio"]["costo_conocido"], "1500.00")
        self.assertEqual(fuentes["traslado"]["costo_conocido"], "8000.00")
        self.assertEqual(datos["costo_operativo_conocido"], "9570.00")
        dipirona = next(i for i in datos["farmacia_por_insumo"] if i["insumo"] == self.insumo.pk)
        self.assertEqual((dipirona["unidades"], dipirona["costo_unitario_aplicado"], dipirona["costo_conocido"]),
                         ("4", "17.5000", "70.00"))
        gasa = next(i for i in datos["farmacia_por_insumo"] if i["insumo"] == otro.pk)
        self.assertEqual((gasa["unidades_sin_valor"], gasa["costo_unitario_aplicado"]), ("1", None))
        # Los totales de atenciones no se mezclan con los operativos.
        self.assertEqual(datos["directo_conocido"], "0.00")

    def test_las_atenciones_existentes_siguen_igual(self):
        """El hecho de atención y su reporte no cambian por las fuentes nuevas."""
        HechoAtencionCosteable.objects.create(
            institucion=self.inst, area=self.area, area_origen_id=self.area.pk, evento_origen_id=1,
            caso_origen_id=1, nodo_origen_id=1, ocurrida_en=timezone.make_aware(
                datetime.combine(self.mes, datetime.min.time())) + timedelta(hours=10),
        )
        datos = self.client.get("/api/reportes-costos/", {
            "institucion": self.inst.pk, "periodo_economico": str(self.mes),
        }).json()
        self.assertEqual(datos["atenciones"], 1)
        self.assertEqual(datos["atenciones_incompletas"], 1)
        fuentes = {f["fuente"]: f for f in datos["por_fuente"]}
        self.assertEqual((fuentes["atencion"]["hechos"], fuentes["atencion"]["sin_valor"]), (1, 1))
        self.assertEqual(fuentes["farmacia"]["hechos"], 0)
