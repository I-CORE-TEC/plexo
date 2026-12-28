"""Ticket asignado al área, sin referente nominal (#380): tomar, roles por área, parámetro y alerta."""
import datetime
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from apps.auditoria.periodicas import TAREAS
from apps.casos.models import Notificacion

from . import alertas, catalogo, motor
from .models import ConfiguracionTicketera, EventoTicket, IntegranteArea, RolArea, Ticket
from .test_api_base import BASE, SOPORTE, ApiBase

TICKETS = f"{BASE}/tickets/"
AREAS = f"{BASE}/areas/"
PARAMETROS = f"{BASE}/parametros/"
DIA = datetime.timedelta(days=1)
GENERICOS = [("Coordinación", True), ("NN1", False), ("NN2", False)]


def roles_de(area):
    return list(area.roles.order_by("nombre").values_list("nombre", "coordinador"))


class RolesGenericosTests(ApiBase, TestCase):
    def test_el_catalogo_inicial_deja_roles_genericos_en_cada_area(self):
        for area in self.areas.values():
            with self.subTest(area=area.nombre):
                self.assertEqual(roles_de(area), GENERICOS)

    def test_un_area_nueva_nace_con_los_roles_genericos(self):
        r = self.cliente("admin").post(AREAS, {"financiador": self.fin.pk, "nombre": "Delegación Rosario"},
                                       format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual([(x["nombre"], x["coordinador"]) for x in r.data["roles"]], GENERICOS)

    def test_los_roles_genericos_se_renombran_y_quitan(self):
        area = self.areas["Soporte PLEXO"]
        r = self.cliente("admin").patch(f"{AREAS}{area.pk}/", {"roles": [
            {"nombre": "Jefatura", "coordinador": True}, {"nombre": "NN1", "coordinador": False}]}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(roles_de(area), [("Jefatura", True), ("NN1", False)])

    def test_la_migracion_completa_solo_las_areas_sin_roles(self):
        import importlib

        from django.apps import apps as registro
        sembrar = importlib.import_module("apps.ticketera.migrations.0004_roles_genericos").sembrar_roles
        vacia, propia = self.areas["Informática"], self.areas["Soporte PLEXO"]
        vacia.roles.all().delete()
        catalogo.actualizar_area(propia, roles=[{"nombre": "Jefe", "coordinador": True}])
        sembrar(registro, None)
        sembrar(registro, None)
        self.assertEqual(roles_de(vacia), GENERICOS)
        self.assertEqual(roles_de(propia), [("Jefe", True)])


class TomarTests(ApiBase, TestCase):
    def test_el_ticket_nace_sin_tomar_en_el_area(self):
        ticket = self.ticket()
        self.assertEqual((ticket.tomado_por, ticket.tomado_en, ticket.alerta_sin_tomar_en), (None, None, None))
        self.assertLess(abs(ticket.creado - ticket.en_area_desde), datetime.timedelta(minutes=1))

    def test_un_ticket_sin_tomar_aparece_en_la_bandeja_de_todos_los_integrantes(self):
        ticket = self.ticket()
        for rol in ("operador", "referente", "auditor"):
            with self.subTest(rol=rol):
                r = self.cliente(rol).get(TICKETS, {"financiador": self.fin.pk, "vista": "bandeja"})
                self.assertIn(ticket.pk, [t["id"] for t in r.data["results"]])
        r = self.cliente(self.informatica).get(TICKETS, {"financiador": self.fin.pk, "vista": "bandeja"})
        self.assertNotIn(ticket.pk, [t["id"] for t in r.data["results"]])

    def test_tomar_registra_quien_y_cuando_y_el_resto_lo_ve_tomado(self):
        ticket = self.ticket()
        antes = timezone.now()
        r = self.cliente("operador").post(f"{TICKETS}{ticket.pk}/tomar/")
        self.assertEqual(r.status_code, 200, r.content)
        ticket.refresh_from_db()
        operador = self.usuarios["operador"]
        self.assertEqual(ticket.tomado_por, operador)
        self.assertTrue(antes <= ticket.tomado_en <= timezone.now())
        evento = EventoTicket.objects.filter(ticket=ticket, tipo="cambio_estado").get()
        self.assertEqual((evento.actor, evento.estado_nuevo), (operador, "en_analisis"))
        self.assertEqual(r.data["tomado_por"], {"id": operador.pk, "nombre": "Operador"})
        self.assertIsNotNone(r.data["tomado_en"])
        visto = self.cliente("referente").get(f"{TICKETS}{ticket.pk}/")
        self.assertEqual(visto.data["tomado_por"], {"id": operador.pk, "nombre": "Operador"})
        self.assertFalse(visto.data["acciones"]["tomar"])

    def test_un_ticket_ya_tomado_no_se_vuelve_a_tomar(self):
        ticket = motor.tomar(self.ticket(), self.usuarios["operador"])
        with self.assertRaisesMessage(motor.ErrorTicket, "Este ticket ya lo tomó Operador."):
            motor.tomar(ticket, self.usuarios["referente"])
        r = self.cliente("referente").post(f"{TICKETS}{ticket.pk}/tomar/")
        self.assertEqual((r.status_code, r.data), (400, {"detail": "Este ticket ya lo tomó Operador."}))
        ticket.refresh_from_db()
        self.assertEqual(ticket.tomado_por, self.usuarios["operador"])

    def test_tomar_desde_otro_estado_sigue_rechazado(self):
        for estado in ("en_analisis", "esperando_dato", "solucionado"):
            with self.subTest(estado=estado), self.assertRaises(motor.ErrorTicket):
                motor.tomar(self.ticket(estado=estado), self.usuarios["operador"])

    def test_derivar_deja_el_ticket_sin_tomar_en_el_area_nueva_y_conserva_el_historial(self):
        ticket = motor.tomar(self.ticket(), self.usuarios["operador"])
        Ticket.objects.filter(pk=ticket.pk).update(alerta_sin_tomar_en=timezone.now())
        eventos = list(EventoTicket.objects.filter(ticket=ticket).values_list("pk", "tipo", "actor_id"))
        antes = timezone.now()
        motor.derivar(ticket, self.usuarios["operador"], self.areas["Informática"], "Corresponde")
        ticket.refresh_from_db()
        self.assertEqual((ticket.tomado_por, ticket.tomado_en, ticket.alerta_sin_tomar_en), (None, None, None))
        self.assertGreaterEqual(ticket.en_area_desde, antes)
        self.assertEqual(
            list(EventoTicket.objects.filter(ticket=ticket).values_list("pk", "tipo", "actor_id"))[:len(eventos)],
            eventos)

    def test_listado_filtra_por_tomado(self):
        sin = self.ticket()
        tomado = self.ticket(estado="en_analisis")
        pedir = lambda valor: self.cliente("admin").get(  # noqa: E731
            TICKETS, {"financiador": self.fin.pk, "vista": "bandeja", "tomado": valor})
        self.assertEqual([t["id"] for t in pedir("no").data["results"]], [sin.pk])
        self.assertEqual([t["id"] for t in pedir("si").data["results"]], [tomado.pk])
        self.assertEqual(pedir("quizas").status_code, 400)
        item = {t["id"]: t for t in self.cliente("admin").get(
            TICKETS, {"financiador": self.fin.pk, "vista": "bandeja"}).data["results"]}
        self.assertEqual(item[sin.pk]["tomado_por"], None)
        self.assertEqual(item[tomado.pk]["tomado_por"], {"id": self.usuarios["admin"].pk, "nombre": "Admin"})
        self.assertIsNotNone(item[tomado.pk]["tomado_en"])
        self.assertIsNotNone(item[sin.pk]["en_area_desde"])


class RolesApiTests(ApiBase, TestCase):
    def url(self, nombre="Soporte PLEXO"):
        return f"{AREAS}{self.areas[nombre].pk}/"

    def cuerpo_roles(self):
        op, ref, aud = (self.usuarios[k].pk for k in ("operador", "referente", "auditor"))
        return {
            "roles": [{"nombre": "NN1", "coordinador": False}, {"nombre": "Coordinación", "coordinador": True}],
            "integrantes": [{"usuario": op, "referente": False, "rol_area": "NN1"},
                            {"usuario": ref, "referente": True, "rol_area": "Coordinación"},
                            {"usuario": aud, "referente": False, "rol_area": None}],
        }

    def test_el_listado_trae_los_roles_genericos_e_integrantes_sin_rol_de_area(self):
        r = self.cliente("admin").get(self.url())
        self.assertEqual([(x["nombre"], x["coordinador"]) for x in r.data["roles"]], GENERICOS)
        self.assertTrue(all(i["rol_area"] is None for i in r.data["integrantes"]))
        self.assertIn("rol", r.data["integrantes"][0])

    def test_configurar_roles_y_asignarlos_a_integrantes(self):
        r = self.cliente("admin").patch(self.url(), self.cuerpo_roles(), format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual([(x["nombre"], x["coordinador"]) for x in r.data["roles"]],
                         [("Coordinación", True), ("NN1", False)])
        self.assertTrue(all(isinstance(x["id"], int) for x in r.data["roles"]))
        por_usuario = {i["usuario"]: (i["rol_area"], i["referente"]) for i in r.data["integrantes"]}
        self.assertEqual(por_usuario, {self.usuarios["operador"].pk: ("NN1", False),
                                       self.usuarios["referente"].pk: ("Coordinación", True),
                                       self.usuarios["auditor"].pk: (None, False)})
        self.assertEqual(self.cliente("admin").get(self.url()).data, r.data)

    def test_crear_una_delegacion_del_interior_como_area_con_roles(self):
        r = self.cliente("admin").post(AREAS, {
            "financiador": self.fin.pk, "nombre": "Delegación Bahía Blanca",
            "roles": [{"nombre": "Coordinador", "coordinador": True}],
            "integrantes": [{"usuario": self.usuarios["operador"].pk, "rol_area": "Coordinador"}]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual([(x["nombre"], x["coordinador"]) for x in r.data["roles"]], [("Coordinador", True)])
        self.assertEqual([i["rol_area"] for i in r.data["integrantes"]], ["Coordinador"])

    def test_patch_sin_roles_conserva_roles_y_asignaciones(self):
        admin = self.cliente("admin")
        admin.patch(self.url(), self.cuerpo_roles(), format="json")
        r = admin.patch(self.url(), {"nombre": "Soporte 2"}, format="json")
        self.assertEqual([x["nombre"] for x in r.data["roles"]], ["Coordinación", "NN1"])
        op = self.usuarios["operador"].pk
        r = admin.patch(self.url(), {"integrantes": [{"usuario": op, "referente": True}]}, format="json")
        self.assertEqual([(i["usuario"], i["referente"], i["rol_area"]) for i in r.data["integrantes"]],
                         [(op, True, "NN1")])

    def test_errores_claros_y_sin_cambios_a_medias(self):
        admin = self.cliente("admin")
        op = self.usuarios["operador"].pk
        casos = (
            ({"roles": [{"nombre": "  "}]}, "Indicá un nombre para cada rol."),
            ({"roles": [{"nombre": "NN1"}, {"nombre": "nn1"}]}, "Hay dos roles con el nombre «nn1»."),
            ({"roles": [{"nombre": "A", "coordinador": True}, {"nombre": "B", "coordinador": True}]},
             "Un área tiene un solo rol coordinador."),
            ({"roles": [{"nombre": "x" * 61}]}, "El nombre del rol no puede superar los 60 caracteres."),
            ({"roles": [{"nombre": "NN1"}], "integrantes": [{"usuario": op, "rol_area": "NN9"}]},
             "El rol «NN9» no existe en el área."),
        )
        antes = list(RolArea.objects.order_by("pk").values_list("pk", "area_id", "nombre", "coordinador"))
        for cuerpo, mensaje in casos:
            with self.subTest(mensaje=mensaje):
                r = admin.patch(self.url(), cuerpo, format="json")
                self.assertEqual((r.status_code, r.data), (400, {"detail": mensaje}))
        self.assertEqual(
            list(RolArea.objects.order_by("pk").values_list("pk", "area_id", "nombre", "coordinador")), antes)

    def test_cambiar_el_coordinador_y_quitar_roles(self):
        admin = self.cliente("admin")
        admin.patch(self.url(), self.cuerpo_roles(), format="json")
        r = admin.patch(self.url(), {"roles": [{"nombre": "NN1", "coordinador": True}]}, format="json")
        self.assertEqual([(x["nombre"], x["coordinador"]) for x in r.data["roles"]], [("NN1", True)])
        self.assertEqual({i["rol_area"] for i in r.data["integrantes"]}, {"NN1", None})
        self.assertEqual(IntegranteArea.objects.filter(rol__isnull=False).count(), 1)

    def test_solo_la_administracion_configura_roles(self):
        for rol in ("operador", "referente", "auditor"):
            with self.subTest(rol=rol):
                self.assertEqual(
                    self.cliente(rol).patch(self.url(), self.cuerpo_roles(), format="json").status_code, 403)

    def test_cambiar_los_integrantes_de_un_rol_no_altera_el_historial(self):
        admin = self.cliente("admin")
        admin.patch(self.url(), self.cuerpo_roles(), format="json")
        ticket = motor.tomar(self.ticket(), self.usuarios["operador"])
        motor.derivar(ticket, self.usuarios["operador"], self.areas["Informática"], "Corresponde")
        motor.derivar(Ticket.objects.get(pk=ticket.pk), self.informatica,
                      self.areas["Soporte PLEXO"], "Vuelve")
        motor.tomar(Ticket.objects.get(pk=ticket.pk), self.usuarios["referente"])
        antes_eventos = list(EventoTicket.objects.values_list("pk", "tipo", "actor_id", "detalle"))
        antes = Ticket.objects.values_list("tomado_por_id", "tomado_en", "area_id").get(pk=ticket.pk)
        admin.patch(self.url(), {"roles": [{"nombre": "NN2", "coordinador": True}], "integrantes": [
            {"usuario": self.usuarios["auditor"].pk, "rol_area": "NN2"}]}, format="json")
        self.assertEqual(list(EventoTicket.objects.values_list("pk", "tipo", "actor_id", "detalle")), antes_eventos)
        self.assertEqual(Ticket.objects.values_list("tomado_por_id", "tomado_en", "area_id").get(pk=ticket.pk), antes)


class ParametrosTests(ApiBase, TestCase):
    def test_valor_inicial_5_sin_crear_nada_al_leer(self):
        r = self.cliente("admin").get(PARAMETROS, {"financiador": self.fin.pk})
        self.assertEqual((r.status_code, r.data), (200, {"dias_alerta_sin_tomar": 5}))
        self.assertEqual(ConfiguracionTicketera.objects.count(), 0)

    def test_el_admin_cambia_el_parametro_y_queda_por_organizacion(self):
        admin = self.cliente("admin")
        for dias in (0, 1, 365):
            r = admin.post(PARAMETROS + f"?financiador={self.fin.pk}", {"dias_alerta_sin_tomar": dias}, format="json")
            self.assertEqual((r.status_code, r.data), (200, {"dias_alerta_sin_tomar": dias}), r.content)
        self.assertEqual(admin.get(PARAMETROS, {"financiador": self.fin.pk}).data, {"dias_alerta_sin_tomar": 365})
        self.assertEqual(self.cliente(self.ajeno).get(PARAMETROS, {"financiador": self.otra.pk}).data,
                         {"dias_alerta_sin_tomar": 5})
        self.assertEqual(ConfiguracionTicketera.objects.filter(financiador=self.fin).count(), 1)

    def test_valores_invalidos_responden_400_sin_cambiar_nada(self):
        admin = self.cliente("admin")
        for valor in (-1, 366, "x", None, True, 1.5):
            with self.subTest(valor=valor):
                r = admin.post(PARAMETROS + f"?financiador={self.fin.pk}", {"dias_alerta_sin_tomar": valor},
                              format="json")
                self.assertEqual(r.status_code, 400)
        self.assertEqual(ConfiguracionTicketera.objects.count(), 0)
        self.assertEqual(admin.post(PARAMETROS + f"?financiador={self.fin.pk}", {}, format="json").status_code, 400)

    def test_solo_admin_y_miembros(self):
        for rol in ("miembro", "auditor", "operador", "referente", "mesa"):
            with self.subTest(rol=rol):
                c = self.cliente(rol)
                self.assertEqual(c.get(PARAMETROS, {"financiador": self.fin.pk}).status_code, 403)
                self.assertEqual(c.post(PARAMETROS + f"?financiador={self.fin.pk}",
                                       {"dias_alerta_sin_tomar": 1}, format="json").status_code, 403)
        sin_membresia = self.cliente(self.ajeno)
        self.assertEqual(sin_membresia.get(PARAMETROS, {"financiador": self.fin.pk}).status_code, 403)
        self.assertEqual(sin_membresia.post(PARAMETROS + f"?financiador={self.fin.pk}",
                                           {"dias_alerta_sin_tomar": 1}, format="json").status_code, 403)
        self.assertEqual(self.cliente("admin").get(PARAMETROS).status_code, 400)
        self.assertEqual(ConfiguracionTicketera.objects.count(), 0)


class AlertaTests(ApiBase, TestCase):
    def setUp(self):
        super().setUp()
        self.coordinador = self.usuarios["referente"]
        catalogo.actualizar_area(self.areas["Soporte PLEXO"], roles=[
            {"nombre": "Coordinación", "coordinador": True}, {"nombre": "NN1", "coordinador": False}],
            integrantes=[{"usuario": self.coordinador.pk, "referente": True, "rol_area": "Coordinación"},
                         {"usuario": self.usuarios["operador"].pk, "rol_area": "NN1"}])

    def correr(self, ticket, dias):
        return alertas.alertar_sin_tomar(ahora=ticket.en_area_desde + dias * DIA)

    def destinatarios(self):
        return sorted(Notificacion.objects.values_list("usuario__email", flat=True))

    def test_derivar_entre_la_lectura_y_el_registro_cancela_la_alerta(self):
        ticket = self.ticket()
        llegada = ticket.en_area_desde
        motor.derivar(ticket, self.usuarios["referente"], self.areas["Informática"], "Corresponde a otra área")
        self.assertIsNone(motor.registrar_alerta_sin_tomar(
            ticket, llegada + 6 * DIA, llegada_esperada=llegada))
        ticket.refresh_from_db()
        self.assertIsNone(ticket.alerta_sin_tomar_en)
        self.assertNotEqual(ticket.en_area_desde, llegada)

    def test_dia_4_no_alerta_y_dia_5_alerta_al_coordinador(self):
        ticket = self.ticket()
        self.assertEqual(self.correr(ticket, 4), 0)
        self.assertEqual(Notificacion.objects.count(), 0)
        ahora = ticket.en_area_desde + 5 * DIA
        self.assertEqual(alertas.alertar_sin_tomar(ahora=ahora), 1)
        n = Notificacion.objects.get()
        self.assertEqual((n.usuario, n.titulo, n.detalle, n.caso),
                         (self.coordinador, f"Ticket {ticket.codigo} sin tomar",
                          "Lleva 5 días en Soporte PLEXO sin que nadie lo tome.", None))
        ticket.refresh_from_db()
        self.assertEqual(ticket.alerta_sin_tomar_en, ahora)

    def test_la_alerta_enlaza_al_ticket_y_la_ve_un_usuario_solo_financiador(self):
        ticket = self.ticket()
        self.assertEqual(self.correr(ticket, 5), 1)
        self.assertEqual(Notificacion.objects.get().enlace, f"/financiadores/tickets/{ticket.pk}")
        r = self.cliente("referente").get("/api/notificaciones/resumen/")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data["no_leidas"], 1)
        self.assertEqual(r.data["items"][0]["enlace"], f"/financiadores/tickets/{ticket.pk}")
        r = self.cliente("referente").get("/api/notificaciones/")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.data["results"][0]["enlace"], f"/financiadores/tickets/{ticket.pk}")

    def test_es_idempotente(self):
        ticket = self.ticket()
        self.assertEqual(self.correr(ticket, 6), 1)
        self.assertEqual(self.correr(ticket, 7), 0)
        self.assertEqual(Notificacion.objects.count(), 1)

    def test_con_el_parametro_en_0_alerta_enseguida(self):
        catalogo.actualizar_parametros(self.fin, 0)
        ticket = self.ticket()
        self.assertEqual(self.correr(ticket, 0), 1)

    def test_el_parametro_es_por_organizacion(self):
        catalogo.actualizar_parametros(self.fin, 1)
        ticket = self.ticket()
        self.assertEqual(self.correr(ticket, 0), 0)
        self.assertEqual(self.correr(ticket, 1), 1)

    def test_los_tickets_tomados_o_cerrados_no_alertan(self):
        tomado = self.ticket(estado="en_analisis")
        cerrado = self.ticket(estado="solucionado")
        self.assertEqual(alertas.alertar_sin_tomar(ahora=tomado.en_area_desde + 30 * DIA), 0)
        self.assertEqual(Ticket.objects.get(pk=cerrado.pk).alerta_sin_tomar_en, None)

    def test_una_nueva_derivacion_habilita_una_nueva_alerta(self):
        ticket = self.ticket()
        self.assertEqual(self.correr(ticket, 5), 1)
        motor.derivar(ticket, self.usuarios["operador"], self.areas["Informática"], "Corresponde")
        derivado = Ticket.objects.get(pk=ticket.pk)
        self.assertIsNone(derivado.alerta_sin_tomar_en)
        self.assertEqual(self.correr(derivado, 5), 1)
        self.assertEqual(Notificacion.objects.count(), 2)
        self.assertEqual(Notificacion.objects.latest("pk").detalle,
                         "Lleva 5 días en Informática sin que nadie lo tome.")

    def test_sin_rol_coordinador_avisa_a_los_admin_activos_de_la_organizacion(self):
        ticket = self.ticket(motivo="Problema con el sistema PLEXO")
        motor.derivar(ticket, self.usuarios["operador"], self.areas["Informática"], "Corresponde")
        derivado = Ticket.objects.get(pk=ticket.pk)
        self.assertEqual(self.correr(derivado, 5), 1)
        self.assertEqual(self.destinatarios(), ["admin@example.test"])

    def test_los_inactivos_no_reciben_y_se_cae_a_los_admin(self):
        ticket = self.ticket()
        self.coordinador.is_active = False
        self.coordinador.save()
        self.assertEqual(self.correr(ticket, 5), 1)
        self.assertEqual(self.destinatarios(), ["admin@example.test"])

    def test_membresia_inactiva_del_coordinador_no_recibe(self):
        from apps.financiadores.models import MembresiaFinanciador
        MembresiaFinanciador.objects.filter(usuario=self.coordinador).update(activo=False)
        ticket = self.ticket()
        self.assertEqual(self.correr(ticket, 5), 1)
        self.assertEqual(self.destinatarios(), ["admin@example.test"])

    def test_sin_destinatarios_no_marca_la_alerta(self):
        from apps.financiadores.models import MembresiaFinanciador
        MembresiaFinanciador.objects.filter(rol="admin", financiador=self.fin).update(activo=False)
        MembresiaFinanciador.objects.filter(usuario=self.coordinador).update(activo=False)
        ticket = self.ticket()
        self.assertEqual(self.correr(ticket, 5), 0)
        self.assertIsNone(Ticket.objects.get(pk=ticket.pk).alerta_sin_tomar_en)

    def test_todos_los_coordinadores_del_area_reciben(self):
        # Un único rol coordinador, pero con varios integrantes.
        catalogo.actualizar_area(self.areas["Soporte PLEXO"], integrantes=[
            {"usuario": self.coordinador.pk, "referente": True, "rol_area": "Coordinación"},
            {"usuario": self.usuarios["operador"].pk, "rol_area": "Coordinación"}])
        ticket = self.ticket()
        self.assertEqual(self.correr(ticket, 5), 1)
        self.assertEqual(self.destinatarios(), ["operador@example.test", "referente@example.test"])

    def test_el_reloj_correr_tiempos_tambien_alerta(self):
        ticket = self.ticket()
        Ticket.objects.filter(pk=ticket.pk).update(en_area_desde=timezone.now() - 6 * DIA)
        call_command("correr_tiempos", "--seco", stdout=StringIO())
        self.assertEqual(Notificacion.objects.count(), 0)
        salida = StringIO()
        call_command("correr_tiempos", stdout=salida)
        self.assertIn("1 ticket(s) sin tomar avisado(s)", salida.getvalue())
        self.assertEqual(self.destinatarios(), ["referente@example.test"])
        call_command("correr_tiempos", stdout=StringIO())
        self.assertEqual(Notificacion.objects.count(), 1)

    def test_comando_y_tarea_periodica(self):
        ticket = self.ticket()
        Ticket.objects.filter(pk=ticket.pk).update(en_area_desde=timezone.now() - 6 * DIA)
        salida = StringIO()
        call_command("alertar_tickets_sin_tomar", stdout=salida)
        self.assertIn("1", salida.getvalue())
        self.assertEqual(Notificacion.objects.count(), 1)
        call_command("alertar_tickets_sin_tomar", stdout=StringIO())
        self.assertEqual(Notificacion.objects.count(), 1)
        argv, timeout = TAREAS["alertar_tickets_sin_tomar"]
        self.assertEqual((argv(), timeout), (["alertar_tickets_sin_tomar"], 600))
