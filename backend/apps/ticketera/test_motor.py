"""Reglas del ticket: alta, transiciones, historial y quién puede qué (#346, #348, #357)."""
from django.core.exceptions import PermissionDenied
from django.test import TestCase

from apps.accounts.models import Usuario
from apps.financiadores.models import Financiador, MembresiaFinanciador

from . import catalogo, motor, permisos
from .models import (
    AdjuntoTicket, AreaTicketera, ComentarioTicket, EventoTicket, IntegranteArea, MotivoTicket, Ticket,
    TipoSolicitante,
)

Estado = Ticket.Estado
ErrorTicket = motor.ErrorTicket


class MotorBase(TestCase):
    """Obra social con el catálogo inicial y una persona por cada rol de la matriz S26."""

    @classmethod
    def usuario(cls, correo, rol, area=None, referente=False, fin=None):
        fin = fin or cls.fin
        usuario = Usuario.objects.create_user(f"{correo}@example.test", "x", nombre=correo.capitalize())
        MembresiaFinanciador.objects.create(financiador=fin, usuario=usuario, rol=rol)
        if area:
            IntegranteArea.objects.create(area=cls.areas[area], usuario=usuario, referente=referente)
        return usuario

    @classmethod
    def setUpTestData(cls):
        cls.fin = Financiador.objects.create(nombre="Obra social motor", tipo="obra_social")
        cls.otra = Financiador.objects.create(nombre="Otra obra social motor", tipo="obra_social")
        catalogo.asegurar_catalogo(cls.fin)
        catalogo.asegurar_catalogo(cls.otra)
        cls.areas = {a.nombre: a for a in AreaTicketera.objects.filter(financiador=cls.fin)}
        cls.motivos = {m.nombre: m for m in MotivoTicket.objects.filter(financiador=cls.fin)}
        cls.tipos = {t.codigo: t for t in TipoSolicitante.objects.all()}
        cls.admin = cls.usuario("admin", "admin")
        cls.agente = cls.usuario("agente", "operador", area="Soporte PLEXO")
        cls.referente = cls.usuario("referente", "operador", area="Soporte PLEXO", referente=True)
        cls.auditor = cls.usuario("auditor", "auditor", area="Soporte PLEXO")
        cls.mesa = cls.usuario("mesa", "operador", area="Mesa de entradas")
        cls.de_tesoreria = cls.usuario("tesoreria", "operador", area="Tesorería")
        cls.miembro = cls.usuario("miembro", "auditor")
        cls.ajeno = cls.usuario("ajeno", "operador", fin=cls.otra)

    def propio(self, usuario=None, **extra):
        """Alta propia: cae en Soporte PLEXO, donde operan agente y referente."""
        return motor.crear(financiador=self.fin, usuario=usuario or self.miembro,
                           motivo=self.motivos["Problema con el sistema PLEXO"],
                           descripcion="No me abre la pantalla", **extra)

    def de_tercero(self, motivo="Reclamo de pago / retenciones", tipo="prestador", usuario=None, **extra):
        return motor.crear(financiador=self.fin, usuario=usuario or self.mesa, motivo=self.motivos[motivo],
                           tipo_solicitante=self.tipos[tipo], descripcion="Reclamo", canal="papel",
                           solicitante_nombre="Clínica sintética", **extra)

    def en_estado(self, estado):
        ticket = self.propio()
        if estado == Estado.RECIBIDO:
            return ticket
        ticket = motor.tomar(ticket, self.agente)
        if estado == Estado.EN_ANALISIS:
            return ticket
        if estado == Estado.ESPERANDO_DATO:
            return motor.pedir_dato(ticket, self.agente, "¿Qué pantalla?")
        return motor.solucionar(ticket, self.agente, "Resuelto")

    def tipos_de_evento(self, ticket):
        return list(EventoTicket.objects.filter(ticket=ticket).values_list("tipo", flat=True))


class AltaTests(MotorBase):
    def test_alta_propia_llega_al_area_del_motivo_como_recibido(self):
        ticket = self.propio()
        self.assertEqual(ticket.codigo, "T-00001")
        self.assertEqual((ticket.estado, ticket.area.nombre, ticket.prioridad, ticket.canal),
                         ("recibido", "Soporte PLEXO", "normal", "web"))
        self.assertEqual((ticket.tipo_solicitante.codigo, ticket.solicitante_nombre, ticket.creado_por),
                         ("personal_interno", "Miembro", self.miembro))
        self.assertIsNone(ticket.cerrado)
        evento, = EventoTicket.objects.filter(ticket=ticket)
        self.assertEqual((evento.tipo, evento.actor, evento.estado_nuevo, evento.area_nueva),
                         ("alta", self.miembro, "recibido", ticket.area))

    def test_los_numeros_son_correlativos_por_organizacion(self):
        self.assertEqual([self.propio().numero, self.propio().numero], [1, 2])
        ticket_otra = motor.crear(financiador=self.otra, usuario=self.ajeno, descripcion="Ajeno",
                                  motivo=MotivoTicket.objects.get(financiador=self.otra, nombre="Otros"))
        self.assertEqual(ticket_otra.numero, 1)

    def test_el_alta_propia_fuerza_personal_interno_y_el_nombre_de_la_cuenta(self):
        ticket = self.propio(solicitante_nombre="Otra persona", solicitante_identificacion="123")
        self.assertEqual((ticket.tipo_solicitante.codigo, ticket.solicitante_nombre, ticket.solicitante_identificacion),
                         ("personal_interno", "Miembro", ""))
        with self.assertRaises(ErrorTicket):
            self.propio(tipo_solicitante=self.tipos["prestador"])

    def test_los_adjuntos_generan_un_evento_cada_uno(self):
        descriptores = [
            {"ruta": f"ticketera/prueba/{i}.pdf", "nombre": f"{i}.pdf", "content_type": "application/pdf",
             "tamano": 10, "sha256": "0" * 64}
            for i in range(2)
        ]
        ticket = self.propio(adjuntos=descriptores)
        self.assertEqual(AdjuntoTicket.objects.filter(ticket=ticket, comentario=None).count(), 2)
        self.assertEqual(self.tipos_de_evento(ticket), ["alta", "adjunto", "adjunto"])

    def test_motivo_no_valido_para_el_tipo_de_solicitante(self):
        with self.assertRaisesMessage(ErrorTicket, "no corresponde"):
            self.de_tercero(motivo="Reclamo de pago / retenciones", tipo="afiliado")
        self.assertFalse(Ticket.objects.exists())

    def test_motivo_inactivo_o_de_otra_organizacion(self):
        MotivoTicket.objects.filter(pk=self.motivos["Problema con el sistema PLEXO"].pk).update(activo=False)
        with self.assertRaises(ErrorTicket):
            motor.crear(financiador=self.fin, usuario=self.miembro, descripcion="x",
                        motivo=MotivoTicket.objects.get(pk=self.motivos["Problema con el sistema PLEXO"].pk))
        with self.assertRaises(ErrorTicket):
            motor.crear(financiador=self.fin, usuario=self.miembro, descripcion="x",
                        motivo=MotivoTicket.objects.get(financiador=self.otra, nombre="Otros"))

    def test_motivo_cuya_area_fue_desactivada(self):
        AreaTicketera.objects.filter(pk=self.areas["Soporte PLEXO"].pk).update(activa=False)
        with self.assertRaises(ErrorTicket):
            self.propio()

    def test_desactivar_un_motivo_no_altera_tickets_existentes(self):
        ticket = self.propio()
        catalogo.actualizar_motivo(self.motivos["Problema con el sistema PLEXO"], activo=False)
        ticket.refresh_from_db()
        self.assertEqual((ticket.motivo, ticket.area.nombre, ticket.estado),
                         (self.motivos["Problema con el sistema PLEXO"], "Soporte PLEXO", "recibido"))
        self.assertEqual(motor.tomar(ticket, self.agente).estado, "en_analisis")

    def test_descripcion_obligatoria(self):
        with self.assertRaises(ErrorTicket):
            motor.crear(financiador=self.fin, usuario=self.miembro, descripcion="  ",
                        motivo=self.motivos["Problema con el sistema PLEXO"])

    def test_sin_acceso_al_financiador_es_403(self):
        with self.assertRaises(PermissionDenied):
            motor.crear(financiador=self.fin, usuario=self.ajeno, descripcion="x",
                        motivo=self.motivos["Problema con el sistema PLEXO"])

    def test_alta_a_nombre_de_terceros_registra_canal_y_quien_cargo(self):
        ticket = self.de_tercero(solicitante_identificacion="20-1", solicitante_contacto="a@example.test")
        self.assertEqual((ticket.area.nombre, ticket.estado, ticket.canal, ticket.creado_por),
                         ("Tesorería", "recibido", "papel", self.mesa))
        self.assertEqual((ticket.solicitante_nombre, ticket.solicitante_identificacion, ticket.solicitante_contacto,
                          ticket.tipo_solicitante.codigo), ("Clínica sintética", "20-1", "a@example.test", "prestador"))

    def test_terceros_solo_mesa_operativa_y_admin(self):
        self.assertEqual(self.de_tercero(usuario=self.admin).creado_por, self.admin)
        for usuario in (self.miembro, self.agente, self.de_tesoreria, self.referente):
            with self.subTest(usuario=usuario.email), self.assertRaises(PermissionDenied):
                self.de_tercero(usuario=usuario)
        # Un auditor integrante de la mesa de entradas solo mira.
        auditor_mesa = self.usuario("auditormesa", "auditor", area="Mesa de entradas")
        with self.assertRaises(PermissionDenied):
            self.de_tercero(usuario=auditor_mesa)

    def test_terceros_exige_nombre_tipo_y_canal_valido(self):
        base = dict(financiador=self.fin, usuario=self.mesa, motivo=self.motivos["Reclamo de pago / retenciones"],
                    descripcion="x", tipo_solicitante=self.tipos["prestador"], canal="telefono",
                    solicitante_nombre="Alguien")
        self.assertEqual(motor.crear(**base).canal, "telefono")
        for cambio in ({"solicitante_nombre": ""}, {"solicitante_nombre": "  "}, {"tipo_solicitante": None},
                       {"canal": "fax"}):
            with self.subTest(cambio=cambio), self.assertRaises(ErrorTicket):
                motor.crear(**{**base, **cambio})


class TransicionesTests(MotorBase):
    def test_tomar_solo_desde_recibido(self):
        ticket = motor.tomar(self.propio(), self.agente)
        self.assertEqual(ticket.estado, "en_analisis")
        evento = EventoTicket.objects.filter(ticket=ticket, tipo="cambio_estado").get()
        self.assertEqual((evento.estado_anterior, evento.estado_nuevo, evento.actor), ("recibido", "en_analisis", self.agente))
        for estado in (Estado.EN_ANALISIS, Estado.ESPERANDO_DATO, Estado.SOLUCIONADO):
            with self.subTest(estado=estado), self.assertRaises(ErrorTicket):
                motor.tomar(self.en_estado(estado), self.agente)

    def test_pedir_dato_solo_en_analisis_y_con_texto(self):
        ticket = motor.pedir_dato(self.en_estado(Estado.EN_ANALISIS), self.agente, "¿Qué pantalla?")
        self.assertEqual(ticket.estado, "esperando_dato")
        comentario = ComentarioTicket.objects.get(ticket=ticket)
        self.assertEqual((comentario.texto, comentario.es_pedido_dato, comentario.interno, comentario.autor),
                         ("¿Qué pantalla?", True, False, self.agente))
        self.assertEqual(self.tipos_de_evento(ticket), ["alta", "cambio_estado", "comentario", "cambio_estado"])
        for estado in (Estado.RECIBIDO, Estado.ESPERANDO_DATO, Estado.SOLUCIONADO):
            with self.subTest(estado=estado), self.assertRaises(ErrorTicket):
                motor.pedir_dato(self.en_estado(estado), self.agente, "Dato")

    def test_pedir_dato_exige_texto_y_no_cambia_nada_sin_el(self):
        ticket = self.en_estado(Estado.EN_ANALISIS)
        for texto in ("", "   ", None):
            with self.subTest(texto=texto), self.assertRaises(ErrorTicket):
                motor.pedir_dato(ticket, self.agente, texto)
        ticket.refresh_from_db()
        self.assertEqual(ticket.estado, "en_analisis")
        self.assertFalse(ComentarioTicket.objects.filter(ticket=ticket).exists())

    def test_el_solicitante_responde_y_el_ticket_vuelve_a_en_analisis(self):
        ticket = self.en_estado(Estado.ESPERANDO_DATO)
        ticket = motor.comentar(ticket, self.miembro, "La de ingreso")
        self.assertEqual(ticket.estado, "en_analisis")
        cambio = EventoTicket.objects.filter(ticket=ticket, tipo="cambio_estado").last()
        self.assertEqual((cambio.estado_anterior, cambio.estado_nuevo, cambio.actor),
                         ("esperando_dato", "en_analisis", self.miembro))

    def test_un_comentario_del_area_en_esperando_dato_no_cambia_el_estado(self):
        ticket = self.en_estado(Estado.ESPERANDO_DATO)
        antes = EventoTicket.objects.filter(ticket=ticket, tipo="cambio_estado").count()
        ticket = motor.comentar(ticket, self.agente, "Seguimos esperando")
        self.assertEqual(ticket.estado, "esperando_dato")
        self.assertEqual(EventoTicket.objects.filter(ticket=ticket, tipo="cambio_estado").count(), antes)

    def test_comentar_en_otros_estados_no_cambia_el_estado(self):
        for estado in (Estado.RECIBIDO, Estado.EN_ANALISIS):
            ticket = motor.comentar(self.en_estado(estado), self.miembro, "Sumo un dato")
            self.assertEqual(ticket.estado, estado)

    def test_solucionar_desde_cualquier_estado_abierto_cierra_con_comentario(self):
        for estado in (Estado.RECIBIDO, Estado.EN_ANALISIS, Estado.ESPERANDO_DATO):
            with self.subTest(estado=estado):
                ticket = motor.solucionar(self.en_estado(estado), self.agente, "Listo, reinstalado")
                self.assertEqual(ticket.estado, "solucionado")
                self.assertIsNotNone(ticket.cerrado)
                self.assertEqual(ComentarioTicket.objects.filter(ticket=ticket).last().texto, "Listo, reinstalado")
                cambio = EventoTicket.objects.filter(ticket=ticket, tipo="cambio_estado").last()
                self.assertEqual((cambio.estado_anterior, cambio.estado_nuevo), (estado, "solucionado"))

    def test_solucionar_exige_comentario_de_cierre(self):
        ticket = self.en_estado(Estado.EN_ANALISIS)
        for texto in ("", "  ", None):
            with self.assertRaises(ErrorTicket):
                motor.solucionar(ticket, self.agente, texto)
        ticket.refresh_from_db()
        self.assertEqual((ticket.estado, ticket.cerrado), ("en_analisis", None))

    def test_solucionado_es_final(self):
        ticket = self.en_estado(Estado.SOLUCIONADO)
        otra_area = self.areas["Tesorería"]
        acciones = {
            "comentar del solicitante": lambda: motor.comentar(ticket, self.miembro, "Gracias"),
            "comentar del área": lambda: motor.comentar(ticket, self.agente, "Cerrado"),
            "comentar interno": lambda: motor.comentar(ticket, self.agente, "Nota", interno=True),
            "tomar": lambda: motor.tomar(ticket, self.agente),
            "pedir dato": lambda: motor.pedir_dato(ticket, self.agente, "Dato"),
            "solucionar": lambda: motor.solucionar(ticket, self.agente, "Otra vez"),
            "derivar": lambda: motor.derivar(ticket, self.agente, otra_area, "Motivo"),
            "prioridad": lambda: motor.marcar_prioridad(ticket, self.referente, "alta"),
        }
        for nombre, accion in acciones.items():
            with self.subTest(nombre), self.assertRaises(ErrorTicket):
                accion()
        ticket.refresh_from_db()
        self.assertEqual((ticket.estado, ticket.area.nombre, ticket.prioridad), ("solucionado", "Soporte PLEXO", "normal"))

    def test_todo_cambio_de_estado_deja_su_evento(self):
        ticket = self.propio()
        ticket = motor.tomar(ticket, self.agente)
        ticket = motor.pedir_dato(ticket, self.agente, "Dato")
        ticket = motor.comentar(ticket, self.miembro, "Respuesta")
        ticket = motor.solucionar(ticket, self.agente, "Cierre")
        cambios = list(EventoTicket.objects.filter(ticket=ticket, tipo="cambio_estado")
                       .values_list("estado_anterior", "estado_nuevo"))
        self.assertEqual(cambios, [("recibido", "en_analisis"), ("en_analisis", "esperando_dato"),
                                   ("esperando_dato", "en_analisis"), ("en_analisis", "solucionado")])


class DerivacionTests(MotorBase):
    def test_derivar_desde_recibido_deja_el_ticket_recibido_en_el_area_nueva(self):
        ticket = motor.derivar(self.propio(), self.agente, self.areas["Informática"], "Es un tema de accesos")
        self.assertEqual((ticket.area.nombre, ticket.estado), ("Informática", "recibido"))
        evento = EventoTicket.objects.filter(ticket=ticket, tipo="derivacion").get()
        self.assertEqual((evento.actor, evento.area_anterior.nombre, evento.area_nueva.nombre, evento.detalle),
                         (self.agente, "Soporte PLEXO", "Informática", "Es un tema de accesos"))
        self.assertEqual(self.tipos_de_evento(ticket), ["alta", "derivacion"])

    def test_derivar_desde_en_analisis_vuelve_a_recibido_y_registra_el_cambio(self):
        ticket = motor.derivar(self.en_estado(Estado.EN_ANALISIS), self.agente, self.areas["Informática"], "Corresponde")
        self.assertEqual((ticket.area.nombre, ticket.estado), ("Informática", "recibido"))
        self.assertEqual(self.tipos_de_evento(ticket), ["alta", "cambio_estado", "derivacion", "cambio_estado"])
        self.assertEqual(EventoTicket.objects.filter(ticket=ticket, tipo="cambio_estado").last().estado_nuevo, "recibido")

    def test_derivar_conserva_el_historial_y_cambia_de_bandeja(self):
        ticket = self.en_estado(Estado.EN_ANALISIS)
        antes = EventoTicket.objects.filter(ticket=ticket).count()
        ticket = motor.derivar(ticket, self.agente, self.areas["Tesorería"], "Corresponde a tesorería")
        self.assertGreater(EventoTicket.objects.filter(ticket=ticket).count(), antes)
        self.assertNotIn(ticket, permisos.tickets_visibles(permisos.alcance(self.agente, self.fin.pk), "bandeja"))
        self.assertIn(ticket, permisos.tickets_visibles(permisos.alcance(self.de_tesoreria, self.fin.pk), "bandeja"))
        with self.assertRaises(PermissionDenied):
            motor.tomar(ticket, self.agente)
        self.assertEqual(motor.tomar(ticket, self.de_tesoreria).estado, "en_analisis")

    def test_derivar_exige_estado_derivable_area_valida_y_motivo(self):
        informatica = self.areas["Informática"]
        ticket = self.en_estado(Estado.EN_ANALISIS)
        inactiva = catalogo.crear_area(self.fin, nombre="Inactiva", activa=False)
        casos = {
            "motivo vacío": (ticket, informatica, ""),
            "mismo área": (ticket, self.areas["Soporte PLEXO"], "Motivo"),
            "área inactiva": (ticket, inactiva, "Motivo"),
            "área de otra organización": (ticket, AreaTicketera.objects.get(financiador=self.otra, nombre="Compras"), "Motivo"),
            "sin área": (ticket, None, "Motivo"),
            "esperando dato": (self.en_estado(Estado.ESPERANDO_DATO), informatica, "Motivo"),
            "solucionado": (self.en_estado(Estado.SOLUCIONADO), informatica, "Motivo"),
        }
        for nombre, (t, area, motivo) in casos.items():
            with self.subTest(nombre), self.assertRaises(ErrorTicket):
                motor.derivar(t, self.agente, area, motivo)
        ticket.refresh_from_db()
        self.assertEqual((ticket.area.nombre, ticket.estado), ("Soporte PLEXO", "en_analisis"))

    def test_un_ticket_de_otros_se_deriva_a_cualquier_area(self):
        for nombre in ("Compras", "Tesorería", "Informática"):
            with self.subTest(area=nombre):
                ticket = self.de_tercero(motivo="Otros", tipo="otro")
                self.assertEqual(ticket.area.nombre, "Mesa de entradas")
                ticket = motor.derivar(ticket, self.mesa, self.areas[nombre], "Corresponde")
                self.assertEqual((ticket.area.nombre, ticket.estado), (nombre, "recibido"))


class ComentariosYPrioridadTests(MotorBase):
    def test_el_area_deja_comentarios_internos_con_evento_interno(self):
        ticket = self.propio()
        motor.comentar(ticket, self.agente, "Nota del área", interno=True)
        comentario = ComentarioTicket.objects.get(ticket=ticket)
        self.assertTrue(comentario.interno)
        evento = EventoTicket.objects.filter(ticket=ticket, tipo="comentario").get()
        self.assertTrue(evento.interno)
        self.assertEqual(evento.comentario, comentario)

    def test_un_comentario_interno_no_resuelve_el_pedido_de_dato(self):
        ticket = self.en_estado(Estado.ESPERANDO_DATO)
        self.assertEqual(motor.comentar(ticket, self.agente, "Nota", interno=True).estado, "esperando_dato")

    def test_quien_cargo_el_ticket_nunca_comenta_interno(self):
        with self.assertRaises(ErrorTicket):
            motor.comentar(self.propio(), self.miembro, "Nota", interno=True)

    def a_nombre_de_tercero_por_el_admin(self):
        """El admin carga a nombre de un prestador (canal papel) y además opera el área."""
        return self.de_tercero(usuario=self.admin)

    def test_quien_cargo_y_opera_el_area_deja_comentarios_internos(self):
        ticket = self.a_nombre_de_tercero_por_el_admin()
        comentario = motor.comentar(ticket, self.admin, "Nota del área", interno=True)
        self.assertEqual(comentario.estado, "recibido")
        guardado = ComentarioTicket.objects.get(ticket=ticket)
        self.assertEqual((guardado.autor, guardado.interno), (self.admin, True))
        self.assertTrue(EventoTicket.objects.get(ticket=ticket, tipo="comentario").interno)

    def test_quien_cargo_sin_operar_el_area_sigue_sin_internos_ni_ver_los_del_area(self):
        ticket = self.de_tercero()  # lo carga la mesa; cae en Tesorería, que la mesa no opera
        with self.assertRaisesMessage(ErrorTicket, "Quien cargó el ticket no deja comentarios internos."):
            motor.comentar(ticket, self.mesa, "Nota", interno=True)
        motor.comentar(ticket, self.de_tesoreria, "Nota del área", interno=True)
        alcance = permisos.alcance(self.mesa, self.fin.pk)
        self.assertFalse(permisos.comentarios_visibles(alcance, ticket).filter(interno=True).exists())
        self.assertFalse(motor.acciones(alcance, ticket)["comentar_interno"])

    def test_comentario_interno_de_quien_cargo_y_opera_no_cambia_el_estado(self):
        ticket = self.a_nombre_de_tercero_por_el_admin()
        motor.tomar(ticket, self.admin)
        ticket = motor.pedir_dato(ticket, self.admin, "¿Qué factura?")
        self.assertEqual(motor.comentar(ticket, self.admin, "Nota", interno=True).estado, "esperando_dato")
        self.assertEqual(self.tipos_de_evento(ticket).count("cambio_estado"), 2)

    def test_comentario_no_interno_de_quien_cargo_responde_el_pedido_de_dato(self):
        ticket = self.a_nombre_de_tercero_por_el_admin()
        motor.tomar(ticket, self.admin)
        ticket = motor.pedir_dato(ticket, self.admin, "¿Qué factura?")
        self.assertEqual(motor.comentar(ticket, self.admin, "La 123").estado, "en_analisis")

    def test_los_adjuntos_de_un_comentario_siguen_su_visibilidad(self):
        ticket = self.propio()
        motor.comentar(ticket, self.agente, "Con archivo", interno=True, adjuntos=[
            {"ruta": "ticketera/prueba/a.pdf", "nombre": "a.pdf", "content_type": "application/pdf",
             "tamano": 1, "sha256": "1" * 64}])
        evento = EventoTicket.objects.filter(ticket=ticket, tipo="adjunto").get()
        self.assertTrue(evento.interno)
        self.assertEqual(AdjuntoTicket.objects.get(ticket=ticket).comentario.interno, True)

    def test_comentar_es_del_solicitante_o_del_area(self):
        ticket = self.propio()
        for usuario in (self.ajeno, self.de_tesoreria, self.auditor):
            with self.subTest(usuario=usuario.email), self.assertRaises(PermissionDenied):
                motor.comentar(ticket, usuario, "Hola")
        for usuario in (self.miembro, self.agente, self.referente, self.admin):
            motor.comentar(ticket, usuario, "Hola")
        self.assertEqual(ComentarioTicket.objects.filter(ticket=ticket).count(), 4)

    def test_comentario_vacio(self):
        with self.assertRaises(ErrorTicket):
            motor.comentar(self.propio(), self.miembro, " ")

    def test_el_referente_y_el_admin_marcan_prioridad(self):
        ticket = motor.marcar_prioridad(self.propio(), self.referente, "alta")
        self.assertEqual(ticket.prioridad, "alta")
        evento = EventoTicket.objects.filter(ticket=ticket, tipo="prioridad").get()
        self.assertEqual((evento.actor, evento.detalle), (self.referente, "Normal → Alta"))
        self.assertEqual(motor.marcar_prioridad(ticket, self.admin, "normal").prioridad, "normal")

    def test_marcar_la_misma_prioridad_no_deja_evento(self):
        ticket = motor.marcar_prioridad(self.propio(), self.referente, "normal")
        self.assertFalse(EventoTicket.objects.filter(ticket=ticket, tipo="prioridad").exists())

    def test_prioridad_invalida(self):
        with self.assertRaises(ErrorTicket):
            motor.marcar_prioridad(self.propio(), self.referente, "urgente")

    def test_quienes_no_pueden_marcar_prioridad(self):
        ticket = self.propio()
        for usuario in (self.agente, self.auditor, self.mesa, self.de_tesoreria, self.miembro, self.ajeno):
            with self.subTest(usuario=usuario.email), self.assertRaises(PermissionDenied):
                motor.marcar_prioridad(ticket, usuario, "alta")
        # El referente de otra área no prioriza tickets de esta.
        referente_tesoreria = self.usuario("reftesoreria", "operador", area="Tesorería", referente=True)
        with self.assertRaises(PermissionDenied):
            motor.marcar_prioridad(ticket, referente_tesoreria, "alta")


class QuienPuedeOperarTests(MotorBase):
    def test_solo_el_operador_integrante_y_el_admin_operan_el_area(self):
        operaciones = {
            "tomar": lambda t, u: motor.tomar(t, u),
            "pedir dato": lambda t, u: motor.pedir_dato(motor.tomar(t, self.admin), u, "Dato"),
            "solucionar": lambda t, u: motor.solucionar(t, u, "Cierre"),
            "derivar": lambda t, u: motor.derivar(t, u, self.areas["Informática"], "Motivo"),
        }
        for nombre, operacion in operaciones.items():
            for usuario in (self.auditor, self.de_tesoreria, self.miembro, self.mesa, self.ajeno):
                with self.subTest(operacion=nombre, usuario=usuario.email), self.assertRaises(PermissionDenied):
                    operacion(self.propio(), usuario)
            for usuario in (self.agente, self.referente, self.admin):
                with self.subTest(operacion=nombre, permitido=usuario.email):
                    operacion(self.propio(), usuario)

    def test_un_auditor_integrante_no_comenta_internos_ni_opera(self):
        ticket = self.propio()
        with self.assertRaises(PermissionDenied):
            motor.comentar(ticket, self.auditor, "Nota", interno=True)
        with self.assertRaises(PermissionDenied):
            motor.tomar(ticket, self.auditor)


class AccionesTests(MotorBase):
    def acciones(self, ticket, usuario):
        return motor.acciones(permisos.alcance(usuario, self.fin.pk), ticket)

    def test_agente_segun_el_estado(self):
        esperadas = {
            Estado.RECIBIDO: dict(tomar=True, comentar=True, comentar_interno=True, pedir_dato=False,
                                  solucionar=True, derivar=True, marcar_prioridad=False),
            Estado.EN_ANALISIS: dict(tomar=False, comentar=True, comentar_interno=True, pedir_dato=True,
                                     solucionar=True, derivar=True, marcar_prioridad=False),
            Estado.ESPERANDO_DATO: dict(tomar=False, comentar=True, comentar_interno=True, pedir_dato=False,
                                        solucionar=True, derivar=False, marcar_prioridad=False),
            Estado.SOLUCIONADO: dict(tomar=False, comentar=False, comentar_interno=False, pedir_dato=False,
                                     solucionar=False, derivar=False, marcar_prioridad=False),
        }
        for estado, esperado in esperadas.items():
            with self.subTest(estado=estado):
                self.assertEqual(self.acciones(self.en_estado(estado), self.agente), esperado)

    def test_referente_y_admin_ademas_marcan_prioridad_si_esta_abierto(self):
        ticket = self.en_estado(Estado.EN_ANALISIS)
        for usuario in (self.referente, self.admin):
            self.assertTrue(self.acciones(ticket, usuario)["marcar_prioridad"])
        cerrado = self.en_estado(Estado.SOLUCIONADO)
        self.assertFalse(self.acciones(cerrado, self.referente)["marcar_prioridad"])

    def test_el_solicitante_solo_comenta_mientras_esta_abierto(self):
        solo_comentar = dict(tomar=False, comentar=True, comentar_interno=False, pedir_dato=False,
                             solucionar=False, derivar=False, marcar_prioridad=False)
        self.assertEqual(self.acciones(self.propio(), self.miembro), solo_comentar)
        self.assertFalse(self.acciones(self.en_estado(Estado.SOLUCIONADO), self.miembro)["comentar"])

    def test_auditor_integrante_y_ajenos_no_actuan(self):
        ticket = self.propio()
        nada = dict.fromkeys(motor.acciones(permisos.alcance(self.agente, self.fin.pk), ticket), False)
        for usuario in (self.auditor, self.de_tesoreria, self.mesa):
            with self.subTest(usuario=usuario.email):
                self.assertEqual(self.acciones(ticket, usuario), nada)

    def test_quien_cargo_a_nombre_de_tercero_y_opera_ve_comentar_interno(self):
        ticket = self.de_tercero(usuario=self.admin)
        self.assertTrue(self.acciones(ticket, self.admin)["comentar_interno"])
        self.assertFalse(self.acciones(self.de_tercero(), self.mesa)["comentar_interno"])
        self.assertFalse(self.acciones(self.en_estado(Estado.SOLUCIONADO), self.admin)["comentar_interno"])

    def test_lado_y_motivos_para(self):
        ticket = self.propio()
        self.assertEqual(motor.lado(ticket, self.miembro.pk), "solicitante")
        self.assertEqual(motor.lado(ticket, self.agente.pk), "area")
        tercero = self.de_tercero()
        for autor in (self.mesa, self.agente, self.admin):
            self.assertEqual(motor.lado(tercero, autor.pk), "area")
        nombres = set(motor.motivos_para(self.fin.pk, self.tipos["personal_interno"]).values_list("nombre", flat=True))
        self.assertEqual(nombres, {"No puedo entrar / me falta un acceso en PLEXO", "Problema con el sistema PLEXO",
                                   "Otros"})
