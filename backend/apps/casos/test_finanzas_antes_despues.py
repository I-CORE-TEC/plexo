"""#11: el recorrido clínico no cambia según el resultado del registro financiero."""
from contextlib import ExitStack
from unittest.mock import patch

from django.test import TestCase

from apps.accounts.models import Usuario
from apps.finanzas.models import HechoAtencionCosteable, PendienteCosteo
from apps.flujos.models import Conexion, Flujo, Nodo, VersionFlujo
from apps.formularios.models import Campo, Formulario
from apps.instituciones.models import Area, Institucion
from apps.registros.models import Ciudadano, EntradaHistoria

from . import motor
from .models import Caso, EventoCaso


class RecorridoClinicoAntesDespuesFinanzasTests(TestCase):
    def setUp(self):
        self.autor = Usuario.objects.create_superuser("antes-despues@salud.local", "x")
        self.inst = Institucion.objects.create(nombre="Hospital Central")
        self.area = Area.objects.create(institucion=self.inst, nombre="Consultorios")
        flujo = Flujo.objects.create(institucion=self.inst, area=self.area, titulo="Consulta")
        self.version = VersionFlujo.objects.create(flujo=flujo, numero=1)
        form = Formulario.objects.create(institucion=self.inst, area=self.area, titulo="Motivo")
        self.campo = Campo.objects.create(formulario=form, label="Motivo de consulta", tipo="texto_largo", requerido=True)
        inicio = Nodo.objects.create(version=self.version, tipo=Nodo.Tipo.INICIO, titulo="Ingreso")
        self.paso_form = Nodo.objects.create(version=self.version, tipo=Nodo.Tipo.FORMULARIO, titulo="Motivo", formulario=form)
        self.atencion = Nodo.objects.create(version=self.version, tipo=Nodo.Tipo.ATENCION, titulo="Consulta")
        fin = Nodo.objects.create(version=self.version, tipo=Nodo.Tipo.FIN, titulo="Cierre")
        Conexion.objects.create(version=self.version, origen=inicio, destino=self.paso_form)
        Conexion.objects.create(version=self.version, origen=self.paso_form, destino=self.atencion)
        Conexion.objects.create(version=self.version, origen=self.atencion, destino=fin)

    def _recorrer(self, nombre):
        """Devuelve (rechazo del paso con carga obligatoria, huella clínica final, caso)."""
        ciudadano = Ciudadano.objects.create(institucion=self.inst, nombre=nombre, apellido="Paz")
        caso = Caso.objects.create(institucion=self.inst, version=self.version, ciudadano=ciudadano, area_actual=self.area)
        motor.iniciar(caso, autor=self.autor)
        caso.refresh_from_db()
        with self.assertRaises(motor.ErrorMotor) as rechazo:
            motor.avanzar(caso, {"valores": {}}, autor=self.autor)
        caso.refresh_from_db()
        self.assertEqual(caso.nodo_actual_id, self.paso_form.id)
        motor.avanzar(caso, {"valores": {str(self.campo.id): "Control"}}, autor=self.autor)
        caso.refresh_from_db()
        self.assertEqual(caso.nodo_actual_id, self.atencion.id)
        with self.captureOnCommitCallbacks(execute=True):
            motor.avanzar(caso, {"titulo": "Consulta", "contenido": "Control sin novedades"}, autor=self.autor)
        caso.refresh_from_db()
        huella = {
            "estado": caso.estado,
            "nodo": caso.nodo_actual.titulo if caso.nodo_actual_id else None,
            "eventos": list(EventoCaso.objects.filter(caso=caso).order_by("id").values_list("titulo", "nodo__titulo")),
            "historia": EntradaHistoria.objects.filter(caso=caso).count(),
        }
        return str(rechazo.exception), huella, caso

    def test_pasos_y_cargas_obligatorias_no_dependen_del_resultado_financiero(self):
        rechazo_ok, huella_ok, caso_ok = self._recorrer("Ana")
        self.assertIn("Motivo de consulta", rechazo_ok)
        self.assertTrue(HechoAtencionCosteable.objects.filter(caso=caso_ok).exists())

        # Cada punto del registro financiero falla; la atención ya confirmada no se toca.
        with ExitStack() as pila:
            for destino in (
                "apps.financiadores.cobros.contexto_cobertura",
                "apps.finanzas.services._congelar_componentes",
                "apps.finanzas.cobros.capturar_cobros_atencion",
                "apps.finanzas.services.solicitar_en_area",
                "apps.finanzas.services.procesar_hecho_atencion",
            ):
                pila.enter_context(patch(destino, side_effect=RuntimeError("falla financiera simulada")))
            rechazo_falla, huella_falla, caso_falla = self._recorrer("Berta")

        self.assertEqual(rechazo_falla, rechazo_ok)
        self.assertEqual(huella_falla, huella_ok)
        hecho = HechoAtencionCosteable.objects.get(caso=caso_falla)
        motivos = set(PendienteCosteo.objects.filter(hecho=hecho, resuelto=False).values_list("motivo", flat=True))
        self.assertIn(PendienteCosteo.Motivo.ERROR_RECUPERABLE, motivos)
        self.assertIn(PendienteCosteo.Motivo.SNAPSHOT_INCOMPLETO, motivos)
