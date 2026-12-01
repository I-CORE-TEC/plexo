"""El sellado no depende de que el reloj avance (#70).

Si el reloj del servidor retrocede entre dos firmas del mismo paciente, o dos
firmas comparten `firmada_at`, la nueva entrada tiene que encadenarse con la
cabeza real de la cadena y la historia tiene que seguir verificándose intacta.
Antes de 646aa51 (#172) `sellar` elegía el eslabón previo por hora: la firma
siguiente violaba `entrada_un_solo_eslabon_siguiente` y `verificar_historia`
acusaba una alteración que nadie hizo.
"""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import Usuario
from apps.instituciones.models import Institucion

from . import integridad
from .models import Ciudadano, EntradaHistoria, HistoriaClinica


class SelladoConRelojQueRetrocedeTests(TestCase):
    def setUp(self):
        inst = Institucion.objects.create(nombre="Hospital sintético del reloj")
        self.autor = Usuario.objects.create_user("reloj@example.test", "x", nombre="Autora")
        self.historia = HistoriaClinica.objects.create(
            ciudadano=Ciudadano.objects.create(institucion=inst, nombre="P")
        )

    def firmar(self, titulo, firmada_at, **extra):
        entrada = EntradaHistoria.objects.create(
            historia=self.historia, autor=self.autor, titulo=titulo, contenido=titulo,
            firmada=True, matricula="MP sintética", firmada_at=firmada_at, **extra,
        )
        return integridad.sellar(entrada)

    def assertCadena(self, entradas):
        """Cada entrada apunta a la anterior y la historia se verifica intacta."""
        self.assertEqual(entradas[0].sello_previo, "")
        for previa, siguiente in zip(entradas, entradas[1:]):
            self.assertEqual(siguiente.sello_previo, previa.sello, siguiente.titulo)
        resultado = integridad.verificar_historia(self.historia)
        self.assertEqual(resultado["problemas"], [])
        self.assertTrue(resultado["ok"])
        self.assertEqual(resultado["selladas"], len(entradas))

    def test_el_reloj_retrocede_entre_dos_firmas_y_las_siguientes_no_fallan(self):
        t = timezone.now()
        h = self.firmar("H", t)
        x = self.firmar("X", t - timedelta(milliseconds=50))  # el reloj retrocedió
        # Las dos firmas siguientes son las que antes fallaban con IntegrityError.
        y = self.firmar("Y", t - timedelta(milliseconds=30))
        z = self.firmar("Z", t - timedelta(milliseconds=10))
        self.assertCadena([h, x, y, z])

    def test_firmas_con_la_misma_hora_se_encadenan_en_el_orden_en_que_se_sellaron(self):
        t = timezone.now()
        entradas = [self.firmar(f"E{i}", t) for i in range(5)]
        self.assertCadena(entradas)

    def test_un_empate_de_hora_con_fecha_e_id_al_reves_no_rompe_la_cadena(self):
        t = timezone.now()
        a = self.firmar("a", t, fecha=t)
        # Misma firmada_at, fecha clínica anterior e id mayor: el desempate por
        # (fecha, id) ya no coincide con el orden en que se sellaron.
        b = self.firmar("b", t, fecha=t - timedelta(days=3))
        c = self.firmar("c", t - timedelta(seconds=1), fecha=t)
        self.assertCadena([a, b, c])
