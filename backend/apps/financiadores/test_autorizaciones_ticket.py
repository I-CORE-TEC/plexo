"""Solicitudes cargadas por Mesa de Entradas desde un ticket, sin prestador definido (#384)."""
import json
from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.accounts.models import Usuario
from apps.auditoria.models import AccesoClinico
from apps.ticketera import catalogo, motor
from apps.ticketera.models import AreaTicketera, IntegranteArea, MotivoTicket, Ticket, TipoSolicitante
from . import models as m
from .test_autorizaciones import AutorizacionSetup

PDF = b"%PDF-1.4\nDocumento totalmente ficticio\n%%EOF"
ESTATICOS = {"staticfiles": settings.STORAGES["staticfiles"]}
ALMACENAMIENTOS = {**ESTATICOS, **{alias: {"BACKEND": "django.core.files.storage.InMemoryStorage"}
                                   for alias in ("default", "prescripciones")}}


def pdf(nombre="indicacion.pdf"):
    return SimpleUploadedFile(nombre, PDF, content_type="application/pdf")


@override_settings(STORAGES=ALMACENAMIENTOS)
class TicketAutorizacionTests(AutorizacionSetup, APITestCase):
    def setUp(self):
        super().setUp()
        catalogo.asegurar_catalogo(self.financiador)
        self.mesa_area = AreaTicketera.objects.get(financiador=self.financiador, es_mesa_entradas=True)
        self.mesa = self.miembro("mesa", "operador", area=self.mesa_area)
        motivo = MotivoTicket.objects.get(financiador=self.financiador, nombre="Pedir una autorización")
        self.ticket = motor.crear(financiador=self.financiador, usuario=self.mesa, motivo=motivo,
                                  descripcion="El afiliado pide una autorización", canal=Ticket.Canal.PAPEL,
                                  tipo_solicitante=TipoSolicitante.objects.get(codigo=TipoSolicitante.AFILIADO),
                                  solicitante_nombre="Afiliado ficticio", solicitante_identificacion="30111222")
        self.otra_comun = m.PrestacionComun.objects.create(codigo="RMN", nombre="Resonancia", categoria="imagenes")
        self.nueva_regla(prestacion=self.otra_comun, requiere_autorizacion=True)
        self.base = f"{self.url}?financiador={self.financiador.pk}"

    def miembro(self, nombre, rol, area=None, **extra):
        usuario = Usuario.objects.create_user(f"{nombre}@ticket.local", "x", nombre=nombre.capitalize())
        m.MembresiaFinanciador.objects.create(financiador=self.financiador, usuario=usuario, rol=rol, **extra)
        if area:
            IntegranteArea.objects.create(area=area, usuario=usuario)
        return usuario

    def datos(self, **cambios):
        datos = {
            "ticket": self.ticket.pk, "afiliado": self.afiliado.pk, "tipo_pedido": "ambulatoria",
            "fecha_solicitud": str(self.hoy), "medico_solicitante": "Dra. Ficticia Pérez", "matricula": "MN 12345",
            "diagnostico_cie10": "M54.5", "justificacion": "Pedido presentado en Mesa de Entradas",
            "prestaciones": json.dumps([{"comun": self.comun.pk, "cantidad": 2}, {"comun": self.otra_comun.pk, "cantidad": 1}]),
            "clave": str(uuid4()),
        }
        datos.update(cambios)
        return {k: v for k, v in datos.items() if v is not None}

    def crear(self, usuario=None, **cambios):
        self.client.force_authenticate(usuario or self.mesa)
        return self.client.post(f"{self.url}desde-ticket/?financiador={self.financiador.pk}",
                                self.datos(**cambios), format="multipart")

    def panel(self, usuario=None):
        self.client.force_authenticate(usuario or self.mesa)
        return self.client.get(f"{self.url}ticket/?financiador={self.financiador.pk}&ticket={self.ticket.pk}")

    def test_desde_ticket_crea_solicitudes_sin_prestador_en_la_bandeja(self):
        respuesta = self.crear(indicacion_medica=pdf())
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        pedido = m.PedidoAutorizacion.objects.get(pk=respuesta.data["pedido"]["id"])
        self.assertEqual((pedido.ticket_id, pedido.tipo, pedido.matricula, pedido.diagnostico_cie10),
                         (self.ticket.pk, "ambulatoria", "MN 12345", "M54.5"))
        solicitudes = list(pedido.solicitudes.order_by("pk"))
        self.assertEqual([(s.origen, s.comun_id, s.cantidad_solicitada, s.estado, s.institucion_id, s.convenio_id)
                          for s in solicitudes],
                         [("ticket", self.comun.pk, 2, "pendiente", None, None),
                          ("ticket", self.otra_comun.pk, 1, "pendiente", None, None)])
        self.assertEqual(list(pedido.adjuntos.values_list("tipo", flat=True)), ["indicacion_medica"])
        self.assertEqual(m.EventoAutorizacion.objects.filter(solicitud__pedido=pedido, accion="solicitar_ticket").count(), 2)
        self.client.force_authenticate(self.operador)
        bandeja = self.client.get(self.base + "&estado=pendiente&origen=ticket")
        self.assertEqual(bandeja.status_code, 200, bandeja.data)
        self.assertEqual(bandeja.data["count"], 2)
        fila = bandeja.data["results"][0]
        self.assertEqual((fila["origen"], fila["institucion_nombre"], fila["ticket_codigo"], fila["tipo_pedido"], fila["sin_prestador"]),
                         ("ticket", None, self.ticket.codigo, "ambulatoria", True))
        detalle = self.client.get(f"{self.url}{fila['id']}/?financiador={self.financiador.pk}")
        self.assertEqual(detalle.status_code, 200, detalle.data)
        self.assertEqual(detalle.data["pedido"]["medico_solicitante"], "Dra. Ficticia Pérez")
        # El diagnóstico es dato clínico: sin designación de Auditoría Médica no se serializa.
        self.assertNotIn("diagnostico_cie10", detalle.data["pedido"])
        self.assertEqual([a["tipo"] for a in detalle.data["pedido"]["adjuntos"]], ["indicacion_medica"])
        ficha = self.client.get(f"/api/financiadores/{self.financiador.pk}/ficha-afiliado-autorizaciones/?afiliado={self.afiliado.pk}")
        self.assertEqual(ficha.status_code, 200, ficha.data)
        self.assertEqual({fila["institucion_nombre"] for fila in ficha.data["results"]}, {None})

    def test_amparo_sin_oficio_o_sin_fecha_limite_no_se_guarda(self):
        limite = str(self.hoy + timedelta(days=2))
        sin_oficio = self.crear(alerta="amparo", amparo_limite=limite)
        sin_fecha = self.crear(alerta="amparo", oficio_amparo=pdf("oficio.pdf"))
        self.assertEqual((sin_oficio.status_code, sin_fecha.status_code), (400, 400))
        self.assertFalse(m.PedidoAutorizacion.objects.exists())
        completo = self.crear(alerta="amparo", amparo_limite=limite, oficio_amparo=pdf("oficio.pdf"))
        self.assertEqual(completo.status_code, 201, completo.data)
        solicitud = m.SolicitudAutorizacion.objects.filter(origen="ticket").first()
        self.assertTrue(solicitud.urgente)
        self.assertEqual(str(solicitud.amparo_limite), limite)
        with self.assertRaises(IntegrityError), transaction.atomic():
            m.PedidoAutorizacion.objects.filter(pk=solicitud.pedido_id).update(amparo_limite=None)

    def test_observada_se_ve_en_el_ticket_y_al_completar_vuelve_al_area(self):
        creada = self.crear()
        self.assertEqual(creada.status_code, 201, creada.data)
        solicitud = m.SolicitudAutorizacion.objects.filter(origen="ticket").order_by("pk").first()
        self.client.force_authenticate(self.operador)
        observada = self.client.post(f"{self.url}{solicitud.pk}/resolver/?financiador={self.financiador.pk}",
            {"revision": 1, "decision": "observar", "motivo": "Falta la indicación médica firmada", "clave": str(uuid4())}, format="json")
        self.assertEqual(observada.status_code, 200, observada.data)
        panel = self.panel()
        self.assertEqual(panel.status_code, 200, panel.data)
        fila = next(s for p in panel.data["pedidos"] for s in p["solicitudes"] if s["id"] == solicitud.pk)
        self.assertEqual((fila["estado"], fila["observacion"], fila["puede_reenviar"]),
                         ("observada", "Falta la indicación médica firmada", True))
        self.assertNotIn("diagnostico_cie10", panel.data["pedidos"][0])
        self.client.force_authenticate(self.mesa)
        adjunto = self.client.post(f"{self.url}{solicitud.pk}/adjuntos/?financiador={self.financiador.pk}",
                                   {"tipo": "indicacion_medica", "archivo": pdf()}, format="multipart")
        self.assertEqual(adjunto.status_code, 201, adjunto.data)
        reenviada = self.client.post(f"{self.url}{solicitud.pk}/reenviar/?financiador={self.financiador.pk}",
            {"revision": 2, "justificacion": "Se adjuntó la indicación firmada", "clave": str(uuid4())}, format="json")
        self.assertEqual(reenviada.status_code, 200, reenviada.data)
        fila = next(s for p in self.panel().data["pedidos"] for s in p["solicitudes"] if s["id"] == solicitud.pk)
        self.assertEqual((fila["estado"], fila["observacion"], fila["puede_reenviar"]), ("pendiente", "", False))

    def test_sin_prestador_no_se_aprueba(self):
        self.assertEqual(self.crear().status_code, 201)
        solicitud = m.SolicitudAutorizacion.objects.filter(origen="ticket").first()
        self.client.force_authenticate(self.operador)
        aprobada = self.client.post(f"{self.url}{solicitud.pk}/resolver/?financiador={self.financiador.pk}",
                                    self.aprobacion(cantidad_aprobada=1), format="json")
        self.assertEqual(aprobada.status_code, 400)
        self.assertIn("prestador", str(aprobada.data))
        with self.assertRaises(IntegrityError), transaction.atomic():
            m.SolicitudAutorizacion.objects.filter(pk=solicitud.pk).update(
                estado="aprobada", cantidad_aprobada=1, vigencia_desde=self.hoy, vigencia_hasta=self.hoy)

    def test_solo_mesa_de_entradas_o_el_area_del_ticket_crean(self):
        auditor = self.miembro("auditor", "auditor", area=self.mesa_area)
        fuera = self.miembro("fuera", "operador")
        admin = self.miembro("adminfin", "admin")
        ajeno = Usuario.objects.create_user("ajeno@ticket.local", "x")
        self.assertEqual(self.crear(usuario=auditor).status_code, 403)
        # Un ticket que no ve se responde como inexistente, igual que en la Ticketera.
        self.assertEqual(self.crear(usuario=fuera).status_code, 404)
        self.assertEqual(self.crear(usuario=ajeno).status_code, 403)
        self.assertEqual(self.panel(usuario=fuera).status_code, 404)
        self.assertEqual(self.crear(usuario=admin).status_code, 201)
        Ticket.objects.filter(pk=self.ticket.pk).update(estado="solucionado")
        otra = self.crear(prestaciones=json.dumps([{"comun": self.otra_comun.pk, "cantidad": 1}]))
        self.assertEqual(otra.status_code, 400)

    def test_validaciones_del_pedido(self):
        casos = {
            "sin prestaciones": {"prestaciones": "[]"},
            "repetida": {"prestaciones": json.dumps([{"comun": self.comun.pk, "cantidad": 1}] * 2)},
            "cantidad cero": {"prestaciones": json.dumps([{"comun": self.comun.pk, "cantidad": 0}])},
            "tipo": {"tipo_pedido": "estetica"},
            "cie10": {"diagnostico_cie10": "no-es-cie"},
            "futura": {"fecha_solicitud": str(self.hoy + timedelta(days=1))},
            "sin medico": {"medico_solicitante": " "},
            "sin matricula": {"matricula": ""},
            "fecha sin amparo": {"amparo_limite": str(self.hoy)},
            "oficio sin amparo": {"oficio_amparo": pdf("oficio.pdf")},
        }
        for nombre, cambios in casos.items():
            with self.subTest(nombre):
                self.assertEqual(self.crear(**cambios).status_code, 400)
        self.regla.requiere_autorizacion = False
        self.regla.save(update_fields=["requiere_autorizacion"])
        no_requiere = self.crear()
        self.assertEqual(no_requiere.status_code, 400)
        self.assertIn("no requiere autorización", str(no_requiere.data))
        self.assertFalse(m.PedidoAutorizacion.objects.exists())
        otra = m.Financiador.objects.create(nombre="Ajena", tipo="mutual")
        ajeno = m.Afiliado.objects.create(financiador=otra, numero="X", documento="X", nombre="X", desde=self.hoy)
        self.assertEqual(self.crear(afiliado=ajeno.pk).status_code, 404)

    def test_reintento_y_duplicado_abierto(self):
        clave = str(uuid4())
        primera, segunda = self.crear(clave=clave), self.crear(clave=clave)
        self.assertEqual((primera.status_code, segunda.status_code), (201, 201))
        self.assertEqual(primera.data["pedido"]["id"], segunda.data["pedido"]["id"])
        self.assertEqual(m.SolicitudAutorizacion.objects.filter(origen="ticket").count(), 2)
        duplicada = self.crear(prestaciones=json.dumps([{"comun": self.comun.pk, "cantidad": 1}]))
        self.assertEqual(duplicada.status_code, 400)

    def test_adjunto_clinico_solo_con_auditoria_medica(self):
        self.assertEqual(self.crear(indicacion_medica=pdf(), alerta="amparo", amparo_limite=str(self.hoy),
                                    oficio_amparo=pdf("oficio.pdf")).status_code, 201)
        solicitud = m.SolicitudAutorizacion.objects.filter(origen="ticket").first()
        clinico = m.AdjuntoPedidoAutorizacion.objects.get(tipo="indicacion_medica")
        oficio = m.AdjuntoPedidoAutorizacion.objects.get(tipo="oficio_amparo")
        url = f"{self.url}{solicitud.pk}/adjunto/?financiador={self.financiador.pk}&id="
        self.client.force_authenticate(self.operador)
        self.assertEqual(self.client.get(url + str(clinico.pk)).status_code, 403)
        self.assertEqual(self.client.get(url + str(oficio.pk)).status_code, 200)
        self.membresia.auditoria_medica = True
        self.membresia.save(update_fields=["auditoria_medica"])
        descarga = self.client.get(url + str(clinico.pk))
        self.assertEqual(descarga.status_code, 200)
        self.assertEqual(b"".join(descarga.streaming_content), PDF)
        self.assertTrue(AccesoClinico.objects.filter(recurso="adjuntopedidoautorizacion", objeto_id=str(clinico.pk)).exists())

    def test_coherencia_de_origen_en_la_base(self):
        manual = dict(origen="manual", financiador=self.financiador, afiliado=self.afiliado, comun=self.comun,
                      cantidad_solicitada=1, justificacion="x", creado_por=self.operador)
        with self.assertRaises(IntegrityError), transaction.atomic():
            m.SolicitudAutorizacion.objects.create(**manual)  # manual sin institución ni convenio
        with self.assertRaises(IntegrityError), transaction.atomic():
            m.SolicitudAutorizacion.objects.create(**{**manual, "origen": "ticket"})  # ticket sin pedido

    def test_evento_no_copia_datos_clinicos(self):
        self.assertEqual(self.crear().status_code, 201)
        peticion = m.EventoAutorizacion.objects.filter(accion="solicitar_ticket").first().peticion
        texto = json.dumps(peticion, ensure_ascii=False)
        for dato in ("M54.5", "Ficticia", "MN 12345"):
            self.assertNotIn(dato, texto)

    def test_plataforma_y_otro_financiador_no_operan(self):
        self.assertEqual(self.crear().status_code, 201)
        solicitud = m.SolicitudAutorizacion.objects.filter(origen="ticket").first()
        sup = Usuario.objects.create_user("sup@ticket.local", "x", is_superuser=True, is_staff=True)
        q = f"?financiador={self.financiador.pk}"
        self.client.force_authenticate(sup)
        self.assertEqual(self.client.post(f"{self.url}desde-ticket/{q}", self.datos(), format="multipart").status_code, 403)
        self.assertEqual(self.client.post(f"{self.url}{solicitud.pk}/adjuntos/{q}", {"tipo": "documentacion", "archivo": pdf()}, format="multipart").status_code, 403)
        self.assertEqual(self.client.post(f"{self.url}{solicitud.pk}/anular/{q}", {"revision": 1, "motivo": "x", "clave": str(uuid4())}, format="json").status_code, 403)
        otra = m.Financiador.objects.create(nombre="Otra OS", tipo="obra_social")
        ajeno = Usuario.objects.create_user("otroop@ticket.local", "x")
        m.MembresiaFinanciador.objects.create(financiador=otra, usuario=ajeno, rol="admin")
        self.client.force_authenticate(ajeno)
        self.assertEqual(self.client.post(f"{self.url}desde-ticket/?financiador={otra.pk}", self.datos(), format="multipart").status_code, 404)
        self.assertEqual(self.client.get(f"{self.url}ticket/?financiador={otra.pk}&ticket={self.ticket.pk}").status_code, 404)

    def test_adjuntar_reglas(self):
        self.assertEqual(self.crear().status_code, 201)
        solicitud = m.SolicitudAutorizacion.objects.filter(origen="ticket").first()
        url = f"{self.url}{solicitud.pk}/adjuntos/?financiador={self.financiador.pk}"
        fuera = self.miembro("fuera2", "operador")
        self.client.force_authenticate(fuera)
        self.assertIn(self.client.post(url, {"tipo": "documentacion", "archivo": pdf()}, format="multipart").status_code, (403, 404))
        self.client.force_authenticate(self.mesa)
        self.assertEqual(self.client.post(url, {"tipo": "oficio_amparo", "archivo": pdf()}, format="multipart").status_code, 400)
        self.assertEqual(self.client.post(url, {"tipo": "documentacion", "archivo": pdf()}, format="multipart").status_code, 201)
        anulada = self.client.post(f"{self.url}{solicitud.pk}/anular/?financiador={self.financiador.pk}",
                                   {"revision": 1, "motivo": "Pedido duplicado", "clave": str(uuid4())}, format="json")
        self.assertEqual(anulada.status_code, 200, anulada.data)
        self.assertEqual(self.client.post(url, {"tipo": "documentacion", "archivo": pdf()}, format="multipart").status_code, 400)
        # Anulada la abierta, la misma prestación se puede volver a pedir.
        otra = self.crear(prestaciones=json.dumps([{"comun": solicitud.comun_id, "cantidad": 1}]))
        self.assertEqual(otra.status_code, 201, otra.data)

    def test_circuito_entre_areas_no_cierra_aprobada_sin_prestador(self):
        # #383: el cierre aplica el dictamen sin pasar por resolver; también exige prestador.
        self.membresia.auditoria_administrativa = True
        self.membresia.save(update_fields=["auditoria_administrativa"])
        medico = self.miembro("medica", "operador", resuelve_autorizaciones=True, auditoria_medica=True)
        self.assertEqual(self.crear().status_code, 201)
        solicitud = m.SolicitudAutorizacion.objects.filter(origen="ticket").first()

        def post(usuario, accion, **datos):
            self.client.force_authenticate(usuario)
            solicitud.refresh_from_db()
            return self.client.post(f"{self.url}{solicitud.pk}/{accion}/?financiador={self.financiador.pk}",
                                    {"revision": solicitud.revision, "clave": str(uuid4()), **datos}, format="json")

        self.assertEqual(post(self.operador, "derivar", area="medica", motivo="Corresponde a Auditoría Médica",
                         motivo_advertencia="Documentación a completar").status_code, 200)
        dictamen = post(medico, "dictaminar", decision="autorizar", motivo="Pertinente", cantidad_aprobada=1,
                        vigencia_desde=str(self.hoy), vigencia_hasta=str(self.hoy + timedelta(days=30)))
        self.assertEqual(dictamen.status_code, 200, dictamen.data)
        cierre = post(self.operador, "cerrar", motivo="Expediente completo")
        self.assertEqual(cierre.status_code, 400, cierre.data)
        self.assertIn("prestador", str(cierre.data))
        solicitud.refresh_from_db()
        self.assertEqual((solicitud.estado, solicitud.etapa), ("pendiente", "cierre"))

    def test_resolver_rechaza_sin_prestador(self):
        self.assertEqual(self.crear().status_code, 201)
        solicitud = m.SolicitudAutorizacion.objects.filter(origen="ticket").first()
        self.client.force_authenticate(self.operador)
        rechazada = self.client.post(f"{self.url}{solicitud.pk}/resolver/?financiador={self.financiador.pk}",
            {"revision": 1, "decision": "rechazar", "motivo": "Sin cobertura en el plan", "clave": str(uuid4())}, format="json")
        self.assertEqual(rechazada.status_code, 200, rechazada.data)
        self.assertEqual(rechazada.data["estado"], "rechazada")
