from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase
from rest_framework.test import APITestCase

from .condiciones import es_visible
from .forms import formulario_afiliado
from .models import VersionPrestacionSurge


def campo(clave, tipo="texto", **extra):
    return {"clave": clave, "tipo": tipo, "responsable": "afiliado", "etiqueta": clave, **extra}


def diseno():
    return dict(
        reglas={"secciones": [
            {"id": "inicio", "titulo": "Datos"},
            {"id": "terapias", "titulo": "Terapias", "repetible": True},
            {"id": "final", "titulo": "Detalle", "visible_si": {"modo": "todas", "reglas": [
                {"campo": "practicas", "op": "incluye", "valor": "Kinesiología"},
                {"campo": "cantidad", "filas": "alguna", "op": "gt", "valor": "10"},
                {"campo": "@filas:terapias", "op": "ge", "valor": "2"},
            ]}},
        ]},
        campos=[
            campo("instrucciones", "informacion", seccion="inicio"),
            campo("interno", seccion="inicio", canal="app", obligatorio=True),
            campo("practicas", "multiple", seccion="inicio", opciones=["Kinesiología", "Otra"], obligatorio=True),
            campo("cantidad", "numero", seccion="terapias", minimo=1, obligatorio=True),
            campo("motivo", seccion="terapias", obligatorio=True,
                  visible_si={"reglas": [{"campo": "cantidad", "op": "gt", "valor": "10"}]}),
            campo("detalle", seccion="final", obligatorio=True),
        ],
    )


class ConstructorTests(SimpleTestCase):
    def test_condiciones_por_fila_y_limites(self):
        version = VersionPrestacionSurge(**diseno())
        version.clean()
        datos = {"campo_practicas": ["Kinesiología"], "filas_terapias": 2, "fila_0_campo_cantidad": 3,
                 "fila_1_campo_cantidad": 12, "fila_0_campo_motivo": "oculto"}
        formulario = formulario_afiliado(version, datos)
        self.assertEqual(set(formulario.errors), {"fila_1_campo_motivo", "campo_detalle"})
        self.assertNotIn("fila_0_campo_motivo", formulario.fields)
        self.assertNotIn("campo_interno", formulario.fields)
        self.assertNotIn("campo_instrucciones", formulario.fields)
        self.assertIn("filas_terapias", formulario_afiliado(version, {**datos, "filas_terapias": 51}).errors)
        datos.update(filas_terapias=1, campo_detalle="oculto")
        formulario = formulario_afiliado(version, datos)
        self.assertTrue(formulario.is_valid(), formulario.errors)
        self.assertNotIn("campo_detalle", formulario.cleaned_data)
        self.assertNotIn("fila_1_campo_cantidad", formulario.cleaned_data)

    def test_reglas_incompatibles(self):
        for regla in [{"campo": "interno", "op": "completo"}, {"campo": "cantidad", "op": "vacio"},
                      {"campo": "practicas", "op": "incluye", "valor": "Inválida"},
                      {"campo": "cantidad", "op": "lt", "valor": "NaN", "filas": "alguna"}]:
            version = VersionPrestacionSurge(**diseno())
            version.reglas["secciones"][-1]["visible_si"] = {"reglas": [regla]}
            with self.subTest(regla=regla), self.assertRaises(ValidationError):
                version.clean()

    def test_operadores(self):
        for op, dato, valor, resultado in [
            ("anterior", "2021-01-01", "2022-03-01", True), ("edad_entre", "2021-01-01", ["0", "99"], True),
            ("no_incluye", [], "X", False), ("no_adjuntado", None, None, True), ("ge", "1.25", "1.25", True),
            ("incluye_alguno", ["A", "B"], ["B", "C"], True), ("ne", "", "3", False),
        ]:
            condicion = {"modo": "alguna", "reglas": [{"campo": "a", "op": op, "valor": valor},
                                                      {"campo": "b", "op": "completo"}]}
            with self.subTest(op=op):
                self.assertEqual(es_visible({"visible_si": condicion}, {"a": dato}), resultado)


class CatalogoTests(APITestCase):
    def test_catalogo_requiere_permiso_y_admite_desactivar(self):
        url = "/api/surge/configuracion/preguntas/"
        self.client.force_authenticate(get_user_model().objects.create(email="sin@example.test"))
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_authenticate(get_user_model().objects.create(email="config@example.test", is_superuser=True))
        datos = {"clave": "practicas", "campo": diseno()["campos"][2]}
        datos["campo"].pop("seccion")
        creada = self.client.post(url, datos, format="json")
        self.assertEqual(creada.status_code, 201, creada.data)
        self.assertEqual(self.client.post(url, datos, format="json").status_code, 400)
        self.assertEqual(self.client.patch(f"{url}{creada.data['id']}/", {"activa": False}, format="json").status_code, 200)
        self.assertFalse(self.client.get(url).data[0]["activa"])
