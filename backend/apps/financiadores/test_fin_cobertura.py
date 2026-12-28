"""Fin de cobertura por motivo y régimen (#321): reglas versionadas y derecho (#216) coherente."""
from datetime import date, datetime, time, timedelta
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Usuario
from . import fin_cobertura, models as m, vigencias
from .ostel_synthetic import Lote, _cuil, _persona, generar_xlsx
from .services import registrar_afiliado

D = date


class FinCoberturaBase(TestCase):
    precargar = True

    def setUp(self):
        self.org = m.Financiador.objects.create(nombre="Obra social ficticia", tipo="obra_social")
        self.admin = Usuario.objects.create_user("admin-fin@example.invalid", "x")
        m.MembresiaFinanciador.objects.create(financiador=self.org, usuario=self.admin, rol="admin")
        self.n = 0
        if self.precargar:
            fin_cobertura.precargar_reglas_ostel(financiador=self.org, usuario=self.admin)

    def afiliado(self, regimen="dependencia", titular=None, org=None):
        self.n += 1
        a = registrar_afiliado(financiador=org or self.org, usuario=self.admin, numero=f"N{self.n}", documento=f"2000{self.n:04d}",
                               nombre=f"Persona {self.n}", plan=None, desde=D(2026, 1, 1))
        a.regimen, a.titular = regimen, titular
        a.save(update_fields=["regimen", "titular"])
        return a

    def baja(self, a, fecha, codigo="", notificado=""):
        return vigencias.finalizar_afiliacion(usuario=self.admin, afiliado=a, motivo="Baja de prueba", fecha=fecha,
                                              motivo_codigo=codigo, motivo_notificado=notificado)

    def cubierto(self, a, fecha):
        """Las cuatro formas del derecho deben coincidir; devuelve la decisión."""
        a = m.Afiliado.objects.select_related("financiador").get(pk=a.pk)
        esperado = vigencias.tiene_cobertura(a, fecha)[0]
        self.assertEqual(m.Afiliado.objects.filter(pk=a.pk).filter(vigencias.q_cobertura(fecha)).exists(), esperado)
        self.assertEqual(vigencias.derecho_padron(a, fecha) == "vigentes", esperado)
        anotado = m.Afiliado.objects.annotate(d=vigencias.expr_derecho_padron(fecha)).get(pk=a.pk)
        self.assertEqual(anotado.d == "vigentes", esperado)
        return esperado


class AceptacionTests(FinCoberturaBase):
    def test_s10_dependencia_renuncia_cubre_tres_meses_mas_fin_de_mes(self):
        a = self.baja(self.afiliado(), D(2026, 3, 15), "04")
        self.assertEqual((a.fin_prestacional, a.fin_prestacional_origen), (D(2026, 6, 30), "regla"))
        self.assertTrue(self.cubierto(a, D(2026, 3, 20)))
        self.assertTrue(self.cubierto(a, D(2026, 6, 25)))
        self.assertFalse(self.cubierto(a, D(2026, 7, 1)))

    def test_s11_monotributista_cualquier_motivo_termina_a_fin_de_mes(self):
        for regimen, codigo in (("monotributo", "03"), ("monotributo", "04"), ("adherente", "12"), ("monotributo", ""), ("adherente", "89")):
            with self.subTest(regimen=regimen, codigo=codigo):
                a = self.baja(self.afiliado(regimen), D(2026, 3, 15), codigo)
                self.assertTrue(self.cubierto(a, D(2026, 3, 31)))
                self.assertFalse(self.cubierto(a, D(2026, 4, 1)))

    def test_s12_cambio_de_obra_social_termina_a_fin_de_mes(self):
        for codigo in ("09", "73", "38"):
            with self.subTest(codigo=codigo):
                a = self.baja(self.afiliado(), D(2026, 5, 10), codigo)
                self.assertTrue(self.cubierto(a, D(2026, 5, 31)))
                self.assertFalse(self.cubierto(a, D(2026, 6, 1)))

    def test_s13_fallecimiento_termina_el_mismo_dia(self):
        a = self.baja(self.afiliado(), D(2026, 3, 15), "02")
        self.assertTrue(self.cubierto(a, D(2026, 3, 15)))
        self.assertFalse(self.cubierto(a, D(2026, 3, 16)))

    def test_s14_baja_a_pedido_cubre_hasta_fin_de_mes(self):
        a = self.baja(self.afiliado(), D(2026, 8, 5), "12")
        self.assertTrue(self.cubierto(a, D(2026, 8, 31)))
        self.assertFalse(self.cubierto(a, D(2026, 9, 1)))

    def test_s15_motivo_20_notificado_aplica_la_regla_del_motivo_notificado(self):
        por_03 = self.baja(self.afiliado(), D(2026, 3, 15), "03")
        por_20 = self.baja(self.afiliado(), D(2026, 3, 15), "20", "03")
        self.assertEqual((por_20.fin_prestacional, por_20.fin_prestacional_regla_id), (por_03.fin_prestacional, por_03.fin_prestacional_regla_id))
        self.assertEqual((por_20.motivo_baja_codigo, por_20.motivo_notificado), ("20", "03"))
        self.assertTrue(self.cubierto(por_20, D(2026, 6, 25)))
        self.assertFalse(self.cubierto(por_20, D(2026, 7, 1)))
        fallecido = self.baja(self.afiliado(), D(2026, 3, 15), "20", "02")
        self.assertEqual(fallecido.fin_prestacional, D(2026, 3, 15))

    def test_s3_motivo_20_sin_motivo_notificado_se_rechaza(self):
        a = self.afiliado()
        with self.assertRaisesMessage(ValidationError, "Registrá el motivo notificado"):
            self.baja(a, D(2026, 3, 15), "20")
        a.refresh_from_db()
        self.assertIsNone(a.finalizado_en)

    def test_s16_familiar_hereda_la_extension_del_titular_en_ambos_ordenes(self):
        for titular_primero in (True, False):
            with self.subTest(titular_primero=titular_primero):
                titular = self.afiliado()
                familiar = self.afiliado(regimen="", titular=titular)
                pasos = [lambda: self.baja(titular, D(2026, 3, 15), "04"), lambda: self.baja(familiar, D(2026, 3, 15), "09")]
                for paso in (pasos if titular_primero else reversed(pasos)):
                    paso()
                familiar.refresh_from_db()
                self.assertEqual((familiar.fin_prestacional, familiar.fin_prestacional_origen), (D(2026, 6, 30), "titular"))
                self.assertTrue(self.cubierto(familiar, D(2026, 6, 25)))
                self.assertFalse(self.cubierto(familiar, D(2026, 7, 1)))

    def test_familiar_dado_de_baja_fuera_de_la_extension_no_hereda(self):
        titular = self.afiliado()
        familiar = self.afiliado(regimen="", titular=titular)
        self.baja(titular, D(2026, 3, 15), "04")
        familiar = self.baja(familiar, D(2026, 8, 1), "09")
        self.assertEqual((familiar.fin_prestacional, familiar.fin_prestacional_origen), (D(2026, 8, 31), "regla"))

    def test_s17_cambiar_la_tabla_conserva_la_regla_de_las_bajas_anteriores(self):
        vieja = self.baja(self.afiliado(), D(2026, 3, 15), "04")
        regla_vieja = vieja.fin_prestacional_regla
        nueva = fin_cobertura.guardar_regla(usuario=self.admin, financiador=self.org, regla=regla_vieja, motivo="04", regimen="dependencia",
                                            calculo="fin_de_mes_mas_n", meses=6, vigente_desde=D(2026, 4, 1), motivo_cambio="Acuerdo nuevo")
        regla_vieja.refresh_from_db()
        self.assertEqual((regla_vieja.vigente_hasta, regla_vieja.meses, regla_vieja.cerrado_por), (D(2026, 4, 1), 3, self.admin))
        self.assertEqual(nueva.reemplaza_id, regla_vieja.pk)
        vieja.refresh_from_db()
        self.assertEqual((vieja.fin_prestacional, vieja.fin_prestacional_regla_id), (D(2026, 6, 30), regla_vieja.pk))
        posterior = self.baja(self.afiliado(), D(2026, 5, 10), "04")
        self.assertEqual((posterior.fin_prestacional, posterior.fin_prestacional_regla_id), (D(2026, 11, 30), nueva.pk))
        anterior_a_la_version = self.baja(self.afiliado(), D(2026, 3, 20), "04")
        self.assertEqual(anterior_a_la_version.fin_prestacional_regla_id, regla_vieja.pk)


class ResolucionTests(FinCoberturaBase):
    def test_s7_motivo_sin_regla_termina_a_fin_de_mes_con_aviso(self):
        a = self.baja(self.afiliado(), D(2026, 3, 15), "89")
        self.assertEqual((a.fin_prestacional, a.fin_prestacional_origen, a.fin_prestacional_regla_id), (D(2026, 3, 31), "defecto", None))
        self.assertEqual(fin_cobertura.AVISO_SIN_REGLA, "motivo sin regla configurada")
        self.assertTrue(self.cubierto(a, D(2026, 3, 31)))
        self.assertFalse(self.cubierto(a, D(2026, 4, 1)))

    def test_s8_precedencia_motivo_y_regimen_antes_que_motivo_antes_que_regimen(self):
        # Supuesto documentado: el fallecimiento de un monotributista termina el mismo día.
        a = self.baja(self.afiliado("monotributo"), D(2026, 3, 15), "02")
        self.assertEqual(a.fin_prestacional, D(2026, 3, 15))
        exacta = fin_cobertura.guardar_regla(usuario=self.admin, financiador=self.org, motivo="09", regimen="monotributo",
                                             calculo="fin_de_mes_mas_n", meses=1, vigente_desde=D(2026, 1, 1), motivo_cambio="Específica")
        b = self.baja(self.afiliado("monotributo"), D(2026, 5, 10), "09")
        self.assertEqual((b.fin_prestacional, b.fin_prestacional_regla_id), (D(2026, 6, 30), exacta.pk))

    def test_s9_financiador_sin_reglas_conserva_el_comportamiento_anterior(self):
        otro = m.Financiador.objects.create(nombre="Sin reglas", tipo="mutual")
        m.MembresiaFinanciador.objects.create(financiador=otro, usuario=self.admin, rol="admin")
        a = self.baja(self.afiliado(org=otro), D(2026, 3, 15), "04")
        self.assertIsNone(a.fin_prestacional)
        self.assertEqual(a.fin_prestacional_origen, "")
        self.assertFalse(self.cubierto(a, D(2026, 3, 15)))

    def test_la_baja_ya_registrada_no_se_recalcula_al_cargar_reglas(self):
        sin = m.Financiador.objects.create(nombre="Luego con reglas", tipo="mutual")
        m.MembresiaFinanciador.objects.create(financiador=sin, usuario=self.admin, rol="admin")
        a = self.baja(self.afiliado(org=sin), D(2026, 3, 15), "04")
        fin_cobertura.precargar_reglas_ostel(financiador=sin, usuario=self.admin)
        a.refresh_from_db()
        self.assertIsNone(a.fin_prestacional)
        self.assertFalse(self.cubierto(a, D(2026, 3, 16)))

    def test_reactivar_limpia_el_fin_prestacional(self):
        a = self.baja(self.afiliado(), D(2026, 3, 15), "04")
        a = vigencias.reactivar_afiliacion(usuario=self.admin, afiliado=a, plan=None, motivo="Reingreso de prueba", desde=D(2026, 7, 10))
        self.assertEqual((a.fin_prestacional, a.fin_prestacional_regla_id, a.fin_prestacional_origen, a.motivo_baja_codigo, a.motivo_notificado), (None, None, "", "", ""))
        self.assertTrue(self.cubierto(a, D(2026, 7, 10)))

    def test_el_fin_informado_por_el_financiador_no_se_pisa(self):
        a = self.afiliado()
        a.fin_prestacional_informado = D(2026, 9, 30)
        a.save(update_fields=["fin_prestacional_informado"])
        self.baja(a, D(2026, 3, 15), "04")
        a.refresh_from_db()
        self.assertEqual((a.fin_prestacional_informado, a.fin_prestacional), (D(2026, 9, 30), D(2026, 6, 30)))

    def test_precarga_crea_las_reglas_de_ostel_y_es_idempotente(self):
        self.assertEqual(self.org.reglas_fin_cobertura.count(), 11)
        self.assertEqual(fin_cobertura.precargar_reglas_ostel(financiador=self.org, usuario=self.admin), [])
        self.assertEqual(self.org.reglas_fin_cobertura.count(), 11)
        r = self.org.reglas_fin_cobertura
        self.assertEqual(r.get(motivo="05", regimen="dependencia").meses, 3)
        self.assertEqual(r.get(motivo="20").calculo, "segun_motivo_notificado")
        self.assertFalse(r.filter(motivo="89").exists())
        self.assertEqual(r.filter(motivo="", regimen__in=["monotributo", "adherente"], calculo="fin_de_mes").count(), 2)
        self.assertEqual(set(r.values_list("vigente_desde", flat=True)), {D(2026, 1, 1)})
        self.assertTrue(m.EventoCobertura.objects.filter(accion="precargar_reglas_fin_cobertura", financiador=self.org).exists())

    def test_versionar_exige_admin_y_audita(self):
        operador = Usuario.objects.create_user("op-fin@example.invalid", "x")
        m.MembresiaFinanciador.objects.create(financiador=self.org, usuario=operador, rol="operador")
        with self.assertRaises(Exception):
            fin_cobertura.guardar_regla(usuario=operador, financiador=self.org, motivo="09", regimen="monotributo", calculo="fin_de_mes", meses=0, motivo_cambio="x")
        with self.assertRaises(Exception):
            fin_cobertura.precargar_reglas_ostel(financiador=self.org, usuario=operador)
        fin_cobertura.guardar_regla(usuario=self.admin, financiador=self.org, motivo="09", regimen="monotributo", calculo="fin_de_mes", meses=0, motivo_cambio="Nueva")
        self.assertTrue(m.EventoCobertura.objects.filter(accion="guardar_regla_fin_cobertura", motivo="Nueva").exists())

    def test_validaciones_de_reglas(self):
        regla = lambda **d: fin_cobertura.guardar_regla(usuario=self.admin, financiador=self.org, **{"motivo": "09", "regimen": "monotributo", "calculo": "fin_de_mes", "meses": 0, "motivo_cambio": "x", **d})
        with self.assertRaises(ValidationError):
            regla(calculo="fin_de_mes_mas_n", meses=0)
        with self.assertRaises(ValidationError):
            regla(motivo_cambio=" ")
        regla()
        with self.assertRaisesMessage(ValidationError, "Ya hay una regla vigente"):
            regla()
        m.CodigoFinanciador.objects.create(financiador=self.org, tabla="02", codigo="09", descripcion="Cambio de O.S.")
        with self.assertRaisesMessage(ValidationError, "motivo"):
            regla(motivo="55", regimen="")

    def test_cerrar_regla_la_retira_y_el_motivo_cae_en_el_defecto(self):
        regla = self.org.reglas_fin_cobertura.get(motivo="12")
        fin_cobertura.cerrar_regla(usuario=self.admin, regla=regla, vigente_hasta=D(2026, 6, 1), motivo_cambio="Se retira")
        regla.refresh_from_db()
        self.assertEqual((regla.vigente_hasta, regla.cerrado_por), (D(2026, 6, 1), self.admin))
        a = self.baja(self.afiliado(), D(2026, 8, 5), "12")
        self.assertEqual(a.fin_prestacional_origen, "defecto")
        with self.assertRaises(ValidationError):
            fin_cobertura.cerrar_regla(usuario=self.admin, regla=regla, motivo_cambio="otra vez")


class ImportacionBajaTests(FinCoberturaBase):
    def setUp(self):
        super().setUp()
        self.user = Usuario.objects.create_user("importa-fin@example.invalid", nombre="Operador ficticio")
        m.MembresiaFinanciador.objects.create(financiador=self.org, usuario=self.user, rol="operador")
        documento = "99018501"
        self.obj = m.Afiliado.objects.create(
            financiador=self.org, numero="FIC185-0001-AAA", numero_interno="000001", documento=documento, cuil=_cuil(documento),
            nombre="PERSONA FICTICIA OSTEL 0001", desde=D(2025, 1, 1), regimen="dependencia")
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.base = f"/api/financiadores/{self.org.pk}/"

    def importar(self, **cambios):
        fila = _persona(1, NUMERO="000001", FECBAJ=D(2026, 3, 15), **cambios)
        r = self.client.post(self.base + "previsualizar-ostel/", {
            "archivo": SimpleUploadedFile("baja.xlsx", generar_xlsx(Lote("baja", (fila,)))),
            "clave": str(uuid4()), "fuente": "base", "cobertura_habilitada": True}, format="multipart")
        self.assertEqual(r.status_code, 200, r.data)
        r = self.client.post(self.base + "aplicar-ostel/", {"importacion": r.data["id"], "grupos": ["baja"], "motivo": "Padrón de prueba", "confirmar_bajas": True}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.obj.refresh_from_db()
        return r.data

    def test_la_baja_importada_calcula_el_fin_con_el_motivo_del_archivo(self):
        for crudo in ("4", 4, "04"):
            with self.subTest(crudo=crudo):
                self.obj.finalizado_en = None
                self.obj.fin_prestacional = None
                self.obj.save(update_fields=["finalizado_en", "fin_prestacional"])
                self.importar(MOTIVO=crudo)
                self.assertEqual((self.obj.motivo_baja_codigo, self.obj.fin_prestacional), ("04", D(2026, 6, 30)))
                self.assertTrue(self.cubierto(self.obj, D(2026, 6, 25)))

    def test_motivo_20_sin_notificado_deja_la_fila_en_revision_sin_romper_el_lote(self):
        lote = self.importar(MOTIVO="20")
        self.assertEqual(lote["resumen"]["aplicada"], 0)
        self.assertIsNone(self.obj.finalizado_en)
        self.assertIn("Registrá el motivo notificado", " ".join(lote["filas"][0]["errores"]))


class EquivalenciaYVersionadoTests(FinCoberturaBase):
    def test_matriz_de_equivalencia_de_las_cuatro_formas(self):
        """tiene_cobertura, q_cobertura, derecho_padron y expr_derecho_padron coinciden en toda combinación."""
        from itertools import product
        for habil, desde_futuro, inactivo, finalizado, fin, fecha in product(
                (True, False), (False, True), (False, True), (False, True),
                (None, D(2026, 6, 29), D(2026, 6, 30), D(2026, 7, 1)),
                (D(2026, 6, 29), D(2026, 6, 30), D(2026, 7, 1))):
            with self.subTest(habil=habil, desde_futuro=desde_futuro, inactivo=inactivo, finalizado=finalizado, fin=fin, fecha=fecha):
                a = self.afiliado()
                m.Afiliado.objects.filter(pk=a.pk).update(
                    cobertura_habilitada=habil, finalizado_en=timezone.now() if finalizado else None, fin_prestacional=fin,
                    desde=fecha + timedelta(days=1) if desde_futuro else D(2026, 1, 1))
                m.Financiador.objects.filter(pk=self.org.pk).update(activo=not inactivo)
                esperado = habil and not desde_futuro and not inactivo and (not finalizado or (fin is not None and fecha <= fin))
                self.assertEqual(self.cubierto(a, fecha), esperado)
                m.Financiador.objects.filter(pk=self.org.pk).update(activo=True)

    def test_una_version_conserva_motivo_y_regimen(self):
        r = self.org.reglas_fin_cobertura.get(motivo="12", vigente_hasta__isnull=True)
        with self.assertRaises(ValidationError):
            fin_cobertura.guardar_regla(usuario=self.admin, financiador=self.org, regla=r, motivo="89", regimen="", calculo="mismo_dia",
                                        meses=0, vigente_desde=D(2026, 6, 1), motivo_cambio="Cambio de clave")

    def test_una_regla_nueva_no_solapa_una_version_cerrada(self):
        r = self.org.reglas_fin_cobertura.get(motivo="12", vigente_hasta__isnull=True)
        fin_cobertura.cerrar_regla(usuario=self.admin, regla=r, vigente_hasta=D(2026, 6, 1), motivo_cambio="Retiro")
        with self.assertRaises(ValidationError):
            fin_cobertura.guardar_regla(usuario=self.admin, financiador=self.org, motivo="12", regimen="", calculo="mismo_dia",
                                        meses=0, vigente_desde=D(2026, 3, 1), motivo_cambio="Solapa")
        nueva = fin_cobertura.guardar_regla(usuario=self.admin, financiador=self.org, motivo="12", regimen="", calculo="mismo_dia",
                                            meses=0, vigente_desde=D(2026, 6, 1), motivo_cambio="Sin solapar")
        self.assertEqual(nueva.vigente_desde, D(2026, 6, 1))


class GrupoFamiliarDerivadoTests(FinCoberturaBase):
    """#216 QA 14/12: el familiar nunca dado de baja mantiene la cobertura del titular sólo durante la extensión."""

    def test_s9_familiar_sin_baja_cubierto_hasta_el_fin_del_titular(self):
        titular = self.afiliado()
        familiar = self.afiliado(regimen="", titular=titular)
        self.baja(titular, D(2026, 3, 15), "04")
        self.assertTrue(self.cubierto(familiar, D(2026, 3, 20)))
        self.assertTrue(self.cubierto(familiar, D(2026, 6, 25)))
        self.assertTrue(self.cubierto(familiar, D(2026, 6, 30)))
        self.assertFalse(self.cubierto(familiar, D(2026, 7, 1)))
        familiar = m.Afiliado.objects.select_related("financiador").get(pk=familiar.pk)
        self.assertEqual(vigencias.tiene_cobertura(familiar, D(2026, 7, 1)), (False, "finalizada"))
        self.assertEqual(vigencias.derecho_padron(familiar, D(2026, 7, 1)), "finalizadas")
        self.assertIsNone(familiar.finalizado_en)

    def test_s10_financiador_sin_reglas_el_familiar_no_cambia(self):
        otro = m.Financiador.objects.create(nombre="Sin reglas", tipo="mutual")
        m.MembresiaFinanciador.objects.create(financiador=otro, usuario=self.admin, rol="admin")
        titular = self.afiliado(org=otro)
        familiar = self.afiliado(regimen="", titular=titular, org=otro)
        self.baja(titular, D(2026, 3, 15), "04")
        self.assertFalse(self.cubierto(titular, D(2026, 3, 16)))
        self.assertTrue(self.cubierto(familiar, D(2026, 3, 16)))
        self.assertTrue(self.cubierto(familiar, D(2026, 7, 1)))

    def test_s11_reactivar_al_titular_restaura_al_familiar(self):
        titular = self.afiliado()
        familiar = self.afiliado(regimen="", titular=titular)
        titular = self.baja(titular, D(2026, 3, 15), "04")
        self.assertFalse(self.cubierto(familiar, D(2026, 7, 1)))
        vigencias.reactivar_afiliacion(usuario=self.admin, afiliado=titular, plan=None, motivo="Reingreso de prueba", desde=D(2026, 7, 10))
        self.assertTrue(self.cubierto(familiar, D(2026, 7, 1)))

    def test_familiar_con_baja_propia_conserva_su_propio_fin(self):
        titular = self.afiliado()
        familiar = self.afiliado(regimen="", titular=titular)
        self.baja(titular, D(2026, 3, 15), "04")
        self.baja(familiar, D(2026, 8, 1), "09")
        self.assertFalse(self.cubierto(familiar, D(2026, 8, 1)))

    def test_matriz_de_equivalencia_con_el_titular(self):
        """Las cuatro formas coinciden también cuando el titular está finalizado con o sin fin calculado."""
        from itertools import product
        titulares = ("sin_titular", "activo", "finalizado_sin_fin", "finalizado_con_fin")
        for estado, finalizado, fin, habil, fecha in product(
                titulares, (False, True), (None, D(2026, 6, 30)), (True, False),
                (D(2026, 6, 29), D(2026, 6, 30), D(2026, 7, 1))):
            with self.subTest(titular=estado, finalizado=finalizado, fin=fin, habil=habil, fecha=fecha):
                titular = None if estado == "sin_titular" else self.afiliado()
                if titular is not None:
                    m.Afiliado.objects.filter(pk=titular.pk).update(
                        finalizado_en=timezone.now() if estado.startswith("finalizado") else None,
                        fin_prestacional=D(2026, 6, 30) if estado == "finalizado_con_fin" else None)
                a = self.afiliado(regimen="", titular=titular)
                m.Afiliado.objects.filter(pk=a.pk).update(cobertura_habilitada=habil, finalizado_en=timezone.now() if finalizado else None, fin_prestacional=fin)
                propio = habil and (not finalizado or (fin is not None and fecha <= fin))
                cortado = estado == "finalizado_con_fin" and fecha > D(2026, 6, 30)
                self.assertEqual(self.cubierto(a, fecha), propio and not cortado)


class FinCoberturaVisibleApiTests(FinCoberturaBase):
    """S2/S3/S8/S9: la ficha, el padrón y el historial muestran el fin calculado y el motivo aplicado."""

    def setUp(self):
        super().setUp()
        m.CodigoFinanciador.objects.create(financiador=self.org, tabla="02", codigo="04", descripcion="Renuncia")
        self.operador = Usuario.objects.create_user("operador-fin@example.invalid", "x", nombre="Operador")
        m.MembresiaFinanciador.objects.create(financiador=self.org, usuario=self.operador, rol="operador")
        self.client = APIClient()
        self.client.force_authenticate(self.operador)
        self.base = f"/api/financiadores/{self.org.pk}/"
        self.titular = self.afiliado()
        self.familiar = self.afiliado(regimen="", titular=self.titular)
        r = self.client.post(self.base + "finalizar-afiliacion/", {"afiliado": self.titular.pk, "motivo": "Renuncia informada",
                                                                   "fecha": "2026-03-15", "motivo_baja_codigo": "04"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)

    def el(self, dia, url):
        from unittest import mock
        with mock.patch("django.utils.timezone.localdate", return_value=dia):
            r = self.client.get(self.base + url)
        self.assertEqual(r.status_code, 200, getattr(r, "data", r))
        return r.data

    def test_s8_la_ficha_muestra_cobertura_hasta_y_motivo(self):
        ficha = self.el(D(2026, 6, 25), f"ficha-afiliado/?afiliado={self.titular.pk}")["afiliado"]
        self.assertEqual(ficha["fin_cobertura"], {"fecha": "2026-06-30", "origen": "regla", "motivo_baja_codigo": "04", "motivo_notificado": "",
                                                  "motivo_descripcion": "Renuncia", "cubierto_hoy": True, "titular": None})
        self.assertEqual(ficha["derecho"], "vigentes")
        despues = self.el(D(2026, 7, 1), f"padron/{self.titular.pk}/")
        self.assertEqual((despues["derecho"], despues["fin_cobertura"]["fecha"], despues["fin_cobertura"]["cubierto_hoy"]), ("finalizadas", "2026-06-30", False))

    def test_s9_el_familiar_muestra_el_fin_heredado_del_titular(self):
        detalle = self.el(D(2026, 6, 25), f"padron/{self.familiar.pk}/")
        self.assertEqual(detalle["fin_cobertura"], {"fecha": "2026-06-30", "origen": "grupo_familiar", "motivo_baja_codigo": "04", "motivo_notificado": "",
                                                    "motivo_descripcion": "Renuncia", "cubierto_hoy": True,
                                                    "titular": {"id": self.titular.pk, "nombre": self.titular.nombre}})
        self.assertEqual(detalle["derecho"], "vigentes")
        fila = next(x for x in self.el(D(2026, 7, 1), "padron/")["results"] if x["id"] == self.familiar.pk)
        self.assertEqual((fila["derecho"], fila["vigente"], fila["fin_cobertura"]["origen"]), ("finalizadas", False, "grupo_familiar"))

    def test_sin_baja_ni_titular_finalizado_no_hay_fin_de_cobertura(self):
        otro = self.afiliado()
        self.assertIsNone(self.el(D(2026, 6, 25), f"padron/{otro.pk}/")["fin_cobertura"])
        self.assertIsNone(self.el(D(2026, 6, 25), f"ficha-afiliado/?afiliado={otro.pk}")["afiliado"]["fin_cobertura"])

    def test_s3_el_historial_registra_la_baja_con_el_motivo_y_el_fin(self):
        historial = self.el(D(2026, 6, 25), f"ficha-afiliado/?afiliado={self.titular.pk}")["historial"]
        baja = next(h for h in historial if h["tipo"] == "finalizacion")
        self.assertEqual((str(baja["desde"]), baja["motivo"], baja["motivo_baja_codigo"], baja["motivo_notificado"], baja["fin_prestacional"]),
                         ("2026-03-15", "Renuncia informada", "04", "", "2026-06-30"))
        padron = self.el(D(2026, 6, 25), f"padron/{self.titular.pk}/historial/")
        cambios = next(h for h in padron["results"] if h["tipo"] == "finalizacion")["cambios"]
        self.assertEqual(cambios, {"motivo_baja_codigo": {"anterior": "", "nuevo": "04"}, "fin_prestacional": {"anterior": None, "nuevo": "2026-06-30"}})

    def test_prefijo_afiliado_tambien_bajo_negacion(self):
        """q_cobertura(prefijo="afiliado__") — the form autorizaciones and acceso use — cuts the familiar and keeps the unrelated one."""
        titular = self.afiliado()
        familiar = self.afiliado(regimen="", titular=titular)
        solo = self.afiliado()
        self.baja(titular, D(2026, 3, 15), "04")
        historial = m.HistorialAfiliacion.objects.filter(afiliado__in=(familiar, solo), tipo="actualizacion")
        q = vigencias.q_cobertura(D(2026, 7, 1), "afiliado__")
        self.assertEqual(set(historial.filter(q).values_list("afiliado_id", flat=True)), {solo.pk})
        self.assertEqual(set(historial.exclude(q).values_list("afiliado_id", flat=True)), {familiar.pk})

    def test_un_titular_de_otro_financiador_no_corta_la_cobertura(self):
        otro = m.Financiador.objects.create(nombre="Otro", tipo="mutual")
        m.MembresiaFinanciador.objects.create(financiador=otro, usuario=self.admin, rol="admin")
        titular = self.afiliado()
        familiar = self.afiliado(regimen="", org=otro)
        m.Afiliado.objects.filter(pk=familiar.pk).update(titular=titular)
        self.baja(titular, D(2026, 3, 15), "04")
        self.assertTrue(self.cubierto(familiar, D(2026, 7, 1)))
        self.assertIsNone(vigencias.fin_cobertura_visible(m.Afiliado.objects.get(pk=familiar.pk), D(2026, 7, 1)))

