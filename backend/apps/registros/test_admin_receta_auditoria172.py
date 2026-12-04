"""AUD-042: la receta no se escribe por Django Admin (#172).

La API no edita ni borra recetas (sólo `suspender`, con asiento firmado). El
Admin no puede ser un segundo escritor que omita esa regla, ni siquiera para
el superusuario. La lectura con alcance institucional se conserva.

Requiere el manifest de estáticos (`manage.py collectstatic`) para renderizar.
"""
from django.contrib import admin
from django.contrib.auth.models import Permission
from django.test import TestCase

from apps.accounts.models import Membresia, Usuario
from apps.admin_alcance import AlcanceInstitucionalAdmin
from apps.instituciones.models import Institucion
from apps.admin_lecturas_pruebas import MotivoDeclaradoAlEntrar

from .models import Ciudadano, HistoriaClinica, Receta


class AdminRecetaSoloLecturaAuditoria172Tests(MotivoDeclaradoAlEntrar, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.institucion = Institucion.objects.create(nombre="Clínica de recetas sintética")
        cls.root = Usuario.objects.create_superuser("root-receta@example.test", "x", nombre="Root")
        cls.staff = Usuario.objects.create_user("staff-receta@example.test", "x", nombre="Staff", is_staff=True)
        cls.staff.user_permissions.add(*Permission.objects.all())
        Membresia.objects.create(usuario=cls.staff, institucion=cls.institucion, rol="admin")
        cls.autor = Usuario.objects.create_user("autor-receta@example.test", "x", nombre="Autor")
        paciente = Ciudadano.objects.create(institucion=cls.institucion, nombre="Paciente receta")
        cls.historia = HistoriaClinica.objects.create(ciudadano=paciente)
        cls.receta = Receta.objects.create(historia=cls.historia, detalle="Detalle original", autor=cls.autor)

    base = "/admin/registros/receta/"

    def datos_cambio(self):
        # `activa` ausente: un guardado válido desmarcaría la receta.
        return {"historia": str(self.historia.pk), "detalle": "Alteración", "autor": str(self.autor.pk),
                "_save": "Guardar"}

    def test_admin_sigue_con_alcance_institucional(self):
        self.assertIsInstance(admin.site._registry[Receta], AlcanceInstitucionalAdmin)

    def test_lectura_en_alcance_sigue_permitida(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.base).status_code, 200)
        self.assertEqual(self.client.get(f"{self.base}{self.receta.pk}/change/").status_code, 200)

    def comprobar_sin_escritura(self, usuario):
        self.client.force_login(usuario)
        self.client.post(f"{self.base}{self.receta.pk}/change/", self.datos_cambio())
        self.receta.refresh_from_db()
        self.assertEqual(self.receta.detalle, "Detalle original")
        self.assertTrue(self.receta.activa)

        self.client.post(f"{self.base}{self.receta.pk}/delete/", {"post": "yes"})
        self.client.post(self.base, {
            "action": "delete_selected", "_selected_action": [str(self.receta.pk)], "post": "yes",
        })
        self.assertTrue(Receta.objects.filter(pk=self.receta.pk).exists())

        self.assertEqual(self.client.get(f"{self.base}add/").status_code, 403)
        self.client.post(f"{self.base}add/", {
            "historia": str(self.historia.pk), "detalle": "Nueva por Admin", "activa": "on",
            "autor": str(self.autor.pk), "_save": "Guardar",
        })
        self.assertEqual(Receta.objects.count(), 1)

    def test_staff_con_permisos_no_escribe_receta(self):
        self.comprobar_sin_escritura(self.staff)

    def test_superusuario_tampoco_escribe_receta(self):
        self.comprobar_sin_escritura(self.root)

    def test_borrado_de_historia_sin_firmadas_conserva_su_cascada_con_recetas(self):
        # El Admin de receta es de sólo lectura, pero el padre sigue
        # borrándose como antes (la cascada no cambia).
        self.client.force_login(self.root)
        self.client.post(f"/admin/registros/historiaclinica/{self.historia.pk}/delete/", {"post": "yes"})
        self.assertFalse(HistoriaClinica.objects.filter(pk=self.historia.pk).exists())
        self.assertFalse(Receta.objects.filter(pk=self.receta.pk).exists())
