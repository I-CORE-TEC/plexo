"""Demo de Reintegros: protegida, repetible y sin correos."""
import shutil
import tempfile
from io import StringIO
from unittest.mock import patch

from django.core import mail
from django.core.files.storage import FileSystemStorage
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from .models import AvisoReintegro, Estado, Reintegro


@override_settings(ENTORNO="desarrollo", SEED_DEMO_OSTEL=True, SEED_DEMO=False, PORTAL_CORREO_EN_SEGUNDO_PLANO=False)
class SeedReintegrosTests(TestCase):
    def correr(self, comando="seed_reintegros_demo"):
        with patch.dict("os.environ", {"DEMO_PASSWORD": "clave-solo-prueba-aislada"}), self.captureOnCommitCallbacks(execute=True):
            call_command(comando, stdout=StringIO())

    @override_settings(SEED_DEMO_OSTEL=False)
    def test_sin_la_opcion_no_carga(self):
        with self.assertRaisesMessage(CommandError, "SEED_DEMO_OSTEL=True"):
            self.correr()

    def test_exige_la_demo_ostel(self):
        with self.assertRaisesMessage(CommandError, "seed_ostel_demo"):
            self.correr()

    def test_un_tramite_por_estado_repetible_y_sin_correos(self):
        carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, carpeta, ignore_errors=True)
        self.correr("seed_ostel_demo")
        with patch("apps.reintegros.archivos.almacenamiento", return_value=FileSystemStorage(location=carpeta)):
            self.correr()
            self.correr()
        self.assertEqual(sorted(Reintegro.objects.values_list("estado", flat=True)), sorted(Estado.values))
        self.assertEqual((len(mail.outbox), AvisoReintegro.objects.count()), (0, 0))
