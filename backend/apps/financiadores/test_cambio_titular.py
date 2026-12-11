"""#320 (S6): el cambio de titular abre un vencimiento de 3 meses para el grupo familiar.

Es un caso puntual: no termina la afiliación ni se aplica a otras ediciones de ficha.
"""
from datetime import date
from unittest import mock

from django.test import TestCase
from rest_framework.test import APITestCase

from apps.accounts.models import Usuario
from . import padron
from .models import Afiliado, Financiador, HistorialAfiliacion, MembresiaFinanciador


class CambioTitularTests(TestCase):
    def setUp(self):
        self.org = Financiador.objects.create(nombre="Cambio de titular ficticio", tipo="obra_social")
        self.user = Usuario.objects.create_user("cambio-titular@example.invalid", nombre="Operador ficticio")
        MembresiaFinanciador.objects.create(financiador=self.org, usuario=self.user, rol="operador")
        self.t1 = self.persona(1)
        self.t2 = self.persona(2)
        self.m1 = self.persona(3, titular=self.t1, parentesco="hijo")
        self.m2 = self.persona(4, titular=self.t2, parentesco="hija")

    def persona(self, n, **campos):
        return Afiliado.objects.create(financiador=self.org, numero=f"N{n}", documento=f"DOC{n}",
                                       nombre=f"Persona ficticia {n}", desde=date(2025, 1, 1), **campos)

    def editar(self, obj, hoy=date(2026, 12, 9), **entrada):
        obj.refresh_from_db()
        with mock.patch("django.utils.timezone.localdate", return_value=hoy):
            return padron.editar_ficha(afiliado=obj, usuario=self.user,
                                       entrada={"revision": obj.revision, "motivo": "Cambio de titular de prueba", **entrada})

    def test_cambio_de_titular_vence_en_tres_meses_para_todo_el_grupo_nuevo(self):
        self.editar(self.m1, titular=self.t2.pk)
        for obj in (self.m1, self.m2):
            obj.refresh_from_db()
            self.assertEqual(obj.vence_cambio_titular, date(2027, 3, 9), obj.pk)
            self.assertIsNone(obj.finalizado_en)
        historia = HistorialAfiliacion.objects.filter(afiliado=self.m2).latest("pk")
        self.assertEqual(historia.cambios["vence_cambio_titular"], {"anterior": None, "nuevo": "2027-03-09"})
        self.t1.refresh_from_db()
        self.assertIsNone(self.t1.vence_cambio_titular)

    def test_fin_de_mes_no_desborda(self):
        self.editar(self.m1, hoy=date(2026, 11, 30), titular=self.t2.pk)
        self.m1.refresh_from_db()
        self.assertEqual(self.m1.vence_cambio_titular, date(2027, 2, 28))

    def test_primera_asignacion_de_titular_no_abre_vencimiento(self):
        libre = self.persona(5)
        self.editar(libre, titular=self.t1.pk)
        for obj in (libre, self.m1):
            obj.refresh_from_db()
            self.assertIsNone(obj.vence_cambio_titular)

    def test_editar_otros_campos_o_repetir_el_mismo_titular_no_abre_vencimiento(self):
        self.editar(self.m1, calle="CALLE NUEVA")
        self.editar(self.m1, titular=self.t1.pk)
        self.m1.refresh_from_db()
        self.assertIsNone(self.m1.vence_cambio_titular)


class CambioTitularApiTests(APITestCase):
    def setUp(self):
        self.org = Financiador.objects.create(nombre="Cambio de titular API", tipo="obra_social")
        self.user = Usuario.objects.create_user("cambio-titular-api@example.invalid", nombre="Operador ficticio")
        MembresiaFinanciador.objects.create(financiador=self.org, usuario=self.user, rol="admin")
        self.client.force_authenticate(self.user)
        self.base = f"/api/financiadores/{self.org.pk}/"
        mk = lambda n, **c: Afiliado.objects.create(financiador=self.org, numero=f"A{n}", documento=f"D{n}", nombre=f"Persona API {n}", desde=date(2025, 1, 1), **c)
        self.t1, self.t2 = mk(1), mk(2)
        self.hijo = mk(3, titular=self.t1, parentesco="hijo")
        self.libre = mk(4)

    def test_listado_y_ficha_devuelven_el_vencimiento_tras_el_cambio(self):
        self.hijo.refresh_from_db()
        r = self.client.patch(self.base + f"padron/{self.hijo.pk}/", {"revision": self.hijo.revision, "motivo": "Cambio", "titular": self.t2.pk}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIsNotNone(r.data["vence_cambio_titular"])
        ficha = self.client.get(self.base + f"padron/{self.hijo.pk}/").data["vence_cambio_titular"]
        fila = {x["id"]: x for x in self.client.get(self.base + "padron/", {"estado": "todos"}).data["results"]}
        self.assertEqual(ficha, r.data["vence_cambio_titular"])
        self.assertEqual(fila[self.hijo.pk]["vence_cambio_titular"], ficha)
        self.assertIsNone(fila[self.libre.pk]["vence_cambio_titular"])
        self.assertIsNone(self.client.get(self.base + f"padron/{self.libre.pk}/").data["vence_cambio_titular"])

    def test_el_cliente_no_puede_escribir_el_vencimiento(self):
        self.libre.refresh_from_db()
        self.client.patch(self.base + f"padron/{self.libre.pk}/", {"revision": self.libre.revision, "motivo": "x", "vence_cambio_titular": "2030-01-01"}, format="json")
        self.libre.refresh_from_db()
        self.assertIsNone(self.libre.vence_cambio_titular)
        alta = self.client.post(self.base + "padron/", {"numero": "Z9", "documento": "DZ9", "nombre": "Alta API", "desde": "2025-01-01", "vence_cambio_titular": "2030-01-01"}, format="json")
        self.assertEqual(alta.status_code, 400, alta.data)
        from .serializers import AfiliadoSerializer
        ser = AfiliadoSerializer(self.libre, data={"vence_cambio_titular": "2030-01-01"}, partial=True)
        self.assertTrue(ser.is_valid(), ser.errors)
        self.assertNotIn("vence_cambio_titular", ser.validated_data)
