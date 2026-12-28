from datetime import date

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from apps.financiadores.models import Financiador

from .configuracion import FORMATO_DOCX
from .forms import formulario_afiliado
from .models import PrestacionSurge, VersionPrestacionSurge, VersionRequisitosSurge


class VersionPrestacionSurgeTests(TestCase):
    def test_el_borrador_no_reemplaza_la_version_vigente(self):
        user_model = get_user_model()
        usuario = user_model.objects.create(
            **{user_model.USERNAME_FIELD: "surge@example.test"}, is_superuser=True, is_active=True
        )
        prestacion = PrestacionSurge.objects.create(codigo="kinesiologia", nombre="Kinesiología")
        atributos = {
            "prestacion": prestacion,
            "grupo": "Rehabilitación",
            "categoria": VersionPrestacionSurge.Categoria.TRATAMIENTO,
            "tipo": VersionPrestacionSurge.Tipo.USO_UNICO,
            "vigente_desde": date(2026, 1, 1),
            "norma_origen": "Configuración de prueba",
        }
        primera = VersionPrestacionSurge.objects.create(**atributos)
        self.assertIsNone(prestacion.version_vigente(date(2026, 1, 1)))
        publicada = VersionPrestacionSurge.publicar(primera.pk, usuario)
        segunda = VersionPrestacionSurge.objects.create(**atributos)
        self.assertEqual(prestacion.version_vigente(date(2026, 1, 1)), publicada)
        nueva = VersionPrestacionSurge.publicar(segunda.pk, usuario)
        self.assertEqual(nueva.numero, 2)
        self.assertEqual(prestacion.version_vigente(date(2026, 1, 1)), nueva)
        with self.assertRaises(ValidationError):
            publicada.save()


class ConfiguracionPrestacionSurgeTests(TestCase):
    def test_vista_previa_renderiza_solo_los_campos_del_afiliado(self):
        version = VersionPrestacionSurge(
            campos=[
                {"clave": "pedido", "tipo": "numero", "responsable": "afiliado", "minimo": 1},
                {"clave": "autorizado", "tipo": "numero", "responsable": "auditor"},
            ],
            documentos=[{"clave": "orden", "formatos": ["application/pdf"], "obligatorio": True}],
        )
        version.clean()
        formulario = formulario_afiliado(version)
        self.assertEqual(list(formulario.fields), ["campo_pedido", "documento_orden"])
        self.assertEqual(formulario.fields["campo_pedido"].min_value, 1)
        self.assertEqual(formulario.fields["documento_orden"].widget.attrs["accept"], "application/pdf")

    def test_rechaza_formatos_invalidos_y_limites_mayores_a_20_mb(self):
        for documento in (
            {"clave": "orden", "formatos": ["text/html"]},
            {"clave": "orden", "formatos": ["application/pdf"], "limite_mb": 21},
        ):
            with self.subTest(documento=documento):
                version = VersionPrestacionSurge(documentos=[documento])
                with self.assertRaises(ValidationError) as error:
                    version.clean()
                self.assertIn("documentos", error.exception.message_dict)


class VersionRequisitosSurgeTests(TestCase):
    def test_requisitos_publicados_se_aislan_y_preservan_la_version_anterior(self):
        user_model = get_user_model()
        usuario = user_model.objects.create(
            **{user_model.USERNAME_FIELD: "config-surge@example.test"}, is_superuser=True, is_active=True
        )
        ostel = Financiador.objects.create(nombre="Financiador A", tipo="obra_social")
        otro = Financiador.objects.create(nombre="Financiador B", tipo="obra_social")
        prestacion = PrestacionSurge.objects.create(codigo="prestacion-demo", nombre="Prestación demo")
        borrador = VersionPrestacionSurge.objects.create(
            prestacion=prestacion,
            grupo="Pruebas",
            categoria=VersionPrestacionSurge.Categoria.TRATAMIENTO,
            tipo=VersionPrestacionSurge.Tipo.USO_UNICO,
            vigente_desde=date(2026, 1, 1),
            norma_origen="Sintética",
            documentos=[{"clave": "orden", "formatos": ["application/pdf"]}],
        )
        base = VersionPrestacionSurge.publicar(borrador.pk, usuario)
        requisitos = VersionRequisitosSurge.objects.create(
            financiador=ostel,
            base=base,
            documentos_quitados=["orden"],
            documentos_extra=[{"clave": "plan", "formatos": [FORMATO_DOCX]}],
        )
        self.assertIsNone(VersionRequisitosSurge.version_publicada(base, ostel))
        primera = VersionRequisitosSurge.publicar(requisitos.pk, usuario)
        self.assertIsNone(VersionRequisitosSurge.version_publicada(base, otro))
        self.assertEqual(list(formulario_afiliado(base).fields), ["documento_orden"])
        self.assertEqual(list(formulario_afiliado(primera).fields), ["documento_plan"])
        segundo_borrador = VersionRequisitosSurge.objects.create(financiador=ostel, base=base)
        segunda = VersionRequisitosSurge.publicar(segundo_borrador.pk, usuario)
        self.assertEqual(VersionRequisitosSurge.version_publicada(base, ostel), segunda)
        self.assertEqual(list(formulario_afiliado(primera).fields), ["documento_plan"])
        with self.assertRaises(ValidationError):
            primera.save()


class ConfiguracionSurgeAPITests(TestCase):
    def test_un_usuario_con_permiso_crea_y_publica_sin_ser_superusuario(self):
        from django.contrib.auth.models import Permission
        from rest_framework.test import APIClient

        usuario_modelo = get_user_model()
        usuario = usuario_modelo.objects.create(
            **{usuario_modelo.USERNAME_FIELD: "equipo-icore@example.test"}, is_active=True
        )
        cliente = APIClient()
        cliente.force_authenticate(usuario)
        url = "/api/surge/configuracion/prestaciones/"
        self.assertEqual(cliente.get(url).status_code, 403)

        self.assertFalse(cliente.get("/api/usuarios/me/").data["puede_configurar_surge"])
        permiso = Permission.objects.get(content_type__app_label="surge", codename="configurar_surge")
        usuario.user_permissions.add(permiso)
        cliente.force_authenticate(usuario_modelo.objects.get(pk=usuario.pk))
        self.assertTrue(cliente.get("/api/usuarios/me/").data["puede_configurar_surge"])
        respuesta = cliente.post(
            url,
            {
                "prestacion": {"codigo": "kinesiologia-demo", "nombre": "Kinesiología"},
                "version": {
                    "grupo": "Rehabilitación", "categoria": "tratamiento", "tipo": "uso_unico",
                    "norma_origen": "Sintética", "vigente_desde": "2026-12-22",
                    "campos": [{"clave": "pedido", "responsable": "afiliado", "tipo": "numero"}],
                },
            },
            format="json",
        )
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        borrador = respuesta.data["versiones"][0]
        self.assertIsNone(borrador["publicada_en"])
        destino = f"/api/surge/configuracion/versiones/{borrador['id']}/"
        publicada = cliente.post(destino, {}, format="json")
        self.assertEqual(publicada.status_code, 200, publicada.data)
        self.assertEqual(publicada.data["numero"], 1)
        self.assertEqual(cliente.put(destino, borrador, format="json").status_code, 409)


class VisibilidadSurgeTests(TestCase):
    def test_campos_ocultos_no_se_piden_y_no_activan_otras_condiciones(self):
        condicion_cud = {"campo": "tiene_cud", "valor": "Sí"}
        version = VersionPrestacionSurge(
            campos=[
                {"clave": "tiene_cud", "tipo": "seleccion", "responsable": "afiliado", "opciones": ["Sí", "No"]},
                {
                    "clave": "vencimiento", "tipo": "fecha", "responsable": "afiliado",
                    "grupo": "Certificado", "visible_si": condicion_cud, "obligatorio": True,
                },
            ],
            documentos=[
                {
                    "clave": "certificado", "formatos": ["application/pdf"], "grupo": "Certificado",
                    "visible_si": {"campo": "vencimiento", "valor": "2027-01-01"}, "obligatorio": True,
                },
            ],
        )
        version.clean()
        oculto = formulario_afiliado(
            version, data={"campo_tiene_cud": "No", "campo_vencimiento": "2027-01-01"}
        )
        self.assertTrue(oculto.is_valid(), oculto.errors)
        self.assertEqual(list(oculto.fields), ["campo_tiene_cud"])
        visible = formulario_afiliado(
            version, data={"campo_tiene_cud": "Sí", "campo_vencimiento": "2027-01-01"}
        )
        self.assertEqual(list(visible.fields), ["campo_tiene_cud", "campo_vencimiento", "documento_certificado"])
        self.assertIn("documento_certificado", visible.errors)

    def test_no_permite_una_condicion_sobre_campo_posterior(self):
        version = VersionPrestacionSurge(campos=[
            {
                "clave": "vencimiento", "tipo": "fecha", "responsable": "afiliado",
                "visible_si": {"campo": "tiene_cud", "valor": "Sí"},
            },
            {"clave": "tiene_cud", "tipo": "seleccion", "responsable": "afiliado", "opciones": ["Sí", "No"]},
        ])
        with self.assertRaises(ValidationError):
            version.clean()
