from django.contrib.auth import get_user_model
from django.core.management import call_command
from rest_framework.test import APITestCase

from .models import VersionPrestacionSurge


class GruposTests(APITestCase):
    grupos = "/api/surge/configuracion/grupos/"
    prestaciones = "/api/surge/configuracion/prestaciones/"

    def setUp(self):
        self.client.force_authenticate(get_user_model().objects.create(email="admin@example.test", is_superuser=True))
        self.grupo = self.crear(self.grupos, nombre="Rehabilitación")
        self.url = f"{self.grupos}{self.grupo['id']}/"
        self.version = dict(
            grupo_id=self.grupo["id"], categoria="tratamiento", tipo="uso_unico",
            norma_origen="Prueba", vigente_desde="2026-01-01",
        )

    def crear(self, url, **datos):
        respuesta = self.client.post(url, datos, format="json")
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        return respuesta.data

    def test_publicar_borrador_de_escritor_anterior(self):
        datos = self.crear(self.prestaciones, prestacion={"codigo": "kine", "nombre": "Kinesiología"}, version=self.version)
        pk = datos["versiones"][0]["id"]
        # El escritor anterior sólo conocía el nombre del grupo.
        VersionPrestacionSurge.objects.filter(pk=pk).update(grupo_catalogo=None)
        url = f"/api/surge/configuracion/versiones/{pk}/"
        self.assertEqual(self.client.post(url).status_code, 200)
        self.assertEqual(VersionPrestacionSurge.objects.get(pk=pk).grupo_catalogo_id, self.grupo["id"])

    def test_vincular_version_historica_despues_del_despliegue(self):
        datos = self.crear(self.prestaciones, prestacion={"codigo": "kine", "nombre": "Kinesiología"}, version=self.version)
        pk = datos["versiones"][0]["id"]
        self.assertEqual(self.client.post(f"/api/surge/configuracion/versiones/{pk}/").status_code, 200)
        VersionPrestacionSurge.objects.filter(pk=pk).update(grupo_catalogo=None)
        call_command("vincular_grupos_surge")
        self.client.patch(self.url, {"nombre": "Terapias"}, format="json")
        call_command("vincular_grupos_surge")
        original = VersionPrestacionSurge.objects.get(pk=pk)
        self.assertEqual(original.grupo_catalogo_id, self.grupo["id"])
        self.assertEqual(original.grupo, "Rehabilitación")
        self.assertEqual(len(self.client.get(self.grupos).data), 1)

    def test_permiso_y_duplicados(self):
        for nombre in (" REHABILITACION ", "Rehabilitación", "  "):
            self.assertEqual(self.client.post(self.grupos, {"nombre": nombre}).status_code, 400)
        self.client.force_authenticate(get_user_model().objects.create(email="otro@example.test"))
        self.assertEqual(self.client.get(self.grupos).status_code, 403)
        self.assertEqual(self.client.post(self.grupos, {"nombre": "Nuevo"}).status_code, 403)
        self.assertEqual(self.client.patch(self.url, {"activo": False}, format="json").status_code, 403)

    def test_renombrar_desactivar_y_reactivar(self):
        p = self.crear(self.prestaciones, prestacion={"codigo": "kine", "nombre": "Kinesiología"}, version=self.version)
        primera = p["versiones"][0]
        url = f"/api/surge/configuracion/versiones/{primera['id']}/"
        self.assertEqual(self.client.post(url).status_code, 200)
        self.assertEqual(self.client.patch(self.url, {"nombre": "Terapias"}, format="json").status_code, 200)
        versiones = f"{self.prestaciones}{p['id']}/versiones/"
        segunda = self.crear(versiones, **self.version)
        self.assertEqual(segunda["grupo"], "Terapias")
        self.assertEqual(self.client.get(self.grupos).data[0]["cantidad"], 1)
        self.client.patch(self.url, {"activo": False}, format="json")
        self.assertEqual(self.client.post(versiones, self.version, format="json").status_code, 400)
        publicar = f"/api/surge/configuracion/versiones/{segunda['id']}/"
        self.assertEqual(self.client.post(publicar).status_code, 400)
        original = VersionPrestacionSurge.objects.get(pk=primera["id"])
        self.assertEqual(original.grupo, "Rehabilitación")
        self.assertIsNotNone(original.publicada_en)
        self.client.patch(self.url, {"activo": True}, format="json")
        self.assertEqual(self.client.post(publicar).status_code, 200)
