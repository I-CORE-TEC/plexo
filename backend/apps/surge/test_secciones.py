from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from .forms import formulario_afiliado
from .models import VersionPrestacionSurge


class SeccionesTests(SimpleTestCase):
    def setUp(self):
        self.version = VersionPrestacionSurge(
            reglas={"secciones": [
                {"id": "datos", "titulo": "Datos médicos"},
                {"id": "tratamiento", "titulo": "Tratamiento", "visible_si": {"campo": "previo", "valor": "Sí"}},
                {"id": "fin", "titulo": "Documentación"},
            ]},
            campos=[
                {"clave": "sesiones", "tipo": "numero", "responsable": "afiliado",
                 "obligatorio": True, "seccion": "tratamiento"},
                {"clave": "previo", "tipo": "seleccion", "responsable": "afiliado",
                 "opciones": ["Sí", "No"], "seccion": "datos"},
            ],
            documentos=[{"clave": "orden", "obligatorio": True, "formatos": ["application/pdf"],
                         "seccion": "fin", "visible_si": {"campo": "sesiones", "valor": "5"}}],
        )

    def test_salta_pantalla_y_descarta_valores_ocultos(self):
        self.version.clean()
        datos = {"campo_previo": "No", "campo_sesiones": "5"}
        oculto = formulario_afiliado(self.version, datos)
        self.assertTrue(oculto.is_valid())
        self.assertEqual(oculto.cleaned_data, {"campo_previo": "No"})
        datos["campo_previo"] = "Sí"
        visible = formulario_afiliado(self.version, datos)
        self.assertEqual(list(visible.fields), ["campo_previo", "campo_sesiones", "documento_orden"])
        self.assertIn("documento_orden", visible.errors)

    def test_rechaza_ciclos_nombres_duplicados_y_referencias_rotas(self):
        pasos = self.version.reglas["secciones"]
        for cambios in [{"titulo": " datos médicos "}, {"id": "datos"}, {"id": "otro"},
                        {"orden": "campos"}, {"orden": ["otro"]},
                        {"visible_si": {"campo": "sesiones", "valor": "2"}}]:
            with self.subTest(cambios=cambios), self.assertRaises(ValidationError):
                self.version.reglas["secciones"] = [pasos[0], {**pasos[1], **cambios}, pasos[2]]
                self.version.clean()
        self.version.reglas["secciones"] = pasos[::-1]
        with self.assertRaises(ValidationError):
            self.version.clean()
