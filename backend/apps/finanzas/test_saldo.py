"""Saldo a favor (#38): sobrepagos que quedan como crédito auditable de la contraparte."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from threading import Barrier
from unittest import skipUnless
from uuid import uuid4

from django.core.exceptions import ValidationError as ModelValidationError
from django.db import connection, connections
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.test import APITestCase

from apps.accounts.models import Membresia, Usuario
from apps.casos.models import Caso
from apps.financiadores import models as fin
from apps.flujos.models import Flujo, VersionFlujo
from apps.instituciones.models import Area, Institucion
from apps.registros.models import Ciudadano
from . import dinero
from .dinero import crear_obligacion_cobro, decidir_movimiento, estado_obligacion, registrar_movimiento
from .models import (ConcesionFinanciera, HechoAtencionCosteable, MovimientoDinero, MovimientoSaldo,
                     Prestacion, SaldoContraparte)
from .saldo import saldo_calculado


class DatosSaldo:
    """Hospital con un financiador que debe dos cargos, más un cargo sin contraparte."""

    def preparar(self):
        self.institucion = Institucion.objects.create(nombre="Hospital Saldo")
        self.area = Area.objects.create(institucion=self.institucion, nombre="Consultorios")
        self.admin = Usuario.objects.create_superuser("saldo-admin@test.local", "x")
        self.operador = Usuario.objects.create_user("saldo-operador@test.local", "x")
        membresia = Membresia.objects.create(usuario=self.operador, institucion=self.institucion, rol=Membresia.Rol.ADMINISTRATIVO)
        for accion in ("ver_dinero", "registrar_dinero", "corregir_dinero"):
            ConcesionFinanciera.objects.create(membresia=membresia, accion=accion, todas_las_areas=True)
        self.financiador = fin.Financiador.objects.create(nombre="Mutual del Valle", tipo="mutual")
        self.otro_financiador = fin.Financiador.objects.create(nombre="Otra Mutual", tipo="mutual")
        self.fecha = date(2026, 9, 1)
        self.contador = 1000
        self.cargo_a = self.cargo_financiador(self.financiador, "100.00")
        self.cargo_b = self.cargo_financiador(self.financiador, "80.00")
        self.cargo_otro = self.cargo_financiador(self.otro_financiador, "50.00")
        self.cargo_libre = self.cargo_sin_contraparte("100.00")

    def hecho(self, ciudadano=None):
        self.contador += 1
        return HechoAtencionCosteable.objects.create(
            institucion=self.institucion, area=self.area, area_origen_id=self.area.pk, evento_origen_id=self.contador,
            caso_origen_id=self.contador, ciudadano=ciudadano, ciudadano_origen_id=getattr(ciudadano, "pk", None),
            nodo_origen_id=self.contador, ocurrida_en=timezone.now(),
        )

    def cargo_sin_contraparte(self, importe):
        return crear_obligacion_cobro(hecho=self.hecho(), importe=importe, contraparte_nombre="Texto libre", contraparte_referencia="financiador:%d" % self.financiador.pk, clave=uuid4())

    def cargo_financiador(self, financiador, importe, ciudadano=None):
        """Cargo con el vínculo estructurado que crea la cobertura."""
        hecho = self.hecho(ciudadano)
        obligacion = crear_obligacion_cobro(hecho=hecho, importe=importe, contraparte_nombre=financiador.nombre, contraparte_referencia=f"financiador:{financiador.pk}", clave=uuid4())
        flujo = Flujo.objects.create(institucion=self.institucion, titulo=f"F{self.contador}")
        caso = Caso.objects.create(institucion=self.institucion, version=VersionFlujo.objects.create(flujo=flujo, numero=1))
        afiliado = fin.Afiliado.objects.create(financiador=financiador, numero=f"A{self.contador}", documento=f"D{self.contador}", nombre="Afiliado", desde=date(2026, 1, 1))
        afiliacion = fin.AfiliacionCaso.objects.create(caso=caso, afiliado=afiliado, estado="verificada", motivo="Prueba")
        prestacion = Prestacion.objects.create(institucion=self.institucion, codigo=f"P{self.contador}", nombre="Consulta")
        comun = fin.PrestacionComun.objects.create(codigo=f"C{self.contador}", nombre="Consulta")
        reserva = fin.ReservaCobertura.objects.create(caso=caso, afiliacion=afiliacion, afiliado=afiliado, prestacion=prestacion, comun=comun, fecha=date(2026, 9, 1), cantidad=1, evaluacion={}, hecho=hecho)
        fin.DistribucionCobro.objects.create(reserva=reserva, importe_financiador=Decimal(importe), obligacion_financiador=obligacion)
        return obligacion

    def cobrar(self, obligacion, importe, usuario=None, **kwargs):
        return registrar_movimiento(obligacion=obligacion, importe=importe, fecha=self.fecha, clave=uuid4(), usuario=usuario or self.admin, **kwargs)

    def aplicar(self, obligacion, importe, usuario=None, **kwargs):
        return dinero.aplicar_saldo(obligacion=obligacion, importe=importe, fecha=self.fecha, clave=uuid4(), usuario=usuario or self.admin, **kwargs)

    def saldo(self, financiador=None):
        return SaldoContraparte.objects.get(tipo_contraparte="financiador", contraparte_id=(financiador or self.financiador).pk)

    def credito(self, importe="30.00"):
        """Deja `importe` de saldo a favor del financiador, aprobado."""
        self.cobrar(self.cargo_a, Decimal("100.00") + Decimal(importe))
        return self.saldo()


class SobrepagoTests(DatosSaldo, APITestCase):
    def setUp(self):
        self.preparar()

    def test_sobrepago_acredita_saldo_solo_al_aprobarse(self):
        pendiente = self.cobrar(self.cargo_a, "130", usuario=self.operador)
        self.assertEqual((pendiente.estado, pendiente.importe, pendiente.excedente), ("pendiente_aprobacion", Decimal("100.00"), Decimal("30.00")))
        self.assertFalse(SaldoContraparte.objects.filter(saldo__gt=0).exists())
        self.assertFalse(MovimientoSaldo.objects.exists())
        decidir_movimiento(movimiento=pendiente, usuario=self.admin, aprobar=True)
        self.assertEqual(self.saldo().saldo, Decimal("30.00"))
        asiento = MovimientoSaldo.objects.get()
        self.assertEqual((asiento.tipo, asiento.importe, asiento.movimiento_origen_id), ("origen", Decimal("30.00"), pendiente.pk))
        self.assertEqual(estado_obligacion(self.cargo_a)["pendiente"], 0)
        # Aprobar de nuevo (idempotente) no acredita dos veces.
        decidir_movimiento(movimiento=pendiente, usuario=self.admin, aprobar=True)
        self.assertEqual(self.saldo().saldo, Decimal("30.00"))
        self.assertEqual(MovimientoSaldo.objects.count(), 1)

    def test_sobrepago_rechazado_no_crea_saldo(self):
        pendiente = self.cobrar(self.cargo_a, "130", usuario=self.operador)
        decidir_movimiento(movimiento=pendiente, usuario=self.admin, aprobar=False, motivo="No llegó el dinero")
        self.assertFalse(MovimientoSaldo.objects.exists())
        self.assertFalse(SaldoContraparte.objects.filter(saldo__gt=0).exists())
        self.assertEqual(estado_obligacion(self.cargo_a)["pendiente"], 100)

    def test_sobrepago_aprobado_de_entrada_acredita_en_el_momento(self):
        movimiento = self.cobrar(self.cargo_a, "130")
        self.assertEqual((movimiento.estado, movimiento.importe, movimiento.excedente), ("aprobado", Decimal("100.00"), Decimal("30.00")))
        self.assertEqual(self.saldo().saldo, Decimal("30.00"))

    def test_sin_contraparte_estructurada_se_rechaza_el_excedente(self):
        # El texto «financiador:N» escrito a mano no cuenta: no es un vínculo.
        with self.assertRaises(ValidationError) as error:
            self.cobrar(self.cargo_libre, "130")
        self.assertIn("contraparte", str(error.exception.detail))
        self.assertFalse(SaldoContraparte.objects.exists())
        self.assertEqual(self.cargo_libre.movimientos.count(), 0)

    def test_obligacion_a_pagar_conserva_el_rechazo(self):
        from .test_dinero import DatosDinero
        datos = DatosDinero()
        datos.preparar()
        with self.assertRaises(ValidationError):
            datos.movimiento("100.01")
        self.assertFalse(SaldoContraparte.objects.exists())

    def test_pago_parcial_y_completo_sin_excedente_no_cambia(self):
        parcial = self.cobrar(self.cargo_a, "40")
        self.assertEqual((parcial.importe, parcial.excedente), (Decimal("40.00"), Decimal("0.00")))
        self.cobrar(self.cargo_a, "60")
        self.assertEqual(estado_obligacion(self.cargo_a)["pendiente"], 0)
        self.assertFalse(SaldoContraparte.objects.exists())

    def test_obligacion_saldada_no_acepta_otro_cobro(self):
        self.cobrar(self.cargo_a, "100")
        with self.assertRaises(ValidationError):
            self.cobrar(self.cargo_a, "10")

    def test_dos_decimales_sin_redondeo_silencioso(self):
        for valor in ("130.005", "130.001"):
            with self.assertRaises(ValidationError):
                self.cobrar(self.cargo_a, valor)
        self.assertFalse(MovimientoDinero.objects.exists())

    def test_reintento_idempotente_no_duplica_saldo(self):
        datos = dict(obligacion=self.cargo_a, importe="130", fecha=self.fecha, clave=uuid4(), usuario=self.admin)
        primero = registrar_movimiento(**datos)
        self.assertEqual(registrar_movimiento(**datos).pk, primero.pk)
        self.assertEqual(self.saldo().saldo, Decimal("30.00"))

    def test_vista_previa_muestra_la_division(self):
        vista = dinero.previsualizar_movimiento(obligacion=self.cargo_a, importe="130", usuario=self.admin)
        self.assertEqual((vista["aplicado"], vista["excedente"], vista["genera_saldo"]), (Decimal("100.00"), Decimal("30.00"), True))
        self.assertIn("$ 100,00 se aplican a esta obligación y $ 30,00 quedan como saldo a favor de Mutual del Valle", vista["mensaje"])
        vista = dinero.previsualizar_movimiento(obligacion=self.cargo_a, importe="130", usuario=self.operador)
        self.assertFalse(vista["acredita_saldo_ahora"])
        self.assertIn("cuando el cobro esté aprobado", vista["mensaje"])
        self.assertFalse(MovimientoDinero.objects.exists())
        with self.assertRaises(ValidationError):
            dinero.previsualizar_movimiento(obligacion=self.cargo_libre, importe="130", usuario=self.admin)

    def test_escena_de_demo_deja_saldo_aplicable(self):
        from apps.demo.escenas_qa import EXCEDENTE_DEMO, cargar_saldo_a_favor_demo
        sobrepagado = cargar_saldo_a_favor_demo(self.financiador)
        self.assertEqual(self.saldo().saldo, EXCEDENTE_DEMO)
        self.assertEqual(estado_obligacion(sobrepagado)["pendiente"], 0)
        otro = next(c for c in (self.cargo_a, self.cargo_b) if c.pk != sobrepagado.pk)
        self.aplicar(otro, "10.00")
        self.assertEqual(self.saldo().saldo, EXCEDENTE_DEMO - Decimal("10.00"))

    def test_reintegro_del_cobro_original_no_incluye_el_excedente(self):
        movimiento = self.cobrar(self.cargo_a, "130")
        self.assertEqual(dinero.disponible_reintegro(movimiento), Decimal("100.00"))


class AplicacionTests(DatosSaldo, APITestCase):
    def setUp(self):
        self.preparar()
        self.credito("30.00")

    def test_aplicar_reduce_pendiente_y_saldo_con_asiento_vinculado(self):
        movimiento = self.aplicar(self.cargo_b, "20")
        self.assertEqual((movimiento.tipo, movimiento.estado, movimiento.importe), ("aplicacion_saldo", "aprobado", Decimal("20.00")))
        self.assertEqual(estado_obligacion(self.cargo_b)["pendiente"], Decimal("60.00"))
        self.assertEqual(self.saldo().saldo, Decimal("10.00"))
        asiento = MovimientoSaldo.objects.get(tipo="aplicacion")
        self.assertEqual((asiento.importe, asiento.movimiento_aplicacion_id, asiento.autor_id), (Decimal("20.00"), movimiento.pk, self.admin.pk))
        self.assertIn(movimiento, self.cargo_b.movimientos.all())

    def test_no_se_puede_gastar_mas_que_el_saldo(self):
        with self.assertRaises(ValidationError) as error:
            self.aplicar(self.cargo_b, "30.01")
        self.assertIn("saldo a favor disponible", str(error.exception.detail))
        self.assertEqual(self.saldo().saldo, Decimal("30.00"))
        self.assertEqual(estado_obligacion(self.cargo_b)["pendiente"], 80)

    def test_no_se_aplica_mas_que_lo_pendiente(self):
        self.cobrar(self.cargo_b, "70")
        with self.assertRaises(ValidationError):
            self.aplicar(self.cargo_b, "11")
        self.assertEqual(self.saldo().saldo, Decimal("30.00"))

    def test_otra_contraparte_no_usa_el_saldo(self):
        with self.assertRaises(ValidationError):
            self.aplicar(self.cargo_otro, "10")
        with self.assertRaises(ValidationError):
            self.aplicar(self.cargo_libre, "10")
        self.assertEqual(self.saldo().saldo, Decimal("30.00"))

    def test_dos_decimales_en_la_aplicacion(self):
        with self.assertRaises(ValidationError):
            self.aplicar(self.cargo_b, "10.005")
        with self.assertRaises(ValidationError):
            self.aplicar(self.cargo_b, "0")

    def test_aplicacion_requiere_el_permiso_de_registrar_dinero(self):
        sin_permiso = Usuario.objects.create_user("saldo-sin@test.local", "x")
        membresia = Membresia.objects.create(usuario=sin_permiso, institucion=self.institucion, rol=Membresia.Rol.ADMINISTRATIVO)
        ConcesionFinanciera.objects.create(membresia=membresia, accion="ver_dinero", todas_las_areas=True)
        with self.assertRaises(PermissionDenied):
            self.aplicar(self.cargo_b, "10", usuario=sin_permiso)

    def test_aplicacion_pendiente_reserva_y_rechazo_revierte_con_asiento(self):
        pendiente = self.aplicar(self.cargo_b, "20", usuario=self.operador)
        self.assertEqual(pendiente.estado, "pendiente_aprobacion")
        self.assertEqual(self.saldo().saldo, Decimal("10.00"))  # reservado: no se puede gastar dos veces
        with self.assertRaises(ValidationError):
            self.aplicar(self.cargo_b, "15")
        self.assertEqual(estado_obligacion(self.cargo_b)["pendiente"], 80)
        decidir_movimiento(movimiento=pendiente, usuario=self.admin, aprobar=False, motivo="Aplicación equivocada")
        self.assertEqual(self.saldo().saldo, Decimal("30.00"))
        reversion = MovimientoSaldo.objects.get(tipo="reversion")
        aplicacion = MovimientoSaldo.objects.get(tipo="aplicacion")
        self.assertEqual((reversion.importe, reversion.revierte_id), (Decimal("20.00"), aplicacion.pk))
        self.assertEqual(MovimientoSaldo.objects.count(), 3)  # nada se borró ni se editó
        decidir_movimiento(movimiento=pendiente, usuario=self.admin, aprobar=False, motivo="Aplicación equivocada")
        self.assertEqual(MovimientoSaldo.objects.filter(tipo="reversion").count(), 1)

    def test_aplicacion_pendiente_aprobada_no_mueve_el_saldo_otra_vez(self):
        pendiente = self.aplicar(self.cargo_b, "20", usuario=self.operador)
        decidir_movimiento(movimiento=pendiente, usuario=self.admin, aprobar=True)
        self.assertEqual(self.saldo().saldo, Decimal("10.00"))
        self.assertEqual(estado_obligacion(self.cargo_b)["pendiente"], 60)

    def test_reintento_idempotente_de_la_aplicacion(self):
        datos = dict(obligacion=self.cargo_b, importe="20", fecha=self.fecha, clave=uuid4(), usuario=self.admin)
        primero = dinero.aplicar_saldo(**datos)
        self.assertEqual(dinero.aplicar_saldo(**datos).pk, primero.pk)
        self.assertEqual(self.saldo().saldo, Decimal("10.00"))

    def test_una_aplicacion_no_se_devuelve_como_dinero(self):
        movimiento = self.aplicar(self.cargo_b, "20")
        self.assertEqual(dinero.disponible_reintegro(movimiento), 0)

    def test_libro_inmutable_y_saldo_igual_a_la_suma(self):
        self.aplicar(self.cargo_b, "20", usuario=self.operador)
        for asiento in MovimientoSaldo.objects.all():
            asiento.importe = Decimal("1.00")
            with self.assertRaises(ModelValidationError):
                asiento.save()
            with self.assertRaises(ModelValidationError):
                asiento.delete()
        saldo = self.saldo()
        self.assertEqual(saldo.saldo, saldo_calculado(saldo))
        with self.assertRaises(ModelValidationError):
            saldo.delete()

    def test_el_saldo_nunca_es_negativo_en_la_base(self):
        from django.db import IntegrityError, transaction
        with self.assertRaises(IntegrityError), transaction.atomic():
            SaldoContraparte.objects.filter(pk=self.saldo().pk).update(saldo=Decimal("-0.01"))


class SaldoApiYReportesTests(DatosSaldo, APITestCase):
    def setUp(self):
        self.preparar()
        self.client.force_authenticate(self.admin)

    def test_api_vista_previa_registrar_aplicar_y_listar(self):
        base = f"/api/obligaciones-financieras/{self.cargo_a.pk}"
        vista = self.client.post(f"{base}/previsualizar-movimiento/", {"importe": "130.00"}, format="json")
        self.assertEqual(vista.status_code, 200, vista.data)
        self.assertEqual((vista.data["aplicado"], vista.data["excedente"]), ("100.00", "30.00"))
        self.assertEqual(vista.data["contraparte"]["nombre"], "Mutual del Valle")
        registro = self.client.post(f"{base}/movimientos/", {"importe": "130.00", "fecha": "2026-09-01", "clave": str(uuid4())}, format="json")
        self.assertEqual(registro.status_code, 201, registro.data)
        self.assertEqual((registro.data["admite_saldo"], registro.data["saldo_a_favor"]), (True, "30.00"))
        lista = self.client.get("/api/obligaciones-financieras/saldos/", {"institucion": self.institucion.pk})
        self.assertEqual(lista.status_code, 200, lista.data)
        self.assertEqual([(f["contraparte_nombre"], f["saldo"]) for f in lista.data["results"]], [("Mutual del Valle", "30.00")])
        self.assertEqual([(a["tipo"], a["importe"], a["obligacion"]) for a in lista.data["results"][0]["asientos"]], [("origen", "30.00", self.cargo_a.pk)])
        aplicado = self.client.post(f"/api/obligaciones-financieras/{self.cargo_b.pk}/aplicar-saldo/", {"importe": "30.00", "fecha": "2026-09-01", "clave": str(uuid4())}, format="json")
        self.assertEqual(aplicado.status_code, 201, aplicado.data)
        self.assertEqual((aplicado.data["pendiente"], aplicado.data["saldo_a_favor"]), ("50.00", "0.00"))
        self.assertEqual(aplicado.data["movimientos"][0]["tipo"], "aplicacion_saldo")
        excedido = self.client.post(f"/api/obligaciones-financieras/{self.cargo_b.pk}/aplicar-saldo/", {"importe": "0.01", "fecha": "2026-09-01", "clave": str(uuid4())}, format="json")
        self.assertEqual(excedido.status_code, 400)

    def test_listado_exige_permiso_y_no_filtra_otra_institucion(self):
        otro = Usuario.objects.create_user("saldo-ajeno@test.local", "x")
        self.client.force_authenticate(otro)
        self.assertEqual(self.client.get("/api/obligaciones-financieras/saldos/").status_code, 403)

    def test_reporte_concilia_dinero_recibido_aplicado_y_saldo(self):
        from .reportes_dinero import resumir_dinero
        self.cobrar(self.cargo_a, "130")      # 100 a la deuda + 30 de saldo
        self.cobrar(self.cargo_otro, "20")    # sin excedente
        self.aplicar(self.cargo_b, "10")      # del saldo, sin caja
        resumen, _ = resumir_dinero(MovimientoDinero.objects.all(), self.institucion.pk)
        self.assertEqual(resumen["cobros_brutos"], "120.00")        # lo cobrado contra deudas
        self.assertEqual(resumen["saldo_a_favor_generado"], "30.00")
        self.assertEqual(resumen["cobros_recibidos"], "150.00")      # caja = aplicado + saldo
        self.assertEqual(resumen["aplicado_saldo"], "10.00")
        self.assertEqual(resumen["pagos_brutos"], "0.00")
        self.assertEqual(Decimal(resumen["cobros_recibidos"]), Decimal(resumen["cobros_brutos"]) + Decimal(resumen["saldo_a_favor_generado"]))
        self.assertEqual(Decimal(resumen["saldo_a_favor_generado"]) - Decimal(resumen["aplicado_saldo"]), self.saldo().saldo)

    def test_reporte_no_cuenta_el_saldo_pendiente_de_aprobar(self):
        from .reportes_dinero import resumir_dinero
        self.cobrar(self.cargo_a, "130", usuario=self.operador)
        resumen, _ = resumir_dinero(MovimientoDinero.objects.all(), self.institucion.pk)
        self.assertEqual((resumen["saldo_a_favor_generado"], resumen["cobros_recibidos"]), ("0.00", "0.00"))
        self.assertEqual(resumen["saldo_a_favor_por_acreditar"], "30.00")


@skipUnless(connection.vendor == "postgresql", "La doble aplicación concurrente requiere PostgreSQL.")
class SaldoConcurrenciaTests(DatosSaldo, TransactionTestCase):
    def setUp(self):
        self.preparar()
        self.credito("30.00")

    def paralelo(self, *operaciones):
        barrera = Barrier(len(operaciones))

        def ejecutar(funcion):
            connections.close_all()
            try:
                barrera.wait(timeout=10)
                funcion()
                return "ok"
            except ValidationError:
                return "rechazado"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=len(operaciones)) as pool:
            return list(pool.map(ejecutar, operaciones))

    def test_doble_aplicacion_simultanea_solo_una_gana(self):
        otro_cargo = self.cargo_financiador(self.financiador, "80.00")
        resultados = self.paralelo(lambda: self.aplicar(self.cargo_b, "30"), lambda: self.aplicar(otro_cargo, "30"))
        self.assertCountEqual(resultados, ["ok", "rechazado"])
        saldo = self.saldo()
        self.assertEqual(saldo.saldo, Decimal("0.00"))
        self.assertEqual(saldo.saldo, saldo_calculado(saldo))
        self.assertEqual(MovimientoDinero.objects.filter(tipo="aplicacion_saldo").count(), 1)

    def test_aplicar_y_acreditar_simultaneamente_conservan_la_suma(self):
        resultados = self.paralelo(lambda: self.aplicar(self.cargo_b, "30"), lambda: self.cobrar(self.cargo_financiador(self.financiador, "10.00"), "25"))
        self.assertEqual(resultados, ["ok", "ok"])
        saldo = self.saldo()
        self.assertEqual(saldo.saldo, saldo_calculado(saldo))
        self.assertEqual(saldo.saldo, Decimal("15.00"))


class AlcanceSaldoTests(DatosSaldo, APITestCase):
    """El saldo de una contraparte es de la institución, pero cada asiento nace o
    se usa en una obligación de un área. Quien sólo ve un área no ve el libro ni
    el saldo que se formó en otra, ni puede gastarlo (verificador tramo 4b)."""

    def setUp(self):
        self.preparar()
        area_1 = self.area
        self.area = self.area_2 = Area.objects.create(institucion=self.institucion, nombre="Guardia")
        self.cargo_area_2 = self.cargo_financiador(self.financiador, "40.00")
        self.area = area_1
        self.credito("30.00")                 # nace en el área 1 (cargo_a)
        self.aplicar(self.cargo_area_2, "10.00")  # se usa en el área 2
        self.solo_area_2 = Usuario.objects.create_user("saldo-area2@test.local", "x")
        membresia = Membresia.objects.create(usuario=self.solo_area_2, institucion=self.institucion, rol=Membresia.Rol.ADMINISTRATIVO)
        for accion in ("ver_dinero", "registrar_dinero"):
            ConcesionFinanciera.objects.create(membresia=membresia, accion=accion).areas.add(self.area_2)

    def test_el_libro_solo_trae_los_asientos_del_alcance_y_oculta_el_saldo(self):
        self.client.force_authenticate(self.solo_area_2)
        respuesta = self.client.get("/api/obligaciones-financieras/saldos/", {"institucion": self.institucion.pk})
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        fila = respuesta.data["results"][0]
        self.assertEqual([(a["tipo"], a["importe"]) for a in fila["asientos"]], [("aplicacion", "10.00")])
        self.assertEqual(fila["asientos_total"], 1)
        self.assertIsNone(fila["saldo"])
        self.assertIs(fila["saldo_completo"], False)

    def test_la_obligacion_del_area_no_muestra_un_saldo_formado_en_otra(self):
        self.client.force_authenticate(self.solo_area_2)
        respuesta = self.client.get(f"/api/obligaciones-financieras/{self.cargo_area_2.pk}/")
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertIsNone(respuesta.data["saldo_a_favor"])
        self.assertIs(respuesta.data["saldo_completo"], False)

    def test_no_puede_gastar_un_saldo_que_no_ve_completo(self):
        self.client.force_authenticate(self.solo_area_2)
        respuesta = self.client.post(
            f"/api/obligaciones-financieras/{self.cargo_area_2.pk}/aplicar-saldo/",
            {"importe": "5.00", "fecha": "2026-09-01", "clave": str(uuid4())}, format="json",
        )
        self.assertEqual(respuesta.status_code, 403, respuesta.data)
        self.assertEqual(self.saldo().saldo, Decimal("20.00"))
        self.assertNotIn("20", str(respuesta.data))

    def test_quien_ve_todas_las_areas_ve_el_saldo_y_el_libro_completos(self):
        self.client.force_authenticate(self.operador)
        fila = self.client.get("/api/obligaciones-financieras/saldos/", {"institucion": self.institucion.pk}).data["results"][0]
        self.assertEqual((fila["saldo"], fila["saldo_completo"], fila["asientos_total"]), ("20.00", True, 2))
        detalle = self.client.get(f"/api/obligaciones-financieras/{self.cargo_area_2.pk}/").data
        self.assertEqual((detalle["saldo_a_favor"], detalle["saldo_completo"]), ("20.00", True))
