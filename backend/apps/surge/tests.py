from datetime import date

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase

from .models import PrestacionSurge, VersionPrestacionSurge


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
        from .forms import formulario_afiliado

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
