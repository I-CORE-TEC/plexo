"""Regresiones de costos del tramo 4: recuperación por lotes y demo sin doble conteo."""
import unicodedata
from datetime import datetime, timedelta
from io import StringIO
from unittest import skipUnless
from unittest.mock import patch

from django.core.management import call_command
from django.db import connection
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import Membresia, Usuario
from apps.casos.models import Caso, EventoCaso
from apps.flujos.models import Nodo
from apps.instituciones.models import Institucion
from apps.registros.models import Ciudadano

from .models import (
    DefinicionComponente, HechoAtencionCosteable, ImputacionCosto, PendienteCosteo,
    Prestacion, ReglaRepartoActividad, ValorComponente,
)
from .services import registrar_atencion_completada
from .test_tramo1_validacion import _armar_institucion


class LoteSinValorNoBloqueaTests(TestCase):
    """#12: un lote de pendientes antiguos SIN_VALOR no puede tapar hechos posteriores."""

    def setUp(self):
        self.institucion, self.area, self.version, nodo_a = _armar_institucion("Hospital Central")
        self.autor = Usuario.objects.create_superuser("lote@salud.local", "x")
        nodo_b = Nodo.objects.create(version=self.version, tipo=Nodo.Tipo.ATENCION, titulo="Con valor")
        sin_valor = Prestacion.objects.create(institucion=self.institucion, nodo=nodo_a, codigo="A", nombre="Sin valor")
        con_valor = Prestacion.objects.create(institucion=self.institucion, nodo=nodo_b, codigo="B", nombre="Con valor")
        DefinicionComponente.objects.create(prestacion=sin_valor, codigo="BASE", nombre="Base")
        comp_b = DefinicionComponente.objects.create(prestacion=con_valor, codigo="BASE", nombre="Base")
        ahora = timezone.now()
        ValorComponente.objects.create(componente=comp_b, importe="100.00", vigente_desde=ahora - timedelta(days=60))
        self.viejos = [self._hecho(nodo_a, ahora - timedelta(days=20 - i)) for i in range(2)]
        self.nuevo = self._hecho(nodo_b, ahora - timedelta(days=1))

    def _hecho(self, nodo, ocurrida_en):
        ciudadano = Ciudadano.objects.create(institucion=self.institucion, nombre="Ana", apellido="Paz")
        caso = Caso.objects.create(
            institucion=self.institucion, version=self.version, ciudadano=ciudadano, area_actual=self.area,
        )
        evento = EventoCaso.objects.create(caso=caso, nodo=nodo, autor=self.autor, titulo="Atención")
        hecho = registrar_atencion_completada(caso, nodo, evento, self.autor)
        HechoAtencionCosteable.objects.filter(pk=hecho.pk).update(ocurrida_en=ocurrida_en)
        return hecho

    def _correr(self):
        call_command("procesar_costos", "--limite", "2", stdout=StringIO(), stderr=StringIO())

    def _sin_valor_vigente(self, hecho):
        return PendienteCosteo.objects.filter(
            hecho=hecho, motivo=PendienteCosteo.Motivo.SIN_VALOR, resuelto=False,
        ).exists()

    def test_pendientes_sin_valor_antiguos_no_impiden_costear_hechos_posteriores(self):
        self._correr()
        # Primera pasada: se revisan los dos hechos antiguos y quedan SIN_VALOR.
        for hecho in self.viejos:
            self.assertTrue(self._sin_valor_vigente(hecho))
        self.assertFalse(ImputacionCosto.objects.filter(hecho=self.nuevo).exists())
        self._correr()
        # Segunda pasada: el lote avanza hasta el hecho nuevo aunque los viejos sigan pendientes.
        self.assertTrue(ImputacionCosto.objects.filter(hecho=self.nuevo).exists())
        for hecho in self.viejos:
            self.assertTrue(self._sin_valor_vigente(hecho))


def _normalizar(texto):
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return " ".join(texto.lower().split())


@skipUnless(connection.vendor == "postgresql", "La semilla requiere PostgreSQL aislado.")
class DemoSinDobleConteoTests(TestCase):
    """#9: en la demo un recurso no es a la vez costo directo y gasto compartido."""

    def test_semilla_central_no_repite_costo_directo_como_gasto_compartido(self):
        central = Institucion.objects.create(nombre="Hospital Central", tipo="Hospital general")
        for email, rol in (("admin.central", Membresia.Rol.ADMIN_INSTITUCION),
                           ("config.central", Membresia.Rol.CONFIGURADOR)):
            usuario = Usuario.objects.create_user(f"{email}@hospital.gob.ar", "clave-inicial")
            Membresia.objects.create(usuario=usuario, institucion=central, rol=rol)
        ahora = timezone.make_aware(datetime.fromisoformat("2026-09-20T12:00:00"))
        with patch("django.utils.timezone.now", return_value=ahora):
            call_command("seed_finanzas_central", stdout=StringIO())
        compartidos = set()
        for regla in ReglaRepartoActividad.objects.filter(institucion=central).select_related("concepto"):
            compartidos.update({_normalizar(regla.concepto.codigo), _normalizar(regla.concepto.nombre)})
        self.assertTrue(compartidos, "La semilla debe crear reglas de reparto para el control.")
        directos = set()
        for componente in DefinicionComponente.objects.filter(prestacion__institucion=central, activo=True):
            directos.update({_normalizar(componente.codigo), _normalizar(componente.nombre)})
        self.assertTrue(directos)
        self.assertEqual(directos & compartidos, set())
