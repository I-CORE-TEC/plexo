"""Efecto de historia clínica (#27): el efecto persiste; el motor coordina y registra."""
import re
from pathlib import Path

from django.test import TestCase

from apps.accounts.models import Usuario
from apps.flujos.models import Conexion, Flujo, Nodo, VersionFlujo
from apps.instituciones.models import Area, Institucion
from apps.registros.models import Ciudadano, Estudio, Receta

from . import motor
from .efectos import historia_clinica
from .models import Caso, EventoCaso


class EfectoHistoriaClinicaTests(TestCase):
    def setUp(self):
        self.jefe = Usuario.objects.create_superuser("jefe-hc@salud.local", "x", nombre="Jefe")
        self.inst = Institucion.objects.create(nombre="Hospital Central")
        self.area = Area.objects.create(institucion=self.inst, nombre="Cardiología")
        flujo = Flujo.objects.create(institucion=self.inst, area=self.area, titulo="Atención")
        ver = VersionFlujo.objects.create(flujo=flujo, numero=1)
        ini = Nodo.objects.create(version=ver, tipo=Nodo.Tipo.INICIO, titulo="Inicio")
        ate = Nodo.objects.create(version=ver, tipo=Nodo.Tipo.ATENCION, titulo="Atención")
        fin = Nodo.objects.create(version=ver, tipo=Nodo.Tipo.FIN, titulo="Cierre")
        Conexion.objects.create(version=ver, origen=ini, destino=ate)
        Conexion.objects.create(version=ver, origen=ate, destino=fin)
        self.ciud = Ciudadano.objects.create(institucion=self.inst, nombre="Pac", apellido="Test")
        self.caso = Caso.objects.create(institucion=self.inst, version=ver, ciudadano=self.ciud)

    def test_el_efecto_persiste_sin_registrar_eventos(self):
        hc = historia_clinica.historia_de(self.caso)
        antes = EventoCaso.objects.count()
        historia_clinica.emitir_receta(hc, "Ibuprofeno 400mg", autor=self.jefe)
        historia_clinica.solicitar_estudio(hc, "Radiografía", autor=self.jefe)
        self.assertTrue(Receta.objects.filter(historia=hc, detalle="Ibuprofeno 400mg").exists())
        self.assertTrue(Estudio.objects.filter(historia=hc, tipo="Radiografía").exists())
        self.assertEqual(EventoCaso.objects.count(), antes)

    def test_el_motor_sigue_registrando_los_eventos(self):
        motor.iniciar(self.caso, autor=self.jefe)
        motor.agregar_receta(self.caso, "Ibuprofeno 400mg", autor=self.jefe)
        motor.agregar_estudio(self.caso, "Radiografía", autor=self.jefe)
        eventos = set(EventoCaso.objects.filter(caso=self.caso).values_list("titulo", "detalle"))
        self.assertIn(("Receta emitida", "Ibuprofeno 400mg"), eventos)
        self.assertIn(("Estudio solicitado", "Radiografía"), eventos)

    def test_caso_sin_paciente_falla_en_el_motor(self):
        self.caso.ciudadano = None
        self.caso.save()
        with self.assertRaises(motor.ErrorMotor):
            motor._hc_del_caso(self.caso)

    def test_los_efectos_no_importan_el_motor(self):
        base = Path(historia_clinica.__file__).parent
        for archivo in (base / "__init__.py", base / "historia_clinica.py"):
            lineas = archivo.read_text(encoding="utf-8").splitlines()
            importes = [l for l in lineas if re.match(r"\s*(from|import)\s", l)]
            self.assertFalse([l for l in importes if "motor" in l], archivo.name)
        self.assertIs(motor.asegurar_historia, historia_clinica.asegurar_historia)
