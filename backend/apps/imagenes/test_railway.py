"""Las imágenes en Railway (.railway/imagenes.ts) son las de docker-compose.yml (#516)."""
import re
from pathlib import Path

import yaml
from django.test import SimpleTestCase

RAIZ = Path(__file__).resolve().parents[3]


class ImagenesRailwayTest(SimpleTestCase):
    def setUp(self):
        self.iac = (RAIZ / ".railway" / "imagenes.ts").read_text(encoding="utf-8")
        self.compose = yaml.safe_load((RAIZ / "docker-compose.yml").read_text(encoding="utf-8"))["services"]

    def test_mismas_versiones(self):
        for servicio in ("orthanc", "visor"):
            self.assertIn(f'image("{self.compose[servicio]["image"]}")', self.iac)
        dockerfile = (RAIZ / "infra/imagenes/Dockerfile").read_text(encoding="utf-8")
        self.assertIn(f'FROM {self.compose["pasarela-imagenes"]["image"]}\n', dockerfile)

    def test_misma_configuracion_y_volumen_del_pacs(self):
        for clave, valor in self.compose["orthanc"]["environment"].items():
            with self.subTest(clave=clave):
                if clave != "ORTHANC__REGISTERED_USERS":
                    self.assertIn(f'{clave}: "{valor}"', self.iac)
        destino = self.compose["orthanc"]["volumes"][0].split(":")[1]
        self.assertIn(f'"{destino}": volume(', self.iac)

    def test_la_clave_no_esta_escrita(self):
        self.assertIn("IMAGENES_PACS_CLAVE: preserve()", self.iac)
        self.assertNotIn("plexo-local", self.iac)

    def test_la_pasarela_no_deja_variables_sin_definir(self):
        """Una variable sin valor quedaría literal en la configuración de nginx."""
        definidas = set(re.findall(r"^export (\w+)=", (RAIZ / "infra/imagenes/credencial.envsh").read_text(), re.M))
        for plantilla in ("pasarela.conf.template", "pacs.inc.template"):
            usadas = set(re.findall(r"\$\{(\w+)\}", (RAIZ / "infra/imagenes" / plantilla).read_text()))
            self.assertLessEqual(usadas, definidas | {"NGINX_LOCAL_RESOLVERS"})
