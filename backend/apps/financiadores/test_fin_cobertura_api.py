"""API de reglas de fin de cobertura (#321): lectura para miembros, escritura sólo del admin del financiador."""
from datetime import date

from rest_framework.test import APITestCase

from apps.accounts.models import Usuario
from . import fin_cobertura, models as m
from .services import registrar_afiliado

D = date


class ReglasFinCoberturaApiTests(APITestCase):
    def setUp(self):
        self.org = m.Financiador.objects.create(nombre="Obra social ficticia", tipo="obra_social")
        self.usuarios = {}
        for rol in ("admin", "operador", "auditor"):
            u = Usuario.objects.create_user(f"{rol}-fin-api@example.invalid", "x", nombre=rol.capitalize())
            m.MembresiaFinanciador.objects.create(financiador=self.org, usuario=u, rol=rol)
            self.usuarios[rol] = u
        self.base = f"/api/financiadores/{self.org.pk}/"
        self.como("admin")
        m.CodigoFinanciador.objects.create(financiador=self.org, tabla="02", codigo="04", descripcion="Renuncia")

    def como(self, rol):
        self.client.force_authenticate(self.usuarios[rol])

    def post(self, accion, datos):
        return self.client.post(self.base + accion + "/", datos, format="json")

    def precargar(self, **datos):
        r = self.post("precargar-reglas-fin-cobertura", datos)
        self.assertEqual(r.status_code, 200, r.data)
        return r.data

    def test_get_devuelve_reglas_catalogos_y_permiso_de_edicion(self):
        self.precargar()
        for rol, edita in (("admin", True), ("operador", False), ("auditor", False)):
            self.como(rol)
            r = self.client.get(self.base + "reglas-fin-cobertura/")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(set(r.data), {"reglas", "motivos", "regimenes", "calculos", "puede_editar"})
            self.assertEqual(r.data["puede_editar"], edita)
        self.assertEqual(r.data["motivos"], [{"codigo": "04", "descripcion": "Renuncia"}])
        self.assertIn({"valor": "dependencia", "etiqueta": "dependencia"}, r.data["regimenes"])
        self.assertIn({"valor": "fin_de_mes_mas_n", "etiqueta": "Fin de mes + N meses"}, r.data["calculos"])
        regla = next(x for x in r.data["reglas"] if x["motivo"] == "04")
        self.assertEqual(set(regla), {"id", "motivo", "motivo_descripcion", "regimen", "calculo", "calculo_etiqueta", "meses", "vigente_desde", "vigente_hasta",
                                      "vigente", "creado_por_nombre", "creado", "cerrado_por_nombre", "cerrado_en", "motivo_cambio", "reemplaza"})
        self.assertEqual((regla["motivo_descripcion"], regla["calculo"], regla["meses"], regla["vigente"], regla["creado_por_nombre"]),
                         ("Renuncia", "fin_de_mes_mas_n", 3, True, "Admin"))

    def test_otro_financiador_no_ve_las_reglas(self):
        otro = Usuario.objects.create_user("otro-fin-api@example.invalid", "x")
        self.client.force_authenticate(otro)
        self.assertIn(self.client.get(self.base + "reglas-fin-cobertura/").status_code, (403, 404))

    def test_post_versiona_cierra_la_anterior_y_el_historial_conserva_ambas(self):
        self.precargar()
        vieja = self.org.reglas_fin_cobertura.get(motivo="04")
        r = self.post("reglas-fin-cobertura", {"regla": vieja.pk, "motivo": "04", "regimen": "dependencia", "calculo": "fin_de_mes_mas_n", "meses": 6,
                                               "vigente_desde": "2026-04-01", "motivo_cambio": "Nuevo acuerdo"})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data["meses"], r.data["reemplaza"], r.data["vigente"], r.data["motivo_cambio"]), (6, vieja.pk, True, "Nuevo acuerdo"))
        vieja.refresh_from_db()
        self.assertEqual(vieja.vigente_hasta, D(2026, 4, 1))
        historial = self.client.get(self.base + "reglas-fin-cobertura/").data["reglas"]
        versiones = [x for x in historial if x["motivo"] == "04"]
        self.assertEqual(sorted(x["meses"] for x in versiones), [3, 6])
        self.assertEqual(next(x for x in versiones if x["meses"] == 3)["vigente_hasta"], "2026-04-01")
        self.assertTrue(m.EventoCobertura.objects.filter(accion="guardar_regla_fin_cobertura", motivo="Nuevo acuerdo", financiador=self.org).exists())

    def test_post_crea_una_regla_nueva_y_valida(self):
        r = self.post("reglas-fin-cobertura", {"motivo": "04", "regimen": "", "calculo": "fin_de_mes", "meses": 0, "motivo_cambio": "Alta"})
        self.assertEqual((r.status_code, r.data["reemplaza"]), (201, None))
        self.assertEqual(self.post("reglas-fin-cobertura", {"motivo": "04", "regimen": "", "calculo": "fin_de_mes", "meses": 0, "motivo_cambio": "Otra"}).status_code, 400)
        self.assertEqual(self.post("reglas-fin-cobertura", {"motivo": "04", "regimen": "pasivo", "calculo": "fin_de_mes_mas_n", "meses": 0, "motivo_cambio": "x"}).status_code, 400)
        self.assertEqual(self.post("reglas-fin-cobertura", {"motivo": "04", "regimen": "pasivo", "calculo": "fin_de_mes", "meses": 0}).status_code, 400)

    def test_escritura_exige_admin_del_financiador(self):
        self.precargar()
        regla = self.org.reglas_fin_cobertura.get(motivo="04")
        for rol in ("operador", "auditor"):
            self.como(rol)
            self.assertEqual(self.post("reglas-fin-cobertura", {"motivo": "04", "calculo": "fin_de_mes", "motivo_cambio": "x"}).status_code, 403)
            self.assertEqual(self.post("cerrar-regla-fin-cobertura", {"regla": regla.pk, "motivo_cambio": "x"}).status_code, 403)
            self.assertEqual(self.post("precargar-reglas-fin-cobertura", {}).status_code, 403)
        self.assertEqual(self.org.reglas_fin_cobertura.get(pk=regla.pk).vigente_hasta, None)

    def test_precargar_crea_las_reglas_una_sola_vez(self):
        primera = self.precargar(vigente_desde="2026-02-01")
        self.assertEqual((primera["creadas"], len(primera["reglas"])), (11, 11))
        self.assertEqual({x["vigente_desde"] for x in primera["reglas"]}, {"2026-02-01"})
        segunda = self.precargar()
        self.assertEqual((segunda["creadas"], len(segunda["reglas"])), (0, 11))

    def test_cerrar_regla_la_retira(self):
        self.precargar()
        regla = self.org.reglas_fin_cobertura.get(motivo="04")
        r = self.post("cerrar-regla-fin-cobertura", {"regla": regla.pk, "vigente_hasta": "2026-06-01", "motivo_cambio": "Se retira"})
        self.assertEqual((r.status_code, r.data["vigente_hasta"], r.data["vigente"], r.data["cerrado_por_nombre"]), (200, "2026-06-01", False, "Admin"))
        self.assertEqual(self.post("cerrar-regla-fin-cobertura", {"regla": regla.pk, "motivo_cambio": "otra vez"}).status_code, 400)
        self.assertTrue(m.EventoCobertura.objects.filter(accion="cerrar_regla_fin_cobertura", financiador=self.org).exists())

    def test_finalizar_con_fecha_y_codigos_calcula_el_fin_y_lo_muestra_la_ficha(self):
        self.precargar()
        a = registrar_afiliado(financiador=self.org, usuario=self.usuarios["admin"], numero="1", documento="30111222", nombre="Ana", plan=None, desde=D(2026, 1, 1))
        a.regimen = "dependencia"
        a.save(update_fields=["regimen"])
        self.como("operador")
        r = self.post("finalizar-afiliacion", {"afiliado": a.pk, "motivo": "Renuncia informada", "fecha": "2026-03-15", "motivo_baja_codigo": "04"})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((r.data["fin_prestacional"], r.data["fin_prestacional_origen"], r.data["fin_prestacional_aviso"], r.data["motivo_baja_codigo"]),
                         ("2026-06-30", "regla", "", "04"))
        self.assertEqual((r.data["fin_prestacional_regla"]["motivo"], r.data["fin_prestacional_regla"]["meses"]), ("04", 3))
        ficha = self.client.get(self.base + f"padron/{a.pk}/")
        self.assertEqual((ficha.status_code, ficha.data["fin_prestacional"], ficha.data["fin_prestacional_regla"]["calculo"]), (200, "2026-06-30", "fin_de_mes_mas_n"))

    def test_finalizar_motivo_20_sin_notificado_es_400_y_sin_regla_avisa(self):
        self.precargar()
        a = registrar_afiliado(financiador=self.org, usuario=self.usuarios["admin"], numero="2", documento="30111223", nombre="Beto", plan=None, desde=D(2026, 1, 1))
        a.regimen = "dependencia"
        a.save(update_fields=["regimen"])
        r = self.post("finalizar-afiliacion", {"afiliado": a.pk, "motivo": "Notificación de la empresa", "fecha": "2026-03-15", "motivo_baja_codigo": "20"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("motivo notificado", str(r.data))
        r = self.post("finalizar-afiliacion", {"afiliado": a.pk, "motivo": "Sin regla", "fecha": "2026-03-15", "motivo_baja_codigo": "89"})
        self.assertEqual((r.data["fin_prestacional"], r.data["fin_prestacional_origen"], r.data["fin_prestacional_aviso"]), ("2026-03-31", "defecto", "motivo sin regla configurada"))

    def test_la_ficha_no_permite_editar_el_fin_calculado(self):
        a = registrar_afiliado(financiador=self.org, usuario=self.usuarios["admin"], numero="3", documento="30111224", nombre="Cora", plan=None, desde=D(2026, 1, 1))
        r = self.client.patch(self.base + f"padron/{a.pk}/", {"revision": a.revision, "motivo": "Intento", "fin_prestacional": "2030-01-01", "motivo_baja_codigo": "04"}, format="json")
        a.refresh_from_db()
        self.assertEqual((a.fin_prestacional, a.motivo_baja_codigo), (None, ""), r.data)
