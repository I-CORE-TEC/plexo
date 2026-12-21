"""Prestador sugerido, cierre y comprobante de autorización (#387, F3, P3, P4, R13–R16)."""
import json
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from uuid import uuid4

from django.conf import settings
from django.core import mail
from pypdf import PdfReader
from django.test import override_settings
from rest_framework.test import APITestCase

from apps.accounts.models import Usuario
from apps.finanzas.cobros import registrar_politica_cobro
from apps.finanzas.models import Prestacion
from apps.flujos.models import Flujo, Nodo, VersionFlujo
from apps.instituciones.models import Area, Institucion
from apps.ticketera import catalogo, motor
from apps.ticketera.models import AdjuntoTicket, AreaTicketera, ComentarioTicket, IntegranteArea, MotivoTicket, Ticket, TipoSolicitante
from . import models as m
from .test_autorizaciones import AutorizacionSetup

ESTATICOS = {"staticfiles": settings.STORAGES["staticfiles"]}
# #386: el pedido de prueba no trae indicación; seguir con advertencias exige motivo.
MOTIVO_ADVERTENCIA = "Documentación pendiente revisada"
ALMACENAMIENTOS = {**ESTATICOS, **{alias: {"BACKEND": "django.core.files.storage.InMemoryStorage"}
                                   for alias in ("default", "prescripciones")}}


class PrestadorSetup(AutorizacionSetup):
    """Solicitud desde un ticket (sin prestador) y prestadores con convenio, zona y arancel."""

    def setUp(self):
        super().setUp()
        catalogo.asegurar_catalogo(self.financiador)
        mesa_area = AreaTicketera.objects.get(financiador=self.financiador, es_mesa_entradas=True)
        self.mesa = Usuario.objects.create_user("mesa@ticket.local", "x", nombre="Mesa")
        m.MembresiaFinanciador.objects.create(financiador=self.financiador, usuario=self.mesa, rol="operador")
        IntegranteArea.objects.create(area=mesa_area, usuario=self.mesa)
        motivo = MotivoTicket.objects.get(financiador=self.financiador, nombre="Pedir una autorización")
        self.ticket = motor.crear(financiador=self.financiador, usuario=self.mesa, motivo=motivo,
                                  descripcion="El afiliado pide una autorización", canal=Ticket.Canal.PAPEL,
                                  tipo_solicitante=TipoSolicitante.objects.get(codigo=TipoSolicitante.AFILIADO),
                                  solicitante_nombre="Afiliado ficticio", solicitante_identificacion="30111222")
        m.ParametrosAuditoria.objects.update_or_create(financiador=self.financiador, defaults={"zonas": ["Norte", "Sur", "Oeste"]})
        self.afiliado.localidad = "norte"
        self.afiliado.save(update_fields=["localidad"])

    def prestador(self, nombre, importe=None, zona="", convenio=True):
        institucion = Institucion.objects.create(nombre=nombre, direccion=f"Calle Ficticia {len(nombre)}")
        area = Area.objects.create(institucion=institucion, nombre="Consultorios")
        flujo = Flujo.objects.create(institucion=institucion, area=area, titulo="Consultas")
        version = VersionFlujo.objects.create(flujo=flujo, numero=1)
        nodo = Nodo.objects.create(version=version, tipo=Nodo.Tipo.ATENCION, titulo="Consulta")
        prestacion = Prestacion.objects.create(institucion=institucion, nodo=nodo, codigo="CONS", nombre="Consulta")
        m.VinculoPrestacion.objects.create(prestacion=prestacion, comun=self.comun)
        if importe is not None:
            registrar_politica_cobro(prestacion=prestacion, registrado_por=self.admin, cobrar=True,
                                     importe=Decimal(importe), contraparte_nombre="Financiador ficticio")
        if convenio:
            m.Convenio.objects.create(financiador=self.financiador, institucion=institucion, estado="activo",
                                      propuesto_por="plataforma", creado_por=self.admin)
        if zona:
            m.ZonaPrestador.objects.create(financiador=self.financiador, institucion=institucion, zona=zona)
        return institucion

    def solicitud_ticket(self, cantidad=2):
        self.client.force_authenticate(self.mesa)
        respuesta = self.client.post(f"{self.url}desde-ticket/?financiador={self.financiador.pk}", {
            "ticket": self.ticket.pk, "afiliado": self.afiliado.pk, "tipo_pedido": "ambulatoria",
            "fecha_solicitud": str(self.hoy), "medico_solicitante": "Dra. Ficticia Pérez", "matricula": "MN 12345",
            "diagnostico_cie10": "M54.5", "justificacion": "Pedido presentado en Mesa de Entradas",
            "prestaciones": json.dumps([{"comun": self.comun.pk, "cantidad": cantidad}]), "clave": str(uuid4()),
        }, format="multipart")
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        return m.SolicitudAutorizacion.objects.get(pk=respuesta.data["solicitudes"][0]["id"])

    def sugeridos(self, solicitud, usuario=None):
        self.client.force_authenticate(usuario or self.operador)
        return self.client.get(f"{self.url}{solicitud.pk}/prestadores-sugeridos/?financiador={self.financiador.pk}")

    def elegir(self, solicitud, institucion, usuario=None, **datos):
        self.client.force_authenticate(usuario or self.operador)
        solicitud.refresh_from_db()
        cuerpo = {"revision": solicitud.revision, "institucion": institucion.pk, "clave": str(uuid4()), **datos}
        return self.client.post(f"{self.url}{solicitud.pk}/elegir-prestador/?financiador={self.financiador.pk}", cuerpo, format="json")


@override_settings(STORAGES=ALMACENAMIENTOS)
class PrestadorSugeridoTests(PrestadorSetup, APITestCase):
    def test_sugiere_primero_la_zona_del_afiliado_y_despues_por_arancel(self):
        cerca_caro = self.prestador("Clínica Norte Uno", "300", zona="Norte")
        cerca_barato = self.prestador("Centro Norte Dos", "200", zona="Norte")
        lejos_barato = self.prestador("Instituto Sur", "50", zona="Sur")
        self.prestador("Sin arancel", None, zona="Norte")
        self.prestador("Sin convenio", "10", zona="Norte", convenio=False)
        solicitud = self.solicitud_ticket()

        respuesta = self.sugeridos(solicitud)

        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(respuesta.data["zona_afiliado"], "Norte")
        self.assertFalse(respuesta.data["ampliada"])
        self.assertEqual([p["institucion"] for p in respuesta.data["prestadores"]],
                         [cerca_barato.pk, cerca_caro.pk, lejos_barato.pk, self.institucion.pk])
        primero = respuesta.data["prestadores"][0]
        self.assertEqual((primero["nombre"], primero["zona"], primero["en_zona"], primero["arancel"]),
                         ("Centro Norte Dos", "Norte", True, "200.00"))
        self.assertFalse(respuesta.data["prestadores"][2]["en_zona"])
        self.assertIn("eleccion_prestador", respuesta.data)

    def test_sin_prestador_en_la_zona_amplia_la_busqueda_y_lo_avisa(self):
        self.afiliado.localidad = "Oeste"
        self.afiliado.save(update_fields=["localidad"])
        sur = self.prestador("Instituto Sur", "50", zona="Sur")
        solicitud = self.solicitud_ticket()

        respuesta = self.sugeridos(solicitud)

        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertTrue(respuesta.data["ampliada"])
        self.assertIn("No hay prestadores con convenio en la zona Oeste", respuesta.data["aviso"])
        self.assertEqual([p["institucion"] for p in respuesta.data["prestadores"]], [sur.pk, self.institucion.pk])

    def test_sin_datos_de_zona_muestra_la_lista_completa_por_arancel(self):
        self.afiliado.localidad = ""
        self.afiliado.save(update_fields=["localidad"])
        norte = self.prestador("Clínica Norte", "300", zona="Norte")
        sur = self.prestador("Instituto Sur", "50", zona="Sur")
        solicitud = self.solicitud_ticket()

        respuesta = self.sugeridos(solicitud)

        self.assertEqual(respuesta.data["zona_afiliado"], "")
        self.assertTrue(respuesta.data["sin_zona"])
        self.assertFalse(respuesta.data["ampliada"])
        self.assertEqual([p["institucion"] for p in respuesta.data["prestadores"]], [sur.pk, self.institucion.pk, norte.pk])

    def test_elegir_el_primero_completa_institucion_y_convenio(self):
        norte = self.prestador("Centro Norte", "200", zona="Norte")
        solicitud = self.solicitud_ticket()

        respuesta = self.elegir(solicitud, norte)

        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        solicitud.refresh_from_db()
        convenio = m.Convenio.objects.get(financiador=self.financiador, institucion=norte)
        self.assertEqual((solicitud.institucion_id, solicitud.convenio_id, solicitud.estado), (norte.pk, convenio.pk, "pendiente"))
        self.assertEqual(respuesta.data["institucion_nombre"], "Centro Norte")
        evento = solicitud.historial.get(accion="elegir_prestador")
        self.assertEqual((evento.peticion["institucion"], evento.peticion["posicion"], evento.motivo), (norte.pk, 1, "Primer prestador sugerido"))

    def test_elegir_el_segundo_sin_motivo_no_se_permite(self):
        self.prestador("Centro Norte", "200", zona="Norte")
        solicitud = self.solicitud_ticket()

        sin_motivo = self.elegir(solicitud, self.institucion)
        fuera_de_lista = self.elegir(solicitud, self.institucion, motivo="Me queda cómodo")
        otro_sin_texto = self.elegir(solicitud, self.institucion, motivo="Otro")

        self.assertEqual((sin_motivo.status_code, fuera_de_lista.status_code, otro_sin_texto.status_code), (400, 400, 400), sin_motivo.data)
        self.assertIn("motivo", str(sin_motivo.data).lower())
        solicitud.refresh_from_db()
        self.assertIsNone(solicitud.institucion_id)
        con_motivo = self.elegir(solicitud, self.institucion, motivo="Disponibilidad de turno")
        self.assertEqual(con_motivo.status_code, 200, con_motivo.data)
        otro = self.elegir(solicitud, self.institucion, motivo="Otro", texto="Lo atiende su médico de cabecera")
        self.assertEqual(otro.status_code, 200, otro.data)
        eventos = list(solicitud.historial.filter(accion="elegir_prestador").order_by("pk"))
        self.assertEqual([(e.peticion["posicion"], e.motivo) for e in eventos],
                         [(2, "Disponibilidad de turno"), (2, "Otro: Lo atiende su médico de cabecera")])

    def test_solo_se_elige_un_prestador_sugerido(self):
        sin_arancel = self.prestador("Sin arancel", None, zona="Norte")
        sin_convenio = self.prestador("Sin convenio", "10", zona="Norte", convenio=False)
        solicitud = self.solicitud_ticket()

        for institucion in (sin_arancel, sin_convenio):
            respuesta = self.elegir(solicitud, institucion, motivo="Disponibilidad de turno")
            self.assertEqual(respuesta.status_code, 400, respuesta.data)
        solicitud.refresh_from_db()
        self.assertIsNone(solicitud.institucion_id)

    def test_la_solicitud_del_hospital_no_cambia_de_prestador(self):
        solicitud = self.solicitud()
        self.client.force_authenticate(self.operador)
        respuesta = self.client.get(f"{self.url}{solicitud.pk}/prestadores-sugeridos/?financiador={self.financiador.pk}")
        self.assertEqual(respuesta.status_code, 400, respuesta.data)
        elegida = self.elegir(solicitud, self.institucion)
        self.assertEqual(elegida.status_code, 400, elegida.data)

    def test_permisos_por_area_del_circuito(self):
        norte = self.prestador("Centro Norte", "200", zona="Norte")
        solicitud = self.solicitud_ticket()
        lector = Usuario.objects.create_user("lector@financiador.local", "x")
        m.MembresiaFinanciador.objects.create(financiador=self.financiador, usuario=lector, rol="operador")
        self.assertEqual(self.elegir(solicitud, norte, usuario=lector).status_code, 403)
        # Con el circuito en uso, la solicitud en Auditoría Médica la elige quien tiene esa designación.
        self.membresia.auditoria_administrativa = True
        self.membresia.save(update_fields=["auditoria_administrativa"])
        medico = Usuario.objects.create_user("medico@financiador.local", "x", nombre="Médica")
        m.MembresiaFinanciador.objects.create(financiador=self.financiador, usuario=medico, rol="operador",
                                              resuelve_autorizaciones=True, auditoria_medica=True)
        self.client.force_authenticate(self.operador)
        derivada = self.client.post(f"{self.url}{solicitud.pk}/derivar/?financiador={self.financiador.pk}",
                                    {"revision": 1, "area": "medica", "motivo": "Requiere dictamen", "clave": str(uuid4()), "motivo_advertencia": MOTIVO_ADVERTENCIA}, format="json")
        self.assertEqual(derivada.status_code, 200, derivada.data)
        self.assertEqual(self.elegir(solicitud, norte).status_code, 403)
        self.assertEqual(self.sugeridos(solicitud, usuario=medico).status_code, 200)
        self.assertEqual(self.elegir(solicitud, norte, usuario=medico).status_code, 200)


def texto_pdf(contenido):
    return " ".join(pagina.extract_text() for pagina in PdfReader(BytesIO(contenido)).pages)


@override_settings(STORAGES=ALMACENAMIENTOS)
class ComprobanteTests(PrestadorSetup, APITestCase):
    def setUp(self):
        super().setUp()
        self.anio = self.hoy.year
        self.afiliado.email = "afiliado@correo.local"
        self.afiliado.save(update_fields=["email"])
        self.norte = self.prestador("Centro Norte", "200", zona="Norte")

    def aprobar_ticket(self, solicitud=None, **datos):
        solicitud = solicitud or self.solicitud_ticket()
        self.assertEqual(self.elegir(solicitud, self.norte).status_code, 200)
        solicitud.refresh_from_db()
        self.client.force_authenticate(self.operador)
        cuerpo = {"revision": solicitud.revision, "decision": "aprobar", "motivo": "Documentación completa",
                  "cantidad_aprobada": 2, "evidencia": "Presentar con la indicación médica original.", "clave": str(uuid4()),
                  "motivo_advertencia": MOTIVO_ADVERTENCIA, **datos}
        with self.captureOnCommitCallbacks(execute=True):
            respuesta = self.client.post(f"{self.url}{solicitud.pk}/resolver/?financiador={self.financiador.pk}", cuerpo, format="json")
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        solicitud.refresh_from_db()
        return solicitud, respuesta

    def descargar(self, solicitud, usuario=None):
        self.client.force_authenticate(usuario or self.operador)
        return self.client.get(f"{self.url}{solicitud.pk}/comprobante/?financiador={self.financiador.pk}")

    def test_el_cierre_numera_correlativo_por_financiador_y_anio(self):
        primera, respuesta = self.aprobar_ticket()
        self.assertEqual(respuesta.data["comprobante"]["numero"], f"AUT-{self.anio}-0001")
        # Una negativa no consume número.
        rechazada = self.solicitud()
        self.client.force_authenticate(self.operador)
        with self.captureOnCommitCallbacks(execute=True):
            negada = self.client.post(f"{self.url}{rechazada.pk}/resolver/?financiador={self.financiador.pk}", {
                "revision": 1, "decision": "rechazar", "motivo": "Prestación no cubierta por el plan", "clave": str(uuid4())}, format="json")
        self.assertEqual(negada.status_code, 200, negada.data)
        self.assertEqual((negada.data["comprobante"]["tipo"], negada.data["comprobante"]["numero"]), ("negativa", ""))
        segunda, _ = self.aprobar_ticket()
        self.assertEqual(segunda.comprobante.numero, f"AUT-{self.anio}-0002")
        otro = m.Financiador.objects.create(nombre="Otra obra social", tipo="obra_social")
        self.assertEqual(m.SecuenciaComprobanteAutorizacion.objects.filter(financiador=otro).count(), 0)
        self.assertEqual(list(m.ComprobanteAutorizacion.objects.filter(tipo="autorizacion").order_by("pk").values_list("numero", flat=True)),
                         [f"AUT-{self.anio}-0001", f"AUT-{self.anio}-0002"])

    def test_el_pdf_tiene_todos_los_campos_de_f3(self):
        self.afiliado.documento = "99012345"
        self.afiliado.save(update_fields=["documento"])
        solicitud, _ = self.aprobar_ticket()

        respuesta = self.descargar(solicitud)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta["Content-Type"], "application/pdf")
        self.assertIn(f"AUT-{self.anio}-0001.pdf", respuesta["Content-Disposition"])
        texto = texto_pdf(respuesta.content)
        hoy = self.hoy.strftime("%d/%m/%Y")
        hasta = (self.hoy + timedelta(days=30)).strftime("%d/%m/%Y")
        for esperado in (f"AUT-{self.anio}-0001", f"Solicitada: {hoy}", f"Autorizada: {hoy}", "Ana Paz", "99012345",
                         "00001", "Plan base", "CONS", "Consulta", "Cantidad autorizada: 2", "Centro Norte",
                         "Coseguro: 20% a cargo del afiliado", f"Vigencia: {hoy} al {hasta}",
                         "Presentar con la indicación médica original.", "Autorizó:"):
            self.assertIn(esperado, texto)

    def test_vigencia_desde_la_fecha_de_solicitud_del_pedido(self):
        solicitud = self.solicitud_ticket()
        pedido = solicitud.pedido
        pedido.fecha_solicitud = self.hoy - timedelta(days=5)
        pedido.save(update_fields=["fecha_solicitud"])
        solicitud, _ = self.aprobar_ticket(solicitud)
        self.assertEqual((solicitud.vigencia_desde, solicitud.vigencia_hasta),
                         (self.hoy - timedelta(days=5), self.hoy + timedelta(days=25)))
        self.assertEqual(solicitud.comprobante.datos["fecha_solicitud"], str(self.hoy - timedelta(days=5)))

    def test_el_comprobante_aparece_en_el_ticket_y_sale_por_correo(self):
        solicitud, _ = self.aprobar_ticket()
        numero = f"AUT-{self.anio}-0001"
        comentario = ComentarioTicket.objects.get(ticket=self.ticket, texto__contains=numero)
        self.assertFalse(comentario.interno)
        adjunto = AdjuntoTicket.objects.get(comentario=comentario)
        self.assertEqual((adjunto.nombre, adjunto.content_type), (f"{numero}.pdf", "application/pdf"))
        self.assertEqual(len(mail.outbox), 1)
        correo = mail.outbox[0]
        self.assertEqual(correo.to, ["afiliado@correo.local"])
        self.assertIn(numero, correo.subject)
        self.assertEqual(correo.attachments[0][0], f"{numero}.pdf")
        # El panel del ticket muestra el comprobante emitido.
        self.client.force_authenticate(self.mesa)
        panel = self.client.get(f"{self.url}ticket/?financiador={self.financiador.pk}&ticket={self.ticket.pk}")
        self.assertEqual(panel.data["pedidos"][0]["solicitudes"][0]["comprobante"]["numero"], numero)

    def test_sin_correo_del_afiliado_solo_se_publica_en_el_ticket(self):
        self.afiliado.email = ""
        self.afiliado.save(update_fields=["email"])
        self.aprobar_ticket()
        self.assertEqual(len(mail.outbox), 0)
        self.assertTrue(ComentarioTicket.objects.filter(ticket=self.ticket, texto__contains="AUT-").exists())

    def test_la_negativa_del_circuito_no_incluye_texto_clinico(self):
        self.membresia.auditoria_administrativa = True
        self.membresia.save(update_fields=["auditoria_administrativa"])
        medico = Usuario.objects.create_user("medico@financiador.local", "x", nombre="Médica")
        m.MembresiaFinanciador.objects.create(financiador=self.financiador, usuario=medico, rol="operador",
                                              resuelve_autorizaciones=True, auditoria_medica=True)
        solicitud = self.solicitud_ticket()
        base = f"?financiador={self.financiador.pk}"
        self.client.force_authenticate(self.operador)
        self.assertEqual(self.client.post(f"{self.url}{solicitud.pk}/derivar/{base}", {"revision": 1, "area": "medica",
                         "motivo": "Requiere dictamen", "clave": str(uuid4()), "motivo_advertencia": MOTIVO_ADVERTENCIA}, format="json").status_code, 200)
        self.client.force_authenticate(medico)
        dictamen = self.client.post(f"{self.url}{solicitud.pk}/dictaminar/{base}", {"revision": 2, "decision": "rechazar",
                   "motivo": "Lumbalgia crónica M54.5 sin estudio que avale la patología",
                   "motivo_rechazo": "No corresponde según auditoría", "clave": str(uuid4())}, format="json")
        self.assertEqual(dictamen.status_code, 200, dictamen.data)
        self.client.force_authenticate(self.operador)
        with self.captureOnCommitCallbacks(execute=True):
            cerrada = self.client.post(f"{self.url}{solicitud.pk}/cerrar/{base}", {"revision": 3, "motivo": "Cierre administrativo",
                     "clave": str(uuid4())}, format="json")
        self.assertEqual(cerrada.status_code, 200, cerrada.data)
        self.assertEqual(cerrada.data["estado"], "rechazada")
        texto = texto_pdf(self.descargar(solicitud).content)
        self.assertIn("Nota de negativa", texto)
        self.assertIn("No corresponde según auditoría", texto)
        for clinico in ("Lumbalgia", "M54.5", "patología", "Dra. Ficticia", "MN 12345"):
            self.assertNotIn(clinico, texto)
            self.assertNotIn(clinico, json.dumps(solicitud.comprobante.datos, ensure_ascii=False))
        comentario = ComentarioTicket.objects.get(ticket=self.ticket, texto__contains="negativa")
        self.assertNotIn("Lumbalgia", comentario.texto)
        self.assertNotIn("Lumbalgia", mail.outbox[0].body)

    def test_el_cierre_del_circuito_emite_con_quien_autorizo(self):
        self.membresia.auditoria_administrativa = True
        self.membresia.save(update_fields=["auditoria_administrativa"])
        medico = Usuario.objects.create_user("medico@financiador.local", "x", nombre="Médica Ficticia")
        m.MembresiaFinanciador.objects.create(financiador=self.financiador, usuario=medico, rol="operador",
                                              resuelve_autorizaciones=True, auditoria_medica=True)
        solicitud = self.solicitud_ticket()
        base = f"?financiador={self.financiador.pk}"
        self.client.force_authenticate(self.operador)
        self.client.post(f"{self.url}{solicitud.pk}/derivar/{base}", {"revision": 1, "area": "medica", "motivo": "Dictamen", "clave": str(uuid4()), "motivo_advertencia": MOTIVO_ADVERTENCIA}, format="json")
        self.assertEqual(self.elegir(solicitud, self.norte, usuario=medico).status_code, 200)
        self.client.force_authenticate(medico)
        dictamen = self.client.post(f"{self.url}{solicitud.pk}/dictaminar/{base}", {"revision": 3, "decision": "autorizar",
                   "motivo": "Turno por la mañana", "cantidad_aprobada": 1, "vigencia_desde": str(self.hoy),
                   "vigencia_hasta": str(self.hoy + timedelta(days=30)), "clave": str(uuid4())}, format="json")
        self.assertEqual(dictamen.status_code, 200, dictamen.data)
        self.client.force_authenticate(self.operador)
        with self.captureOnCommitCallbacks(execute=True):
            cerrada = self.client.post(f"{self.url}{solicitud.pk}/cerrar/{base}", {"revision": 4, "motivo": "Presentar la orden original",
                     "clave": str(uuid4())}, format="json")
        self.assertEqual(cerrada.status_code, 200, cerrada.data)
        texto = texto_pdf(self.descargar(solicitud).content)
        self.assertIn(f"AUT-{self.anio}-0001", texto)
        self.assertIn("Autorizó: Médica Ficticia (Auditoría Médica)", texto)
        # Las observaciones las escribe Administrativa al cerrar; el texto del dictamen profesional no llega al afiliado.
        self.assertIn("Observaciones: Presentar la orden original", texto)
        self.assertNotIn("Turno por la mañana", texto)
        self.assertIn("Cantidad autorizada: 1", texto)

    def test_autorizaciones_emitidas_para_liquidaciones(self):
        solicitud, _ = self.aprobar_ticket()
        self.solicitud()  # pendiente: no figura
        self.client.force_authenticate(self.operador)
        respuesta = self.client.get(f"{self.url}emitidas/?financiador={self.financiador.pk}")
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(respuesta.data["count"], 1)
        fila = respuesta.data["results"][0]
        self.assertEqual((fila["numero"], fila["solicitud"], fila["prestador"], fila["cantidad"], fila["vigencia_desde"]),
                         (f"AUT-{self.anio}-0001", solicitud.pk, "Centro Norte", 2, str(self.hoy)))
        self.assertEqual(fila["prestaciones"], [{"codigo": "CONS", "nombre": "Consulta", "cantidad": 2}])
        buscada = self.client.get(f"{self.url}emitidas/?financiador={self.financiador.pk}&search=0001")
        self.assertEqual(buscada.data["count"], 1)
        ajeno = Usuario.objects.create_user("ajeno@financiador.local", "x")
        self.client.force_authenticate(ajeno)
        self.assertEqual(self.client.get(f"{self.url}emitidas/?financiador={self.financiador.pk}").status_code, 403)
        self.assertEqual(self.descargar(solicitud, usuario=ajeno).status_code, 403)

    def test_el_comprobante_se_descarga_aunque_el_convenio_haya_cerrado(self):
        solicitud, _ = self.aprobar_ticket()
        from django.utils import timezone
        m.Convenio.objects.filter(pk=solicitud.convenio_id).update(estado="finalizado", cerrado_en=timezone.now() - timedelta(minutes=1))
        self.client.force_authenticate(self.operador)
        self.assertEqual(self.client.get(f"{self.url}emitidas/?financiador={self.financiador.pk}").data["count"], 1)
        self.assertEqual(self.descargar(solicitud).status_code, 200)

    def test_reintento_exacto_no_emite_dos_veces(self):
        solicitud = self.solicitud_ticket()
        self.assertEqual(self.elegir(solicitud, self.norte).status_code, 200)
        solicitud.refresh_from_db()
        cuerpo = {"revision": solicitud.revision, "decision": "aprobar", "motivo": "Ok", "cantidad_aprobada": 2, "evidencia": "Orden validada", "clave": str(uuid4()),
                  "motivo_advertencia": MOTIVO_ADVERTENCIA}
        self.client.force_authenticate(self.operador)
        for _ in range(2):
            with self.captureOnCommitCallbacks(execute=True):
                respuesta = self.client.post(f"{self.url}{solicitud.pk}/resolver/?financiador={self.financiador.pk}", cuerpo, format="json")
            self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(m.ComprobanteAutorizacion.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 1)
