"""Verificación independiente de la ticketera: pruebas derivadas de las specs, no del código.

Cubren las zonas de alto riesgo (permisos y visibilidad, concurrencia, máquina
de estados, historial inmutable, catálogo, adjuntos y el validador compartido)
sin depender de los tests del escritor. Datos sintéticos (`example.test`).
"""
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest import skipUnless

from django.contrib import admin as django_admin
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection, transaction
from django.db.models import ProtectedError
from django.test import RequestFactory, TestCase, TransactionTestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import Usuario
from apps.financiadores.models import Financiador, MembresiaFinanciador

from . import catalogo, motor
from .models import (
    AdjuntoTicket, AreaTicketera, ComentarioTicket, ContadorTicket, EventoTicket, IntegranteArea,
    MotivoTicket, Ticket, TipoSolicitante,
)
from .test_api_base import BASE, OTROS, PDF, SOPORTE, ApiBase, pdf

TICKETS = f"{BASE}/tickets/"
AREA_SOPORTE = "Soporte PLEXO"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 16


def detalle(cliente, ticket):
    return cliente.get(f"{TICKETS}{ticket.pk}/")


def estado_de(ticket):
    return Ticket.objects.get(pk=ticket.pk).estado


class SeguridadTests(ApiBase, TestCase):
    """S13, S26: ningún rol accede fuera de su alcance (ítem 2)."""

    def test_anonimo_no_llega_a_ninguna_ruta(self):
        ticket = self.ticket()
        adjunto = AdjuntoTicket.objects.create(
            ticket=ticket, ruta="uploads/ticketera/x/anon.pdf", nombre="a.pdf", content_type="application/pdf",
            tamano=1, sha256="0" * 64, subido_por=self.solicitante)
        area = self.areas[AREA_SOPORTE]
        motivo = self.motivos[SOPORTE]
        anonimo = APIClient()
        anonimo.raise_request_exception = False
        f = f"?financiador={self.fin.pk}"
        gets = [f"{BASE}/contexto/{f}", f"{TICKETS}{f}", f"{TICKETS}{ticket.pk}/", f"{BASE}/adjuntos/{adjunto.pk}/descargar/",
                f"{BASE}/areas/{f}", f"{BASE}/areas/{area.pk}/", f"{BASE}/motivos/{f}", f"{BASE}/motivos/{motivo.pk}/",
                f"{BASE}/usuarios/{f}"]
        posts = [TICKETS] + [f"{TICKETS}{ticket.pk}/{a}/" for a in
                             ("tomar", "comentarios", "pedir-dato", "solucionar", "derivar", "prioridad")] + \
                [f"{BASE}/areas/", f"{BASE}/motivos/"]
        for url in gets:
            with self.subTest(get=url):
                self.assertIn(anonimo.get(url).status_code, (401, 403))
        for url in posts:
            with self.subTest(post=url):
                self.assertIn(anonimo.post(url, {"financiador": self.fin.pk}, format="json").status_code, (401, 403))
        for url in (f"{BASE}/areas/{area.pk}/", f"{BASE}/motivos/{motivo.pk}/"):
            with self.subTest(patch=url):
                self.assertIn(anonimo.patch(url, {"nombre": "x"}, format="json").status_code, (401, 403))

    def test_otra_organizacion_no_ve_ni_actua_sobre_el_ticket(self):
        ticket = self.ticket()
        c = self.cliente(self.ajeno)
        self.assertEqual(detalle(c, ticket).status_code, 404)
        for accion, cuerpo in (("tomar", {}), ("comentarios", {"texto": "x"}), ("pedir-dato", {"texto": "x"}),
                               ("solucionar", {"texto": "x"}), ("derivar", {"area": 1, "motivo": "x"}),
                               ("prioridad", {"prioridad": "alta"})):
            with self.subTest(accion=accion):
                self.assertEqual(c.post(f"{TICKETS}{ticket.pk}/{accion}/", cuerpo, format="json").status_code, 404)
        self.assertEqual(Ticket.objects.get(pk=ticket.pk).estado, "recibido")
        f = f"?financiador={self.fin.pk}"
        for url in (f"{BASE}/contexto/{f}", f"{TICKETS}{f}", f"{TICKETS}{f}&vista=bandeja", f"{BASE}/areas/{f}",
                    f"{BASE}/motivos/{f}", f"{BASE}/usuarios/{f}"):
            with self.subTest(url=url):
                self.assertEqual(c.get(url).status_code, 403)
        self.assertEqual(c.post(TICKETS, {"financiador": self.fin.pk, "motivo": self.motivos[SOPORTE].pk,
                                          "descripcion": "x"}, format="json").status_code, 403)
        self.assertEqual(c.get(f"{BASE}/areas/{self.areas[AREA_SOPORTE].pk}/").status_code, 403)
        self.assertEqual(c.patch(f"{BASE}/areas/{self.areas[AREA_SOPORTE].pk}/", {"nombre": "Hackeada"}, format="json").status_code, 403)
        self.assertEqual(c.patch(f"{BASE}/motivos/{self.motivos[SOPORTE].pk}/", {"nombre": "Hackeado"}, format="json").status_code, 403)
        self.assertEqual(AreaTicketera.objects.get(pk=self.areas[AREA_SOPORTE].pk).nombre, AREA_SOPORTE)

    def test_admin_de_otra_organizacion_y_su_propio_ticket_no_se_cruzan(self):
        propio = motor.crear(financiador=self.otra, usuario=self.ajeno,
                             motivo=MotivoTicket.objects.get(financiador=self.otra, nombre=SOPORTE), descripcion="De la otra")
        self.assertEqual(detalle(self.cliente("admin"), propio).status_code, 404)
        self.assertEqual(self.cliente("superusuario").get(f"{TICKETS}{propio.pk}/").status_code, 200)
        lista = self.cliente("admin").get(f"{TICKETS}?financiador={self.fin.pk}&vista=bandeja")
        self.assertNotIn(propio.pk, [t["id"] for t in lista.data["results"]])
        # aunque pida el financiador ajeno en el listado
        self.assertEqual(self.cliente("admin").get(f"{TICKETS}?financiador={self.otra.pk}&vista=bandeja").status_code, 403)

    def test_miembro_ajeno_al_ticket_recibe_404_sin_ningun_dato(self):
        ticket = self.ticket()
        for rol in ("miembro", "informatica"):
            with self.subTest(rol=rol):
                usuario = self.usuarios.get(rol) or self.informatica
                r = detalle(self.cliente(usuario), ticket)
                self.assertEqual(r.status_code, 404)
                for secreto in ("Pantalla trabada", ticket.codigo, self.solicitante.email, "Soporte PLEXO"):
                    self.assertNotIn(secreto.encode(), r.content)

    def test_solicitante_no_ve_internos_por_ninguna_ruta(self):
        ticket = self.ticket()
        op = self.cliente("operador")
        r = op.post(f"{TICKETS}{ticket.pk}/comentarios/", {
            "texto": "SECRETO-INTERNO", "interno": "true", "archivos": [pdf("secreto-interno.pdf")]}, format="multipart")
        self.assertEqual(r.status_code, 200, r.content)
        op.post(f"{TICKETS}{ticket.pk}/comentarios/", {"texto": "publico-visible"}, format="json")
        interno = ComentarioTicket.objects.get(texto="SECRETO-INTERNO")
        adj = AdjuntoTicket.objects.get(comentario=interno)

        quien = self.cliente(self.solicitante)
        d = detalle(quien, ticket)
        self.assertEqual(d.status_code, 200)
        self.assertNotIn(b"SECRETO-INTERNO", d.content)
        self.assertNotIn(b"secreto-interno.pdf", d.content)
        self.assertIn(b"publico-visible", d.content)
        self.assertEqual([c["interno"] for c in d.data["comentarios"]], [False])
        self.assertEqual(d.data["adjuntos"], [])
        self.assertTrue(all(not e["detalle"].endswith("secreto-interno.pdf") for e in d.data["historial"]))
        self.assertEqual([e["tipo"] for e in d.data["historial"]].count("adjunto"), 0)
        self.assertFalse(d.data["acciones"]["comentar_interno"])
        # descarga por id adivinado: 404, indistinguible de uno inexistente
        propio = quien.get(f"{BASE}/adjuntos/{adj.pk}/descargar/")
        inexistente = quien.get(f"{BASE}/adjuntos/999999/descargar/")
        self.assertEqual((propio.status_code, inexistente.status_code), (404, 404))
        self.assertEqual(propio.content, inexistente.content)
        # el listado no filtra nada interno
        self.assertNotIn(b"SECRETO-INTERNO", quien.get(f"{TICKETS}?financiador={self.fin.pk}").content)
        # el lado área sí
        self.assertEqual(op.get(f"{BASE}/adjuntos/{adj.pk}/descargar/").status_code, 200)
        # y el solicitante no puede escribir uno interno por la API
        r = quien.post(f"{TICKETS}{ticket.pk}/comentarios/", {"texto": "quiero uno interno", "interno": True}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(ComentarioTicket.objects.filter(texto="quiero uno interno").exists())

    def test_respuestas_posteriores_a_comentario_interno_no_filtran_en_el_detalle_de_la_accion(self):
        """Las acciones devuelven el detalle: para el solicitante también va filtrado."""
        ticket = self.ticket(estado="en_analisis")
        self.cliente("operador").post(f"{TICKETS}{ticket.pk}/comentarios/",
                                      {"texto": "NOTA-INTERNA-XYZ", "interno": True}, format="json")
        r = self.cliente("operador").post(f"{TICKETS}{ticket.pk}/pedir-dato/", {"texto": "¿Qué pantalla?"}, format="json")
        self.assertIn(b"NOTA-INTERNA-XYZ", r.content)  # el área sí
        r = self.cliente(self.solicitante).post(f"{TICKETS}{ticket.pk}/comentarios/", {"texto": "La de login"}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertNotIn(b"NOTA-INTERNA-XYZ", r.content)

    def test_auditor_integrante_no_ejecuta_ninguna_escritura(self):
        for estado in ("recibido", "en_analisis"):
            ticket = self.ticket(estado=estado)
            c = self.cliente("auditor")
            antes = (estado_de(ticket), EventoTicket.objects.filter(ticket=ticket).count())
            for accion, cuerpo in (("tomar", {}), ("comentarios", {"texto": "x"}), ("comentarios", {"texto": "x", "interno": True}),
                                   ("pedir-dato", {"texto": "x"}), ("solucionar", {"texto": "x"}),
                                   ("derivar", {"area": self.areas["Tesorería"].pk, "motivo": "x"}),
                                   ("prioridad", {"prioridad": "alta"})):
                with self.subTest(estado=estado, accion=accion):
                    self.assertEqual(c.post(f"{TICKETS}{ticket.pk}/{accion}/", cuerpo, format="json").status_code, 403)
            self.assertEqual(antes, (estado_de(ticket), EventoTicket.objects.filter(ticket=ticket).count()))
            acciones = detalle(c, ticket).data["acciones"]
            self.assertFalse(any(acciones.values()), acciones)

    def test_auditor_no_carga_por_terceros_ni_siendo_de_mesa(self):
        auditor_mesa = self.usuario("auditormesa", "auditor", area="Mesa de entradas")
        r = self.cliente(auditor_mesa).post(TICKETS, {
            "financiador": self.fin.pk, "motivo": self.motivos[OTROS].pk, "descripcion": "x", "canal": "papel",
            "solicitante_nombre": "Tercero", "tipo_solicitante": self.tipos["afiliado"].pk}, format="json")
        self.assertEqual(r.status_code, 403)

    def test_operador_fuera_del_area_no_actua_aunque_vea_otra_cosa(self):
        ticket = self.ticket()  # Soporte PLEXO
        c = self.cliente(self.informatica)
        self.assertEqual(detalle(c, ticket).status_code, 404)
        self.assertEqual(c.post(f"{TICKETS}{ticket.pk}/tomar/").status_code, 404)
        self.assertNotIn(ticket.pk, [t["id"] for t in c.get(f"{TICKETS}?financiador={self.fin.pk}&vista=bandeja").data["results"]])

    def test_prioridad_solo_referente_operador_o_admin(self):
        esperado = {"miembro": 404, "auditor": 403, "operador": 403, "referente": 200, "mesa": 403, "admin": 200,
                    "superusuario": 200}
        for rol, codigo in esperado.items():
            with self.subTest(rol=rol):
                ticket = self.ticket(motivo=OTROS if rol == "mesa" else SOPORTE)
                r = self.cliente(rol).post(f"{TICKETS}{ticket.pk}/prioridad/", {"prioridad": "alta"}, format="json")
                self.assertEqual(r.status_code, codigo, r.content)
                self.assertEqual(Ticket.objects.get(pk=ticket.pk).prioridad, "alta" if codigo == 200 else "normal")
        referente_auditor = self.usuario("refauditor", "auditor", area="Soporte PLEXO", referente=True)
        ticket = self.ticket()
        self.assertEqual(self.cliente(referente_auditor).post(
            f"{TICKETS}{ticket.pk}/prioridad/", {"prioridad": "alta"}, format="json").status_code, 403)
        # referente de OTRA área no marca en esta
        ref_otra = self.usuario("refinfo", "operador", area="Informática", referente=True)
        self.assertEqual(self.cliente(ref_otra).post(
            f"{TICKETS}{ticket.pk}/prioridad/", {"prioridad": "alta"}, format="json").status_code, 404)

    def test_configuracion_solo_admin_en_todas_las_rutas(self):
        area, motivo = self.areas[AREA_SOPORTE], self.motivos[SOPORTE]
        f = f"?financiador={self.fin.pk}"
        for rol in ("miembro", "auditor", "operador", "referente", "mesa"):
            c = self.cliente(rol)
            with self.subTest(rol=rol):
                for url in (f"{BASE}/areas/{f}", f"{BASE}/motivos/{f}", f"{BASE}/usuarios/{f}",
                            f"{BASE}/areas/{area.pk}/", f"{BASE}/motivos/{motivo.pk}/"):
                    self.assertEqual(c.get(url).status_code, 403, url)
                self.assertEqual(c.post(f"{BASE}/areas/", {"financiador": self.fin.pk, "nombre": "Nueva"}, format="json").status_code, 403)
                self.assertEqual(c.post(f"{BASE}/motivos/", {"financiador": self.fin.pk, "nombre": "Nuevo", "area_destino": area.pk,
                                                             "tipos": [self.tipos["afiliado"].pk]}, format="json").status_code, 403)
                self.assertEqual(c.patch(f"{BASE}/areas/{area.pk}/", {"nombre": "Otro"}, format="json").status_code, 403)
                self.assertEqual(c.patch(f"{BASE}/motivos/{motivo.pk}/", {"activo": False}, format="json").status_code, 403)
        self.assertFalse(AreaTicketera.objects.filter(nombre__in=["Nueva", "Otro"]).exists())
        self.assertTrue(MotivoTicket.objects.get(pk=motivo.pk).activo)

    def test_integrantes_solo_miembros_activos_de_esa_organizacion(self):
        admin = self.cliente("admin")
        area = self.areas["Compras"]
        inactivo = self.usuario("inactivo", "operador")
        MembresiaFinanciador.objects.filter(usuario=inactivo).update(activo=False)
        sin_membresia = self.usuario("sinmembresia")
        casos = {"otra organizacion": self.ajeno.pk, "membresia inactiva": inactivo.pk, "sin membresia": sin_membresia.pk,
                 "inexistente": 99999999}
        for nombre, usuario in casos.items():
            with self.subTest(caso=nombre):
                r = admin.patch(f"{BASE}/areas/{area.pk}/", {"integrantes": [{"usuario": usuario}]}, format="json")
                self.assertEqual(r.status_code, 400, r.content)
                self.assertFalse(IntegranteArea.objects.filter(area=area).exists())
        r = admin.patch(f"{BASE}/areas/{area.pk}/", {"integrantes": [{"usuario": "abc"}]}, format="json")
        self.assertEqual(r.status_code, 400, r.content)
        # el alta de un área nueva con integrantes ajenos no deja el área a medias
        r = admin.post(f"{BASE}/areas/", {"financiador": self.fin.pk, "nombre": "Area nueva",
                                         "integrantes": [{"usuario": self.ajeno.pk}]}, format="json")
        self.assertEqual(r.status_code, 400, r.content)
        self.assertFalse(AreaTicketera.objects.filter(nombre="Area nueva").exists())

    def test_areas_y_motivos_de_otra_organizacion_no_se_aceptan(self):
        area_ajena = AreaTicketera.objects.filter(financiador=self.otra).first()
        motivo_ajeno = MotivoTicket.objects.filter(financiador=self.otra).first()
        admin = self.cliente("admin")
        r = admin.post(TICKETS, {"financiador": self.fin.pk, "motivo": motivo_ajeno.pk, "descripcion": "x"}, format="json")
        self.assertEqual(r.status_code, 400)
        ticket = self.ticket()
        r = admin.post(f"{TICKETS}{ticket.pk}/derivar/", {"area": area_ajena.pk, "motivo": "x"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Ticket.objects.get(pk=ticket.pk).area_id, self.areas[AREA_SOPORTE].pk)
        r = admin.patch(f"{BASE}/motivos/{self.motivos[SOPORTE].pk}/", {"area_destino": area_ajena.pk}, format="json")
        self.assertEqual(r.status_code, 400)
        r = admin.post(f"{BASE}/motivos/", {"financiador": self.fin.pk, "nombre": "M nuevo", "area_destino": area_ajena.pk,
                                           "tipos": [self.tipos["afiliado"].pk]}, format="json")
        self.assertEqual(r.status_code, 400)
        # un admin tampoco edita el área de la otra organización por id
        self.assertIn(admin.patch(f"{BASE}/areas/{area_ajena.pk}/", {"nombre": "Robada"}, format="json").status_code, (403, 404))
        self.assertNotEqual(AreaTicketera.objects.get(pk=area_ajena.pk).nombre, "Robada")

    def test_membresia_inactiva_y_financiador_inactivo(self):
        ticket = self.ticket(creador=self.solicitante)
        MembresiaFinanciador.objects.filter(usuario=self.solicitante).update(activo=False)
        c = self.cliente(self.solicitante)
        self.assertEqual(detalle(c, ticket).status_code, 404)
        self.assertEqual(c.get(f"{BASE}/contexto/?financiador={self.fin.pk}").status_code, 403)
        MembresiaFinanciador.objects.filter(usuario=self.solicitante).update(activo=True)
        self.assertEqual(detalle(c, ticket).status_code, 200)
        Financiador.objects.filter(pk=self.fin.pk).update(activo=False)
        for rol in ("operador", "admin"):
            c = self.cliente(rol)
            self.assertEqual(c.get(f"{BASE}/contexto/?financiador={self.fin.pk}").status_code, 403)
            self.assertEqual(detalle(c, ticket).status_code, 404)
            self.assertEqual(c.post(f"{TICKETS}{ticket.pk}/tomar/").status_code, 404)

    def test_membresia_desactivada_no_conserva_acceso_al_area(self):
        ticket = self.ticket()
        MembresiaFinanciador.objects.filter(usuario=self.usuarios["operador"]).update(activo=False)
        c = self.cliente("operador")
        self.assertEqual(detalle(c, ticket).status_code, 404)
        self.assertEqual(c.post(f"{TICKETS}{ticket.pk}/tomar/").status_code, 404)

    def test_cuerpo_json_que_no_es_objeto_da_400(self):
        c = self.cliente("admin")
        c.raise_request_exception = False
        for url in (TICKETS, f"{BASE}/areas/", f"{BASE}/motivos/"):
            for cuerpo in ([], [1, 2], "texto", 7):
                with self.subTest(url=url, cuerpo=cuerpo):
                    r = c.post(url, cuerpo, format="json")
                    self.assertEqual(r.status_code, 400)
                    self.assertEqual(r.data, {"detail": "El cuerpo del pedido debe ser un objeto JSON."})

    def test_pedidos_malformados_no_dan_500(self):
        ticket = self.ticket()
        c = self.cliente("admin")
        c.raise_request_exception = False
        for url in (f"{TICKETS}?financiador=abc", f"{TICKETS}?financiador={self.fin.pk}&search=99999999999999999999",
                    f"{TICKETS}?financiador={self.fin.pk}&area=x", f"{TICKETS}?financiador={self.fin.pk}&desde=2026-13-45",
                    f"{TICKETS}?financiador={self.fin.pk}&vista=otra", f"{TICKETS}99999999999999999999/",
                    f"{TICKETS}abc/", f"{BASE}/adjuntos/99999999999999999999/descargar/",
                    f"{TICKETS}?financiador=99999999999999999999"):
            with self.subTest(url=url):
                self.assertLess(c.get(url).status_code, 500)
        for cuerpo in ({"texto": None}, {"area": "x", "motivo": "m"}, {"prioridad": "urgente"}):
            for accion in ("comentarios", "derivar", "prioridad", "solucionar", "pedir-dato"):
                with self.subTest(accion=accion, cuerpo=cuerpo):
                    self.assertLess(c.post(f"{TICKETS}{ticket.pk}/{accion}/", cuerpo, format="json").status_code, 500)


class MaquinaDeEstadosTests(ApiBase, TestCase):
    """S4, S18, S25: todas las transiciones permitidas y prohibidas."""

    ACCIONES = {
        "tomar": ({}, {"recibido"}, "en_analisis"),
        "pedir-dato": ({"texto": "¿Cuál?"}, {"en_analisis"}, "esperando_dato"),
        "solucionar": ({"texto": "Listo"}, {"recibido", "en_analisis", "esperando_dato"}, "solucionado"),
    }

    def test_tabla_completa_de_transiciones(self):
        admin = self.cliente("admin")
        for estado in ("recibido", "en_analisis", "esperando_dato", "solucionado"):
            for accion, (cuerpo, validos, destino) in self.ACCIONES.items():
                with self.subTest(estado=estado, accion=accion):
                    ticket = self.ticket(estado=estado)
                    eventos = EventoTicket.objects.filter(ticket=ticket).count()
                    r = admin.post(f"{TICKETS}{ticket.pk}/{accion}/", cuerpo, format="json")
                    if estado in validos:
                        self.assertEqual((r.status_code, r.data["estado"]), (200, destino), r.content)
                        self.assertTrue(EventoTicket.objects.filter(
                            ticket=ticket, tipo="cambio_estado", estado_anterior=estado, estado_nuevo=destino).exists())
                    else:
                        self.assertEqual(r.status_code, 400, r.content)
                        self.assertIn("detail", r.data)
                        self.assertEqual(estado_de(ticket), estado)
                        self.assertEqual(EventoTicket.objects.filter(ticket=ticket).count(), eventos)
            with self.subTest(estado=estado, accion="derivar"):
                ticket = self.ticket(estado=estado)
                r = admin.post(f"{TICKETS}{ticket.pk}/derivar/", {"area": self.areas["Tesorería"].pk, "motivo": "Va a tesorería"},
                               format="json")
                if estado in ("recibido", "en_analisis"):
                    self.assertEqual((r.status_code, r.data["estado"], r.data["area"]["nombre"]), (200, "recibido", "Tesorería"))
                else:
                    self.assertEqual(r.status_code, 400, r.content)
                    self.assertEqual(Ticket.objects.get(pk=ticket.pk).area_id, self.areas[AREA_SOPORTE].pk)
            with self.subTest(estado=estado, accion="comentar"):
                ticket = self.ticket(estado=estado)
                r = admin.post(f"{TICKETS}{ticket.pk}/comentarios/", {"texto": "Hola"}, format="json")
                self.assertEqual(r.status_code, 400 if estado == "solucionado" else 200, r.content)
            with self.subTest(estado=estado, accion="prioridad"):
                ticket = self.ticket(estado=estado)
                r = admin.post(f"{TICKETS}{ticket.pk}/prioridad/", {"prioridad": "alta"}, format="json")
                self.assertEqual(r.status_code, 400 if estado == "solucionado" else 200, r.content)

    def test_comentarios_obligatorios(self):
        admin = self.cliente("admin")
        for accion, estado in (("pedir-dato", "en_analisis"), ("solucionar", "en_analisis"), ("solucionar", "recibido")):
            for texto in ("", "   ", "\n\t"):
                with self.subTest(accion=accion, texto=repr(texto)):
                    ticket = self.ticket(estado=estado)
                    r = admin.post(f"{TICKETS}{ticket.pk}/{accion}/", {"texto": texto}, format="json")
                    self.assertEqual(r.status_code, 400, r.content)
                    self.assertEqual(estado_de(ticket), estado)
            r = admin.post(f"{TICKETS}{self.ticket(estado=estado).pk}/{accion}/", {}, format="json")
            self.assertEqual(r.status_code, 400)
        ticket = self.ticket()
        for motivo in ("", "  "):
            r = admin.post(f"{TICKETS}{ticket.pk}/derivar/", {"area": self.areas["Tesorería"].pk, "motivo": motivo}, format="json")
            self.assertEqual(r.status_code, 400)
        r = admin.post(f"{TICKETS}{ticket.pk}/derivar/", {"motivo": "sin area"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(estado_de(ticket), "recibido")

    def test_derivar_a_la_misma_area_o_a_una_inactiva(self):
        admin = self.cliente("admin")
        ticket = self.ticket()
        r = admin.post(f"{TICKETS}{ticket.pk}/derivar/", {"area": self.areas[AREA_SOPORTE].pk, "motivo": "x"}, format="json")
        self.assertEqual(r.status_code, 400)
        compras = self.areas["Compras"]
        self.assertEqual(admin.patch(f"{BASE}/areas/{compras.pk}/", {"activa": False}, format="json").status_code, 200)
        r = admin.post(f"{TICKETS}{ticket.pk}/derivar/", {"area": compras.pk, "motivo": "x"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_solucionado_es_final(self):
        ticket = self.ticket(estado="solucionado")
        self.assertIsNotNone(Ticket.objects.get(pk=ticket.pk).cerrado)
        for rol in ("admin", "operador", self.solicitante):
            c = self.cliente(rol)
            for accion, cuerpo in (("tomar", {}), ("comentarios", {"texto": "x"}), ("pedir-dato", {"texto": "x"}),
                                   ("solucionar", {"texto": "x"}), ("derivar", {"area": self.areas["Compras"].pk, "motivo": "x"}),
                                   ("prioridad", {"prioridad": "alta"})):
                with self.subTest(rol=str(rol), accion=accion):
                    self.assertIn(c.post(f"{TICKETS}{ticket.pk}/{accion}/", cuerpo, format="json").status_code, (400, 403))
        self.assertEqual(estado_de(ticket), "solucionado")
        acciones = detalle(self.cliente("admin"), ticket).data["acciones"]
        self.assertFalse(any(acciones.values()), acciones)

    def test_responder_en_esperando_dato_vuelve_a_en_analisis_solo_para_quien_cargo(self):
        ticket = self.ticket(estado="esperando_dato")
        # el área comentando no lo mueve
        r = self.cliente("operador").post(f"{TICKETS}{ticket.pk}/comentarios/", {"texto": "ping"}, format="json")
        self.assertEqual((r.status_code, r.data["estado"]), (200, "esperando_dato"))
        # un tercero sin relación no puede
        self.assertEqual(self.cliente("miembro").post(f"{TICKETS}{ticket.pk}/comentarios/", {"texto": "x"}, format="json").status_code, 404)
        r = self.cliente(self.solicitante).post(f"{TICKETS}{ticket.pk}/comentarios/", {"texto": "La de login"}, format="json")
        self.assertEqual((r.status_code, r.data["estado"]), (200, "en_analisis"))
        self.assertTrue(EventoTicket.objects.filter(ticket=ticket, tipo="cambio_estado", estado_anterior="esperando_dato",
                                                    estado_nuevo="en_analisis").exists())
        self.assertEqual(r.data["comentarios"][-1]["lado"], "solicitante")

    def test_el_pedido_de_dato_es_un_comentario_visible_para_el_solicitante(self):
        ticket = self.ticket(estado="en_analisis")
        r = self.cliente("operador").post(f"{TICKETS}{ticket.pk}/pedir-dato/", {"texto": "¿Qué pantalla?"}, format="json")
        self.assertEqual(r.status_code, 200)
        propio = detalle(self.cliente(self.solicitante), ticket).data
        self.assertEqual([(c["texto"], c["es_pedido_dato"], c["interno"], c["lado"]) for c in propio["comentarios"]],
                         [("¿Qué pantalla?", True, False, "area")])

    def test_nada_fuera_del_motor_escribe_estado_area_o_prioridad(self):
        raiz = Path(__file__).parent
        patron = re.compile(r"\.(estado|area|prioridad)\s*=(?!=)|(?<![A-Za-z])Ticket\.objects\.(create|update|bulk_create|bulk_update)|"
                            r"(?<![A-Za-z])Ticket\((?!Dueno)|\.update\([^)]*\b(estado|area|prioridad)\b|update_fields=\[[^\]]*\b(estado|area|prioridad)\b")
        culpables = []
        for archivo in raiz.glob("*.py"):
            if archivo.name.startswith("test_") or archivo.name in ("motor.py",):
                continue
            for numero, linea in enumerate(archivo.read_text(encoding="utf-8").splitlines(), 1):
                if patron.search(linea) and not linea.lstrip().startswith(("#", "class ")):
                    culpables.append(f"{archivo.name}:{numero}: {linea.strip()}")
        self.assertEqual(culpables, [])


class HistorialTests(ApiBase, TestCase):
    """S9: todo cambio de estado y derivación deja evento; el historial no se edita."""

    def test_recorrido_completo_deja_un_evento_por_cada_cambio(self):
        ticket = self.ticket()
        op, quien, admin = self.cliente("operador"), self.cliente(self.solicitante), self.cliente("admin")
        op.post(f"{TICKETS}{ticket.pk}/tomar/")
        op.post(f"{TICKETS}{ticket.pk}/pedir-dato/", {"texto": "dato?"}, format="json")
        quien.post(f"{TICKETS}{ticket.pk}/comentarios/", {"texto": "dato"}, format="json")
        op.post(f"{TICKETS}{ticket.pk}/derivar/", {"area": self.areas["Tesorería"].pk, "motivo": "Es de tesorería"}, format="json")
        admin.post(f"{TICKETS}{ticket.pk}/prioridad/", {"prioridad": "alta"}, format="json")
        admin.post(f"{TICKETS}{ticket.pk}/tomar/")
        r = admin.post(f"{TICKETS}{ticket.pk}/solucionar/", {"texto": "Cerrado"}, format="json")
        cambios = [(e["estado_anterior"], e["estado_nuevo"]) for e in r.data["historial"] if e["tipo"] == "cambio_estado"]
        self.assertEqual(cambios, [("recibido", "en_analisis"), ("en_analisis", "esperando_dato"),
                                   ("esperando_dato", "en_analisis"), ("en_analisis", "recibido"),
                                   ("recibido", "en_analisis"), ("en_analisis", "solucionado")])
        tipos = [e["tipo"] for e in r.data["historial"]]
        self.assertEqual(tipos.count("alta"), 1)
        self.assertEqual(tipos.count("derivacion"), 1)
        self.assertEqual(tipos.count("prioridad"), 1)
        derivacion = next(e for e in r.data["historial"] if e["tipo"] == "derivacion")
        self.assertEqual((derivacion["area_anterior"]["nombre"], derivacion["area_nueva"]["nombre"], derivacion["detalle"]),
                         (AREA_SOPORTE, "Tesorería", "Es de tesorería"))
        self.assertEqual(derivacion["actor"]["id"], self.usuarios["operador"].pk)
        # el contador real de la base coincide con la cadena de estados del ticket
        estados = ["recibido"] + [e.estado_nuevo for e in EventoTicket.objects.filter(ticket=ticket, tipo="cambio_estado")]
        self.assertEqual(estados[-1], "solucionado")
        self.assertEqual(len(estados) - 1, EventoTicket.objects.filter(ticket=ticket, tipo="cambio_estado").count())

    def test_derivar_desde_en_analisis_registra_derivacion_y_cambio_de_estado(self):
        ticket = self.ticket(estado="en_analisis")
        self.cliente("operador").post(f"{TICKETS}{ticket.pk}/derivar/",
                                      {"area": self.areas["Tesorería"].pk, "motivo": "x"}, format="json")
        tipos = list(EventoTicket.objects.filter(ticket=ticket).values_list("tipo", flat=True))
        self.assertIn("derivacion", tipos)
        self.assertTrue(EventoTicket.objects.filter(ticket=ticket, tipo="cambio_estado", estado_anterior="en_analisis",
                                                    estado_nuevo="recibido").exists())

    def test_el_historial_conserva_todo_tras_derivar_y_cambia_de_bandeja(self):
        ticket = self.ticket(estado="en_analisis")
        self.cliente("operador").post(f"{TICKETS}{ticket.pk}/comentarios/", {"texto": "antes"}, format="json")
        previos = EventoTicket.objects.filter(ticket=ticket).count()
        self.cliente("operador").post(f"{TICKETS}{ticket.pk}/derivar/", {"area": self.areas["Informática"].pk, "motivo": "x"},
                                      format="json")
        self.assertGreater(EventoTicket.objects.filter(ticket=ticket).count(), previos)
        self.assertEqual(detalle(self.cliente("operador"), ticket).status_code, 404)
        nuevo = detalle(self.cliente(self.informatica), ticket)
        self.assertEqual(nuevo.status_code, 200)
        self.assertGreaterEqual(len(nuevo.data["historial"]), previos)
        self.assertIn("antes", [c["texto"] for c in nuevo.data["comentarios"]])
        bandeja = lambda u: [t["id"] for t in self.cliente(u).get(f"{TICKETS}?financiador={self.fin.pk}&vista=bandeja").data["results"]]  # noqa: E731
        self.assertNotIn(ticket.pk, bandeja("operador"))
        self.assertIn(ticket.pk, bandeja(self.informatica))

    def test_eventos_y_comentarios_inmutables_en_modelo_admin_y_api(self):
        ticket = self.ticket()
        self.cliente("operador").post(f"{TICKETS}{ticket.pk}/comentarios/", {"texto": "hola"}, format="json")
        evento = EventoTicket.objects.filter(ticket=ticket).first()
        comentario = ComentarioTicket.objects.filter(ticket=ticket).first()
        evento.detalle = "adulterado"
        with self.assertRaises(ValueError):
            evento.save()
        with self.assertRaises(ValueError):
            evento.delete()
        with self.assertRaises(ValueError):
            EventoTicket.objects.filter(pk=evento.pk).update(detalle="x")
        with self.assertRaises(ValueError):
            EventoTicket.objects.filter(pk=evento.pk).delete()
        with self.assertRaises(ValueError), transaction.atomic():
            EventoTicket.objects.bulk_update([evento], ["detalle"])
        with self.assertRaises(ValueError):
            comentario.delete()
        with self.assertRaises((ProtectedError, ValueError)):
            Ticket.objects.filter(pk=ticket.pk).delete()
        self.assertTrue(Ticket.objects.filter(pk=ticket.pk).exists())
        self.assertEqual(EventoTicket.objects.get(pk=evento.pk).detalle, evento.__class__.objects.get(pk=evento.pk).detalle)
        self.assertNotEqual(EventoTicket.objects.get(pk=evento.pk).detalle, "adulterado")
        # API: solo lectura
        c = self.cliente("admin")
        c.raise_request_exception = False
        for metodo in ("put", "patch", "delete"):
            self.assertEqual(getattr(c, metodo)(f"{TICKETS}{ticket.pk}/", {"estado": "solucionado"}, format="json").status_code, 405)
        self.assertEqual(c.get(f"{BASE}/eventos/").status_code, 404)
        self.assertEqual(c.post(TICKETS + f"{ticket.pk}/", {}, format="json").status_code, 405)
        self.assertEqual(c.delete(f"{BASE}/areas/{self.areas[AREA_SOPORTE].pk}/").status_code, 405)
        self.assertEqual(c.delete(f"{BASE}/motivos/{self.motivos[SOPORTE].pk}/").status_code, 405)
        # no se puede forzar estado/área/prioridad por el alta ni por PATCH
        r = c.post(TICKETS, {"financiador": self.fin.pk, "motivo": self.motivos[SOPORTE].pk, "descripcion": "x",
                             "estado": "solucionado", "prioridad": "alta", "area": self.areas["Compras"].pk}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual((r.data["estado"], r.data["prioridad"], r.data["area"]["nombre"]), ("recibido", "normal", AREA_SOPORTE))
        # Admin: solo lectura
        peticion = RequestFactory().get("/")
        peticion.user = Usuario.objects.create_superuser("su@example.test", "x", nombre="Su")
        for modelo in (EventoTicket, Ticket, AreaTicketera, MotivoTicket):
            ma = django_admin.site._registry[modelo]
            self.assertEqual((ma.has_add_permission(peticion), ma.has_change_permission(peticion, None),
                              ma.has_delete_permission(peticion, None)), (False, False, False), modelo)
        self.assertNotIn(ComentarioTicket, django_admin.site._registry)
        self.assertNotIn(AdjuntoTicket, django_admin.site._registry)


class NumeroTests(ApiBase, TestCase):
    """S2: secuencial por organización, único a nivel de base."""

    def test_secuencia_por_organizacion_y_formato(self):
        a = self.ticket()
        b = self.ticket()
        propio = motor.crear(financiador=self.otra, usuario=self.ajeno,
                             motivo=MotivoTicket.objects.get(financiador=self.otra, nombre=SOPORTE), descripcion="x")
        self.assertEqual((a.codigo, b.codigo, propio.codigo), ("T-00001", "T-00002", "T-00001"))
        ContadorTicket.objects.filter(financiador=self.fin).update(ultimo=99999)
        self.assertEqual(self.ticket().codigo, "T-100000")

    def test_unico_en_la_base_y_un_solo_dueno(self):
        a = self.ticket()
        datos = dict(financiador=self.fin, tipo_solicitante=a.tipo_solicitante, motivo=a.motivo, area=a.area,
                     descripcion="x", solicitante_nombre="x", creado_por=self.solicitante)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Ticket.objects.create(numero=a.numero, **datos)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Ticket.objects.create(numero=50, financiador=None, **{k: v for k, v in datos.items() if k != "financiador"})
        with self.assertRaises(IntegrityError), transaction.atomic():
            ContadorTicket.objects.create(financiador=self.fin)  # ya existe

    def test_alta_rechazada_no_consume_numero(self):
        self.ticket()
        malos = [{"motivo": self.motivos[SOPORTE].pk, "descripcion": ""},
                 {"motivo": self.motivos["Reclamo de pago / retenciones"].pk, "descripcion": "x"}]
        for cuerpo in malos:
            r = self.cliente(self.solicitante).post(TICKETS, {"financiador": self.fin.pk, **cuerpo}, format="json")
            self.assertEqual(r.status_code, 400)
        self.assertEqual(self.ticket().codigo, "T-00002")

    def test_busqueda_por_codigo(self):
        t = self.ticket()
        for _ in range(12):
            self.ticket()
        f = f"{TICKETS}?financiador={self.fin.pk}&vista=mios&search="
        c = self.cliente(self.solicitante)
        for q, esperado in (("T-00012", {"T-00012"}), ("12", {"T-00012"}), ("t-12", {"T-00012"}), ("1", {"T-00001"})):
            with self.subTest(q=q):
                codigos = {x["codigo"] for x in c.get(f + q).data["results"]}
                self.assertTrue(esperado <= codigos, (q, codigos))
        self.assertEqual(t.codigo, "T-00001")


@skipUnless(connection.vendor == "postgresql", "Requiere bloqueos reales de PostgreSQL.")
class ConcurrenciaTests(TransactionTestCase):
    """Ítem 4: conexiones separadas; el candado por ticket serializa las transiciones."""

    HILOS = 6

    def setUp(self):
        self.fin = Financiador.objects.create(nombre="Obra social verificación", tipo="obra_social")
        self.admin = Usuario.objects.create_user("verif-admin@example.test", "x", nombre="Admin")
        MembresiaFinanciador.objects.create(financiador=self.fin, usuario=self.admin, rol="admin")
        for orden, (codigo, nombre) in enumerate((("afiliado", "Afiliado"), ("prestador", "Prestador"), ("otro", "Otro"),
                                                  ("personal_interno", "Personal interno")), 1):
            TipoSolicitante.objects.get_or_create(codigo=codigo, defaults={"nombre": nombre, "orden": orden})
        catalogo.asegurar_catalogo(self.fin)
        self.motivo = MotivoTicket.objects.get(financiador=self.fin, nombre=SOPORTE)

    def _en_paralelo(self, funcion, n):
        barrera = Barrier(n)

        def correr(i):
            try:
                barrera.wait(timeout=10)
                return funcion(i)
            except Exception as error:  # noqa: BLE001
                return error
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=n) as pool:
            return [f.result(timeout=60) for f in [pool.submit(correr, i) for i in range(n)]]

    def test_conexiones_distintas_y_numeros_unicos(self):
        conexiones = self._en_paralelo(lambda i: connection.connection.get_backend_pid(), self.HILOS)
        self.assertGreater(len(set(conexiones)), 1)
        resultados = self._en_paralelo(lambda i: motor.crear(
            financiador=self.fin, usuario=self.admin, motivo=self.motivo, descripcion="Alta").numero, self.HILOS)
        self.assertEqual(sorted(resultados), list(range(1, self.HILOS + 1)), resultados)

    def test_dos_tomar_simultaneos_solo_uno_gana(self):
        ticket = motor.crear(financiador=self.fin, usuario=self.admin, motivo=self.motivo, descripcion="x")
        resultados = self._en_paralelo(lambda i: motor.tomar(ticket, self.admin), 4)
        errores = [r for r in resultados if isinstance(r, motor.ErrorTicket)]
        self.assertEqual((len(errores), len(resultados) - len(errores)), (3, 1), resultados)
        self.assertEqual(EventoTicket.objects.filter(ticket=ticket, tipo="cambio_estado").count(), 1)

    def test_dos_solucionar_simultaneos_dejan_un_cierre(self):
        ticket = motor.crear(financiador=self.fin, usuario=self.admin, motivo=self.motivo, descripcion="x")
        resultados = self._en_paralelo(lambda i: motor.solucionar(ticket, self.admin, f"Cierre {i}"), 4)
        self.assertEqual(sum(isinstance(r, motor.ErrorTicket) for r in resultados), 3, resultados)
        self.assertEqual(ComentarioTicket.objects.filter(ticket=ticket).count(), 1)
        self.assertEqual(EventoTicket.objects.filter(ticket=ticket, tipo="cambio_estado").count(), 1)

    def test_comentar_y_solucionar_a_la_vez_no_comenta_un_ticket_cerrado(self):
        ticket = motor.crear(financiador=self.fin, usuario=self.admin, motivo=self.motivo, descripcion="x")
        otro = Usuario.objects.create_user("verif-op@example.test", "x", nombre="Op")
        MembresiaFinanciador.objects.create(financiador=self.fin, usuario=otro, rol="admin")

        def accion(i):
            if i % 2:
                return motor.solucionar(ticket, self.admin, "Cierre")
            return motor.comentar(ticket, otro, f"Comentario {i}")

        self._en_paralelo(accion, 6)
        cierre = EventoTicket.objects.filter(ticket=ticket, tipo="cambio_estado", estado_nuevo="solucionado").get()
        posteriores = ComentarioTicket.objects.filter(ticket=ticket, creado__gt=cierre.creado).count()
        self.assertEqual(posteriores, 0)


class CatalogoTests(ApiBase, TestCase):
    """S3, S27: carga inicial idempotente y reglas de catálogo."""

    def test_catalogo_inicial_exacto_y_idempotente(self):
        areas = set(AreaTicketera.objects.filter(financiador=self.fin).values_list("nombre", flat=True))
        self.assertEqual(areas, {"Mesa de entradas", "Tesorería", "Liquidaciones", "Autorizaciones", "Auditoría médica", "Compras",
                                 "Atención al afiliado", "Beneficiarios / Padrón", "Informática", "Soporte PLEXO"})
        esperado = {
            "Reclamo de pago / retenciones": ({"prestador"}, "Tesorería"),
            "Enviar facturas o documentación para cobrar": ({"prestador"}, "Liquidaciones"),
            "Pedir una autorización": ({"afiliado", "prestador"}, "Autorizaciones"),
            "Paciente internado / novedades de internación": ({"prestador"}, "Auditoría médica"),
            "Medicamentos de alto costo e insumos": ({"prestador", "afiliado"}, "Auditoría médica"),
            "Consulta de cobertura": ({"afiliado"}, "Atención al afiliado"),
            "No figuro en el padrón / alta / datos personales": ({"afiliado"}, "Beneficiarios / Padrón"),
            "Quiero ser prestador / afiliado": ({"otro"}, "Mesa de entradas"),
            "No puedo entrar / me falta un acceso en PLEXO": ({"personal_interno"}, "Informática"),
            "Problema con el sistema PLEXO": ({"afiliado", "prestador", "otro", "personal_interno"}, "Soporte PLEXO"),
            "Otros": ({"afiliado", "prestador", "otro", "personal_interno"}, "Mesa de entradas"),
        }
        real = {m.nombre: ({t.codigo for t in m.tipos.all()}, m.area_destino.nombre)
                for m in MotivoTicket.objects.filter(financiador=self.fin)}
        self.assertEqual(real, esperado)
        self.assertEqual(MotivoTicket.objects.filter(financiador=self.fin, es_otros=True).count(), 1)
        self.assertEqual(AreaTicketera.objects.filter(financiador=self.fin, es_mesa_entradas=True).get().nombre, "Mesa de entradas")
        self.assertFalse(catalogo.asegurar_catalogo(self.fin))
        self.assertEqual(MotivoTicket.objects.filter(financiador=self.fin).count(), 11)
        self.assertEqual(self.cliente("admin").get(f"{BASE}/contexto/?financiador={self.fin.pk}").status_code, 200)
        self.assertEqual(MotivoTicket.objects.filter(financiador=self.fin).count(), 11)

    def test_catalogo_nuevo_organizacion_solo_en_el_primer_uso(self):
        nueva = Financiador.objects.create(nombre="Obra social nueva", tipo="obra_social")
        admin = self.usuario("adminnueva", "admin", fin=nueva)
        self.assertFalse(AreaTicketera.objects.filter(financiador=nueva).exists())
        r = self.cliente(admin).get(f"{BASE}/contexto/?financiador={nueva.pk}")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.data["motivos"]), 11)
        self.assertEqual(len(r.data["areas"]), 10)

    def test_reglas_de_desactivacion(self):
        admin = self.cliente("admin")
        mesa, otros = self.areas["Mesa de entradas"], self.motivos[OTROS]
        self.assertEqual(admin.patch(f"{BASE}/areas/{mesa.pk}/", {"activa": False}, format="json").status_code, 400)
        self.assertEqual(admin.patch(f"{BASE}/motivos/{otros.pk}/", {"activo": False}, format="json").status_code, 400)
        self.assertEqual(admin.patch(f"{BASE}/motivos/{otros.pk}/", {"area_destino": self.areas["Compras"].pk}, format="json").status_code, 400)
        tes = self.areas["Tesorería"]
        self.assertEqual(admin.patch(f"{BASE}/areas/{tes.pk}/", {"activa": False}, format="json").status_code, 400)  # destino de motivos
        rec = self.motivos["Reclamo de pago / retenciones"]
        ticket = motor.crear(financiador=self.fin, usuario=self.usuarios["admin"], motivo=rec, descripcion="Reclamo",
                             tipo_solicitante=self.tipos["prestador"], canal="telefono", solicitante_nombre="Clínica X")
        self.assertEqual(admin.patch(f"{BASE}/motivos/{rec.pk}/", {"activo": False}, format="json").status_code, 200)
        # con tickets sin solucionar no se desactiva el área, aunque el motivo ya esté inactivo
        self.assertEqual(admin.patch(f"{BASE}/areas/{tes.pk}/", {"activa": False}, format="json").status_code, 400)
        admin.post(f"{TICKETS}{ticket.pk}/solucionar/", {"texto": "ok"}, format="json")
        self.assertEqual(admin.patch(f"{BASE}/areas/{tes.pk}/", {"activa": False}, format="json").status_code, 200)
        # desactivar no toca tickets existentes
        t = Ticket.objects.get(pk=ticket.pk)
        self.assertEqual((t.estado, t.area_id, t.motivo_id), ("solucionado", tes.pk, rec.pk))
        # motivo inactivo: no aparece en el contexto ni admite altas nuevas
        ctx = self.cliente("miembro").get(f"{BASE}/contexto/?financiador={self.fin.pk}").data
        self.assertNotIn(rec.pk, [m["id"] for m in ctx["motivos"]])
        self.assertNotIn(tes.pk, [a["id"] for a in ctx["areas"]])
        r = self.cliente("admin").post(TICKETS, {"financiador": self.fin.pk, "motivo": rec.pk, "descripcion": "x",
                                                 "tipo_solicitante": self.tipos["prestador"].pk, "canal": "papel",
                                                 "solicitante_nombre": "Z"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_motivo_activo_no_puede_apuntar_a_area_inactiva_ni_reactivarse_asi(self):
        admin = self.cliente("admin")
        compras = self.areas["Compras"]
        self.assertEqual(admin.patch(f"{BASE}/areas/{compras.pk}/", {"activa": False}, format="json").status_code, 200)
        r = admin.post(f"{BASE}/motivos/", {"financiador": self.fin.pk, "nombre": "Pedido de compra", "area_destino": compras.pk,
                                           "tipos": [self.tipos["personal_interno"].pk]}, format="json")
        self.assertEqual(r.status_code, 400)
        r = admin.post(f"{BASE}/motivos/", {"financiador": self.fin.pk, "nombre": "Pedido de compra",
                                           "area_destino": self.areas["Informática"].pk, "tipos": []}, format="json")
        self.assertEqual(r.status_code, 400)
        r = admin.post(f"{BASE}/motivos/", {"financiador": self.fin.pk, "nombre": "otros",
                                           "area_destino": self.areas["Informática"].pk,
                                           "tipos": [self.tipos["afiliado"].pk]}, format="json")
        self.assertEqual(r.status_code, 400)  # nombre repetido sin distinguir mayúsculas
        r = admin.post(f"{BASE}/areas/", {"financiador": self.fin.pk, "nombre": "  compras "}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_ruteo_motivo_a_area_en_el_alta(self):
        r = self.cliente(self.solicitante).post(TICKETS, {"financiador": self.fin.pk, "motivo": self.motivos[SOPORTE].pk,
                                                           "descripcion": "x"}, format="json")
        self.assertEqual((r.status_code, r.data["area"]["nombre"], r.data["estado"], r.data["codigo"]), (201, AREA_SOPORTE, "recibido", "T-00001"))
        # motivo que el tipo de solicitante no ve
        r = self.cliente(self.solicitante).post(TICKETS, {"financiador": self.fin.pk, "motivo": self.motivos["Consulta de cobertura"].pk,
                                                           "descripcion": "x"}, format="json")
        self.assertEqual(r.status_code, 400)
        # carga por terceros: mesa puede, y el tipo debe corresponder al motivo
        mesa = self.cliente("mesa")
        cuerpo = {"financiador": self.fin.pk, "motivo": self.motivos["Consulta de cobertura"].pk, "descripcion": "x",
                  "tipo_solicitante": self.tipos["afiliado"].pk, "canal": "papel", "solicitante_nombre": "Ana"}
        r = mesa.post(TICKETS, cuerpo, format="json")
        self.assertEqual((r.status_code, r.data["area"]["nombre"], r.data["canal"], r.data["solicitante_nombre"]),
                         (201, "Atención al afiliado", "papel", "Ana"))
        self.assertEqual(r.data["creado_por"]["id"], self.usuarios["mesa"].pk)
        self.assertEqual(mesa.post(TICKETS, {**cuerpo, "tipo_solicitante": self.tipos["prestador"].pk}, format="json").status_code, 400)
        self.assertEqual(mesa.post(TICKETS, {**cuerpo, "solicitante_nombre": ""}, format="json").status_code, 400)
        self.assertEqual(mesa.post(TICKETS, {**cuerpo, "canal": "fax"}, format="json").status_code, 400)
        # el operador común no carga por terceros
        self.assertEqual(self.cliente("operador").post(TICKETS, cuerpo, format="json").status_code, 403)
        # alta propia con otro tipo
        self.assertEqual(self.cliente(self.solicitante).post(
            TICKETS, {**cuerpo, "canal": "web"}, format="json").status_code, 400)


class AdjuntosTests(ApiBase, TestCase):
    """S10, S28: límites, tipos, descarga solo por Django."""

    def alta(self, archivos, rol="miembro"):
        return self.cliente(rol).post(TICKETS, {"financiador": self.fin.pk, "motivo": self.motivos[SOPORTE].pk,
                                                "descripcion": "Con adjunto", "archivos": archivos}, format="multipart")

    def test_limite_por_envio_en_alta_y_comentario(self):
        r = self.alta([pdf(f"a{i}.pdf") for i in range(6)])
        self.assertEqual((r.status_code, r.data), (400, {"detail": "Podés adjuntar hasta 5 archivos por envío."}))
        self.assertEqual(self.archivos_guardados(), [])
        self.assertEqual(self.alta([pdf(f"a{i}.pdf") for i in range(5)]).status_code, 201)
        ticket = Ticket.objects.get()
        r = self.cliente("operador").post(f"{TICKETS}{ticket.pk}/comentarios/",
                                          {"texto": "x", "archivos": [pdf(f"b{i}.pdf") for i in range(6)]}, format="multipart")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(len(self.archivos_guardados()), 5)

    def test_un_archivo_invalido_entre_validos_no_guarda_ninguno(self):
        r = self.alta([pdf("bueno.pdf"), pdf("malo.pdf", b"no soy pdf"), pdf("otro.pdf")])
        self.assertEqual(r.status_code, 400)
        self.assertEqual((self.archivos_guardados(), Ticket.objects.count(), AdjuntoTicket.objects.count()), ([], 0, 0))

    def test_regla_de_negocio_rechazada_no_deja_archivos_huerfanos(self):
        ticket = self.ticket(estado="solucionado")
        r = self.cliente("admin").post(f"{TICKETS}{ticket.pk}/comentarios/", {"texto": "x", "archivos": [pdf()]}, format="multipart")
        self.assertEqual(r.status_code, 400)
        r = self.cliente("admin").post(f"{TICKETS}{self.ticket().pk}/pedir-dato/", {"texto": "x", "archivos": [pdf()]}, format="multipart")
        self.assertEqual(r.status_code, 400)  # recibido: no se puede pedir dato
        self.assertEqual(self.archivos_guardados(), [])
        r = self.cliente("miembro").post(TICKETS, {"financiador": self.fin.pk, "motivo": self.motivos[SOPORTE].pk,
                                                   "descripcion": "", "archivos": [pdf()]}, format="multipart")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.archivos_guardados(), [])

    def test_extensiones_y_firmas(self):
        casos = [
            (pdf("MAYUS.PDF"), 201),
            (pdf("foto.JPG", b"\xff\xd8\xff\xe0" + b"0" * 16, "image/jpeg"), 201),
            (pdf("foto.webp", b"RIFF" + b"0" * 4 + b"WEBP" + b"0" * 8, "image/webp"), 201),
            (pdf("sin_extension", PDF), 400),
            (pdf("x.pdf.exe", PDF), 400),
            (pdf("x.svg", b"<svg/>", "image/svg+xml"), 400),
            (pdf("x.html", b"<html></html>", "text/html"), 400),
            (pdf("x.txt", b"hola", "text/plain"), 400),
            (pdf("x.jpg", PNG, "image/png"), 400),
        ]
        for archivo, esperado in casos:
            with self.subTest(archivo=archivo.name):
                self.assertEqual(self.alta([archivo]).status_code, esperado)

    @override_settings(TICKETERA_ADJUNTO_TIPOS=("pdf",), TICKETERA_ADJUNTO_MAX_BYTES=100)
    def test_configuracion_por_ajustes(self):
        r = self.alta([pdf("foto.png", PNG, "image/png")])
        self.assertEqual((r.status_code, r.data), (400, {"detail": "El archivo «foto.png» no es de un tipo permitido (PDF)."}))
        r = self.alta([pdf("grande.pdf", PDF + b"0" * 100)])
        self.assertEqual((r.status_code, r.data), (400, {"detail": "El archivo «grande.pdf» supera el máximo de 100 bytes."}))
        self.assertEqual(self.alta([pdf("justo.pdf", PDF + b"0" * (100 - len(PDF)))]).status_code, 201)
        ctx = self.cliente("miembro").get(f"{BASE}/contexto/?financiador={self.fin.pk}").data
        self.assertEqual(ctx["adjuntos"], {"max_bytes": 100, "extensiones": ["pdf"], "max_por_envio": 5})

    def test_descarga_solo_para_quien_ve_el_ticket_y_siempre_como_adjunto(self):
        r = self.alta([pdf("constancia.pdf")], rol="miembro")
        adj = r.data["adjuntos"][0]["id"]
        url = f"{BASE}/adjuntos/{adj}/descargar/"
        propio = self.cliente("miembro").get(url)
        self.assertEqual(propio.status_code, 200)
        self.assertIn("attachment", propio["Content-Disposition"])
        self.assertEqual(b"".join(propio.streaming_content), PDF)
        self.assertEqual(self.cliente("operador").get(url).status_code, 200)  # integra Soporte PLEXO
        self.assertEqual(self.cliente("mesa").get(url).status_code, 404)  # otra área
        self.assertEqual(self.cliente("auditor").get(url).status_code, 200)  # integra Soporte PLEXO: mira sin actuar
        for ajeno in (self.informatica, self.ajeno, self.solicitante):
            with self.subTest(ajeno=str(ajeno)):
                self.assertEqual(self.cliente(ajeno).get(url).status_code, 404)
        self.assertEqual(self.cliente("admin").get(url).status_code, 200)
        self.assertEqual(self.cliente("superusuario").get(url).status_code, 200)
        self.assertEqual(self.cliente("admin").post(url, {}).status_code, 405)

    def test_la_ruta_no_se_sirve_por_media(self):
        r = self.alta([pdf("constancia.pdf")])
        ruta = AdjuntoTicket.objects.get(pk=r.data["adjuntos"][0]["id"]).ruta
        for cliente in (APIClient(), self.cliente("admin")):
            self.assertNotEqual(cliente.get(f"/media/{ruta}").status_code, 200)

    def test_nombre_con_ruta_se_sanea(self):
        r = self.alta([pdf("../../etc/passwd.pdf")])
        self.assertEqual(r.status_code, 201)
        adj = AdjuntoTicket.objects.get()
        self.assertEqual(adj.nombre, "passwd.pdf")
        self.assertTrue(adj.ruta.startswith(f"uploads/ticketera/{self.fin.pk}/"))
        self.assertNotIn("..", adj.ruta)


class ValidadorCompartidoTests(TestCase):
    """Ítem 3: `_validar_archivo_clinico` conserva comportamiento y mensajes del baseline (812678a9)."""

    def validar(self, nombre, contenido, content_type):
        from apps.common import _validar_archivo_clinico
        return _validar_archivo_clinico(SimpleUploadedFile(nombre, contenido, content_type=content_type), nombre)

    def test_aceptados_devuelven_la_misma_tupla(self):
        self.assertEqual(self.validar("a.pdf", PDF, "application/pdf"), ("application/pdf", ".pdf", len(PDF)))
        self.assertEqual(self.validar("a.PNG", PNG, "image/png"), ("image/png", ".png", len(PNG)))
        self.assertEqual(self.validar("nota.txt", b"hola", "text/plain"), ("text/plain", ".txt", 4))
        self.assertEqual(self.validar("sinext", PDF, "application/pdf"), ("application/pdf", ".pdf", len(PDF)))
        self.assertEqual(self.validar("a.pdf", PDF, "application/pdf; charset=binary")[0], "application/pdf")

    def test_rechazos_con_los_mensajes_del_baseline(self):
        casos = [
            (("a.pdf", b"", "application/pdf"), "El archivo esta vacio."),
            (("a.zip", b"PK", "application/zip"), "Tipo de archivo no permitido para adjuntos clinicos."),
            (("a.exe", b"MZ", ""), "Tipo de archivo no permitido para adjuntos clinicos."),
            (("a.png", PDF, "application/pdf"), "La extension no coincide con el tipo de archivo declarado."),
            (("a.pdf", b"no es pdf", "application/pdf"), "El contenido del archivo no coincide con el tipo declarado."),
            (("a.txt", b"\x00\x01\x02binario", "text/plain"), "El contenido del archivo no coincide con el tipo declarado."),
        ]
        for argumentos, mensaje in casos:
            with self.subTest(mensaje=mensaje, archivo=argumentos[0]):
                r = self.validar(*argumentos)
                self.assertEqual((r.status_code, r.data), (400, {"detail": mensaje}))

    def test_limite_de_tamano_y_su_mensaje(self):
        with override_settings(ARCHIVO_CLINICO_MAX_BYTES=2 * 1024 * 1024):
            r = self.validar("a.pdf", PDF + b"0" * (2 * 1024 * 1024), "application/pdf")
            self.assertEqual((r.status_code, r.data), (400, {"detail": "El archivo supera el maximo permitido de 2 MB."}))
            self.assertEqual(self.validar("a.pdf", PDF + b"0" * 100, "application/pdf")[2], len(PDF) + 100)
        # exactamente en el límite se acepta
        with override_settings(ARCHIVO_CLINICO_MAX_BYTES=len(PDF)):
            self.assertEqual(self.validar("a.pdf", PDF, "application/pdf")[2], len(PDF))


class ContratoYListadoTests(ApiBase, TestCase):
    """S6, S11, S29: orden, filtros, fechas, actualización y cabeceras de descarga."""

    def test_orden_filtros_y_fechas_del_listado(self):
        import datetime

        from django.utils import timezone
        normal = self.ticket()
        alta = self.ticket()
        self.cliente("referente").post(f"{TICKETS}{alta.pk}/prioridad/", {"prioridad": "alta"}, format="json")
        vieja = self.ticket(estado="solucionado")
        Ticket.objects.filter(pk=vieja.pk).update(creado=timezone.now() - datetime.timedelta(days=10))
        url = f"{TICKETS}?financiador={self.fin.pk}&vista=bandeja"
        c = self.cliente("admin")
        ids = lambda q="": [t["id"] for t in c.get(url + q).data["results"]]  # noqa: E731
        orden = ids()
        self.assertEqual(orden[0], alta.pk)
        self.assertEqual(set(ids("&estado=solucionado")), {vieja.pk})
        self.assertEqual(set(ids("&prioridad=alta")), {alta.pk})
        hoy = timezone.localdate().isoformat()
        self.assertEqual(set(ids(f"&desde={hoy}&hasta={hoy}")), {normal.pk, alta.pk})
        ayer = (timezone.localdate() - datetime.timedelta(days=1)).isoformat()
        self.assertEqual(set(ids(f"&hasta={ayer}")), {vieja.pk})
        self.assertEqual(set(ids(f"&area={self.areas[AREA_SOPORTE].pk}&motivo={self.motivos[SOPORTE].pk}")), {normal.pk, alta.pk, vieja.pk})
        self.assertEqual(ids(f"&area={self.areas['Compras'].pk}"), [])
        r = c.get(url + "&page_size=1")
        self.assertEqual((len(r.data["results"]), r.data["count"]), (1, 3))
        self.assertEqual(set(r.data["results"][0]), {"id", "codigo", "estado", "estado_etiqueta", "prioridad", "motivo", "area",
                                                    "tipo_solicitante", "solicitante_nombre", "canal", "creado", "actualizado",
                                                    "cerrado", "tomado_por", "tomado_en", "en_area_desde"})

    def test_comentar_actualiza_la_fecha_de_ultima_actualizacion_y_cerrar_fija_cerrado(self):
        ticket = self.ticket()
        antes = Ticket.objects.get(pk=ticket.pk).actualizado
        self.cliente("operador").post(f"{TICKETS}{ticket.pk}/comentarios/", {"texto": "hola"}, format="json")
        self.assertGreater(Ticket.objects.get(pk=ticket.pk).actualizado, antes)
        self.assertIsNone(Ticket.objects.get(pk=ticket.pk).cerrado)
        r = self.cliente("operador").post(f"{TICKETS}{ticket.pk}/solucionar/", {"texto": "ok"}, format="json")
        self.assertIsNotNone(r.data["cerrado"])
        self.assertEqual(r.data["comentarios"][-1]["texto"], "ok")

    def test_descarga_con_cabeceras_seguras(self):
        r = self.cliente("miembro").post(TICKETS, {"financiador": self.fin.pk, "motivo": self.motivos[SOPORTE].pk, "descripcion": "x",
                                                   "archivos": [pdf("a.pdf")]}, format="multipart")
        d = self.cliente("miembro").get(f"{BASE}/adjuntos/{r.data['adjuntos'][0]['id']}/descargar/")
        self.assertEqual(d.status_code, 200)
        self.assertEqual(d["X-Content-Type-Options"], "nosniff")
        self.assertIn("no-store", d["Cache-Control"])
        self.assertEqual(d["Content-Type"], "application/pdf")

    def test_contexto_y_detalle_tienen_las_claves_del_contrato(self):
        c = self.cliente("operador").get(f"{BASE}/contexto/?financiador={self.fin.pk}").data
        self.assertEqual(set(c), {"organizacion", "permisos", "tipos_solicitante", "motivos", "areas", "canales", "estados",
                                  "prioridades", "adjuntos"})
        self.assertEqual(set(c["permisos"]), {"configurar", "cargar_por_terceros", "ve_todas_las_areas", "areas"})
        self.assertEqual(c["permisos"]["areas"], [{"id": self.areas[AREA_SOPORTE].pk, "nombre": AREA_SOPORTE, "referente": False,
                                                   "puede_operar": True}])
        self.assertEqual({m["nombre"] for m in c["motivos"]} >= {OTROS}, True)
        ticket = self.ticket()
        d = detalle(self.cliente("admin"), ticket).data
        self.assertEqual(set(d["acciones"]), {"tomar", "comentar", "comentar_interno", "pedir_dato", "solucionar", "derivar",
                                              "marcar_prioridad"})
        self.assertEqual({k for k in d} >= {"descripcion", "creado_por", "solicitante_identificacion", "solicitante_contacto",
                                            "comentarios", "adjuntos", "historial", "acciones"}, True)

    def test_el_solicitante_con_membresia_de_solo_lectura_ve_su_ticket_y_no_los_ajenos(self):
        propio = self.ticket(creador=self.solicitante)
        ajeno = self.ticket(creador=self.usuarios["miembro"])
        c = self.cliente(self.solicitante)
        self.assertEqual(detalle(c, propio).status_code, 200)
        self.assertEqual(detalle(c, ajeno).status_code, 404)
        mios = c.get(f"{TICKETS}?financiador={self.fin.pk}&vista=mios").data["results"]
        self.assertEqual([t["id"] for t in mios], [propio.pk])
        self.assertEqual(c.get(f"{TICKETS}?financiador={self.fin.pk}&vista=bandeja").data["results"], [])
