from datetime import timedelta
from decimal import Decimal

from django.utils import timezone
from rest_framework.test import APITestCase

from apps.accounts.models import Membresia, Usuario
from apps.casos.models import Caso, EventoCaso
from apps.registros.models import Ciudadano

from .models import (
    AjusteCosto, ConcesionFinanciera, DefinicionComponente, ImputacionCosto,
    PendienteCosteo, Prestacion, ValorComponente,
)
from .services import procesar_hecho_atencion, registrar_atencion_completada
from .test_tramo1_validacion import _armar_institucion

MENSAJE_CERO = (
    "Un valor de $0 requiere un motivo documentado (por ejemplo, insumo donado o provisto por un programa)."
)


class ValorCeroMotivoTests(APITestCase):
    def setUp(self):
        self.institucion, _, _, self.nodo = _armar_institucion("Hospital Central")
        self.superuser = Usuario.objects.create_superuser("cero-super@salud.local", "x")
        prestacion = Prestacion.objects.create(
            institucion=self.institucion, nodo=self.nodo, codigo="CONS", nombre="Consulta",
        )
        self.componente = DefinicionComponente.objects.create(
            prestacion=prestacion, codigo="BASE", nombre="Costo directo",
        )
        self.client.force_authenticate(self.superuser)

    def _post(self, **extra):
        datos = {
            "componente": self.componente.id, "importe": "0.00",
            "vigente_desde": (timezone.now() - timedelta(days=1)).isoformat(),
            **extra,
        }
        return self.client.post("/api/valores-componentes/", datos, format="json")

    def test_cero_sin_motivo_es_rechazado(self):
        response = self._post()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["motivo_importe_cero"], [MENSAJE_CERO])
        self.assertFalse(ValorComponente.objects.filter(componente=self.componente).exists())

    def test_cero_con_motivo_en_blanco_es_rechazado(self):
        response = self._post(motivo_importe_cero="   ")
        self.assertEqual(response.status_code, 400)
        self.assertIn("motivo_importe_cero", response.data)
        self.assertFalse(ValorComponente.objects.filter(componente=self.componente).exists())

    def test_cero_con_motivo_se_registra(self):
        response = self._post(motivo_importe_cero="Insumo donado")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["motivo_importe_cero"], "Insumo donado")
        valor = ValorComponente.objects.get(componente=self.componente)
        self.assertEqual(valor.importe, Decimal("0.00"))
        self.assertEqual(valor.motivo_importe_cero, "Insumo donado")

    def test_valor_no_cero_no_requiere_motivo(self):
        response = self._post(importe="10.00")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(ValorComponente.objects.get(componente=self.componente).motivo_importe_cero, "")

    def test_correccion_a_cero_sin_motivo_es_rechazada(self):
        desde = timezone.now() - timedelta(days=2)
        original = ValorComponente.objects.create(
            componente=self.componente, importe=Decimal("50.00"), vigente_desde=desde,
        )
        response = self.client.post(
            "/api/valores-componentes/",
            {
                "componente": self.componente.id, "importe": "0.00",
                "vigente_desde": desde.isoformat(), "reemplaza": original.id,
                "motivo_correccion": "Error de carga",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["motivo_importe_cero"], [MENSAJE_CERO])
        self.assertEqual(ValorComponente.objects.filter(componente=self.componente).count(), 1)


class PendientesYDetalleTests(APITestCase):
    def setUp(self):
        self.institucion, self.area, self.version, self.nodo = _armar_institucion("Hospital Central")
        self.otra, otra_area, otra_version, otro_nodo = _armar_institucion("Hospital Norte")
        self.autor = Usuario.objects.create_user("autor10@salud.local", "x")
        self.admin = Usuario.objects.create_user("admin10@salud.local", "x")
        Membresia.objects.create(
            usuario=self.admin, institucion=self.institucion, rol=Membresia.Rol.ADMIN_INSTITUCION,
        )
        self.superuser = Usuario.objects.create_superuser("super10@salud.local", "x")
        self.prestacion = Prestacion.objects.create(
            institucion=self.institucion, nodo=self.nodo, codigo="CONS", nombre="Consulta general",
        )
        self.comp = DefinicionComponente.objects.create(
            prestacion=self.prestacion, codigo="HONOR", nombre="Honorarios médicos",
        )
        self.comp_sensible = DefinicionComponente.objects.create(
            prestacion=self.prestacion, codigo="SENS", nombre="Insumo reservado", sensible=True,
        )
        # Componente de otra institución con su propio pendiente.
        prest_otra = Prestacion.objects.create(
            institucion=self.otra, nodo=otro_nodo, codigo="CONS", nombre="Consulta norte",
        )
        self.comp_otra = DefinicionComponente.objects.create(
            prestacion=prest_otra, codigo="AJENO", nombre="Componente ajeno",
        )
        self.hecho1 = self._atender(self.institucion, self.area, self.version, self.nodo)
        self.hecho2 = self._atender(self.institucion, self.area, self.version, self.nodo)
        self._atender(self.otra, otra_area, otra_version, otro_nodo)

    def _atender(self, institucion, area, version, nodo):
        ciudadano = Ciudadano.objects.create(institucion=institucion, nombre="Ana", apellido="Paz")
        caso = Caso.objects.create(
            institucion=institucion, version=version, ciudadano=ciudadano, area_actual=area,
        )
        evento = EventoCaso.objects.create(caso=caso, nodo=nodo, autor=self.autor, titulo="Atención")
        hecho = registrar_atencion_completada(caso, nodo, evento, self.autor)
        procesar_hecho_atencion(hecho.id)
        return hecho

    def _url(self, institucion=None):
        return f"/api/componentes-costo/pendientes-valor/?institucion={(institucion or self.institucion).id}"

    def test_faltantes_incluyen_nombre_del_componente(self):
        self.client.force_authenticate(self.superuser)
        response = self.client.get(f"/api/hechos-costo/{self.hecho1.id}/")
        self.assertEqual(response.status_code, 200)
        faltantes = [f for f in response.data["faltantes"] if f["motivo"] == "sin_valor"]
        self.assertTrue(faltantes)
        por_codigo = {f["componente_codigo"]: f for f in faltantes}
        self.assertEqual(por_codigo["HONOR"]["componente_nombre"], "Honorarios médicos")
        sintetico = [f for f in response.data["faltantes"] if f["motivo"] == "fuentes_no_integradas"][0]
        self.assertIsNone(sintetico["componente_nombre"])

    def test_pendientes_valor_lista_nombres_y_cantidad(self):
        self.client.force_authenticate(self.superuser)
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            sorted(fila["componente_nombre"] for fila in response.data),
            ["Honorarios médicos", "Insumo reservado"],
        )
        fila = next(f for f in response.data if f["componente"] == self.comp.id)
        self.assertEqual(fila["componente_codigo"], "HONOR")
        self.assertEqual(fila["prestacion"], self.prestacion.id)
        self.assertEqual(fila["prestacion_nombre"], "Consulta general")
        self.assertIs(fila["sensible"], False)
        self.assertEqual(fila["atenciones"], 2)

    def test_pendientes_resueltos_no_se_cuentan(self):
        PendienteCosteo.objects.filter(
            hecho=self.hecho1, componente=self.comp, motivo=PendienteCosteo.Motivo.SIN_VALOR,
        ).update(resuelto=True)
        self.client.force_authenticate(self.superuser)
        fila = next(f for f in self.client.get(self._url()).data if f["componente"] == self.comp.id)
        self.assertEqual(fila["atenciones"], 1)
        PendienteCosteo.objects.filter(componente=self.comp).update(resuelto=True)
        componentes = [f["componente"] for f in self.client.get(self._url()).data]
        self.assertNotIn(self.comp.id, componentes)

    def test_no_lista_componentes_de_otra_institucion(self):
        self.client.force_authenticate(self.superuser)
        componentes = [f["componente"] for f in self.client.get(self._url()).data]
        self.assertNotIn(self.comp_otra.id, componentes)

    def test_admin_institucional_ve_tambien_los_sensibles(self):
        self.client.force_authenticate(self.admin)
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn(self.comp_sensible.id, [f["componente"] for f in response.data])

    def test_concesion_sin_sensibles_oculta_componentes_sensibles(self):
        usuario = Usuario.objects.create_user("sin-sens@salud.local", "x")
        membresia = Membresia.objects.create(
            usuario=usuario, institucion=self.institucion, rol=Membresia.Rol.ADMINISTRATIVO,
        )
        ConcesionFinanciera.objects.create(
            membresia=membresia, accion=ConcesionFinanciera.Accion.CONFIGURAR_COMPONENTES,
            todas_las_areas=True, permite_sensibles=False,
        )
        self.client.force_authenticate(usuario)
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, 200, response.data)
        componentes = [f["componente"] for f in response.data]
        self.assertIn(self.comp.id, componentes)
        self.assertNotIn(self.comp_sensible.id, componentes)

    def test_usuario_sin_configurar_componentes_recibe_403(self):
        usuario = Usuario.objects.create_user("sin-permiso@salud.local", "x")
        Membresia.objects.create(
            usuario=usuario, institucion=self.institucion, rol=Membresia.Rol.ADMINISTRATIVO,
        )
        self.client.force_authenticate(usuario)
        self.assertEqual(self.client.get(self._url()).status_code, 403)

    def test_admin_de_otra_institucion_recibe_403(self):
        admin_otra = Usuario.objects.create_user("admin-otra10@salud.local", "x")
        Membresia.objects.create(
            usuario=admin_otra, institucion=self.otra, rol=Membresia.Rol.ADMIN_INSTITUCION,
        )
        self.client.force_authenticate(admin_otra)
        self.assertEqual(self.client.get(self._url()).status_code, 403)

    def test_institucion_obligatoria(self):
        self.client.force_authenticate(self.superuser)
        response = self.client.get("/api/componentes-costo/pendientes-valor/")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["institucion"], "Indicá la institución.")

    def test_imputaciones_exponen_id_y_permiten_ajustar(self):
        ValorComponente.objects.create(
            componente=self.comp, importe=Decimal("100.00"),
            vigente_desde=timezone.now() - timedelta(days=1),
        )
        hecho = self._atender(self.institucion, self.area, self.version, self.nodo)
        imputacion = ImputacionCosto.objects.get(hecho=hecho, componente=self.comp)
        self.client.force_authenticate(self.admin)
        detalle = self.client.get(f"/api/hechos-costo/{hecho.id}/")
        self.assertEqual(detalle.status_code, 200, detalle.data)
        item = next(i for i in detalle.data["imputaciones"] if i["componente"] == self.comp.id)
        self.assertEqual(item["id"], imputacion.pk)
        response = self.client.post(
            "/api/ajustes-costo/",
            {"imputacion": item["id"], "importe": "-10.00", "motivo": "Descuento posterior"},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(AjusteCosto.objects.filter(imputacion=imputacion).exists())
