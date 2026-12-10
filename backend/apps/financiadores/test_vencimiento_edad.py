"""Vencimiento por edad (PARIENTE.VENCE): informa, nunca da de baja."""
from datetime import date, timedelta

from django.test import SimpleTestCase
from django.test.utils import CaptureQueriesContext
from django.db import connection
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.accounts.models import Usuario

from . import models as m
from .vencimiento_edad import calcular_vencimiento_edad

HOY = date(2026, 12, 9)


class CalculoTests(SimpleTestCase):
    def calcular(self, nacimiento, vence=21, motivo="06", hoy=HOY):
        return calcular_vencimiento_edad(nacimiento, vence, motivo, hoy=hoy)

    def lista(self):
        return {x["id"]: x["vencimiento_edad"] for x in self.client.get(self.base + "padron/", {"estado": "todos"}).data["results"]}

    def test_hijo_de_21_anios_sin_motivo_16_vencido(self):
        r = self.calcular(date(2005, 12, 9))
        self.assertEqual((r["estado"], r["vence"], r["edad_limite"], r["motivo"]), ("vencido", date(2026, 12, 9), 21, "06"))

    def test_estudiante_26_con_la_misma_edad_vigente(self):
        r = self.calcular(date(2005, 12, 9), vence=26, motivo="16")
        self.assertEqual((r["estado"], r["vence"], r["motivo"]), ("vigente", date(2031, 12, 9), "16"))

    def test_proximo_dentro_de_60_dias_y_vigente_mas_alla(self):
        self.assertEqual(self.calcular(date(2005, 12, 9) + timedelta(days=60))["estado"], "proximo")
        self.assertEqual(self.calcular(date(2005, 12, 9) + timedelta(days=61))["estado"], "vigente")

    def test_pasado_el_limite_sigue_vencido(self):
        self.assertEqual(self.calcular(date(1990, 1, 1))["estado"], "vencido")

    def test_29_de_febrero_no_falla(self):
        self.assertEqual(self.calcular(date(2004, 2, 29))["vence"], date(2025, 2, 28))

    def test_sin_dato(self):
        for nacimiento, vence in [(None, 21), (date(2005, 1, 1), None), (date(2005, 1, 1), "abc"), (date(2005, 1, 1), True), (date(2005, 1, 1), 0)]:
            with self.subTest(nacimiento=nacimiento, vence=vence):
                r = calcular_vencimiento_edad(nacimiento, vence, "06", hoy=HOY)
                self.assertEqual((r["estado"], r["vence"], r["edad_limite"]), ("sin_dato", None, None))

    def test_vence_texto_numerico(self):
        self.assertEqual(self.calcular(date(2005, 12, 9), vence="21")["estado"], "vencido")


class VencimientoApiTests(APITestCase):
    def setUp(self):
        self.hoy = timezone.localdate()
        self.org = m.Financiador.objects.create(nombre="Demo A", tipo="obra_social")
        self.user = Usuario.objects.create_user("venc@test.local", "clave")
        m.MembresiaFinanciador.objects.create(financiador=self.org, usuario=self.user, rol="admin")
        for codigo, vence, motivo in [("H01", 21, "06"), ("H02", 26, "16")]:
            m.CodigoFinanciador.objects.create(financiador=self.org, tabla="parentescos", codigo=codigo, atributos={"VENCE": vence, "MOTIVO": motivo})
        m.CodigoFinanciador.objects.create(financiador=self.org, tabla="parentescos", codigo="AAA", atributos={})
        self.base = f"/api/financiadores/{self.org.pk}/"
        m.MembresiaFinanciador.objects.filter(usuario=self.user).update(acceso_padron_salud=True)
        self.client.force_authenticate(self.user)

    def lista(self):
        return {x["id"]: x["vencimiento_edad"] for x in self.client.get(self.base + "padron/", {"estado": "todos"}).data["results"]}

    def afiliado(self, n, codpar, anios=21, dias=0):
        hoy = self.hoy
        try:
            nac = hoy.replace(year=hoy.year - anios)
        except ValueError:
            nac = hoy.replace(year=hoy.year - anios, day=28)
        a = m.Afiliado.objects.create(financiador=self.org, numero=n, documento=f"3000000{n}", nombre=f"Persona {n}", desde=hoy, fecha_nacimiento=nac + timedelta(days=dias))
        if codpar is not None:
            m.SaludPadron.objects.create(afiliado=a, codpar_ostel=codpar)
        return a

    def test_hijo_de_21_vencido_sin_baja_automatica(self):
        a = self.afiliado("1", "H01")
        escrituras = lambda: m.EventoCobertura.objects.exclude(accion__startswith="consultar").count()
        estado_antes = (a.finalizado_en, a.revision, escrituras())
        r = self.client.get(self.base + f"padron/{a.pk}/")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["vencimiento_edad"]["estado"], "vencido")
        v = self.lista()[a.pk]
        self.assertEqual((v["estado"], v["motivo"], v["edad_limite"]), ("vencido", "06", 21))
        self.assertEqual(calcular_vencimiento_edad(None, None, None)["estado"], "sin_dato")
        self.client.get(self.base + "padron/", {"estado": "todos"})
        a.refresh_from_db()
        self.assertEqual((a.finalizado_en, a.revision, escrituras()), estado_antes)
        self.assertIsNone(a.finalizado_en)

    def test_sin_acceso_salud_no_expone_motivo_ni_edad_limite(self):
        a = self.afiliado("7", "H01")
        m.MembresiaFinanciador.objects.filter(usuario=self.user).update(acceso_padron_salud=False)
        v = self.lista()[a.pk]
        self.assertEqual(set(v), {"estado", "vence"})
        self.assertEqual(v["estado"], "vencido")
        m.MembresiaFinanciador.objects.filter(usuario=self.user).update(acceso_padron_salud=True)
        v = self.lista()[a.pk]
        self.assertEqual((v["motivo"], v["edad_limite"]), ("06", 21))

    def test_ficha_respeta_el_permiso_de_salud(self):
        a = self.afiliado("8", "H01")
        ficha = lambda: self.client.get(self.base + f"padron/{a.pk}/").data["vencimiento_edad"]
        self.assertEqual((ficha()["motivo"], ficha()["edad_limite"]), ("06", 21))
        m.MembresiaFinanciador.objects.filter(usuario=self.user).update(acceso_padron_salud=False)
        self.assertEqual(set(ficha()), {"estado", "vence"})

    def test_estudiante_vigente_y_sin_codpar_sin_dato(self):
        e = self.afiliado("2", "H02")
        s = self.afiliado("3", None)
        t = self.afiliado("4", "AAA")
        d = {x["id"]: x["vencimiento_edad"]["estado"] for x in self.client.get(self.base + "padron/", {"estado": "todos"}).data["results"]}
        self.assertEqual((d[e.pk], d[s.pk], d[t.pk]), ("vigente", "sin_dato", "sin_dato"))

    def test_proximo(self):
        a = self.afiliado("5", "H01", dias=30)
        self.assertEqual(self.client.get(self.base + f"padron/{a.pk}/").data["vencimiento_edad"]["estado"], "proximo")

    def test_listado_con_consultas_acotadas(self):
        self.afiliado("6", "H01")
        self.client.get(self.base + "padron/", {"estado": "todos"})
        with CaptureQueriesContext(connection) as pocas:
            self.client.get(self.base + "padron/", {"estado": "todos"})
        for i in range(7, 13):
            self.afiliado(str(i), "H01" if i % 2 else "H02")
        with CaptureQueriesContext(connection) as muchas:
            r = self.client.get(self.base + "padron/", {"estado": "todos"})
        self.assertEqual(len(r.data["results"]), 7)
        self.assertLessEqual(len(muchas), len(pocas) + 1)
