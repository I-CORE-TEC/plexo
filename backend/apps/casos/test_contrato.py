"""
Contrato publico de Casos para Agenda y Red (issue #29).

Casos es dueno de sus eventos, filas y camas. Agenda y Red solo hablan con el a
traves de `apps.casos.contrato`, dentro de la transaccion de quien llama.
"""
import ast
from pathlib import Path

from django.conf import settings
from django.test import TestCase

from apps.accounts.models import Usuario
from apps.flujos.models import Conexion, Flujo, Nodo, VersionFlujo
from apps.instituciones.models import Area, Cama, EstadiaCama, Institucion, Subarea
from apps.registros.models import Ciudadano

from . import contrato, motor
from .models import Caso, EventoCaso

ESPERADO = {
    "ErrorMotor",
    "iniciar",
    "cancelar_caso",
    "version_receptora_para_area",
    "registrar_evento",
    "liberar_camas_por_derivacion",
}


def _arbol(ruta_relativa):
    ruta = Path(settings.BASE_DIR) / ruta_relativa
    return ast.parse(ruta.read_text(encoding="utf-8"))


def _importa_motor_de_casos(arbol):
    """True si el modulo importa `apps.casos.motor` de cualquier forma."""
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.ImportFrom):
            if nodo.module == "apps.casos.motor":
                return True
            if nodo.module == "apps.casos" and any(a.name == "motor" for a in nodo.names):
                return True
        elif isinstance(nodo, ast.Import):
            if any(a.name == "apps.casos.motor" for a in nodo.names):
                return True
    return False


def _alias_del_contrato(arbol):
    alias = set()
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.ImportFrom) and nodo.module == "apps.casos":
            for a in nodo.names:
                if a.name == "contrato":
                    alias.add(a.asname or a.name)
    return alias


class FronterasTests(TestCase):
    def test_red_y_agenda_no_importan_el_motor_de_casos(self):
        for ruta in ("apps/red/motor.py", "apps/agenda/motor.py"):
            with self.subTest(modulo=ruta):
                self.assertFalse(_importa_motor_de_casos(_arbol(ruta)))

    def test_red_y_agenda_usan_el_contrato_y_nada_privado(self):
        for ruta in ("apps/red/motor.py", "apps/agenda/motor.py"):
            with self.subTest(modulo=ruta):
                arbol = _arbol(ruta)
                alias = _alias_del_contrato(arbol)
                self.assertTrue(alias, "no importa apps.casos.contrato")
                for nodo in ast.walk(arbol):
                    if (
                        isinstance(nodo, ast.Attribute)
                        and isinstance(nodo.value, ast.Name)
                        and nodo.value.id in alias
                    ):
                        self.assertFalse(nodo.attr.startswith("_"), nodo.attr)
                        self.assertIn(nodo.attr, ESPERADO)

    def test_el_contrato_expone_exactamente_su_interfaz(self):
        self.assertEqual(set(contrato.__all__), ESPERADO)
        for nombre in contrato.__all__:
            self.assertTrue(hasattr(contrato, nombre), nombre)


class ContratoTests(TestCase):
    def setUp(self):
        self.jefe = Usuario.objects.create_superuser("jefe@salud.local", "x", nombre="Jefe")
        self.inst = Institucion.objects.create(nombre="Hospital Central")
        self.area = Area.objects.create(institucion=self.inst, nombre="Internacion")
        self.sala = Subarea.objects.create(area=self.area, nombre="Clinica medica")
        flujo = Flujo.objects.create(institucion=self.inst, area=self.area, titulo="Internacion")
        self.ver = VersionFlujo.objects.create(flujo=flujo, numero=1)
        ini = Nodo.objects.create(version=self.ver, tipo=Nodo.Tipo.INICIO, titulo="Inicio")
        self.cama_nodo = Nodo.objects.create(
            version=self.ver, tipo=Nodo.Tipo.CAMA, titulo="Asignar cama",
            config={"sector": self.sala.id},
        )
        fin = Nodo.objects.create(version=self.ver, tipo=Nodo.Tipo.FIN, titulo="Alta")
        Conexion.objects.create(version=self.ver, origen=ini, destino=self.cama_nodo)
        Conexion.objects.create(version=self.ver, origen=self.cama_nodo, destino=fin)
        self.cama = Cama.objects.create(area=self.area, subarea=self.sala, nombre="101-A")
        pac = Ciudadano.objects.create(institucion=self.inst, nombre="Ana", apellido="T")
        self.caso = Caso.objects.create(institucion=self.inst, version=self.ver, ciudadano=pac)

    def test_registrar_evento_crea_un_evento_con_sus_datos(self):
        antes = EventoCaso.objects.filter(caso=self.caso).count()
        evento = contrato.registrar_evento(
            self.caso, "Titulo", detalle="Detalle", autor=self.jefe, nodo=self.cama_nodo
        )
        self.assertEqual(EventoCaso.objects.filter(caso=self.caso).count(), antes + 1)
        self.assertEqual(evento.titulo, "Titulo")
        self.assertEqual(evento.detalle, "Detalle")
        self.assertEqual(evento.autor, self.jefe)
        self.assertEqual(evento.nodo, self.cama_nodo)

    def test_liberar_camas_por_derivacion_cierra_la_estadia_y_deja_higiene(self):
        contrato.iniciar(self.caso, autor=self.jefe)
        self.caso.refresh_from_db()
        motor.asignar_cama(self.caso, self.cama.id, autor=self.jefe)
        self.caso.refresh_from_db()
        estado_antes = self.caso.estado
        filas_antes = self.caso.en_filas.filter(atendido=False).count()

        n = contrato.liberar_camas_por_derivacion(self.caso, autor=self.jefe)

        self.assertEqual(n, 1)
        estadia = EstadiaCama.objects.get(caso=self.caso)
        self.assertIsNotNone(estadia.hasta)
        self.assertEqual(estadia.motivo_egreso, EstadiaCama.Egreso.DERIVACION)
        self.cama.refresh_from_db()
        self.assertEqual(self.cama.estado, Cama.Estado.HIGIENE)
        self.assertIsNone(self.cama.caso_id)
        self.caso.refresh_from_db()
        self.assertEqual(self.caso.estado, estado_antes)
        self.assertEqual(self.caso.en_filas.filter(atendido=False).count(), filas_antes)

    def test_liberar_camas_sin_estadia_abierta_devuelve_cero(self):
        self.assertEqual(contrato.liberar_camas_por_derivacion(self.caso, autor=self.jefe), 0)
