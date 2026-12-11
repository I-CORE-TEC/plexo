"""Modelo de la ticketera: número legible, dueño único, historial inmutable y migración (#346)."""
from unittest import skipUnless

from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase

from apps.accounts.models import Usuario
from apps.financiadores.models import Financiador
from apps.instituciones.models import Institucion

from .models import (
    AreaTicketera, ComentarioTicket, EventoTicket, MotivoTicket, Ticket, TipoSolicitante,
    formatear_codigo,
)


class FabricaTickets:
    """Datos sintéticos mínimos para armar tickets sin pasar por el motor."""

    @classmethod
    def preparar(cls):
        cls.fin = Financiador.objects.create(nombre="Obra social modelo", tipo="obra_social")
        cls.otro_fin = Financiador.objects.create(nombre="Otra obra social modelo", tipo="obra_social")
        cls.usuario = Usuario.objects.create_user("modelo@example.test", "x", nombre="Persona Modelo")
        cls.tipo = TipoSolicitante.objects.get(codigo="personal_interno")

    @classmethod
    def ticket(cls, financiador, numero):
        area = AreaTicketera.objects.get_or_create(financiador=financiador, nombre="Informática")[0]
        motivo = MotivoTicket.objects.get_or_create(
            financiador=financiador, nombre="Acceso", defaults={"area_destino": area})[0]
        return Ticket.objects.create(
            financiador=financiador, numero=numero, tipo_solicitante=cls.tipo, motivo=motivo, area=area,
            descripcion="Prueba", solicitante_nombre="Persona Modelo", creado_por=cls.usuario,
        )


class CodigoYDuenoTests(FabricaTickets, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.preparar()

    def test_codigo_tiene_cinco_digitos_con_ceros(self):
        self.assertEqual(self.ticket(self.fin, 1).codigo, "T-00001")
        self.assertEqual(self.ticket(self.fin, 42).codigo, "T-00042")

    def test_codigo_crece_mas_alla_de_cinco_digitos(self):
        self.assertEqual(formatear_codigo(99999), "T-99999")
        self.assertEqual(self.ticket(self.fin, 123456).codigo, "T-123456")

    def test_el_dueno_es_exactamente_uno(self):
        institucion = Institucion.objects.create(nombre="Hospital modelo sintetico")
        with self.assertRaises(IntegrityError), transaction.atomic():
            AreaTicketera.objects.create(nombre="Sin dueño")
        with self.assertRaises(IntegrityError), transaction.atomic():
            AreaTicketera.objects.create(nombre="Dos dueños", financiador=self.fin, institucion=institucion)
        area = AreaTicketera.objects.create(nombre="De la institución", institucion=institucion)
        self.assertEqual(area.dueno, {"institucion_id": institucion.pk})

    def test_el_numero_es_unico_por_organizacion(self):
        self.ticket(self.fin, 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.ticket(self.fin, 1)
        # Otra organización puede tener su propio T-00001.
        self.assertEqual(self.ticket(self.otro_fin, 1).codigo, "T-00001")

    def test_el_nombre_de_area_es_unico_por_organizacion(self):
        AreaTicketera.objects.create(financiador=self.fin, nombre="Tesorería")
        with self.assertRaises(IntegrityError), transaction.atomic():
            AreaTicketera.objects.create(financiador=self.fin, nombre="Tesorería")
        AreaTicketera.objects.create(financiador=self.otro_fin, nombre="Tesorería")

    def test_a_lo_sumo_una_mesa_de_entradas_por_organizacion(self):
        AreaTicketera.objects.create(financiador=self.fin, nombre="Mesa", es_mesa_entradas=True)
        with self.assertRaises(IntegrityError), transaction.atomic():
            AreaTicketera.objects.create(financiador=self.fin, nombre="Otra mesa", es_mesa_entradas=True)


class HistorialInmutableTests(FabricaTickets, TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.preparar()
        cls.t = cls.ticket(cls.fin, 1)
        cls.evento = EventoTicket.objects.create(ticket=cls.t, tipo="alta", actor=cls.usuario)
        cls.comentario = ComentarioTicket.objects.create(ticket=cls.t, autor=cls.usuario, texto="Hola")

    def test_evento_no_se_modifica_ni_se_borra(self):
        self.evento.detalle = "cambiado"
        with self.assertRaises(ValueError):
            self.evento.save()
        with self.assertRaises(ValueError):
            self.evento.delete()
        with self.assertRaises(ValueError):
            EventoTicket.objects.filter(pk=self.evento.pk).update(detalle="cambiado")
        with self.assertRaises(ValueError):
            EventoTicket.objects.filter(pk=self.evento.pk).delete()
        with self.assertRaises(ValueError):
            self.t.eventos.all().delete()
        self.assertEqual(EventoTicket.objects.get(pk=self.evento.pk).detalle, "")

    def test_comentario_no_se_modifica_ni_se_borra(self):
        self.comentario.texto = "cambiado"
        with self.assertRaises(ValueError):
            self.comentario.save()
        with self.assertRaises(ValueError):
            self.comentario.delete()
        with self.assertRaises(ValueError):
            ComentarioTicket.objects.filter(pk=self.comentario.pk).update(texto="cambiado")
        with self.assertRaises(ValueError):
            ComentarioTicket.objects.filter(pk=self.comentario.pk).delete()
        self.assertEqual(ComentarioTicket.objects.get(pk=self.comentario.pk).texto, "Hola")

    def test_se_pueden_crear_nuevos(self):
        EventoTicket.objects.create(ticket=self.t, tipo="comentario", actor=self.usuario)
        self.assertEqual(self.t.eventos.count(), 2)


@skipUnless(connection.vendor == "postgresql", "Prueba DDL de PostgreSQL.")
class MigracionTicketeraTests(TransactionTestCase):
    def test_ida_y_vuelta(self):
        ultimas = MigrationExecutor(connection).loader.graph.leaf_nodes("ticketera")
        try:
            MigrationExecutor(connection).migrate([("ticketera", None)])
            self.assertNotIn("ticketera_ticket", connection.introspection.table_names())

            MigrationExecutor(connection).migrate([("ticketera", "0001_initial")])
            self.assertIn("ticketera_ticket", connection.introspection.table_names())
            self.assertEqual(TipoSolicitante.objects.count(), 0)

            MigrationExecutor(connection).migrate(ultimas)
            self.assertEqual(
                list(TipoSolicitante.objects.values_list("codigo", flat=True)),
                ["afiliado", "prestador", "otro", "personal_interno"],
            )
        finally:
            MigrationExecutor(connection).migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())
