"""Re-homologación del TIPODOC de lotes OSTEL aplicados (#318). Personas ficticias;
los códigos TIPODOC son los del catálogo de OSTEL (no son datos personales)."""
from io import StringIO
from uuid import uuid4

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import Usuario
from . import models as m, rehomologacion_ostel
from .ostel_importacion import VERSION

TIPODOC = (("1", "CI", "CI"), ("2", "LE", "LE"), ("3", "LC", "LC"), ("4", "DU", "DU"),
           ("5", "PA", "PA"), ("0", "ET (EN TRAMITE)", "ET"), ("6", "CM (CERT. MIGRATORIO)", "CM"))


class Base(TestCase):
    def setUp(self):
        self.org = m.Financiador.objects.create(nombre="OSTEL ficticia", tipo="obra_social")
        self.user = Usuario.objects.create_user("rehomologa@example.invalid")
        m.MembresiaFinanciador.objects.create(financiador=self.org, usuario=self.user, rol="operador")
        for codigo, descripcion, codsss in TIPODOC:
            m.CodigoFinanciador.objects.create(financiador=self.org, tabla="tipos_documento", codigo=codigo,
                                               descripcion=descripcion, atributos={"CODSSS": codsss})
        self.n = 0

    def afiliado(self, tipo):
        self.n += 1
        return m.Afiliado.objects.create(financiador=self.org, numero=f"F-{self.n}", documento=f"9900{self.n:04d}",
                                         nombre="Persona ficticia", tipo_documento=tipo,
                                         desde=timezone.localdate(), cobertura_habilitada=False)

    def lote(self, *filas, version=VERSION):
        return m.Importacion.objects.create(
            financiador=self.org, tipo="padron", version=version, clave=uuid4(), huella="x" * 64,
            creado_por=self.user, estado="aplicada",
            filas=[{"fila": i, "estado": estado, "afiliado": afi.pk, "grupo": grupo,
                    "original": {"TIPODOC": tipodoc, "APENOM": "FICTICIA"}}
                   for i, (afi, tipodoc, estado, grupo) in enumerate(filas, start=1)])


class RehomologacionTipodocTests(Base):
    def test_corrige_lo_que_escribio_la_tabla_interna(self):
        du = self.afiliado("CI")      # TIPODOC 4 quedó como CI
        ci = self.afiliado("DNI")     # TIPODOC 1 quedó como DNI
        pas = self.afiliado("PAS")    # TIPODOC 5 ya coincide
        et = self.afiliado("")        # TIPODOC 0 no se tradujo
        cm = self.afiliado("")        # TIPODOC 6 no se tradujo
        lote = self.lote((du, 4.0, "aplicada", "alta"), (ci, "1", "aplicada", "modificacion"),
                         (pas, "5", "aplicada", "alta"), (et, "0", "aplicada", "alta"), (cm, 6, "aplicada", None))
        resumen, _ = rehomologacion_ostel.aplicar(financiador=self.org, usuario=self.user)
        self.assertEqual(resumen, {"corregida": 4, "sin_cambios": 1})
        for afi, esperado in ((du, "DU"), (ci, "CI"), (pas, "PAS"), (et, "ET"), (cm, "CM")):
            afi.refresh_from_db()
            self.assertEqual(afi.tipo_documento, esperado)
        du.refresh_from_db()
        self.assertEqual(du.revision, 2)
        historia = m.HistorialAfiliacion.objects.filter(afiliado=du).latest("pk")
        self.assertEqual(historia.cambios, {"tipo_documento": {"anterior": "CI", "nuevo": "DU"}})
        self.assertEqual(historia.lote_id, lote.pk)
        self.assertIn("Re-homologación TIPODOC 4", historia.motivo)
        # Idempotente: una segunda pasada no escribe.
        resumen, _ = rehomologacion_ostel.aplicar(financiador=self.org, usuario=self.user)
        self.assertEqual(resumen, {"sin_cambios": 5})
        du.refresh_from_db()
        self.assertEqual(du.revision, 2)

    def test_valor_cambiado_despues_queda_como_conflicto(self):
        afi = self.afiliado("LE")  # TIPODOC 4 escribió CI y luego alguien puso LE
        self.lote((afi, "4", "aplicada", "alta"))
        resumen, plan = rehomologacion_ostel.aplicar(financiador=self.org, usuario=self.user)
        self.assertEqual(resumen, {"conflicto": 1})
        self.assertEqual(plan[0]["nuevo"], "DU")
        afi.refresh_from_db()
        self.assertEqual((afi.tipo_documento, afi.revision), ("LE", 1))

    def test_usa_la_ultima_fila_aplicada_y_omite_bajas_pendientes_y_otros_lotes(self):
        afi = self.afiliado("CI")
        self.lote((afi, "1", "aplicada", "alta"))          # anterior: CI inactivo
        self.lote((afi, "4", "aplicada", "modificacion"))  # última que escribió ficha: DU
        self.lote((afi, "2", "aplicada", "baja"))           # baja: no escribe ficha
        self.lote((afi, "3", "valida", "modificacion"))     # sin aplicar
        self.lote((afi, "2", "aplicada", "alta"), version=VERSION - 1)  # otro formato
        resumen, _ = rehomologacion_ostel.aplicar(financiador=self.org, usuario=self.user)
        self.assertEqual(resumen, {"corregida": 1})
        afi.refresh_from_db()
        self.assertEqual(afi.tipo_documento, "DU")

    def test_fila_posterior_sin_tipodoc_no_tapa_la_que_lo_escribio(self):
        afi = self.afiliado("CI")
        self.lote((afi, "4", "aplicada", "alta"))           # escribió CI con la tabla interna
        self.lote((afi, "", "aplicada", "modificacion"))     # sin TIPODOC: no escribió tipo
        self.lote((afi, None, "aplicada", "modificacion"))
        resumen, _ = rehomologacion_ostel.aplicar(financiador=self.org, usuario=self.user)
        self.assertEqual(resumen, {"corregida": 1})
        afi.refresh_from_db()
        self.assertEqual(afi.tipo_documento, "DU")

    def test_codigo_fuera_del_catalogo_no_se_toca(self):
        afi = self.afiliado("")
        self.lote((afi, "9", "aplicada", "alta"))
        resumen, _ = rehomologacion_ostel.aplicar(financiador=self.org, usuario=self.user)
        self.assertEqual(resumen, {"sin_equivalencia": 1})

    def test_otro_financiador_no_se_mezcla(self):
        otro = m.Financiador.objects.create(nombre="Otra ficticia", tipo="obra_social")
        ajeno = m.Afiliado.objects.create(financiador=otro, numero="X-1", documento="99009999", nombre="Ficticia",
                                          tipo_documento="CI", desde=timezone.localdate(), cobertura_habilitada=False)
        m.Importacion.objects.create(financiador=otro, tipo="padron", version=VERSION, clave=uuid4(),
                                     huella="y" * 64, creado_por=self.user,
                                     filas=[{"fila": 1, "estado": "aplicada", "afiliado": ajeno.pk, "grupo": "alta",
                                             "original": {"TIPODOC": "4"}}])
        self.assertEqual(rehomologacion_ostel.planificar(self.org), [])
        ajeno.refresh_from_db()
        self.assertEqual(ajeno.tipo_documento, "CI")


class ComandoRehomologacionTests(Base):
    def llamar(self, *args):
        salida = StringIO()
        call_command("rehomologar_tipodoc_ostel", "--financiador", str(self.org.pk),
                     "--usuario", self.user.email, *args, stdout=salida)
        return salida.getvalue()

    def test_simulacion_no_escribe_y_aplicar_si(self):
        afi = self.afiliado("CI")
        conflicto = self.afiliado("LC")
        self.lote((afi, "4", "aplicada", "alta"), (conflicto, "4", "aplicada", "alta"))
        salida = self.llamar()
        self.assertIn("simulación: conflicto: 1, corregir: 1", salida)
        self.assertIn(f"conflicto: afiliado {conflicto.pk}", salida)
        self.assertNotIn("FICTICIA", salida)
        afi.refresh_from_db()
        self.assertEqual(afi.tipo_documento, "CI")
        self.assertIn("aplicado: conflicto: 1, corregida: 1", self.llamar("--aplicar"))
        afi.refresh_from_db()
        self.assertEqual(afi.tipo_documento, "DU")

    def test_sin_diccionario_o_sin_usuario_falla(self):
        with self.assertRaisesMessage(CommandError, "El usuario no existe"):
            call_command("rehomologar_tipodoc_ostel", "--financiador", str(self.org.pk),
                         "--usuario", "nadie@example.invalid", stdout=StringIO())
        m.CodigoFinanciador.objects.filter(financiador=self.org).delete()
        with self.assertRaisesMessage(CommandError, "no tiene cargado el diccionario"):
            self.llamar()
