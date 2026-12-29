"""Costo conocido por caso o paciente (#39): mismo alcance que el detalle por atención."""
from datetime import datetime, timedelta
from decimal import Decimal

from django.utils import timezone

from apps.accounts.models import Membresia, Usuario
from apps.auditoria.models import AccesoClinico
from apps.casos.models import Caso
from apps.flujos.models import Flujo, VersionFlujo
from apps.instituciones.models import Institucion
from apps.registros.models import Ciudadano
from rest_framework.test import APITestCase

from . import test_reportes_costos
from .models import (
    AjusteCosto, ConcesionFinanciera, CostoOperativo, HechoAtencionCosteable, HechoCosteableOperativo, PendienteCosteo,
    TrabajoReparto,
)

class CostoPorCasoTests(APITestCase):
    URL = "/api/hechos-costo/resumen/"
    # Los armadores de datos son los del reporte del mes: misma fuente, mismas cifras.
    prestacion = test_reportes_costos.ReporteCostosTests.prestacion
    costear = test_reportes_costos.ReporteCostosTests.costear
    gasto = test_reportes_costos.ReporteCostosTests.gasto
    atribuir = test_reportes_costos.ReporteCostosTests.atribuir

    def setUp(self):
        test_reportes_costos.ReporteCostosTests.setUp(self)
        flujo = Flujo.objects.create(institucion=self.institucion, area=self.area, titulo="Consulta")
        self.version = VersionFlujo.objects.create(flujo=flujo, numero=1)
        self.ciudadano = Ciudadano.objects.create(institucion=self.institucion, nombre="Persona", apellido="Ficticia")
        self.caso, self.otro_caso = self.nuevo_caso(), self.nuevo_caso()

    def nuevo_caso(self, ciudadano=None):
        return Caso.objects.create(
            institucion=self.institucion, version=self.version, ciudadano=ciudadano or self.ciudadano, area_actual=self.area,
        )

    def hecho(self, caso=None, area=None, dias=0):
        self.secuencia += 1
        caso, area = caso or self.caso, area or self.area
        return HechoAtencionCosteable.objects.create(
            institucion=self.institucion, area=area, area_origen_id=area.pk, evento_origen_id=self.secuencia,
            caso=caso, caso_origen_id=caso.pk, ciudadano=caso.ciudadano, ciudadano_origen_id=caso.ciudadano_id,
            nodo_origen_id=self.secuencia, ocurrida_en=self.momento - timedelta(days=dias),
        )

    def operativo(self, fuente, importe=None, area=None, caso=None):
        self.secuencia += 1
        area = area or self.area
        hecho = HechoCosteableOperativo.objects.create(
            institucion=self.institucion, fuente=fuente, origen_id=self.secuencia, area=area, area_origen_id=area.pk,
            caso=caso or self.caso, caso_origen_id=(caso or self.caso).pk, ocurrida_en=self.momento, descripcion="Insumo reservado",
        )
        if importe:
            CostoOperativo.objects.create(hecho=hecho, importe=Decimal(importe))
        return hecho

    def limitar(self, **permiso):
        usuario = Usuario.objects.create_user("costos-limitado@demo.local", "x")
        membresia = Membresia.objects.create(usuario=usuario, institucion=self.institucion, rol=Membresia.Rol.ADMINISTRATIVO)
        concesion = ConcesionFinanciera.objects.create(membresia=membresia, accion="ver_costos", **permiso)
        concesion.areas.add(self.area)
        self.client.force_authenticate(usuario)
        return usuario

    def consultar(self, **filtros):
        return self.client.get(self.URL, filtros)

    def test_caso_suma_todos_los_meses_y_separa_directo_compartido_y_operativo(self):
        _, componente, valor = self.prestacion()
        uno, dos = self.hecho(), self.hecho(dias=60)
        self.costear(uno, componente, valor)
        self.costear(dos, componente, valor, "50.00")
        for importe, estado in (("10.00", "aprobado"), ("-5.00", "pendiente_aprobacion")):
            AjusteCosto.objects.create(
                imputacion=uno.imputaciones.get(), importe=Decimal(importe), motivo="Corrección", registrado_por=self.usuario, estado=estado,
                **({"aprobado_por": self.usuario, "aprobado_en": timezone.now()} if estado == "aprobado" else {}),
            )
        gasto = self.gasto()
        self.atribuir(uno, 3334, gasto=gasto)
        self.atribuir(dos, 9999, reemplazado=True)
        self.operativo("farmacia", "70.00")
        self.operativo("farmacia")
        ajeno = self.hecho(caso=self.otro_caso)
        self.costear(ajeno, componente, valor, "999.00")
        r = self.consultar(caso=self.caso.pk)
        self.assertEqual(r.status_code, 200, r.data)
        d = r.data
        self.assertEqual((d["caso"], d["ciudadano"], d["casos"]), (self.caso.pk, None, 1))
        self.assertEqual((d["atenciones"], d["atenciones_incompletas"], d["ajustes_pendientes"]), (2, 0, 1))
        # 100 + 10 aprobado + 50; el reparto reemplazado no cuenta.
        self.assertEqual((d["directo_conocido"], d["compartido_conocido"]), ("160.00", "33.34"))
        self.assertEqual([datetime.fromisoformat(d[c]) for c in ("primera_atencion", "ultima_atencion")], [dos.ocurrida_en, uno.ocurrida_en])
        fuentes = {f["fuente"]: f for f in d["operativos"]}
        self.assertEqual((fuentes["farmacia"]["hechos"], fuentes["farmacia"]["sin_valor"], fuentes["farmacia"]["costo_conocido"]), (2, 1, "70.00"))
        self.assertIs(d["total_es_completo"], False)
        self.assertFalse({"total", "costo_total"} & set(d))
        for reservado in ("Persona", "Ficticia", "Insumo reservado"):
            self.assertNotIn(reservado, str(d))

    def test_paciente_reune_sus_casos_y_no_los_de_otra_persona(self):
        _, componente, valor = self.prestacion()
        self.costear(self.hecho(), componente, valor)
        self.costear(self.hecho(caso=self.otro_caso), componente, valor, "40.00")
        otra = Ciudadano.objects.create(institucion=self.institucion, nombre="Otra", apellido="Persona")
        self.costear(self.hecho(caso=self.nuevo_caso(otra)), componente, valor, "999.00")
        self.operativo("estudio", "15.00", caso=self.otro_caso)
        d = self.consultar(ciudadano=self.ciudadano.pk).data
        self.assertEqual((d["caso"], d["ciudadano"], d["casos"], d["atenciones"]), (None, self.ciudadano.pk, 2, 2))
        self.assertEqual(d["directo_conocido"], "140.00")
        self.assertEqual({f["fuente"]: f["costo_conocido"] for f in d["operativos"]}["estudio"], "15.00")

    def test_lo_desconocido_es_nulo_y_no_cero(self):
        hecho = self.hecho()
        PendienteCosteo.objects.create(hecho=hecho, motivo="snapshot_incompleto")
        self.operativo("estudio")
        d = self.consultar(caso=self.caso.pk).data
        self.assertEqual((d["directo_conocido"], d["compartido_conocido"], d["atenciones_incompletas"]), (None, None, 1))
        self.assertIsNone({f["fuente"]: f["costo_conocido"] for f in d["operativos"]}["estudio"])

    def test_reparto_en_curso_no_informa_un_compartido_parcial(self):
        hecho = self.hecho()
        gasto = self.gasto()
        self.atribuir(hecho, 3334, gasto=gasto)
        TrabajoReparto.objects.update_or_create(gasto=gasto, defaults={"revision": 5, "revision_procesada": 1, "reintentar_en": timezone.now()})
        d = self.consultar(caso=self.caso.pk).data
        self.assertTrue(d["reparto_actualizando"])
        self.assertIsNone(d["compartido_conocido"])

    def test_acceso_limitado_excluye_otras_areas_y_sensibles(self):
        _, componente, valor = self.prestacion()
        _, reservado, valor_reservado = self.prestacion("RES", "Reservada", sensible=True)
        self.costear(self.hecho(), componente, valor)
        self.costear(self.hecho(area=self.otra), componente, valor, "500.00")
        self.costear(self.hecho(caso=self.otro_caso), reservado, valor_reservado, "700.00")
        self.operativo("farmacia", "70.00")
        self.operativo("farmacia", "80.00", area=self.otra)
        self.limitar()
        for filtro in ({"caso": self.caso.pk}, {"ciudadano": self.ciudadano.pk}):
            d = self.consultar(**filtro).data
            self.assertEqual((d["atenciones"], d["directo_conocido"]), (1, "100.00"))
            self.assertEqual({f["fuente"]: f["costo_conocido"] for f in d["operativos"]}["farmacia"], "70.00")

    def test_consumos_de_un_caso_reservado_no_se_revelan(self):
        """El consumo no tiene marca propia: hereda la reserva de su caso."""
        _, comun, valor = self.prestacion()
        _, reservado, valor_reservado = self.prestacion("RES", "Reservada", sensible=True)
        solo_consumo = self.nuevo_caso()
        # Un caso todo reservado, otro mixto y otro sin ninguna atención que abrir.
        self.costear(self.hecho(), reservado, valor_reservado, "700.00")
        self.costear(self.hecho(caso=self.otro_caso), comun, valor)
        self.costear(self.hecho(caso=self.otro_caso), reservado, valor_reservado, "700.00")
        for caso in (self.caso, self.otro_caso, solo_consumo):
            self.operativo("farmacia", "70.00", caso=caso)
        completo = self.consultar(ciudadano=self.ciudadano.pk).data
        self.assertEqual((completo["casos"], completo["operativos"][0]["costo_conocido"]), (3, "210.00"))

        self.limitar()
        inexistente = dict(self.consultar(caso=999999).data, caso=None)
        for caso in (self.caso, solo_consumo):
            self.assertEqual(dict(self.consultar(caso=caso.pk).data, caso=None), inexistente)
        for filtro in ({"caso": self.otro_caso.pk}, {"ciudadano": self.ciudadano.pk}):
            d = self.consultar(**filtro).data
            self.assertEqual((d["casos"], d["atenciones"], d["directo_conocido"], d["operativos"]), (1, 1, "100.00", []))

    def test_gasto_compartido_sensible_tambien_reserva_los_consumos(self):
        hecho = self.hecho()
        self.costear(hecho, *self.prestacion()[1:])
        gasto = self.gasto()
        type(gasto).objects.filter(pk=gasto.pk).update(sensible=True)
        self.atribuir(hecho, 3334, gasto=gasto)
        self.operativo("farmacia", "70.00")
        self.limitar()
        d = self.consultar(caso=self.caso.pk).data
        self.assertEqual((d["casos"], d["atenciones"], d["operativos"]), (0, 0, []))

    def test_consumo_valuado_con_un_componente_sensible_se_reserva(self):
        self.costear(self.hecho(), *self.prestacion()[1:])
        _, reservado, valor = self.prestacion("EST", "Reservado", sensible=True)
        CostoOperativo.objects.create(hecho=self.operativo("estudio"), importe=valor.importe, componente=reservado, valor=valor)
        self.operativo("farmacia", "70.00")
        self.assertEqual(len(self.consultar(caso=self.caso.pk).data["operativos"]), 2)
        self.limitar()
        d = self.consultar(caso=self.caso.pk).data
        self.assertEqual([(f["fuente"], f["costo_conocido"]) for f in d["operativos"]], [("farmacia", "70.00")])

    def test_permiso_sensible_ve_los_consumos_de_su_area(self):
        self.costear(self.hecho(), *self.prestacion("RES", "Reservada", sensible=True)[1:], "700.00")
        self.operativo("farmacia", "70.00")
        self.operativo("farmacia", "80.00", area=self.otra)
        self.limitar(permite_sensibles=True)
        d = self.consultar(caso=self.caso.pk).data
        self.assertEqual((d["directo_conocido"], d["operativos"][0]["costo_conocido"]), ("700.00", "70.00"))

    def test_sin_ver_costos_no_accede(self):
        self.hecho()
        usuario = Usuario.objects.create_user("sin-costos@demo.local", "x")
        Membresia.objects.create(usuario=usuario, institucion=self.institucion, rol=Membresia.Rol.ADMINISTRATIVO)
        self.client.force_authenticate(usuario)
        self.assertEqual(self.consultar(caso=self.caso.pk).status_code, 403)

    def test_otra_institucion_no_distingue_un_caso_ajeno_de_uno_inexistente(self):
        self.costear(self.hecho(), *self.prestacion()[1:])
        self.operativo("farmacia", "70.00")
        ajena = Institucion.objects.create(nombre="Otra institución")
        usuario = Usuario.objects.create_user("ajeno@demo.local", "x")
        Membresia.objects.create(usuario=usuario, institucion=ajena, rol=Membresia.Rol.ADMIN_INSTITUCION)
        self.client.force_authenticate(usuario)
        existente, inexistente = (dict(self.consultar(caso=pk).data) for pk in (self.caso.pk, 999999))
        self.assertEqual((existente.pop("caso"), inexistente.pop("caso")), (self.caso.pk, 999999))
        self.assertEqual(existente, inexistente)
        self.assertEqual(existente["atenciones"], 0)
        # Sin nada que mostrar no hubo lectura de esa historia.
        self.assertFalse(AccesoClinico.objects.filter(ciudadano=self.ciudadano).exists())

    def test_exige_un_caso_o_un_paciente(self):
        for filtros in ({}, {"caso": self.caso.pk, "ciudadano": self.ciudadano.pk}, {"caso": "x"}, {"ciudadano": "0"}, {"caso": "1.0"}, {"caso": self.caso.pk, "institucion": "1.0"}):
            self.assertEqual(self.consultar(**filtros).status_code, 400, filtros)
        # Reúne todos los meses y áreas: un recorte pedido no se ignora en silencio.
        for recorte in ({"area": self.area.pk}, {"periodo_economico": str(self.mes)}, {"area_sin_asignar": "true"}):
            self.assertEqual(self.consultar(caso=self.caso.pk, **recorte).status_code, 400, recorte)

    def test_la_lectura_queda_registrada_a_nombre_de_la_persona(self):
        self.hecho()
        for filtro in ({"caso": self.caso.pk}, {"ciudadano": self.ciudadano.pk}):
            antes = AccesoClinico.objects.filter(ciudadano=self.ciudadano).count()
            self.assertEqual(self.consultar(**filtro).status_code, 200)
            self.assertEqual(AccesoClinico.objects.filter(ciudadano=self.ciudadano).count(), antes + 1)
        acceso = AccesoClinico.objects.latest("pk")
        self.assertEqual((acceso.usuario, acceso.recurso, acceso.institucion_id, acceso.resultados),
                         (self.usuario, "hechoatencioncosteable", self.institucion.pk, 1))
