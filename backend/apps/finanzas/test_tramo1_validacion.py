from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.utils import timezone
from rest_framework.test import APITestCase

from apps.accounts.models import Membresia, Usuario
from apps.casos.models import Caso, EventoCaso
from apps.flujos.models import Flujo, Nodo, VersionFlujo
from apps.instituciones.models import Area, Institucion
from apps.registros.models import Ciudadano

from .models import (
    AjusteCosto, ConcesionFinanciera, CorreccionSnapshotCosteo, DefinicionComponente,
    ImputacionCosto, Prestacion, ValorComponente,
)
from .services import procesar_hecho_atencion, registrar_atencion_completada


def _armar_institucion(nombre):
    institucion = Institucion.objects.create(nombre=nombre)
    area = Area.objects.create(institucion=institucion, nombre="Guardia")
    flujo = Flujo.objects.create(institucion=institucion, area=area, titulo="Guardia")
    version = VersionFlujo.objects.create(flujo=flujo, numero=1)
    nodo = Nodo.objects.create(version=version, tipo=Nodo.Tipo.ATENCION, titulo="Consulta")
    return institucion, area, version, nodo


class PrestacionInactivaApiTests(APITestCase):
    """Una prestación inactiva conserva históricos y no se ofrece para nuevas configuraciones."""

    def setUp(self):
        self.usuario = Usuario.objects.create_user("config-inactiva@salud.local", "x")
        self.institucion, _, _, self.nodo = _armar_institucion("Hospital Central")
        membresia = Membresia.objects.create(
            usuario=self.usuario, institucion=self.institucion, rol=Membresia.Rol.ADMINISTRATIVO,
        )
        ConcesionFinanciera.objects.create(
            membresia=membresia, accion=ConcesionFinanciera.Accion.CONFIGURAR_COMPONENTES,
            todas_las_areas=True,
        )
        self.prestacion = Prestacion.objects.create(
            institucion=self.institucion, nodo=self.nodo, codigo="CONS", nombre="Consulta",
        )
        self.componente = DefinicionComponente.objects.create(
            prestacion=self.prestacion, codigo="BASE", nombre="Costo directo",
        )
        self.valor = ValorComponente.objects.create(
            componente=self.componente, importe=Decimal("100.00"),
            vigente_desde=timezone.now() - timedelta(days=3),
            vigente_hasta=timezone.now() - timedelta(days=2),
        )
        self.client.force_authenticate(self.usuario)

    def _inactivar(self):
        self.prestacion.activo = False
        self.prestacion.save(update_fields=["activo"])

    def _post_componente(self, codigo="NUEVO"):
        return self.client.post(
            "/api/componentes-costo/",
            {
                "prestacion": self.prestacion.id, "codigo": codigo, "nombre": "Nuevo",
                "fuente": DefinicionComponente.Fuente.ATENCION_DIRECTA,
            },
            format="json",
        )

    def _post_valor(self):
        return self.client.post(
            "/api/valores-componentes/",
            {
                "componente": self.componente.id, "importe": "150.00",
                "vigente_desde": (timezone.now() - timedelta(days=1)).isoformat(),
            },
            format="json",
        )

    def test_prestacion_activa_admite_nuevo_componente_y_valor(self):
        self.assertEqual(self._post_componente().status_code, 201)
        self.assertEqual(self._post_valor().status_code, 201)

    def test_prestacion_inactiva_rechaza_nuevo_componente(self):
        self._inactivar()
        response = self._post_componente()
        self.assertEqual(response.status_code, 400)
        self.assertIn("inactiva", str(response.data))
        self.assertFalse(DefinicionComponente.objects.filter(codigo="NUEVO").exists())

    def test_prestacion_inactiva_rechaza_nuevo_valor(self):
        self._inactivar()
        response = self._post_valor()
        self.assertEqual(response.status_code, 400)
        self.assertIn("inactiva", str(response.data))
        self.assertEqual(ValorComponente.objects.filter(componente=self.componente).count(), 1)

    def test_prestacion_inactiva_conserva_historicos_legibles(self):
        self._inactivar()
        componentes = self.client.get(f"/api/componentes-costo/?prestacion={self.prestacion.id}")
        self.assertEqual(componentes.status_code, 200)
        self.assertEqual([c["id"] for c in componentes.data["results"]], [self.componente.id])
        valores = self.client.get(f"/api/valores-componentes/?componente={self.componente.id}")
        self.assertEqual(valores.status_code, 200)
        self.assertEqual([v["id"] for v in valores.data["results"]], [self.valor.id])
        self.valor.refresh_from_db()
        self.assertEqual(self.valor.importe, Decimal("100.00"))

    def test_reactivar_la_prestacion_restituye_la_configuracion(self):
        self._inactivar()
        self.assertEqual(self._post_componente().status_code, 400)
        self.prestacion.activo = True
        self.prestacion.save(update_fields=["activo"])
        self.assertEqual(self._post_componente().status_code, 201)


class AdminInstitucionalCorreccionCostosTests(APITestCase):
    """El admin institucional hereda corregir costos (sensible) dentro de su institución."""

    def setUp(self):
        self.institucion, area, version, nodo = _armar_institucion("Hospital Central")
        self.otra, _, _, _ = _armar_institucion("Hospital Norte")
        self.admin = Usuario.objects.create_user("admin-central@salud.local", "x")
        Membresia.objects.create(
            usuario=self.admin, institucion=self.institucion, rol=Membresia.Rol.ADMIN_INSTITUCION,
        )
        self.admin_otra = Usuario.objects.create_user("admin-norte@salud.local", "x")
        Membresia.objects.create(
            usuario=self.admin_otra, institucion=self.otra, rol=Membresia.Rol.ADMIN_INSTITUCION,
        )
        self.autor = Usuario.objects.create_user("autor@salud.local", "x")
        self.hecho, self.componente, self.imputacion = self._hecho_costeado(
            self.institucion, area, version, nodo
        )

    def _hecho_costeado(self, institucion, area, version, nodo):
        ciudadano = Ciudadano.objects.create(institucion=institucion, nombre="Ana", apellido="Paz")
        caso = Caso.objects.create(
            institucion=institucion, version=version, ciudadano=ciudadano, area_actual=area,
        )
        prestacion = Prestacion.objects.create(
            institucion=institucion, nodo=nodo, codigo="CONS", nombre="Consulta",
        )
        componente = DefinicionComponente.objects.create(
            prestacion=prestacion, codigo="BASE", nombre="Costo directo", sensible=True,
        )
        ValorComponente.objects.create(
            componente=componente, importe=Decimal("100.00"),
            vigente_desde=timezone.now() - timedelta(days=1),
        )
        evento = EventoCaso.objects.create(caso=caso, nodo=nodo, autor=self.autor, titulo="Atención")
        hecho = registrar_atencion_completada(caso, nodo, evento, self.autor)
        procesar_hecho_atencion(hecho.id)
        return hecho, componente, ImputacionCosto.objects.get(hecho=hecho, componente=componente)

    def _post_ajuste(self):
        return self.client.post(
            "/api/ajustes-costo/",
            {"imputacion": self.imputacion.id, "importe": "-10.00", "motivo": "Descuento posterior"},
            format="json",
        )

    def test_admin_institucional_sin_concesion_explicita_registra_ajuste(self):
        self.client.force_authenticate(self.admin)
        response = self._post_ajuste()
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(AjusteCosto.objects.filter(imputacion=self.imputacion).exists())

    def test_admin_con_membresia_inactiva_no_corrige_costos(self):
        usuario = Usuario.objects.create_user("admin-inactivo@salud.local", "x")
        Membresia.objects.create(
            usuario=usuario, institucion=self.institucion,
            rol=Membresia.Rol.ADMIN_INSTITUCION, activo=False,
        )
        self.client.force_authenticate(usuario)
        response = self._post_ajuste()
        self.assertEqual(response.status_code, 403)
        self.assertFalse(AjusteCosto.objects.filter(imputacion=self.imputacion).exists())

    def test_admin_institucional_sin_concesion_explicita_corrige_snapshot(self):
        evento = EventoCaso.objects.create(
            caso=self.hecho.caso, nodo=self.hecho.nodo, autor=self.autor, titulo="Sin catálogo",
        )
        with patch(
            "apps.finanzas.services._congelar_componentes",
            side_effect=RuntimeError("catálogo no disponible"),
        ):
            hecho = registrar_atencion_completada(self.hecho.caso, self.hecho.nodo, evento, self.autor)
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            f"/api/hechos-costo/{hecho.id}/corregir-snapshot/",
            {"motivo": "Se recuperó el catálogo aplicable"},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(CorreccionSnapshotCosteo.objects.filter(hecho=hecho).exists())

    def test_admin_de_otra_institucion_no_corrige_costos_ajenos(self):
        self.client.force_authenticate(self.admin_otra)
        response = self._post_ajuste()
        self.assertIn(response.status_code, (400, 403, 404))
        self.assertFalse(AjusteCosto.objects.filter(imputacion=self.imputacion).exists())

    def test_admin_institucional_no_aprueba_su_propio_ajuste(self):
        self.client.force_authenticate(self.admin)
        ajuste_id = self._post_ajuste().data["id"]
        response = self.client.post(f"/api/ajustes-costo/{ajuste_id}/aprobar/")
        self.assertEqual(response.status_code, 403)

    def test_concesion_explicita_no_sensible_sigue_sin_poder_corregir(self):
        usuario = Usuario.objects.create_user("no-sensible@salud.local", "x")
        membresia = Membresia.objects.create(
            usuario=usuario, institucion=self.institucion, rol=Membresia.Rol.ADMINISTRATIVO,
        )
        ConcesionFinanciera.objects.create(
            membresia=membresia, accion=ConcesionFinanciera.Accion.CORREGIR_COSTOS,
            todas_las_areas=True,
        )
        self.client.force_authenticate(usuario)
        self.assertEqual(self._post_ajuste().status_code, 403)
