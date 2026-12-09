"""Identidad de reintento y referencia de comprobante de los gastos (issue #36)."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import connection, connections
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.test import APITestCase

from .models import ConceptoGasto, Gasto
from .services import ConflictoClaveReintento, registrar_gasto
from .test_cobros import CobrosSetup


class Preparacion(CobrosSetup):
    def preparar(self):
        super().setUp()
        self.concepto = ConceptoGasto.objects.create(institucion=self.institucion, codigo="LUZ", nombre="Electricidad")
        self.mes = timezone.localdate().replace(day=1)

    def cuerpo(self, **extra):
        datos = {
            "institucion": self.institucion.pk, "concepto": self.concepto.pk, "area": self.area.pk,
            "importe": "100.00", "periodo_economico": self.mes.isoformat(),
        }
        datos.update(extra)
        return datos


class GastosIdentidadApiTests(Preparacion, APITestCase):
    def setUp(self):
        self.preparar()
        self.client.force_authenticate(self.admin)

    def crear(self, **extra):
        return self.client.post("/api/gastos/", self.cuerpo(**extra), format="json")

    def test_misma_clave_y_misma_carga_devuelve_el_gasto_existente(self):
        clave = str(uuid4())
        primera = self.crear(clave_reintento=clave)
        segunda = self.crear(clave_reintento=clave)
        self.assertEqual(primera.status_code, 201, primera.data)
        self.assertEqual(segunda.status_code, 200, segunda.data)
        self.assertEqual(segunda.data["id"], primera.data["id"])
        self.assertEqual(Gasto.objects.count(), 1)

    def test_misma_clave_con_otra_carga_es_conflicto(self):
        clave = str(uuid4())
        self.assertEqual(self.crear(clave_reintento=clave).status_code, 201)
        respuesta = self.crear(clave_reintento=clave, importe="250.00")
        self.assertEqual(respuesta.status_code, 409, respuesta.data)
        self.assertIn("ya fue utilizada", respuesta.data["clave_reintento"][0])
        self.assertEqual(Gasto.objects.count(), 1)

    def test_sin_clave_conserva_el_comportamiento_anterior(self):
        self.assertEqual(self.crear().status_code, 201)
        self.assertEqual(self.crear().status_code, 201)
        self.assertEqual(Gasto.objects.count(), 2)

    def test_clave_invalida_se_rechaza(self):
        self.assertEqual(self.crear(clave_reintento="no-es-uuid").status_code, 400)

    def test_clave_no_convierte_otra_validacion_del_gasto_en_conflicto_de_reintento(self):
        with self.assertRaises(ValidationError):
            registrar_gasto(
                self.concepto,
                self.institucion,
                self.area,
                Decimal("100"),
                self.mes.replace(day=2),
                self.admin,
                clave_reintento=uuid4(),
            )
        self.assertEqual(Gasto.objects.count(), 0)

    def test_comprobante_repetido_crea_y_advierte_sin_bloquear(self):
        primero = self.crear(referencia_documento="FC-0001-123")
        self.assertEqual(primero.status_code, 201, primero.data)
        self.assertEqual(primero.data["advertencias"], [])
        segundo = self.crear(referencia_documento="  fc-0001-123 ")
        self.assertEqual(segundo.status_code, 201, segundo.data)
        self.assertEqual(Gasto.objects.count(), 2)
        self.assertEqual(
            segundo.data["advertencias"],
            [f"Ya existe un gasto con el comprobante fc-0001-123 (#{primero.data['id']})."],
        )
        self.assertEqual(segundo.data["referencia_documento"], "fc-0001-123")

    def test_comprobante_distinto_o_vacio_no_advierte(self):
        self.crear(referencia_documento="A-1")
        self.assertEqual(self.crear(referencia_documento="A-2").data["advertencias"], [])
        self.assertEqual(self.crear().data["advertencias"], [])
        self.assertEqual(self.crear().data["advertencias"], [])

    def test_el_reemplazo_no_advierte_contra_el_gasto_que_reemplaza(self):
        original = registrar_gasto(self.concepto, self.institucion, self.area, Decimal("100"), self.mes, self.admin, aprobado=False, referencia_documento="R-9")
        respuesta = self.crear(referencia_documento="R-9", reemplaza=original.pk, importe="120.00", aprobado=False)
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertEqual(respuesta.data["advertencias"], [])


@skipUnless(connection.vendor == "postgresql", "La concurrencia requiere PostgreSQL.")
class GastosIdentidadConcurrenciaTests(Preparacion, TransactionTestCase):
    def setUp(self):
        self.preparar()

    def test_dos_altas_simultaneas_con_la_misma_clave_crean_un_solo_gasto(self):
        clave = uuid4()
        barrera = Barrier(2)

        def alta():
            connections.close_all()
            try:
                barrera.wait(timeout=10)
                gasto = registrar_gasto(
                    self.concepto, self.institucion, self.area, Decimal("100"), self.mes, self.admin,
                    clave_reintento=clave,
                )
                return gasto.pk
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            ids = list(pool.map(lambda _: alta(), range(2)))
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(Gasto.objects.count(), 1)

    def test_misma_clave_con_distinto_concepto_simultaneo_crea_uno_y_conflicta_en_el_otro(self):
        otro = ConceptoGasto.objects.create(institucion=self.institucion, codigo="GAS", nombre="Gas")
        clave = uuid4()
        barrera = Barrier(2)

        def alta(concepto):
            connections.close_all()
            try:
                barrera.wait(timeout=10)
                registrar_gasto(concepto, self.institucion, self.area, Decimal("100"), self.mes, self.admin, clave_reintento=clave)
                return "ok"
            except ConflictoClaveReintento:
                return "conflicto"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            resultados = list(pool.map(alta, [self.concepto, otro]))
        self.assertCountEqual(resultados, ["ok", "conflicto"])
        self.assertEqual(Gasto.objects.count(), 1)

    def test_colision_de_base_despues_de_validar_clave_se_mapea_a_conflicto(self):
        otro = ConceptoGasto.objects.create(institucion=self.institucion, codigo="GAS", nombre="Gas")
        clave = uuid4()
        validar = Gasto.full_clean
        ganador_id = []

        def insertar_competidor_despues_de_validar(gasto, *args, **kwargs):
            resultado = validar(gasto, *args, **kwargs)
            if gasto.pk is None and gasto.clave_reintento == clave and gasto.concepto_id == self.concepto.pk:
                def registrar_competidor():
                    connections.close_all()
                    try:
                        return registrar_gasto(
                            otro,
                            self.institucion,
                            self.area,
                            Decimal("100"),
                            self.mes,
                            self.admin,
                            clave_reintento=clave,
                        ).pk
                    finally:
                        connections.close_all()

                with ThreadPoolExecutor(max_workers=1) as pool:
                    ganador_id.append(pool.submit(registrar_competidor).result(timeout=10))
            return resultado

        with patch.object(Gasto, "full_clean", insertar_competidor_despues_de_validar):
            with self.assertRaises(ConflictoClaveReintento):
                registrar_gasto(
                    self.concepto,
                    self.institucion,
                    self.area,
                    Decimal("100"),
                    self.mes,
                    self.admin,
                    clave_reintento=clave,
                )

        self.assertEqual(len(ganador_id), 1)
        self.assertEqual(Gasto.objects.count(), 1)
        ganador = Gasto.objects.get(institucion=self.institucion, clave_reintento=clave)
        self.assertEqual(ganador.pk, ganador_id[0])
        self.assertEqual(ganador.concepto_id, otro.pk)
        self.assertEqual(ganador.importe, Decimal("100.00"))

    def test_colision_antes_de_insert_usa_conflicto_de_negocio(self):
        otro = ConceptoGasto.objects.create(institucion=self.institucion, codigo="GAS", nombre="Gas")
        clave = uuid4()
        guardar = Gasto.save

        def guardar_con_competidor(gasto, *args, **kwargs):
            if gasto.pk is None and gasto.clave_reintento == clave and gasto.concepto_id == self.concepto.pk:
                with ThreadPoolExecutor(max_workers=1) as pool:
                    pool.submit(
                        registrar_gasto,
                        otro,
                        self.institucion,
                        self.area,
                        Decimal("100"),
                        self.mes,
                        self.admin,
                        clave_reintento=clave,
                    ).result()
            return guardar(gasto, *args, **kwargs)

        with patch.object(Gasto, "save", guardar_con_competidor):
            with self.assertRaises(ConflictoClaveReintento):
                registrar_gasto(
                    self.concepto,
                    self.institucion,
                    self.area,
                    Decimal("100"),
                    self.mes,
                    self.admin,
                    clave_reintento=clave,
                )

        self.assertEqual(Gasto.objects.count(), 1)

    def test_colision_no_oculta_otra_validacion_del_gasto(self):
        otro = ConceptoGasto.objects.create(institucion=self.institucion, codigo="GAS", nombre="Gas")
        clave = uuid4()
        guardar = Gasto.save

        def guardar_con_competidor(gasto, *args, **kwargs):
            if gasto.pk is None and gasto.clave_reintento == clave and gasto.concepto_id == self.concepto.pk:
                with ThreadPoolExecutor(max_workers=1) as pool:
                    pool.submit(
                        registrar_gasto,
                        otro,
                        self.institucion,
                        self.area,
                        Decimal("100"),
                        self.mes,
                        self.admin,
                        clave_reintento=clave,
                    ).result()
            return guardar(gasto, *args, **kwargs)

        with patch.object(Gasto, "save", guardar_con_competidor):
            with self.assertRaises(ValidationError):
                registrar_gasto(
                    self.concepto,
                    self.institucion,
                    self.area,
                    Decimal("100"),
                    self.mes.replace(day=2),
                    self.admin,
                    clave_reintento=clave,
                )

        self.assertEqual(Gasto.objects.count(), 1)
