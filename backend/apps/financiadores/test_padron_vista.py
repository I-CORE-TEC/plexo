from django.core.cache import caches
from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import Usuario
from apps.simulacion.models import Ambito
from apps.simulacion.preparacion import preparar_cuenta

from .models import Financiador, MembresiaFinanciador, Plan


CLAVE = "Vista-sintetica-375!"


class VistaPadronTests(APITestCase):
    def setUp(self):
        caches["portal"].clear()
        self.a = Financiador.objects.create(nombre="Financiador A", tipo="mutual")
        self.b = Financiador.objects.create(nombre="Financiador B", tipo="mutual")
        self.ajeno = Financiador.objects.create(nombre="Financiador sin acceso", tipo="mutual")
        self.plan = Plan.objects.create(financiador=self.a, codigo="BASE", nombre="Base")
        self.ana = Usuario.objects.create_user("ana375@example.test", CLAVE)
        self.bea = Usuario.objects.create_user("bea375@example.test", CLAVE)
        for usuario, financiador in ((self.ana, self.a), (self.ana, self.b), (self.bea, self.a)):
            MembresiaFinanciador.objects.create(usuario=usuario, financiador=financiador, rol="auditor")
        self.vista = {
            "columnas": ["nombre", "localidad", "numero", "documento"],
            "filtros": {"estado": "vigentes", "plan": str(self.plan.pk), "flt_provincia": "Córdoba", "flt_localidad": "Río Cuarto"},
        }

    def ruta(self, financiador=None):
        return f"/api/financiadores/{(financiador or self.a).pk}/padron/vista/"

    def sesion(self, usuario):
        client = APIClient()
        entrada = client.post("/api/auth/token/", {"email": usuario.email, "password": CLAVE}, format="json")
        self.assertEqual(entrada.status_code, 200, entrada.data)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {entrada.data['access']}")
        return client

    def test_vista_privada_conserva_orden_y_filtros_entre_sesiones(self):
        ana = self.sesion(self.ana)
        inicial = ana.get(self.ruta())
        self.assertEqual(inicial.status_code, 200)
        self.assertIsNone(inicial.json())
        self.assertIn("no-store", inicial["Cache-Control"])
        self.assertIsNone(ana.get(self.ruta()).json())

        guardada = ana.put(self.ruta(), self.vista, format="json")
        self.assertEqual((guardada.status_code, guardada.json()), (200, self.vista))
        self.assertIn("no-store", guardada["Cache-Control"])
        nueva_sesion = self.sesion(self.ana)
        self.assertEqual(nueva_sesion.get(self.ruta()).json(), self.vista)

        bea = self.sesion(self.bea)
        self.assertIsNone(bea.get(self.ruta()).json())
        otra_vista = {"columnas": ["nombre", "numero"], "filtros": {"regimen": "pasivo"}}
        self.assertEqual(bea.put(self.ruta(), otra_vista, format="json").json(), otra_vista)
        self.assertEqual(nueva_sesion.get(self.ruta()).json(), self.vista)
        self.assertIsNone(nueva_sesion.get(self.ruta(self.b)).json())
        self.assertEqual(nueva_sesion.put(self.ruta(self.b), otra_vista, format="json").json(), otra_vista)
        self.assertEqual(nueva_sesion.get(self.ruta()).json(), self.vista)

        reemplazo = {"columnas": ["nombre", "numero", "provincia"], "filtros": {}}
        self.assertEqual(nueva_sesion.put(self.ruta(), reemplazo, format="json").json(), reemplazo)
        self.assertEqual(ana.get(self.ruta()).json(), reemplazo)
        self.assertEqual(bea.get(self.ruta()).json(), otra_vista)

    def test_una_sesion_abierta_pierde_acceso_al_revocar_su_membresia(self):
        ana = self.sesion(self.ana)
        self.assertEqual(ana.put(self.ruta(), self.vista, format="json").status_code, 200)
        membresia = MembresiaFinanciador.objects.get(usuario=self.ana, financiador=self.a)
        membresia.activo = False
        membresia.save(update_fields=["activo"])

        self.assertEqual(ana.get(self.ruta()).status_code, 404)
        self.assertEqual(ana.put(self.ruta(), self.vista, format="json").status_code, 404)
        self.assertEqual(ana.get(self.ruta(self.b)).status_code, 200)

    def test_rechaza_filtros_no_guardables_o_invalidos_sin_reemplazar_vista(self):
        self.client.force_authenticate(self.ana)
        self.assertEqual(self.client.put(self.ruta(), self.vista, format="json").status_code, 200)
        for payload in (
            {**self.vista, "usuario": self.bea.pk},
            {**self.vista, "financiador": self.b.pk},
            {**self.vista, "columnas": ["nombre", "numero", "numero"]},
            {**self.vista, "columnas": ["nombre", "numero", "dato-privado-no-reflejar"]},
            {**self.vista, "columnas": ["localidad"]},
            {**self.vista, "filtros": []},
            *({**self.vista, "filtros": {clave: valor}} for clave, valor in (
                ("search", "texto privado"), ("page", "3"), ("page_size", "25"), ("ordering", "nombre"),
                ("formato", "xlsx"), ("flt_cbu", "secreto"), ("flt_localidad", ["Córdoba"]),
                ("estado", "inventado"), ("plan", "-1"), ("regimen", "inventado"),
                ("flt_provincia_vacio", "quizás"), ("flt_localidad", "x" * 101),
            )),
            {**self.vista, "filtros": {"alta_desde": "2026-04-01", "alta_hasta": "2026-01-01"}},
        ):
            with self.subTest(payload=payload):
                respuesta = self.client.put(self.ruta(), payload, format="json")
                self.assertEqual(respuesta.status_code, 400, respuesta.data)
                self.assertNotIn("texto privado", str(respuesta.data))
                self.assertNotIn("dato-privado-no-reflejar", str(respuesta.data))
        self.assertEqual(self.client.get(self.ruta()).json(), self.vista)

    def test_respeta_acceso_al_padron_y_no_escribe_bajo_simulacion(self):
        self.assertEqual(self.client.get(self.ruta()).status_code, 401)
        ana = self.sesion(self.ana)
        self.assertEqual(ana.get(self.ruta(self.ajeno)).status_code, 404)
        self.assertEqual(ana.put(self.ruta(self.ajeno), self.vista, format="json").status_code, 404)
        self.assertEqual(ana.put(self.ruta(), self.vista, format="json").status_code, 200)

        root = Usuario.objects.create_superuser("soporte375@example.test", CLAVE)
        preparar_cuenta(Ambito.FINANCIADOR, "auditor", financiador=self.a)
        soporte = self.sesion(root)
        inicio = soporte.post("/api/simulaciones/", {
            "ambito": "financiador", "rol": "auditor", "financiador": self.a.pk,
        }, format="json")
        self.assertEqual(inicio.status_code, 201, inicio.data)
        sim = {"HTTP_X_PLEXO_SIMULACION": inicio.data["id"]}
        leida = soporte.get(self.ruta(), **sim)
        self.assertEqual((leida.status_code, leida.json()), (200, None))
        self.assertEqual(soporte.put(self.ruta(), self.vista, format="json", **sim).status_code, 403)
        self.assertIsNone(soporte.get(self.ruta()).json())
        self.assertEqual(ana.get(self.ruta()).json(), self.vista)
