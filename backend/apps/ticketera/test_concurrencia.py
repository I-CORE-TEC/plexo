"""El número del ticket no se repite con altas concurrentes (#346).

Cada hilo abre su propia conexión a PostgreSQL y crea un ticket a la vez que
los demás. Se prueba el primer alta de la organización (el contador todavía no
existe, así que la carrera es también por crearlo) y las siguientes.
"""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless

from django.db import connection
from django.test import TransactionTestCase

from apps.accounts.models import Usuario
from apps.financiadores.models import Financiador, MembresiaFinanciador

from . import motor
from .models import AreaTicketera, ContadorTicket, MotivoTicket, Ticket, TipoSolicitante

HILOS = 8


@skipUnless(connection.vendor == "postgresql", "Requiere bloqueos reales de PostgreSQL.")
class NumeroConcurrenteTests(TransactionTestCase):
    def setUp(self):
        self.financiador = Financiador.objects.create(nombre="Obra social concurrente", tipo="obra_social")
        self.usuarios = []
        for i in range(HILOS):
            usuario = Usuario.objects.create_user(f"concurrente{i}@example.test", "x", nombre=f"Persona {i}")
            MembresiaFinanciador.objects.create(financiador=self.financiador, usuario=usuario, rol="operador")
            self.usuarios.append(usuario)
        self.interno, _ = TipoSolicitante.objects.get_or_create(
            codigo=TipoSolicitante.PERSONAL_INTERNO, defaults={"nombre": "Personal interno", "orden": 4},
        )
        area = AreaTicketera.objects.create(financiador=self.financiador, nombre="Informática")
        self.motivo = MotivoTicket.objects.create(financiador=self.financiador, nombre="Acceso", area_destino=area)
        self.motivo.tipos.add(self.interno)

    def _altas_simultaneas(self):
        barrera = Barrier(HILOS)

        def alta(usuario):
            try:
                barrera.wait(timeout=10)
                return motor.crear(financiador=self.financiador, usuario=usuario,
                                   motivo=self.motivo, descripcion="Alta simultánea").numero
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=HILOS) as pool:
            return [f.result(timeout=30) for f in [pool.submit(alta, u) for u in self.usuarios]]

    def test_primer_alta_concurrente_crea_un_solo_contador_y_numeros_unicos(self):
        numeros = self._altas_simultaneas()

        self.assertEqual(sorted(numeros), list(range(1, HILOS + 1)))
        self.assertEqual(ContadorTicket.objects.filter(financiador=self.financiador).count(), 1)
        self.assertEqual(ContadorTicket.objects.get(financiador=self.financiador).ultimo, HILOS)

    def test_altas_concurrentes_con_contador_existente_siguen_la_secuencia(self):
        primera = self._altas_simultaneas()
        segunda = self._altas_simultaneas()

        self.assertEqual(sorted(primera + segunda), list(range(1, 2 * HILOS + 1)))
        codigos = set(Ticket.objects.filter(financiador=self.financiador).values_list("numero", flat=True))
        self.assertEqual(len(codigos), 2 * HILOS)
