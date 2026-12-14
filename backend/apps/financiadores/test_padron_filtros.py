from io import BytesIO

from django.conf import settings
from django.test import Client, override_settings
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APITestCase

from apps.accounts.models import Usuario

from .models import Afiliado, Financiador, MembresiaFinanciador, Plan


class FiltrosPadronTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.org = Financiador.objects.create(nombre="Financiador A", tipo="mutual")
        cls.otra = Financiador.objects.create(nombre="Financiador B", tipo="mutual")
        cls.ajena = Financiador.objects.create(nombre="Financiador C", tipo="mutual")
        cls.usuario = Usuario.objects.create_user("filtros375@example.test")
        cls.root = Usuario.objects.create_superuser("admin-filtros375@example.test")
        MembresiaFinanciador.objects.create(usuario=cls.usuario, financiador=cls.org, rol="auditor")
        MembresiaFinanciador.objects.create(usuario=cls.usuario, financiador=cls.otra, rol="auditor")
        cls.base = Plan.objects.create(financiador=cls.org, codigo="BASE", nombre="Base")
        cls.otro_plan = Plan.objects.create(financiador=cls.org, codigo="OTRO", nombre="Otro")

    def setUp(self):
        self.client.force_authenticate(self.usuario)
        self.padron = f"/api/financiadores/{self.org.pk}/padron/"

    def afiliacion(self, sufijo, **datos):
        valores = {
            "financiador": self.org, "numero": f"N-{sufijo}", "documento": f"850000{sufijo}",
            "nombre": f"Afiliación ficticia {sufijo}", "desde": timezone.localdate(), "plan": self.base,
            "localidad": "Río Cuarto", "provincia": "Córdoba", "estado_tramite": "completo",
            "regimen": "pasivo",
        }
        return Afiliado.objects.create(**{**valores, **datos})

    def test_familia_y_filtros_legados_combinan_antes_de_paginar_y_exportar(self):
        titular = self.afiliacion("01")
        familia = [self.afiliacion(sufijo, titular=titular) for sufijo in ("02", "03")]
        self.afiliacion("04", titular=titular, localidad="Villa María")
        self.afiliacion("05", titular=titular, provincia="San Luis")
        self.afiliacion("06", titular=titular, plan=self.otro_plan)
        self.afiliacion("07", titular=titular, estado_tramite="pendiente")
        self.afiliacion("08", titular=titular, finalizado_en=timezone.now())
        self.afiliacion("09", titular=titular, regimen="dependencia")
        titular_ajeno = self.afiliacion("10", financiador=self.otra, plan=None)
        self.afiliacion("11", titular=titular_ajeno)  # vínculo de otro financiador: no es confirmación válida
        self.afiliacion("12", financiador=self.otra, titular=titular_ajeno, plan=None)
        filtros = {
            "estado": "vigentes", "plan": str(self.base.pk), "estado_administrativo": "activo",
            "regimen": "pasivo", "flt_localidad": "Río Cuarto", "flt_provincia": "Córdoba",
        }
        params = {**filtros, "flt_tipo_familia": "familiar", "page_size": 1}
        for pagina, afiliacion in enumerate(familia, 1):
            listado = self.client.get(self.padron, {**params, "page": pagina})
            self.assertEqual(listado.status_code, 200, listado.data)
            self.assertEqual(listado.data["count"], 2)
            self.assertEqual([fila["id"] for fila in listado.data["results"]], [afiliacion.pk])
            self.assertNotIn("codpar_ostel", listado.data["results"][0])
        sin_vinculo = self.client.get(self.padron, {**filtros, "flt_tipo_familia": "titular"})
        self.assertEqual([fila["id"] for fila in sin_vinculo.data["results"]], [titular.pk])
        descarga = self.client.get(self.padron + "exportar/", {**params, "columnas": "nombre,numero"})
        self.assertEqual(descarga.status_code, 200, getattr(descarga, "data", None))
        libro = load_workbook(BytesIO(descarga.content), read_only=True)
        try:
            self.assertEqual(list(libro.active.values)[1:], [(fila.nombre, fila.numero) for fila in familia])
        finally:
            libro.close()
        self.assertEqual(self.client.get(self.padron, {"flt_tipo_familia": "inventado"}).status_code, 400)

    @override_settings(STORAGES={
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_admin_configura_menu_en_ejecucion_sin_restringir_consultas_ni_afectar_otras_orgs(self):
        ruta = self.padron + "filtros/"
        inicial = self.client.get(ruta)
        self.assertEqual(inicial.status_code, 200, inicial.content)
        self.assertIsNone(inicial.data["campos"])
        especiales = {campo["key"]: campo for campo in inicial.data["especiales"]}
        self.assertEqual(set(especiales), {"tipo_familia", "categoria_ostel"})
        self.assertEqual(set(especiales["tipo_familia"]["options"]), {"titular", "familiar"})
        self.assertIn("no-store", inicial["Cache-Control"])
        self.assertEqual(self.client.get(f"/api/financiadores/{self.ajena.pk}/padron/filtros/").status_code, 404)

        afiliacion = self.afiliacion("20", categoria_ostel="pasivo")
        vista = {"columnas": ["nombre", "numero"], "filtros": {"flt_categoria_ostel": "pasivo"}}
        guardada = self.client.put(self.padron + "vista/", vista, format="json")
        self.assertEqual((guardada.status_code, guardada.data), (200, vista))

        ruta_admin = "/admin/financiadores/configuracionfiltrospadron/add/"
        configuracion = {"financiador": self.org.pk, "campos": '["localidad"]', "_save": "Guardar"}
        staff = Client()
        staff.force_login(Usuario.objects.create_user("staff-filtros375@example.test", is_staff=True))
        self.assertEqual(staff.get(ruta_admin).status_code, 403)
        self.assertEqual(staff.post(ruta_admin, configuracion).status_code, 403)
        self.assertIsNone(self.client.get(ruta).data["campos"])

        admin = Client()
        admin.force_login(self.root)
        alta = admin.post(ruta_admin, configuracion)
        self.assertEqual(alta.status_code, 302)
        self.assertEqual(self.client.get(ruta).data["campos"], ["localidad"])
        config_id = admin.get("/admin/financiadores/configuracionfiltrospadron/").context["cl"].result_list[0].pk
        edicion = f"/admin/financiadores/configuracionfiltrospadron/{config_id}/change/"
        for invalido in ('["salud_padron__cud"]', '["localidad", "localidad"]', '{"localidad": true}'):
            respuesta = admin.post(edicion, {"financiador": self.org.pk, "campos": invalido, "_save": "Guardar"})
            self.assertEqual(respuesta.status_code, 200)
            self.assertTrue(respuesta.context["adminform"].form.errors)
        self.assertEqual(self.client.get(ruta).data["campos"], ["localidad"])
        cambio = admin.post(edicion, {
            "financiador": self.org.pk, "campos": '["fecha_nacimiento","tipo_familia","localidad"]', "_save": "Guardar",
        })
        self.assertEqual(cambio.status_code, 302)
        self.assertEqual(self.client.get(ruta).data["campos"], ["fecha_nacimiento", "tipo_familia", "localidad"])
        self.assertIsNone(self.client.get(f"/api/financiadores/{self.otra.pk}/padron/filtros/").data["campos"])
        # Es una preferencia del menú: no rompe filtros de enlaces ni vistas históricas.
        self.assertEqual(self.client.get(self.padron, {"flt_provincia": "Córdoba"}).status_code, 200)
        self.assertEqual(self.client.get(self.padron + "vista/").data, vista)
        listado = self.client.get(self.padron, vista["filtros"])
        self.assertEqual(listado.status_code, 200, listado.data)
        self.assertEqual([fila["id"] for fila in listado.data["results"]], [afiliacion.pk])
