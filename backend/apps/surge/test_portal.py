from datetime import date

from apps.financiadores.models import Afiliado, Financiador
from apps.portal.tests_red import RedBase


class IngresoSurgeTests(RedBase):
    url = "/api/mi/surge/ingreso/"

    def setUp(self):
        super().setUp()
        self.financiador = Financiador.objects.create(nombre="Financiador sintético", tipo="obra_social")
        self.afiliado = Afiliado.objects.create(
            financiador=self.financiador,
            nombre="Afiliado sintético",
            numero="A-77",
            documento="34521521",
            desde=date(2025, 1, 1),
        )

    def verificar(self, documento="34.521.521", numero="A-77"):
        return self.api.post(self.url, {"documento": documento, "numero_afiliado": numero}, format="json")

    def test_valida_afiliacion_propia_activa_en_el_padron(self):
        respuesta = self.verificar()
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(respuesta.data, {"financiador": self.financiador.nombre})

    def test_documento_ajeno_numero_incorrecto_y_baja_devuelven_mismo_mensaje(self):
        ajeno = self.verificar(documento="30111222")
        incorrecto = self.verificar(numero="A-78")
        self.afiliado.cobertura_habilitada = False
        self.afiliado.save(update_fields=["cobertura_habilitada"])
        baja = self.verificar()
        self.assertEqual((ajeno.status_code, incorrecto.status_code, baja.status_code), (403, 403, 403))
        self.assertEqual(ajeno.data, incorrecto.data)
        self.assertEqual(incorrecto.data, baja.data)

    def test_exige_sesion_del_portal_y_limita_intentos_por_cuenta(self):
        anonimo = self.client.post(self.url, {"documento": "34521521", "numero_afiliado": "A-77"})
        self.assertEqual(anonimo.status_code, 401)
        for _ in range(10):
            self.assertEqual(self.verificar(numero="Incorrecto").status_code, 403)
        self.assertEqual(self.verificar().status_code, 429)
