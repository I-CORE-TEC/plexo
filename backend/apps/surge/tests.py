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
