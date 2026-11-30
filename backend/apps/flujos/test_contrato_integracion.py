"""#28: contrato versionado de `Nodo.config` para el tipo Integración.

Cubre las tres capas que antes acordaban la forma del JSON en silencio:
persistencia (API de nodos), validación (crear, editar y publicar) y consumo
(el motor lee la configuración a través del contrato).
"""
import json
from unittest.mock import MagicMock, patch

from django.test import TestCase, override_settings
from rest_framework.test import APITestCase

from apps.accounts.models import Usuario
from apps.casos import motor
from apps.casos.models import Caso, EventoCaso
from apps.instituciones.models import Institucion

from .models import Conexion, Flujo, Nodo, VersionFlujo

HOST = "servicio.example.test"
URL = f"https://{HOST}/afiliado"


class _Base(APITestCase):
    def setUp(self):
        self.inst = Institucion.objects.create(nombre="Hospital sintético")
        self.user = Usuario.objects.create_user(
            email="contrato28@test.local", password="x", is_superuser=True, is_staff=True
        )
        self.client.force_authenticate(self.user)
        self.flujo = Flujo.objects.create(institucion=self.inst, titulo="Ingreso")
        self.version = VersionFlujo.objects.create(flujo=self.flujo, numero=1)

    def _grafo_con(self, config):
        """Inicio → Integración(config) → Fin, con la config escrita por ORM
        para simular datos persistidos antes del contrato."""
        inicio = Nodo.objects.create(version=self.version, tipo="inicio", titulo="Inicio")
        integ = Nodo.objects.create(
            version=self.version, tipo="integracion", titulo="Padrón", config=config
        )
        fin = Nodo.objects.create(version=self.version, tipo="fin", titulo="Fin")
        Conexion.objects.create(version=self.version, origen=inicio, destino=integ)
        Conexion.objects.create(version=self.version, origen=integ, destino=fin)
        return integ


class PersistenciaYValidacionApiTests(_Base):
    def test_crear_persiste_la_forma_normalizada_con_version(self):
        r = self.client.post("/api/nodos/", {
            "version": self.version.pk, "tipo": "integracion", "titulo": "Padrón",
            "config": {"url": f"  {URL} ", "metodo": "post", "guardar_en": "12",
                       "ruta": "afiliado.plan", "fhir": None, "sistema": None},
        }, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        esperado = {"contrato": 1, "url": URL, "metodo": "POST", "guardar_en": 12, "ruta": "afiliado.plan"}
        self.assertEqual(r.data["config"], esperado)
        self.assertEqual(Nodo.objects.get(pk=r.data["id"]).config, esperado)

    def test_crear_sin_config_queda_con_la_version_del_contrato(self):
        r = self.client.post("/api/nodos/", {
            "version": self.version.pk, "tipo": "integracion", "titulo": "Padrón",
        }, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(Nodo.objects.get(pk=r.data["id"]).config, {"contrato": 1})

    def test_crear_rechaza_con_un_error_por_campo(self):
        r = self.client.post("/api/nodos/", {
            "version": self.version.pk, "tipo": "integracion", "titulo": "Padrón",
            "config": {"url": URL, "metodo": "PUT", "obligatorio": "si",
                       "fhir": "Practitioner", "cuerpo": "texto", "guardar_en": "doce",
                       "contrato": 2, "reintentos": 3},
        }, format="json")
        self.assertEqual(r.status_code, 400, r.data)
        errores = r.data["config"]
        self.assertEqual(
            set(errores),
            {"metodo", "obligatorio", "fhir", "cuerpo", "guardar_en", "contrato", "reintentos"},
        )
        self.assertIn("GET o POST", str(errores["metodo"]))
        self.assertIn("contrato 1", str(errores["contrato"]))
        self.assertFalse(Nodo.objects.filter(tipo="integracion").exists())

    def test_editar_config_invalida_se_rechaza_y_no_toca_la_base(self):
        nodo = self._grafo_con({"url": URL})
        r = self.client.patch(f"/api/nodos/{nodo.pk}/", {"config": {"url": URL, "metodo": "DELETE"}}, format="json")
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn("metodo", r.data["config"])
        nodo.refresh_from_db()
        self.assertEqual(nodo.config, {"url": URL})

    def test_editar_sin_tocar_config_no_revalida_lo_ya_persistido(self):
        # Mover un nodo en el lienzo no puede fallar por una config vieja.
        nodo = self._grafo_con({"url": URL, "metodo": "PUT"})
        r = self.client.patch(f"/api/nodos/{nodo.pk}/", {"x": 40}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        nodo.refresh_from_db()
        self.assertEqual(nodo.config, {"url": URL, "metodo": "PUT"})

    def test_otros_tipos_no_cambian(self):
        r = self.client.post("/api/nodos/", {
            "version": self.version.pk, "tipo": "notificar", "titulo": "Aviso",
            "config": {"titulo": "Hola", "cualquier": "cosa"},
        }, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["config"], {"titulo": "Hola", "cualquier": "cosa"})


@override_settings(INTEGRACIONES_PERMITIDAS=[HOST])
class PublicacionTests(_Base):
    def test_config_legada_del_editor_sigue_publicando(self):
        # La forma que el editor guardaba antes del contrato: sin versión, con
        # nulos de cambiar de modo y `guardar_en` vacío.
        self._grafo_con({"url": URL, "metodo": "GET", "guardar_en": None, "ruta": None,
                         "fhir": None, "sistema": None, "obligatorio": False})
        r = self.client.post(f"/api/versiones-flujo/{self.version.pk}/publicar/", {}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.version.refresh_from_db()
        self.assertEqual(self.version.estado, VersionFlujo.Estado.PUBLICADA)

    def test_modo_fhir_legado_sigue_publicando(self):
        self._grafo_con({"url": URL, "fhir": "Patient", "sistema": "http://renaper/dni",
                         "metodo": None, "guardar_en": None, "ruta": None, "obligatorio": True})
        r = self.client.post(f"/api/versiones-flujo/{self.version.pk}/publicar/", {}, format="json")
        self.assertEqual(r.status_code, 200, r.data)

    def test_publicar_rechaza_config_incompatible_con_el_campo(self):
        integ = self._grafo_con({"url": URL, "metodo": "DELETE", "obligatorio": "si"})
        r = self.client.post(f"/api/versiones-flujo/{self.version.pk}/publicar/", {}, format="json")
        self.assertEqual(r.status_code, 400, r.data)
        del_contrato = [p for p in r.data["problemas"] if p.get("campo", "").startswith("config.")]
        self.assertEqual({p["campo"] for p in del_contrato}, {"config.metodo", "config.obligatorio"})
        for p in del_contrato:
            self.assertEqual(p["sev"], "error")
            self.assertEqual(p["nodo_id"], integ.pk)
            self.assertIn("«Padrón»", p["detalle"])
        self.version.refresh_from_db()
        self.assertEqual(self.version.estado, VersionFlujo.Estado.BORRADOR)

    def test_publicar_rechaza_version_de_contrato_desconocida(self):
        self._grafo_con({"contrato": 7, "url": URL})
        r = self.client.post(f"/api/versiones-flujo/{self.version.pk}/publicar/", {}, format="json")
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn("config.contrato", {p.get("campo") for p in r.data["problemas"]})


@override_settings(INTEGRACIONES_PERMITIDAS=[HOST])
class ConsumoDelMotorTests(TestCase):
    def setUp(self):
        inst = Institucion.objects.create(nombre="Hospital sintético")
        flujo = Flujo.objects.create(institucion=inst, titulo="Ingreso")
        version = VersionFlujo.objects.create(flujo=flujo, numero=1)
        self.caso = Caso.objects.create(institucion=inst, version=version)
        self.version = version

    def test_leer_aplica_los_defaults_del_contrato(self):
        from .contratos import leer_integracion

        self.assertEqual(leer_integracion({}), {
            "contrato": 1, "url": "", "metodo": "GET", "cuerpo": None, "guardar_en": None,
            "ruta": "", "obligatorio": False, "fhir": None, "sistema": None,
        })
        # Tolerante: lo persistido antes del contrato se lee igual que antes.
        self.assertEqual(leer_integracion(None)["metodo"], "GET")
        self.assertIs(leer_integracion({"obligatorio": "si"})["obligatorio"], True)

    def _llamar(self, config, respuesta=b"{}"):
        nodo = Nodo.objects.create(version=self.version, tipo="integracion", titulo="Padrón", config=config)
        r = MagicMock()
        r.__enter__.return_value.read.return_value = respuesta
        with patch.object(motor, "urlopen", return_value=r) as abrir:
            motor._llamar_externo(self.caso, nodo)
        return abrir

    def test_config_legada_sin_metodo_consulta_con_get_y_sin_cuerpo(self):
        abrir = self._llamar({"url": URL})
        pedido = abrir.call_args.args[0]
        self.assertEqual(pedido.get_method(), "GET")
        self.assertIsNone(pedido.data)

    def test_config_versionada_post_envia_el_cuerpo(self):
        abrir = self._llamar({"contrato": 1, "url": URL, "metodo": "POST", "cuerpo": {"dni": "1"}})
        pedido = abrir.call_args.args[0]
        self.assertEqual(pedido.get_method(), "POST")
        self.assertEqual(json.loads(pedido.data), {"dni": "1"})

    def test_sin_obligatorio_la_falla_se_anota_y_el_caso_sigue(self):
        nodo = Nodo.objects.create(version=self.version, tipo="integracion", titulo="Padrón",
                                   config={"contrato": 1, "url": URL})
        with patch.object(motor, "urlopen", side_effect=OSError("caído")):
            motor._llamar_externo(self.caso, nodo)
        self.assertTrue(EventoCaso.objects.filter(caso=self.caso, titulo="Integración fallida: Padrón").exists())
