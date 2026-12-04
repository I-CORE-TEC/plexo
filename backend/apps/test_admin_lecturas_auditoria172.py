"""AUD-042: lecturas auditadas y operador excepcional en el Django Admin (#172).

El dueño decidió registrar las lecturas del Admin («Sí, registrarlas»). Contrato:

- El Admin es un canal excepcional para datos de pacientes. Quien abre un
  listado, un detalle, el historial o la confirmación de borrado de un modelo
  con datos de pacientes declara antes un motivo (10 a 500 caracteres). El
  motivo vale por un tiempo acotado en la sesión del Admin.
- Cada lectura queda en `AccesoClinico` con `variante="admin"` y el motivo,
  igual que las lecturas de la API: el paciente ve quién miró su historia.
- Si el registro falla, el Admin no muestra los datos (503): acá no hay
  atención clínica que proteger, y una lectura sin evidencia es lo que la
  auditoría pidió cerrar.
- El Admin del portal del paciente no tiene institución: solo lo abre el
  superusuario (el operador excepcional), con motivo y registro.

Requiere el manifest de estáticos (`manage.py collectstatic`) para renderizar.
"""
from datetime import timedelta
from unittest import mock

from django.contrib import admin
from django.contrib.admin.widgets import ForeignKeyRawIdWidget, RelatedFieldWidgetWrapper
from django.test import RequestFactory
from django.contrib.auth.models import Permission
from django.db.models import ForeignKey
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import Membresia, Usuario
from apps.admin_alcance import MODELOS_PACIENTE
from apps.admin_lecturas import (
    CAMPO_MOTIVO, CLAVE_SESION, LecturaAuditadaAdmin, declarar_motivo_en_sesion,
)
from apps.auditoria.models import AccesoClinico, FalloAuditoria
from apps.casos.models import Caso
from apps.flujos.models import Flujo, VersionFlujo
from apps.instituciones.models import Institucion
from apps.portal.models import CuentaPaciente
from apps.registros.models import Ciudadano, HistoriaClinica

MOTIVO = "Soporte: corregir carga duplicada pedida por la guardia"


def url(modelo, accion="changelist", pk=None):
    return reverse(f"admin:{modelo._meta.app_label}_{modelo._meta.model_name}_{accion}",
                   args=[pk] if pk is not None else [])


def con_motivo(client, motivo=MOTIVO):
    sesion = client.session
    declarar_motivo_en_sesion(sesion, motivo)
    sesion.save()


class AdminLecturasAuditoria172Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = Institucion.objects.create(nombre="Hospital Alfa lecturas")
        cls.b = Institucion.objects.create(nombre="Hospital Beta lecturas")
        cls.root = Usuario.objects.create_superuser("root-lecturas@example.test", "x", nombre="Root")
        cls.staff = Usuario.objects.create_user("staff-lecturas@example.test", "x", nombre="Staff", is_staff=True)
        cls.staff.user_permissions.add(*Permission.objects.all())
        Membresia.objects.create(usuario=cls.staff, institucion=cls.a, rol="admin")
        cls.ciu_a = Ciudadano.objects.create(institucion=cls.a, nombre="Rosa", apellido="Alfaro", documento="30111222")
        cls.ciu_a2 = Ciudadano.objects.create(institucion=cls.a, nombre="Luis", apellido="Alfaro", documento="30111333")
        cls.ciu_b = Ciudadano.objects.create(institucion=cls.b, nombre="Ana", apellido="Beltran", documento="30999888")
        cls.hc_a = HistoriaClinica.objects.create(ciudadano=cls.ciu_a, alergias="Penicilina")
        flujo = Flujo.objects.create(institucion=cls.a, titulo="Flujo lecturas")
        version = VersionFlujo.objects.create(flujo=flujo, numero=1)
        cls.caso_a = Caso.objects.create(institucion=cls.a, version=version, ciudadano=cls.ciu_a)
        cls.cuenta = CuentaPaciente.objects.create(email="paciente-lecturas@example.test", documento="30111222")

    # --- motivo previo -------------------------------------------------------

    def test_sin_motivo_el_detalle_pide_motivo_y_no_muestra_datos(self):
        self.client.force_login(self.staff)
        r = self.client.get(url(Ciudadano, "change", self.ciu_a.pk))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, CAMPO_MOTIVO)
        self.assertNotContains(r, "30111222")
        self.assertFalse(AccesoClinico.objects.exists())

    def test_sin_motivo_el_listado_pide_motivo_y_no_muestra_datos(self):
        self.client.force_login(self.root)
        r = self.client.get(url(Ciudadano))
        self.assertContains(r, CAMPO_MOTIVO)
        self.assertNotContains(r, "Alfaro")
        self.assertFalse(AccesoClinico.objects.exists())

    def test_motivo_corto_se_rechaza(self):
        self.client.force_login(self.staff)
        destino = url(Ciudadano, "change", self.ciu_a.pk)
        r = self.client.post(destino, {CAMPO_MOTIVO: "porque si"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "entre 10 y 500")
        self.assertNotIn(CLAVE_SESION, self.client.session)
        self.assertNotContains(r, "30111222")

    def test_declarar_motivo_vuelve_a_la_pagina_y_queda_en_cada_lectura(self):
        self.client.force_login(self.staff)
        destino = url(Ciudadano, "change", self.ciu_a.pk)
        r = self.client.post(destino, {CAMPO_MOTIVO: f"  {MOTIVO}  "})
        self.assertRedirects(r, destino, fetch_redirect_response=False)
        # Declarar no es leer: todavía no hay acceso registrado.
        self.assertFalse(AccesoClinico.objects.exists())
        r = self.client.get(destino)
        self.assertContains(r, "30111222")
        acceso = AccesoClinico.objects.get()
        self.assertEqual(acceso.tipo, AccesoClinico.Tipo.DETALLE)
        self.assertEqual(acceso.usuario, self.staff)
        self.assertEqual(acceso.ciudadano, self.ciu_a)
        self.assertEqual(acceso.institucion, self.a)
        self.assertEqual(acceso.recurso, "ciudadano")
        self.assertEqual(acceso.objeto_id, str(self.ciu_a.pk))
        self.assertEqual(acceso.variante, "admin")
        self.assertEqual(acceso.motivo, MOTIVO)

    def test_motivo_vencido_se_vuelve_a_pedir(self):
        self.client.force_login(self.staff)
        con_motivo(self.client)
        luego = timezone.now() + timedelta(minutes=31)
        with mock.patch("apps.admin_lecturas.timezone.now", return_value=luego):
            r = self.client.get(url(Ciudadano, "change", self.ciu_a.pk))
        self.assertContains(r, CAMPO_MOTIVO)
        self.assertNotContains(r, "30111222")

    @override_settings(ADMIN_ACCESO_EXCEPCIONAL_MINUTOS=5)
    def test_la_vigencia_del_motivo_es_configurable(self):
        self.client.force_login(self.staff)
        con_motivo(self.client)
        luego = timezone.now() + timedelta(minutes=6)
        with mock.patch("apps.admin_lecturas.timezone.now", return_value=luego):
            r = self.client.get(url(Ciudadano, "change", self.ciu_a.pk))
        self.assertContains(r, CAMPO_MOTIVO)

    # --- qué se registra -----------------------------------------------------

    def test_listado_registra_una_fila_por_institucion_con_la_cantidad(self):
        self.client.force_login(self.root)
        con_motivo(self.client)
        r = self.client.get(url(Ciudadano), {"q": "Alfaro"})
        self.assertContains(r, "Alfaro")
        acceso = AccesoClinico.objects.get()
        self.assertEqual(acceso.tipo, AccesoClinico.Tipo.LISTADO)
        self.assertEqual(acceso.institucion, self.a)
        self.assertEqual(acceso.resultados, 2)
        self.assertIn("q=Alfaro", acceso.detalle)
        self.assertEqual((acceso.usuario, acceso.variante, acceso.motivo), (self.root, "admin", MOTIVO))

    def test_listado_del_superusuario_separa_instituciones(self):
        self.client.force_login(self.root)
        con_motivo(self.client)
        self.client.get(url(Ciudadano))
        por_institucion = dict(AccesoClinico.objects.values_list("institucion", "resultados"))
        self.assertEqual(por_institucion, {self.a.pk: 2, self.b.pk: 1})

    def test_historia_con_entradas_registra_al_paciente(self):
        self.client.force_login(self.staff)
        con_motivo(self.client)
        r = self.client.get(url(HistoriaClinica, "change", self.hc_a.pk))
        self.assertContains(r, "Penicilina")
        acceso = AccesoClinico.objects.get()
        self.assertEqual((acceso.ciudadano, acceso.recurso), (self.ciu_a, "historiaclinica"))

    def test_historial_y_confirmacion_de_borrado_tambien_son_lecturas(self):
        self.client.force_login(self.root)
        con_motivo(self.client)
        self.client.get(url(Caso, "history", self.caso_a.pk))
        self.client.get(url(Caso, "delete", self.caso_a.pk))
        self.assertEqual(
            list(AccesoClinico.objects.order_by("id").values_list("tipo", "ciudadano", "recurso")),
            [("detalle", self.ciu_a.pk, "caso")] * 2,
        )

    def test_objeto_fuera_de_alcance_no_registra_lectura(self):
        self.client.force_login(self.staff)
        con_motivo(self.client)
        r = self.client.get(url(Ciudadano, "change", self.ciu_b.pk))
        self.assertNotEqual(r.status_code, 200)
        self.assertFalse(AccesoClinico.objects.exists())

    def test_modelos_sin_datos_de_paciente_no_piden_motivo(self):
        self.client.force_login(self.staff)
        r = self.client.get(url(Institucion, "change", self.a.pk))
        self.assertContains(r, "Hospital Alfa lecturas")
        self.assertNotContains(r, CAMPO_MOTIVO)
        self.assertFalse(AccesoClinico.objects.exists())

    def test_si_el_registro_falla_no_se_muestran_datos(self):
        self.client.force_login(self.staff)
        con_motivo(self.client)
        with mock.patch.object(AccesoClinico.objects, "bulk_create", side_effect=RuntimeError("db")):
            r = self.client.get(url(Ciudadano, "change", self.ciu_a.pk))
        self.assertEqual(r.status_code, 503)
        self.assertNotIn(b"30111222", r.content)
        self.assertFalse(AccesoClinico.objects.exists())
        self.assertEqual(FalloAuditoria.objects.get().recurso, "ciudadano")

    def test_guardar_sin_motivo_no_queda_bloqueado(self):
        # Las escrituras conservan sus propias reglas y su LogEntry; el motivo
        # gobierna lo que el Admin muestra.
        self.client.force_login(self.root)
        r = self.client.post(url(Ciudadano, "change", self.ciu_a2.pk), {
            "nombre": "Luis Maria", "apellido": "Alfaro", "documento": "30111333", "institucion": self.a.pk,
        })
        self.assertEqual(r.status_code, 302)
        self.ciu_a2.refresh_from_db()
        self.assertEqual(self.ciu_a2.nombre, "Luis Maria")
        self.assertFalse(AccesoClinico.objects.exists())

    def test_post_que_vuelve_a_mostrar_el_formulario_exige_motivo(self):
        self.client.force_login(self.root)
        r = self.client.post(url(Ciudadano, "change", self.ciu_a2.pk), {"nombre": "", "institucion": ""})
        self.assertContains(r, CAMPO_MOTIVO)
        self.assertNotContains(r, "30111333")

    # --- portal ---------------------------------------------------------------

    def test_portal_solo_para_el_superusuario(self):
        self.client.force_login(self.staff)
        con_motivo(self.client)
        self.assertEqual(self.client.get(url(CuentaPaciente)).status_code, 403)
        self.assertEqual(self.client.get(url(CuentaPaciente, "change", self.cuenta.pk)).status_code, 403)
        self.assertNotContains(self.client.get(reverse("admin:index")), url(CuentaPaciente))

    def test_portal_del_superusuario_queda_registrado(self):
        self.client.force_login(self.root)
        con_motivo(self.client)
        r = self.client.get(url(CuentaPaciente, "change", self.cuenta.pk))
        self.assertContains(r, "paciente-lecturas@example.test")
        acceso = AccesoClinico.objects.get()
        self.assertEqual((acceso.recurso, acceso.objeto_id, acceso.ciudadano), ("cuentapaciente", str(self.cuenta.pk), None))
        self.assertEqual(acceso.motivo, MOTIVO)

    # --- guardia de cobertura -------------------------------------------------

    def test_alta_no_lista_pacientes_en_los_desplegables(self):
        self.client.force_login(self.root)
        self.assertContains(self.client.get(url(Caso, "add")), CAMPO_MOTIVO)
        con_motivo(self.client)
        for modelo in (Caso, HistoriaClinica):
            with self.subTest(modelo=modelo.__name__):
                r = self.client.get(url(modelo, "add"))
                self.assertEqual(r.status_code, 200)
                self.assertNotContains(r, "Alfaro")
                self.assertNotContains(r, "Beltran")
        self.assertFalse(AccesoClinico.objects.exists())

    def test_confirmacion_de_borrado_masivo_registra_cada_paciente(self):
        self.client.force_login(self.root)
        con_motivo(self.client)
        r = self.client.post(url(Caso), {"action": "delete_selected", "_selected_action": [self.caso_a.pk]})
        self.assertContains(r, str(self.caso_a))
        self.assertContains(r, "_selected_action")
        acceso = AccesoClinico.objects.get()
        self.assertEqual((acceso.tipo, acceso.ciudadano, acceso.objeto_id), ("detalle", self.ciu_a, str(self.caso_a.pk)))
        self.assertTrue(Caso.objects.filter(pk=self.caso_a.pk).exists())

    # --- guardia de cobertura -------------------------------------------------

    def test_todo_admin_con_datos_de_paciente_audita_lecturas(self):
        faltan = []
        for modelo, modelo_admin in admin.site._registry.items():
            toca_paciente = modelo._meta.label_lower in MODELOS_PACIENTE or any(
                isinstance(campo, ForeignKey) and campo.related_model._meta.label_lower in MODELOS_PACIENTE
                for campo in modelo._meta.get_fields()
            )
            if toca_paciente and not isinstance(modelo_admin, LecturaAuditadaAdmin):
                faltan.append(modelo._meta.label_lower)
        self.assertEqual(faltan, [], "Admin con datos de pacientes sin LecturaAuditadaAdmin")

    def test_ninguna_fk_a_pacientes_se_muestra_como_desplegable(self):
        request = RequestFactory().get("/admin/")
        request.user = self.root
        desplegables = []
        for modelo, modelo_admin in admin.site._registry.items():
            for dueno in [modelo_admin, *modelo_admin.get_inline_instances(request)]:
                for campo in dueno.model._meta.get_fields():
                    if not (isinstance(campo, ForeignKey) and campo.related_model._meta.label_lower in MODELOS_PACIENTE):
                        continue
                    formfield = dueno.formfield_for_dbfield(campo, request)
                    if formfield is None:
                        continue
                    widget = formfield.widget
                    if isinstance(widget, RelatedFieldWidgetWrapper):
                        widget = widget.widget
                    if not isinstance(widget, ForeignKeyRawIdWidget):
                        desplegables.append(f"{dueno.model._meta.label_lower}.{campo.name}")
        self.assertEqual(desplegables, [], "FK a pacientes que el Admin listaría en un select")
