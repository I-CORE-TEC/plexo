"""API de tickets: matriz rol × acción (S26), aislamiento, visibilidad, filtros y recorrido (S5-S13, S29)."""
import datetime

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.financiadores.models import Financiador, MembresiaFinanciador

from . import motor
from .models import AreaTicketera, EventoTicket, MotivoTicket, Ticket
from .test_api_base import BASE, OTROS, ROLES, SOPORTE, ApiBase

TICKETS = f"{BASE}/tickets/"
ITEM = {"id", "codigo", "estado", "estado_etiqueta", "prioridad", "motivo", "area", "tipo_solicitante",
        "solicitante_nombre", "canal", "creado", "actualizado", "cerrado", "tomado_por", "tomado_en",
        "en_area_desde"}
DETALLE = ITEM | {"descripcion", "creado_por", "solicitante_identificacion", "solicitante_contacto",
                  "comentarios", "adjuntos", "historial", "acciones"}


def todos(codigo):
    return {rol: codigo for rol in ROLES}


class MatrizRolPorAccionTests(ApiBase, TestCase):
    """Códigos literales de la tabla S26. El ticket de cada persona está en SU área."""

    def ticket_de(self, rol, estado):
        """Cada rol opera en su área: la mesa en «Mesa de entradas»; el resto, en Soporte PLEXO."""
        return self.ticket(motivo=OTROS if rol == "mesa" else SOPORTE, estado=estado)

    def probar_accion(self, estado, llamada, esperado):
        for rol in ROLES:
            with self.subTest(rol=rol):
                ticket = self.ticket_de(rol, estado)
                respuesta = llamada(self.cliente(rol), f"{TICKETS}{ticket.pk}")
                self.assertEqual(respuesta.status_code, esperado[rol], respuesta.content)

    def test_tomar(self):
        self.probar_accion("recibido", lambda c, url: c.post(f"{url}/tomar/"), {
            "miembro": 404, "auditor": 403, "operador": 200, "referente": 200, "mesa": 200,
            "admin": 200, "superusuario": 200})

    def test_comentar_como_area(self):
        self.probar_accion("recibido", lambda c, url: c.post(f"{url}/comentarios/", {"texto": "Lo miramos"}), {
            "miembro": 404, "auditor": 403, "operador": 200, "referente": 200, "mesa": 200,
            "admin": 200, "superusuario": 200})

    def test_comentario_interno(self):
        self.probar_accion("recibido", lambda c, url: c.post(
            f"{url}/comentarios/", {"texto": "Nota del área", "interno": True}, format="json"), {
            "miembro": 404, "auditor": 403, "operador": 200, "referente": 200, "mesa": 200,
            "admin": 200, "superusuario": 200})

    def test_pedir_dato(self):
        self.probar_accion("en_analisis", lambda c, url: c.post(f"{url}/pedir-dato/", {"texto": "¿Qué pantalla?"}), {
            "miembro": 404, "auditor": 403, "operador": 200, "referente": 200, "mesa": 200,
            "admin": 200, "superusuario": 200})

    def test_solucionar(self):
        self.probar_accion("en_analisis", lambda c, url: c.post(f"{url}/solucionar/", {"texto": "Resuelto"}), {
            "miembro": 404, "auditor": 403, "operador": 200, "referente": 200, "mesa": 200,
            "admin": 200, "superusuario": 200})

    def test_derivar(self):
        tesoreria = self.areas["Tesorería"].pk
        self.probar_accion("recibido", lambda c, url: c.post(
            f"{url}/derivar/", {"area": tesoreria, "motivo": "Es de tesorería"}, format="json"), {
            "miembro": 404, "auditor": 403, "operador": 200, "referente": 200, "mesa": 200,
            "admin": 200, "superusuario": 200})

    def test_marcar_prioridad(self):
        self.probar_accion("recibido", lambda c, url: c.post(f"{url}/prioridad/", {"prioridad": "alta"}, format="json"), {
            "miembro": 404, "auditor": 403, "operador": 403, "referente": 200, "mesa": 403,
            "admin": 200, "superusuario": 200})

    def test_el_operador_no_actua_sobre_tickets_de_otra_area(self):
        ticket = self.ticket(motivo=OTROS)  # Mesa de entradas: el operador de Soporte no la ve.
        cliente = self.cliente("operador")
        self.assertEqual(cliente.get(f"{TICKETS}{ticket.pk}/").status_code, 404)
        for accion, cuerpo in (("tomar", {}), ("comentarios", {"texto": "x"}), ("solucionar", {"texto": "x"}),
                               ("pedir-dato", {"texto": "x"}), ("prioridad", {"prioridad": "alta"}),
                               ("derivar", {"area": self.areas["Tesorería"].pk, "motivo": "x"})):
            with self.subTest(accion=accion):
                self.assertEqual(cliente.post(f"{TICKETS}{ticket.pk}/{accion}/", cuerpo, format="json").status_code, 404)

    def test_crear_ticket_propio_y_ver_mis_tickets(self):
        for rol in ROLES:
            with self.subTest(rol=rol):
                cliente = self.cliente(rol)
                alta = cliente.post(TICKETS, {"financiador": self.fin.pk, "motivo": self.motivos[SOPORTE].pk,
                                              "descripcion": "No me abre la pantalla"})
                self.assertEqual(alta.status_code, 201, alta.content)
                lista = cliente.get(TICKETS, {"financiador": self.fin.pk, "vista": "mios"})
                self.assertEqual(lista.status_code, 200)
                self.assertEqual([t["id"] for t in lista.data["results"]], [alta.data["id"]])

    def test_ver_el_ticket_que_cargo_sin_internos_si_no_es_del_lado_area(self):
        """El ticket cae en Informática, donde ningún rol de la matriz es integrante."""
        for rol in ROLES:
            with self.subTest(rol=rol):
                alta = self.cliente(rol).post(TICKETS, {
                    "financiador": self.fin.pk, "motivo": self.motivos["No puedo entrar / me falta un acceso en PLEXO"].pk,
                    "descripcion": "Sin acceso"})
                self.assertEqual(alta.status_code, 201, alta.content)
                ticket = Ticket.objects.get(pk=alta.data["id"])
                motor.comentar(ticket, self.informatica, "Nota interna del área", interno=True)
                motor.comentar(ticket, self.informatica, "Respuesta pública")
                detalle = self.cliente(rol).get(f"{TICKETS}{ticket.pk}/")
                self.assertEqual(detalle.status_code, 200)
                textos = [c["texto"] for c in detalle.data["comentarios"]]
                ve_internos = rol in ("admin", "superusuario")
                self.assertEqual("Nota interna del área" in textos, ve_internos)
                self.assertIn("Respuesta pública", textos)

    def test_ver_bandeja_y_detalle_de_sus_areas(self):
        ticket = self.ticket()  # Soporte PLEXO
        esperado = {"miembro": 0, "auditor": 1, "operador": 1, "referente": 1, "mesa": 0, "admin": 1, "superusuario": 1}
        for rol in ROLES:
            with self.subTest(rol=rol):
                cliente = self.cliente(rol)
                bandeja = cliente.get(TICKETS, {"financiador": self.fin.pk, "vista": "bandeja"})
                self.assertEqual(bandeja.status_code, 200)
                self.assertEqual(bandeja.data["count"], esperado[rol])
                detalle = cliente.get(f"{TICKETS}{ticket.pk}/")
                self.assertEqual(detalle.status_code, 200 if esperado[rol] else 404)

    def test_cargar_a_nombre_de_terceros(self):
        esperado = {"miembro": 403, "auditor": 403, "operador": 403, "referente": 403, "mesa": 201,
                    "admin": 201, "superusuario": 201}
        for rol in ROLES:
            with self.subTest(rol=rol):
                alta = self.cliente(rol).post(TICKETS, {
                    "financiador": self.fin.pk, "motivo": self.motivos["Reclamo de pago / retenciones"].pk,
                    "tipo_solicitante": self.tipos["prestador"].pk, "descripcion": "Retención de enero",
                    "canal": "papel", "solicitante_nombre": "Clínica sintética",
                    "solicitante_identificacion": "30-00000000-0", "solicitante_contacto": "clinica@example.test"})
                self.assertEqual(alta.status_code, esperado[rol], alta.content)
                if alta.status_code == 201:
                    self.assertEqual((alta.data["canal"], alta.data["solicitante_nombre"], alta.data["area"]["nombre"]),
                                     ("papel", "Clínica sintética", "Tesorería"))

    def test_configurar_areas_integrantes_motivos_y_usuarios(self):
        esperado = {"miembro": 403, "auditor": 403, "operador": 403, "referente": 403, "mesa": 403,
                    "admin": 200, "superusuario": 200}
        area = self.areas["Compras"].pk
        pedidos = {
            "listar áreas": lambda c: c.get(f"{BASE}/areas/", {"financiador": self.fin.pk}),
            "integrantes": lambda c: c.patch(f"{BASE}/areas/{area}/", {"integrantes": []}, format="json"),
            "listar motivos": lambda c: c.get(f"{BASE}/motivos/", {"financiador": self.fin.pk}),
            "editar motivo": lambda c: c.patch(f"{BASE}/motivos/{self.motivos[SOPORTE].pk}/", {"activo": True}, format="json"),
            "usuarios": lambda c: c.get(f"{BASE}/usuarios/", {"financiador": self.fin.pk}),
        }
        for nombre, llamada in pedidos.items():
            for rol in ROLES:
                with self.subTest(pedido=nombre, rol=rol):
                    self.assertEqual(llamada(self.cliente(rol)).status_code, esperado[rol])
        for rol in ROLES:
            with self.subTest(pedido="crear área", rol=rol):
                alta = self.cliente(rol).post(f"{BASE}/areas/", {"financiador": self.fin.pk, "nombre": f"Área de {rol}"},
                                              format="json")
                self.assertEqual(alta.status_code, 201 if rol in ("admin", "superusuario") else 403)


class ParametroFinanciadorTests(ApiBase, TestCase):
    def test_sin_financiador_o_con_uno_invalido_responde_400(self):
        cliente = self.cliente("admin")
        for url in (f"{BASE}/contexto/", TICKETS, f"{BASE}/areas/", f"{BASE}/motivos/", f"{BASE}/usuarios/"):
            for valor in (None, "", "abc", "1.5"):
                with self.subTest(url=url, valor=valor):
                    r = cliente.get(url, {"financiador": valor} if valor is not None else {})
                    # Sin organización se pide cualquiera de las dos (#367); con un valor inválido, la pedida.
                    esperado = "Indicá el financiador o la institución." if not valor else "Indicá el financiador."
                    self.assertEqual((r.status_code, r.data), (400, {"detail": esperado}))
        r = cliente.post(TICKETS, {"motivo": 1}, format="json")
        self.assertEqual((r.status_code, r.data), (400, {"detail": "Indicá el financiador o la institución."}))

    def test_financiador_inexistente_o_sin_membresia_responde_403_tambien_al_superusuario(self):
        for rol in ("admin", "superusuario"):
            self.assertEqual(self.cliente(rol).get(TICKETS, {"financiador": 999999}).status_code, 403)
        sin_membresia = self.usuario("sinmembresia")
        inactiva = self.usuario("inactiva", "admin")
        MembresiaFinanciador.objects.filter(usuario=inactiva).update(activo=False)
        for usuario in (sin_membresia, inactiva):
            self.assertEqual(self.cliente(usuario).get(TICKETS, {"financiador": self.fin.pk}).status_code, 403)

    def test_vista_desconocida_responde_400(self):
        r = self.cliente("admin").get(TICKETS, {"financiador": self.fin.pk, "vista": "todos"})
        self.assertEqual(r.status_code, 400)

    def test_vista_por_defecto_es_mis_tickets(self):
        self.ticket()
        r = self.cliente("admin").get(TICKETS, {"financiador": self.fin.pk})
        self.assertEqual(r.data["count"], 0)


class AislamientoEntreFinanciadoresTests(ApiBase, TestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        creador = cls.usuario("alta-ajena", "auditor", fin=cls.otra)
        cls.de_otra = motor.crear(
            financiador=cls.otra, usuario=creador,
            motivo=MotivoTicket.objects.get(financiador=cls.otra, nombre=SOPORTE),
            descripcion="Pantalla trabada secreta")

    def test_listados_no_cruzan_organizaciones(self):
        propio = self.ticket()
        for rol in ("admin", "superusuario"):
            with self.subTest(rol=rol):
                r = self.cliente(rol).get(TICKETS, {"financiador": self.fin.pk, "vista": "bandeja"})
                self.assertEqual([t["id"] for t in r.data["results"]], [propio.pk])
        r = self.cliente(self.ajeno).get(TICKETS, {"financiador": self.otra.pk, "vista": "bandeja"})
        self.assertEqual([t["id"] for t in r.data["results"]], [self.de_otra.pk])

    def test_la_busqueda_nunca_cruza_organizaciones(self):
        self.ticket()
        for texto in ("secreta", "T-00001", "1"):
            with self.subTest(texto=texto):
                r = self.cliente("admin").get(TICKETS, {"financiador": self.fin.pk, "vista": "bandeja", "search": texto})
                self.assertNotIn(self.de_otra.pk, [t["id"] for t in r.data["results"]])

    def test_detalle_y_acciones_de_otra_organizacion_son_404(self):
        for rol in ("admin", "operador"):
            with self.subTest(rol=rol):
                cliente = self.cliente(rol)
                self.assertEqual(cliente.get(f"{TICKETS}{self.de_otra.pk}/").status_code, 404)
                for accion in ("tomar", "comentarios", "solucionar", "pedir-dato", "derivar", "prioridad"):
                    self.assertEqual(cliente.post(f"{TICKETS}{self.de_otra.pk}/{accion}/",
                                                  {"texto": "x", "area": 1, "motivo": "x", "prioridad": "alta"},
                                                  format="json").status_code, 404)

    def test_contexto_configuracion_y_usuarios_de_otra_organizacion_son_403(self):
        cliente = self.cliente("admin")
        for url in (f"{BASE}/contexto/", f"{BASE}/areas/", f"{BASE}/motivos/", f"{BASE}/usuarios/", TICKETS):
            with self.subTest(url=url):
                self.assertEqual(cliente.get(url, {"financiador": self.otra.pk}).status_code, 403)
        alta = cliente.post(TICKETS, {"financiador": self.otra.pk, "motivo": 1}, format="json")
        self.assertEqual(alta.status_code, 403)
        area_ajena = AreaTicketera.objects.filter(financiador=self.otra).first()
        self.assertEqual(cliente.get(f"{BASE}/areas/{area_ajena.pk}/").status_code, 403)

    def test_quien_es_de_la_otra_organizacion_no_entra_a_esta(self):
        cliente = self.cliente(self.ajeno)
        ticket = self.ticket()
        self.assertEqual(cliente.get(f"{TICKETS}{ticket.pk}/").status_code, 404)
        self.assertEqual(cliente.get(TICKETS, {"financiador": self.fin.pk}).status_code, 403)
        self.assertEqual(cliente.get(f"{BASE}/contexto/", {"financiador": self.fin.pk}).status_code, 403)
        self.assertEqual(cliente.get(f"{BASE}/usuarios/", {"financiador": self.fin.pk}).status_code, 403)


class VisibilidadPorAreaTests(ApiBase, TestCase):
    def test_no_se_ve_el_ticket_de_otra_area_ni_en_bandeja_ni_en_detalle(self):
        ticket = self.ticket(motivo=OTROS)  # Mesa de entradas
        operador = self.cliente("operador")  # Soporte PLEXO
        bandeja = operador.get(TICKETS, {"financiador": self.fin.pk, "vista": "bandeja"})
        self.assertEqual(bandeja.data["count"], 0)
        self.assertEqual(operador.get(f"{TICKETS}{ticket.pk}/").status_code, 404)
        self.assertEqual(self.cliente("mesa").get(f"{TICKETS}{ticket.pk}/").status_code, 200)

    def test_al_derivar_el_area_vieja_lo_pierde_y_la_nueva_lo_ve_con_todo_el_historial(self):
        ticket = self.ticket()
        motor.comentar(ticket, self.usuarios["operador"], "Nota previa", interno=True)
        respuesta = self.cliente("operador").post(
            f"{TICKETS}{ticket.pk}/derivar/", {"area": self.areas["Informática"].pk, "motivo": "Es de sistemas"},
            format="json")
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.data["area"]["nombre"], "Informática")
        self.assertEqual(respuesta.data["estado"], "recibido")
        self.assertEqual(self.cliente("operador").get(f"{TICKETS}{ticket.pk}/").status_code, 404)
        vieja = self.cliente("operador").get(TICKETS, {"financiador": self.fin.pk, "vista": "bandeja"})
        self.assertEqual(vieja.data["count"], 0)
        nueva = self.cliente(self.informatica).get(f"{TICKETS}{ticket.pk}/")
        self.assertEqual(nueva.status_code, 200)
        self.assertEqual([c["texto"] for c in nueva.data["comentarios"]], ["Nota previa"])
        derivacion = [e for e in nueva.data["historial"] if e["tipo"] == "derivacion"][0]
        self.assertEqual((derivacion["area_anterior"]["nombre"], derivacion["area_nueva"]["nombre"], derivacion["detalle"],
                          derivacion["actor"]["nombre"]), ("Soporte PLEXO", "Informática", "Es de sistemas", "Operador"))

    def test_derivar_a_un_area_desconocida_o_de_otra_organizacion_responde_400(self):
        ticket = self.ticket()
        ajena = AreaTicketera.objects.filter(financiador=self.otra).first()
        for area in (999999, ajena.pk, None):
            with self.subTest(area=area):
                r = self.cliente("admin").post(f"{TICKETS}{ticket.pk}/derivar/", {"area": area, "motivo": "x"}, format="json")
                self.assertEqual((r.status_code, r.data), (400, {"detail": "El área de destino no está disponible."}))


class InternosTests(ApiBase, TestCase):
    def test_lo_interno_nunca_llega_al_solicitante(self):
        ticket = self.ticket()
        agente = self.usuarios["operador"]
        motor.comentar(ticket, agente, "Solo para el área", interno=True, adjuntos=[{
            "ruta": "uploads/ticketera/x/interno.pdf", "nombre": "interno.pdf", "content_type": "application/pdf",
            "tamano": 5, "sha256": "0" * 64}])
        motor.comentar(ticket, agente, "Para todos")
        detalle = self.cliente(self.solicitante).get(f"{TICKETS}{ticket.pk}/").data
        self.assertEqual([c["texto"] for c in detalle["comentarios"]], ["Para todos"])
        self.assertEqual(detalle["adjuntos"], [])
        self.assertTrue(all(c["adjuntos"] == [] for c in detalle["comentarios"]))
        self.assertEqual([e["tipo"] for e in detalle["historial"]], ["alta", "comentario"])
        interno = self.cliente(agente).get(f"{TICKETS}{ticket.pk}/").data
        self.assertEqual([c["texto"] for c in interno["comentarios"]], ["Solo para el área", "Para todos"])
        self.assertTrue(EventoTicket.objects.filter(ticket=ticket, interno=True).exists())
        self.assertEqual(len(interno["historial"]), 4)


class ListadoTests(ApiBase, TestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.tickets = [cls.ticket(creador=cls.usuarios["miembro"]) for _ in range(12)]
        cls.mesa_ticket = cls.ticket(motivo=OTROS, creador=cls.usuarios["miembro"])

    def listar(self, rol="admin", **filtros):
        r = self.cliente(rol).get(TICKETS, {"financiador": self.fin.pk, "vista": "bandeja", **filtros})
        self.assertEqual(r.status_code, 200, r.content)
        return r

    def test_forma_del_item_y_de_la_pagina(self):
        r = self.listar(page_size=5)
        self.assertEqual(set(r.data), {"count", "next", "previous", "results"})
        self.assertEqual((r.data["count"], len(r.data["results"])), (13, 5))
        self.assertIsNotNone(r.data["next"])
        item = r.data["results"][0]
        self.assertEqual(set(item), ITEM)
        self.assertEqual(set(item["motivo"]), {"id", "nombre"})
        self.assertEqual(set(item["area"]), {"id", "nombre"})
        self.assertEqual(set(item["tipo_solicitante"]), {"id", "codigo", "nombre"})
        self.assertEqual((item["estado"], item["estado_etiqueta"]), ("recibido", "Recibido"))

    def test_busqueda_por_codigo(self):
        for texto in ("T-00012", "t-12", "12", "00012"):
            with self.subTest(texto=texto):
                self.assertEqual([t["codigo"] for t in self.listar(search=texto).data["results"]], ["T-00012"])

    def test_busqueda_por_solicitante_y_descripcion(self):
        self.assertEqual(self.listar(search="trabada").data["count"], 13)
        self.assertEqual(self.listar(search="miembro").data["count"], 13)
        self.assertEqual(self.listar(search="no existe").data["count"], 0)

    def test_filtros_exactos(self):
        admin = self.usuarios["admin"]
        motor.tomar(self.tickets[0], admin)
        motor.marcar_prioridad(self.tickets[1], admin, "alta")
        self.assertEqual([t["id"] for t in self.listar(estado="en_analisis").data["results"]], [self.tickets[0].pk])
        self.assertEqual([t["id"] for t in self.listar(prioridad="alta").data["results"]], [self.tickets[1].pk])
        self.assertEqual(self.listar(area=self.areas["Mesa de entradas"].pk).data["count"], 1)
        self.assertEqual(self.listar(motivo=self.motivos[SOPORTE].pk).data["count"], 12)
        self.assertEqual(self.listar(estado="solucionado").data["count"], 0)
        self.assertEqual(self.cliente("admin").get(
            TICKETS, {"financiador": self.fin.pk, "vista": "bandeja", "area": "x"}).status_code, 400)

    def test_filtro_por_fechas_inclusivo_sobre_el_dia_local(self):
        zona = timezone.get_current_timezone()
        Ticket.objects.filter(pk=self.tickets[0].pk).update(creado=datetime.datetime(2026, 1, 10, 23, 30, tzinfo=zona))
        Ticket.objects.filter(pk=self.tickets[1].pk).update(creado=datetime.datetime(2026, 1, 11, 0, 30, tzinfo=zona))
        un_dia = self.listar(desde="2026-01-10", hasta="2026-01-10").data["results"]
        self.assertEqual([t["id"] for t in un_dia], [self.tickets[0].pk])
        dos_dias = self.listar(desde="2026-01-10", hasta="2026-01-11").data["results"]
        self.assertEqual({t["id"] for t in dos_dias}, {self.tickets[0].pk, self.tickets[1].pk})
        self.assertEqual(self.listar(desde="2026-01-11", hasta="2026-01-11").data["count"], 1)
        for malo in ({"desde": "ayer"}, {"hasta": "2026-13-40"}):
            r = self.cliente("admin").get(TICKETS, {"financiador": self.fin.pk, "vista": "bandeja", **malo})
            self.assertEqual(r.status_code, 400)

    def test_orden_prioridad_alta_primero_y_luego_mas_recientes(self):
        motor.marcar_prioridad(self.tickets[0], self.usuarios["admin"], "alta")  # el más viejo
        codigos = [t["codigo"] for t in self.listar().data["results"]]
        self.assertEqual(codigos[0], "T-00001")
        self.assertEqual(codigos[1:], [f"T-{n:05d}" for n in range(13, 1, -1)])

    def test_mis_tickets_trae_solo_los_que_cargo(self):
        r = self.cliente("miembro").get(TICKETS, {"financiador": self.fin.pk, "vista": "mios"})
        self.assertEqual(r.data["count"], 13)
        r = self.cliente("operador").get(TICKETS, {"financiador": self.fin.pk, "vista": "mios"})
        self.assertEqual(r.data["count"], 0)

    def test_el_listado_no_hace_consultas_por_fila(self):
        consultas = []
        for filas in (2, 13):
            with CaptureQueriesContext(connection) as capturadas:
                self.listar(page_size=filas)
            consultas.append(len(capturadas))
        self.assertEqual(consultas[0], consultas[1])


class DetalleTests(ApiBase, TestCase):
    def test_forma_del_detalle_y_acciones(self):
        ticket = self.ticket(estado="en_analisis")
        r = self.cliente("operador").get(f"{TICKETS}{ticket.pk}/")
        self.assertEqual(set(r.data), DETALLE)
        self.assertEqual(r.data["creado_por"], {"id": self.solicitante.pk, "nombre": "Solicitante"})
        self.assertEqual(r.data["acciones"], {
            "tomar": False, "comentar": True, "comentar_interno": True, "pedir_dato": True,
            "solucionar": True, "derivar": True, "marcar_prioridad": False})
        self.assertEqual(set(r.data["historial"][0]), {
            "id", "tipo", "actor", "creado", "estado_anterior", "estado_nuevo", "area_anterior", "area_nueva", "detalle"})
        self.assertEqual(r.data["historial"][0]["area_anterior"], None)
        propio = self.cliente(self.solicitante).get(f"{TICKETS}{ticket.pk}/")
        self.assertEqual(propio.data["acciones"], {
            "tomar": False, "comentar": True, "comentar_interno": False, "pedir_dato": False,
            "solucionar": False, "derivar": False, "marcar_prioridad": False})

    def test_comentarios_con_lado_y_pedido_de_dato(self):
        ticket = self.ticket(estado="esperando_dato")
        motor.comentar(ticket, self.solicitante, "Es la de facturas")
        r = self.cliente("admin").get(f"{TICKETS}{ticket.pk}/")
        self.assertEqual([(c["lado"], c["es_pedido_dato"], c["interno"]) for c in r.data["comentarios"]],
                         [("area", True, False), ("solicitante", False, False)])
        self.assertEqual(set(r.data["comentarios"][0]), {
            "id", "autor", "lado", "texto", "interno", "es_pedido_dato", "creado", "adjuntos"})
        self.assertEqual(r.data["estado"], "en_analisis")

    def test_ticket_a_nombre_de_tercero_cargado_por_quien_opera_el_area(self):
        """El admin carga a nombre de un prestador, comenta y deja una nota interna: todo es del lado área."""
        admin = self.cliente("admin")
        alta = admin.post(TICKETS, {
            "financiador": self.fin.pk, "motivo": self.motivos[SOPORTE].pk, "canal": "papel",
            "tipo_solicitante": self.tipos["prestador"].pk, "solicitante_nombre": "Clínica sintética",
            "descripcion": "Reclamo"}, format="json")
        self.assertEqual(alta.status_code, 201, alta.content)
        url = f"{TICKETS}{alta.data['id']}"
        self.assertEqual(admin.post(f"{url}/tomar/").status_code, 200)
        nota = admin.post(f"{url}/comentarios/", {"texto": "Nota del área", "interno": True}, format="json")
        publico = admin.post(f"{url}/comentarios/", {"texto": "Lo estamos viendo"}, format="json")
        self.assertEqual((nota.status_code, publico.status_code), (200, 200), (nota.content, publico.content))
        r = admin.get(f"{url}/")
        self.assertEqual([(c["texto"], c["lado"], c["interno"]) for c in r.data["comentarios"]],
                         [("Nota del área", "area", True), ("Lo estamos viendo", "area", False)])
        self.assertTrue(r.data["acciones"]["comentar_interno"])

    def test_quien_cargo_a_nombre_de_tercero_sin_operar_el_area_no_deja_internos_ni_los_ve(self):
        mesa = self.cliente("mesa")
        alta = mesa.post(TICKETS, {
            "financiador": self.fin.pk, "motivo": self.motivos[SOPORTE].pk, "canal": "papel",
            "tipo_solicitante": self.tipos["prestador"].pk, "solicitante_nombre": "Clínica sintética",
            "descripcion": "Reclamo"}, format="json")
        self.assertEqual(alta.status_code, 201, alta.content)
        url = f"{TICKETS}{alta.data['id']}"
        r = mesa.post(f"{url}/comentarios/", {"texto": "Nota", "interno": True}, format="json")
        self.assertEqual((r.status_code, r.data), (400, {"detail": "Quien cargó el ticket no deja comentarios internos."}))
        motor.comentar(Ticket.objects.get(pk=alta.data["id"]), self.usuarios["operador"], "Del área", interno=True)
        r = mesa.get(f"{url}/")
        self.assertEqual(r.data["comentarios"], [])
        self.assertFalse(r.data["acciones"]["comentar_interno"])

    def test_detalle_inexistente_o_mal_formado_es_404(self):
        for pk in ("999999", "abc"):
            self.assertEqual(self.cliente("admin").get(f"{TICKETS}{pk}/").status_code, 404)


class RecorridoCompletoTests(ApiBase, TestCase):
    def test_alta_tomar_pedir_dato_responder_derivar_tomar_solucionar(self):
        solicitante, operador, informatica = self.cliente(self.solicitante), self.cliente("operador"), self.cliente(self.informatica)
        alta = solicitante.post(TICKETS, {"financiador": self.fin.pk, "motivo": self.motivos[SOPORTE].pk,
                                          "descripcion": "No me abre la pantalla"})
        self.assertEqual((alta.status_code, alta.data["codigo"], alta.data["estado"], alta.data["area"]["nombre"]),
                         (201, "T-00001", "recibido", "Soporte PLEXO"))
        url = f"{TICKETS}{alta.data['id']}"

        self.assertEqual(operador.post(f"{url}/tomar/").data["estado"], "en_analisis")
        pedido = operador.post(f"{url}/pedir-dato/", {"texto": "¿Qué pantalla?"})
        self.assertEqual((pedido.status_code, pedido.data["estado"]), (200, "esperando_dato"))
        self.assertEqual(operador.post(f"{url}/pedir-dato/", {"texto": "otra vez"}).status_code, 400)
        respuesta = solicitante.post(f"{url}/comentarios/", {"texto": "La de facturas"})
        self.assertEqual((respuesta.status_code, respuesta.data["estado"]), (200, "en_analisis"))
        derivado = operador.post(f"{url}/derivar/", {"area": self.areas["Informática"].pk, "motivo": "Es de sistemas"},
                                 format="json")
        self.assertEqual((derivado.data["estado"], derivado.data["area"]["nombre"]), ("recibido", "Informática"))
        self.assertEqual(informatica.post(f"{url}/tomar/").data["estado"], "en_analisis")
        cierre = informatica.post(f"{url}/solucionar/", {"texto": "Reinstalado"})
        self.assertEqual((cierre.status_code, cierre.data["estado"]), (200, "solucionado"))
        self.assertIsNotNone(cierre.data["cerrado"])

        detalle = solicitante.get(f"{url}/").data
        self.assertEqual([c["texto"] for c in detalle["comentarios"]], ["¿Qué pantalla?", "La de facturas", "Reinstalado"])
        self.assertEqual(detalle["acciones"]["comentar"], False)
        cerrado = {"detail": "El ticket está solucionado y no admite comentarios."}
        for quien, cuerpo in ((solicitante, {"texto": "Gracias"}), (informatica, {"texto": "Gracias"}),
                              (informatica, {"texto": "nota", "interno": True})):
            r = quien.post(f"{url}/comentarios/", cuerpo, format="json")
            self.assertEqual((r.status_code, r.data), (400, cerrado))

    def test_reglas_incumplidas_responden_400_con_detalle(self):
        ticket = self.ticket()
        admin = self.cliente("admin")
        casos = [
            ("pedir-dato", {"texto": "x"}, "Solo se pide un dato con el ticket en análisis."),
            ("solucionar", {"texto": ""}, "Escribí el comentario de cierre."),
            ("comentarios", {"texto": " "}, "El comentario no puede estar vacío."),
            ("derivar", {"area": self.areas["Informática"].pk, "motivo": ""}, "Indicá el motivo de la derivación."),
        ]
        for accion, cuerpo, mensaje in casos:
            with self.subTest(accion=accion):
                r = admin.post(f"{TICKETS}{ticket.pk}/{accion}/", cuerpo, format="json")
                self.assertEqual((r.status_code, r.data), (400, {"detail": mensaje}))
        self.assertEqual(admin.post(f"{TICKETS}{ticket.pk}/prioridad/", {"prioridad": "urgente"}, format="json").status_code, 400)

    def test_alta_con_datos_invalidos(self):
        cliente = self.cliente("miembro")
        base = {"financiador": self.fin.pk, "motivo": self.motivos[SOPORTE].pk, "descripcion": "Hola"}
        for cuerpo, mensaje in (
            ({**base, "motivo": 999999}, "El motivo no está disponible."),
            ({**base, "tipo_solicitante": 999999}, "El tipo de solicitante no existe."),
            ({**base, "descripcion": ""}, "Contá brevemente qué necesitás."),
            ({**base, "tipo_solicitante": self.tipos["afiliado"].pk},
             "El alta propia se registra como personal interno; para otro tipo de solicitante, cargalo desde la mesa de entradas."),
        ):
            with self.subTest(mensaje=mensaje):
                r = cliente.post(TICKETS, cuerpo, format="json")
                self.assertEqual((r.status_code, r.data), (400, {"detail": mensaje}))
        de_otra = MotivoTicket.objects.get(financiador=self.otra, nombre=SOPORTE)
        ajeno = cliente.post(TICKETS, {**base, "motivo": de_otra.pk}, format="json")
        self.assertEqual((ajeno.status_code, ajeno.data), (400, {"detail": "El motivo no está disponible."}))
        self.assertEqual(Ticket.objects.count(), 0)

    def test_datos_del_solicitante_demasiado_largos_dan_400_sin_recortar_ni_gastar_numero(self):
        mesa = self.cliente("mesa")
        base = {"financiador": self.fin.pk, "motivo": self.motivos[SOPORTE].pk, "canal": "papel",
                "tipo_solicitante": self.tipos["prestador"].pk, "solicitante_nombre": "Clínica sintética",
                "descripcion": "Reclamo"}
        for campo, largo in (("solicitante_nombre", 160), ("solicitante_identificacion", 60),
                             ("solicitante_contacto", 160)):
            with self.subTest(campo=campo):
                r = mesa.post(TICKETS, {**base, campo: "x" * (largo + 1)}, format="json")
                self.assertEqual(r.status_code, 400, r.content)
                self.assertEqual(list(r.data), [campo])
        self.assertEqual(Ticket.objects.count(), 0)
        ok = mesa.post(TICKETS, {**base, "solicitante_nombre": "x" * 160, "solicitante_identificacion": "9" * 60,
                                 "solicitante_contacto": "c" * 160}, format="json")
        self.assertEqual(ok.status_code, 201, ok.content)
        ticket = Ticket.objects.get()
        self.assertEqual((ticket.numero, len(ticket.solicitante_nombre)), (1, 160))

    def test_alta_acepta_multipart_y_json(self):
        cliente = self.cliente("miembro")
        for formato in ("json", "multipart"):
            r = cliente.post(TICKETS, {"financiador": self.fin.pk, "motivo": self.motivos[SOPORTE].pk,
                                       "descripcion": formato}, format=formato)
            self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(Ticket.objects.filter(financiador=self.fin).count(), 2)

