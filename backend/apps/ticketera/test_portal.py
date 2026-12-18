"""
Tickets desde el portal del paciente (#358), con la sesión del portal.

El afiliado carga tickets solo en la obra social donde hoy tiene cobertura
vigente, ve únicamente los suyos y nunca lo interno; el ticket llega al área
del motivo como cualquier ticket del core, y el lado área lo trabaja igual.
"""
from datetime import date, timedelta

from django.core.cache import caches
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.financiadores.models import Afiliado, Plan
from apps.portal.models import CuentaPaciente
from apps.portal.tokens import abrir_sesion

from . import motor
from .models import ComentarioTicket, EventoTicket, Ticket
from .test_api_base import BASE, PDF, SOPORTE, ApiBase, pdf

MI = "/api/mi/tickets"
COBERTURA = "Consulta de cobertura"
AUTORIZACION = "Pedir una autorización"


class PortalBase(ApiBase, TestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.plan = Plan.objects.create(financiador=cls.fin, codigo="P1", nombre="Plan 210")
        cls.afiliado = Afiliado.objects.create(
            financiador=cls.fin, numero="A-77", documento="34521521", nombre="Sosa Martina",
            plan=cls.plan, desde=date(2025, 1, 1),
        )
        cls.martina = cls.cuenta_validada("martina@correo.test", "34521521", "Martina", "Sosa")
        cls.pedro = cls.cuenta_validada("pedro@correo.test", "20111222", "Pedro", "Gómez")
        Afiliado.objects.create(financiador=cls.fin, numero="A-78", documento="20111222", nombre="Gómez Pedro",
                                desde=date(2025, 1, 1))

    @staticmethod
    def cuenta_validada(email, documento, nombre, apellido, **extra):
        cuenta = CuentaPaciente(
            email=email, email_verificado_at=timezone.now(), identidad="validada", documento=documento,
            sexo="F", identidad_via="renaper", identidad_validada_at=timezone.now(),
            nombre=nombre, apellido=apellido, **extra,
        )
        cuenta.set_password("Clave-segura-123")
        cuenta.save()
        return cuenta

    def setUp(self):
        super().setUp()
        caches["portal"].clear()

    def portal(self, cuenta=None):
        _, acceso, _ = abrir_sesion(cuenta or self.martina)
        cliente = APIClient()
        cliente.credentials(HTTP_AUTHORIZATION=f"Bearer {acceso}")
        return cliente

    def alta(self, cliente=None, motivo=COBERTURA, financiador=None, archivos=(), **extra):
        datos = {"financiador": (financiador or self.fin).pk, "motivo": self.motivos[motivo].pk,
                 "descripcion": "¿Cubren la resonancia?", **extra}
        if archivos:
            datos["archivos"] = list(archivos)
        return (cliente or self.portal()).post(f"{MI}/", datos, format="multipart")


class ContextoTests(PortalBase):
    def test_lista_solo_la_obra_social_con_cobertura_vigente_y_motivos_de_afiliado(self):
        r = self.portal().get(f"{MI}/contexto/")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([f["id"] for f in r.data["financiadores"]], [self.fin.pk])
        nombres = [m["nombre"] for m in r.data["financiadores"][0]["motivos"]]
        self.assertIn(COBERTURA, nombres)
        self.assertIn(AUTORIZACION, nombres)
        self.assertIn("Otros", nombres)
        self.assertNotIn("Reclamo de pago / retenciones", nombres)  # solo prestador
        self.assertNotIn("No puedo entrar / me falta un acceso en PLEXO", nombres)  # personal interno
        self.assertEqual(r.data["adjuntos"]["max_por_envio"], 5)

    def test_sin_cobertura_vigente_no_hay_obras_sociales(self):
        self.afiliado.cobertura_habilitada = False
        self.afiliado.save()
        r = self.portal().get(f"{MI}/contexto/")
        self.assertEqual(r.data["financiadores"], [])

    def test_identidad_sin_validar_no_entra(self):
        cuenta = self.cuenta_validada("x@correo.test", "30000000", "X", "Y")
        cuenta.identidad = "sin_validar"
        cuenta.save()
        r = self.portal(cuenta).get(f"{MI}/contexto/")
        self.assertEqual((r.status_code, r.data["codigo"]), (403, "identidad_sin_validar"))

    def test_sin_token_del_portal_da_401_y_un_usuario_del_sistema_no_entra(self):
        self.assertEqual(APIClient().get(f"{MI}/").status_code, 401)
        # Un usuario del sistema, aun autenticado a la fuerza, no es una cuenta del portal.
        self.assertEqual(self.cliente("admin").get(f"{MI}/").status_code, 403)


class AltaTests(PortalBase):
    def test_llega_al_area_del_motivo_como_afiliado_y_queda_recibido(self):
        r = self.alta(archivos=[pdf()])
        self.assertEqual(r.status_code, 201, r.data)
        ticket = Ticket.objects.get(pk=r.data["id"])
        self.assertEqual(ticket.area, self.motivos[COBERTURA].area_destino)
        self.assertEqual(ticket.area.nombre, "Atención al afiliado")
        self.assertEqual(ticket.estado, "recibido")
        self.assertEqual(ticket.tipo_solicitante.codigo, "afiliado")
        self.assertEqual(ticket.canal, "portal")
        self.assertEqual(ticket.cuenta_paciente, self.martina)
        self.assertIsNone(ticket.creado_por)
        self.assertEqual(ticket.solicitante_nombre, "Martina Sosa")
        self.assertEqual(ticket.solicitante_identificacion, "DNI 34521521")
        self.assertEqual(ticket.solicitante_contacto, "martina@correo.test")
        self.assertEqual(r.data["codigo"], ticket.codigo)
        self.assertEqual([a["nombre"] for a in r.data["adjuntos"]], ["constancia.pdf"])
        alta = ticket.eventos.get(tipo="alta")
        self.assertEqual((alta.actor, alta.actor_paciente), (None, self.martina))
        self.assertEqual(ticket.adjuntos.get().subido_por_paciente, self.martina)

    def test_comparte_la_numeracion_y_la_bandeja_del_core(self):
        core = self.ticket()
        r = self.alta()
        self.assertEqual(Ticket.objects.get(pk=r.data["id"]).numero, core.numero + 1)
        agente = self.usuario("agente", "operador", area="Atención al afiliado")
        bandeja = self.cliente(agente).get(f"{BASE}/tickets/", {"financiador": self.fin.pk, "vista": "bandeja"})
        self.assertIn(r.data["id"], [t["id"] for t in bandeja.data["results"]])

    def test_motivo_que_no_es_de_afiliado_se_rechaza(self):
        r = self.alta(motivo="Reclamo de pago / retenciones")
        self.assertEqual((r.status_code, r.data["detail"]),
                         (400, "El motivo elegido no corresponde a ese tipo de solicitante."))
        self.assertFalse(Ticket.objects.exists())

    def test_obra_social_sin_cobertura_vigente_responde_404(self):
        r = self.alta(financiador=self.otra)
        self.assertEqual(r.status_code, 404)
        self.afiliado.desde = timezone.localdate() + timedelta(days=5)
        self.afiliado.save()
        self.assertEqual(self.alta().status_code, 404)
        self.assertFalse(Ticket.objects.exists())

    def test_descripcion_obligatoria_y_archivo_invalido_no_dejan_nada(self):
        r = self.alta(descripcion="  ")
        self.assertEqual((r.status_code, r.data["detail"]), (400, "Contá brevemente qué necesitás."))
        r = self.alta(archivos=[pdf("x.exe", b"MZ", "application/octet-stream")])
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Ticket.objects.exists())
        self.assertEqual(self.archivos_guardados(), [])


class VisibilidadTests(PortalBase):
    def setUp(self):
        super().setUp()
        self.propio = Ticket.objects.get(pk=self.alta().data["id"])
        self.agente = self.usuario("agente", "operador", area="Atención al afiliado")
        motor.tomar(self.propio, self.agente)
        motor.comentar(self.propio, self.agente, "Nota interna del área", interno=True, adjuntos=[])
        motor.pedir_dato(self.propio, self.agente, "Mandanos la orden médica")

    def test_lista_solo_los_propios(self):
        ajeno = Ticket.objects.get(pk=self.alta(self.portal(self.pedro)).data["id"])
        self.ticket()  # del core
        r = self.portal().get(f"{MI}/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual([t["id"] for t in r.data["tickets"]], [self.propio.pk])
        item = r.data["tickets"][0]
        self.assertEqual(item["estado"], "esperando_dato")
        self.assertTrue(item["esperando_respuesta"])
        self.assertEqual(item["financiador"], {"id": self.fin.pk, "nombre": self.fin.nombre})
        self.assertEqual(self.portal().get(f"{MI}/{ajeno.pk}/").status_code, 404)

    def test_detalle_sin_internos_ni_nombres_del_personal(self):
        r = self.portal().get(f"{MI}/{self.propio.pk}/")
        self.assertEqual(r.status_code, 200)
        textos = [c["texto"] for c in r.data["comentarios"]]
        self.assertEqual(textos, ["Mandanos la orden médica"])
        comentario = r.data["comentarios"][0]
        self.assertEqual((comentario["lado"], comentario["autor"], comentario["es_pedido_dato"]),
                         ("obra_social", self.fin.nombre, True))
        self.assertNotIn(self.agente.nombre, str(r.data))
        self.assertNotIn("interno", str(r.data).lower())
        self.assertEqual(r.data["acciones"], {"comentar": True})
        self.assertEqual(r.data["area"]["nombre"], "Atención al afiliado")

    def test_ticket_del_core_o_inexistente_responde_404(self):
        core = self.ticket()
        self.assertEqual(self.portal().get(f"{MI}/{core.pk}/").status_code, 404)
        self.assertEqual(self.portal().get(f"{MI}/999999/").status_code, 404)

    def test_adjunto_interno_o_ajeno_no_se_descarga(self):
        motor.comentar(self.propio, self.agente, "Adjunto interno", interno=True, adjuntos=[{
            "ruta": "uploads/ticketera/x/interno.pdf", "nombre": "interno.pdf", "content_type": "application/pdf",
            "tamano": 3, "sha256": "0" * 64}])
        interno = self.propio.adjuntos.get(nombre="interno.pdf")
        propio = self.propio.adjuntos.first()
        self.assertEqual(self.portal().get(f"{MI}/adjuntos/{interno.pk}/").status_code, 404)
        self.assertEqual(self.portal(self.pedro).get(f"{MI}/adjuntos/{propio.pk}/").status_code, 404)

    def test_descarga_su_adjunto(self):
        r = self.alta(archivos=[pdf()])
        adjunto = r.data["adjuntos"][0]["id"]
        respuesta = self.portal().get(f"{MI}/adjuntos/{adjunto}/")
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(b"".join(respuesta.streaming_content), PDF)
        self.assertEqual(respuesta["Cache-Control"], "private, no-store")

    def test_el_lado_area_ve_al_afiliado_como_solicitante(self):
        r = self.cliente(self.agente).get(f"{BASE}/tickets/{self.propio.pk}/")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIsNone(r.data["creado_por"])
        self.assertEqual(r.data["solicitante_nombre"], "Martina Sosa")
        self.assertEqual(r.data["historial"][0]["actor"]["nombre"], "Martina Sosa (afiliado)")


class RespuestaTests(PortalBase):
    def setUp(self):
        super().setUp()
        self.propio = Ticket.objects.get(pk=self.alta().data["id"])
        self.agente = self.usuario("agente", "operador", area="Atención al afiliado")

    def comentar(self, texto="Adjunto la orden", cuenta=None, ticket=None, **extra):
        ticket = ticket or self.propio
        return self.portal(cuenta).post(f"{MI}/{ticket.pk}/comentarios/", {"texto": texto, **extra},
                                        format="multipart")

    def test_responder_el_pedido_de_dato_vuelve_a_en_analisis(self):
        motor.tomar(self.propio, self.agente)
        motor.pedir_dato(self.propio, self.agente, "Mandanos la orden médica")
        r = self.comentar(archivos=[pdf("orden.pdf")])
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["estado"], "en_analisis")
        ultimo = r.data["comentarios"][-1]
        self.assertEqual((ultimo["lado"], ultimo["autor"], ultimo["texto"]), ("afiliado", "Vos", "Adjunto la orden"))
        self.assertEqual([a["nombre"] for a in ultimo["adjuntos"]], ["orden.pdf"])
        comentario = ComentarioTicket.objects.get(texto="Adjunto la orden")
        self.assertEqual((comentario.autor, comentario.autor_paciente, comentario.interno),
                         (None, self.martina, False))
        cambio = EventoTicket.objects.filter(ticket=self.propio, tipo="cambio_estado").last()
        self.assertEqual((cambio.estado_nuevo, cambio.actor_paciente), ("en_analisis", self.martina))
        lado_area = self.cliente(self.agente).get(f"{BASE}/tickets/{self.propio.pk}/").data
        self.assertEqual(lado_area["comentarios"][-1]["lado"], "solicitante")

    def test_comentario_en_recibido_no_cambia_el_estado(self):
        r = self.comentar()
        self.assertEqual((r.status_code, r.data["estado"]), (200, "recibido"))

    def test_no_puede_marcar_interno(self):
        self.comentar(interno="true")
        self.assertFalse(ComentarioTicket.objects.filter(interno=True).exists())

    def test_solucionado_no_admite_comentarios(self):
        motor.solucionar(self.propio, self.agente, "Resuelto")
        r = self.comentar()
        self.assertEqual((r.status_code, r.data["detail"]),
                         (400, "El ticket está solucionado y no admite comentarios."))
        self.assertEqual(self.portal().get(f"{MI}/{self.propio.pk}/").data["acciones"], {"comentar": False})

    def test_ticket_ajeno_responde_404(self):
        self.assertEqual(self.comentar(cuenta=self.pedro).status_code, 404)
        self.assertEqual(self.comentar(ticket=self.ticket()).status_code, 404)

    def test_texto_obligatorio(self):
        r = self.comentar(texto=" ")
        self.assertEqual((r.status_code, r.data["detail"]), (400, "El comentario no puede estar vacío."))

    def test_sigue_viendo_sus_tickets_si_la_cobertura_termina(self):
        self.afiliado.cobertura_habilitada = False
        self.afiliado.save()
        self.assertEqual(self.portal().get(f"{MI}/{self.propio.pk}/").status_code, 200)
        self.assertEqual(self.comentar().status_code, 200)


class SoporteTests(PortalBase):
    def test_el_motor_core_sigue_igual_para_quien_carga_desde_el_core(self):
        ticket = self.ticket(motivo=SOPORTE)
        self.assertEqual(ticket.canal, "web")
        self.assertEqual(ticket.creado_por, self.solicitante)
        self.assertIsNone(ticket.cuenta_paciente)
        self.assertEqual(motor.lado(ticket, self.solicitante.pk), "solicitante")


class AutoriaTests(PortalBase):
    def test_cada_autoria_exige_exactamente_un_usuario_o_una_cuenta(self):
        ticket = self.ticket()
        casos = [
            lambda: ComentarioTicket.objects.create(ticket=ticket, texto="x"),
            lambda: ComentarioTicket.objects.create(ticket=ticket, texto="x", autor=self.solicitante,
                                                    autor_paciente=self.martina),
            lambda: EventoTicket.objects.create(ticket=ticket, tipo="comentario"),
        ]
        for crear in casos:
            with self.subTest(crear=crear), self.assertRaises(IntegrityError), transaction.atomic():
                crear()

    def test_el_core_no_elige_el_canal_portal(self):
        r = self.cliente("mesa").post(f"{BASE}/tickets/", {
            "financiador": self.fin.pk, "motivo": self.motivos[COBERTURA].pk, "tipo_solicitante": self.tipos["afiliado"].pk,
            "descripcion": "x", "canal": "portal", "solicitante_nombre": "Tercero"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Ticket.objects.filter(canal="portal").exists())


class MigracionTests(TransactionTestCase):
    """0006 va y vuelve sin tocar los tickets existentes del core."""

    def test_ida_y_vuelta_conserva_los_tickets_del_core(self):
        ejecutor = MigrationExecutor(connection)
        try:
            ejecutor.migrate([("ticketera", "0005_bandeja_institucion")])
            apps = MigrationExecutor(connection).loader.project_state([("ticketera", "0005_bandeja_institucion")]).apps
            Fin = apps.get_model("financiadores", "Financiador")
            User = apps.get_model("accounts", "Usuario")
            Area, Motivo = apps.get_model("ticketera", "AreaTicketera"), apps.get_model("ticketera", "MotivoTicket")
            Tipo, T = apps.get_model("ticketera", "TipoSolicitante"), apps.get_model("ticketera", "Ticket")
            fin = Fin.objects.create(nombre="Obra social 0005", tipo="obra_social")
            usuario = User.objects.create(email="mig-0005@example.test", nombre="A")
            area = Area.objects.create(financiador=fin, nombre="Informática")
            motivo = Motivo.objects.create(financiador=fin, nombre="Acceso", area_destino=area)
            tipo = Tipo.objects.get_or_create(codigo="personal_interno", defaults={"nombre": "Personal interno"})[0]
            ticket = T.objects.create(financiador=fin, numero=1, tipo_solicitante=tipo, motivo=motivo, area=area,
                                      descripcion="Prueba", solicitante_nombre="Persona", creado_por=usuario)

            MigrationExecutor(connection).migrate([("ticketera", "0006_tickets_portal_paciente")])
            T5 = MigrationExecutor(connection).loader.project_state(
                [("ticketera", "0006_tickets_portal_paciente")]).apps.get_model("ticketera", "Ticket")
            self.assertEqual(T5.objects.filter(pk=ticket.pk).values_list("creado_por_id", "cuenta_paciente_id").get(),
                             (usuario.pk, None))

            MigrationExecutor(connection).migrate([("ticketera", "0005_bandeja_institucion")])
            self.assertEqual(T.objects.get(pk=ticket.pk).creado_por_id, usuario.pk)
        finally:
            MigrationExecutor(connection).migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())
