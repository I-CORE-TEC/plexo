"""Panel de validaciones a la fecha de solicitud (#386): afiliación, plan, tope, capitación y documentación."""
import json
from datetime import date, timedelta
from uuid import uuid4

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.accounts.models import Usuario
from apps.ticketera import catalogo, motor
from apps.ticketera.models import AreaTicketera, IntegranteArea, MotivoTicket, Ticket, TipoSolicitante
from . import fin_cobertura, models as m, vigencias
from .test_autorizaciones_ticket import ALMACENAMIENTOS, pdf
from .test_circuito_autorizaciones import CircuitoSetup

D = date
INICIO = D(2026, 1, 1)


class ValidacionesSetup(CircuitoSetup):
    def setUp(self):
        super().setUp()
        # Los escenarios con fechas pasadas necesitan afiliación y regla anteriores a ellas.
        self.afiliado.desde = INICIO
        self.afiliado.estado_tramite = "completo"
        self.afiliado.save(update_fields=["desde", "estado_tramite"])
        self.regla.vigente_desde = INICIO
        self.regla.save(update_fields=["vigente_desde"])
        self.admin_fin = Usuario.objects.create_user("admin-fin@financiador.local", "x", nombre="Admin")
        m.MembresiaFinanciador.objects.create(financiador=self.financiador, usuario=self.admin_fin, rol="admin")
        catalogo.asegurar_catalogo(self.financiador)
        area = AreaTicketera.objects.get(financiador=self.financiador, es_mesa_entradas=True)
        self.mesa = Usuario.objects.create_user("mesa@ticket.local", "x", nombre="Mesa")
        m.MembresiaFinanciador.objects.create(financiador=self.financiador, usuario=self.mesa, rol="operador")
        IntegranteArea.objects.create(area=area, usuario=self.mesa)
        motivo = MotivoTicket.objects.get(financiador=self.financiador, nombre="Pedir una autorización")
        self.ticket = motor.crear(financiador=self.financiador, usuario=self.mesa, motivo=motivo,
                                  descripcion="Pedido", canal=Ticket.Canal.PAPEL,
                                  tipo_solicitante=TipoSolicitante.objects.get(codigo=TipoSolicitante.AFILIADO),
                                  solicitante_nombre="Afiliado ficticio", solicitante_identificacion="30111222")

    def pedido(self, fecha=None, **cambios):
        datos = dict(financiador=self.financiador, ticket=self.ticket, afiliado=self.afiliado, tipo="ambulatoria",
                     fecha_solicitud=fecha or self.hoy, medico_solicitante="Dra. Ficticia", matricula="MN 1",
                     diagnostico_cie10="M54.5", creado_por=self.mesa)
        datos.update(cambios)
        return m.PedidoAutorizacion.objects.create(**datos)

    def adjunto(self, pedido, tipo):
        return m.AdjuntoPedidoAutorizacion.objects.create(
            pedido=pedido, tipo=tipo, nombre="a.pdf", ruta=f"pedidos/{uuid4().hex}.pdf", content_type="application/pdf",
            extension=".pdf", tamano=10, sha256="0" * 64, creado_por=self.mesa)

    def de_ticket(self, fecha=None, cantidad=1, **cambios_pedido):
        # Una sola solicitud abierta por afiliado y prestación: las de pruebas anteriores se anulan.
        m.SolicitudAutorizacion.objects.filter(origen="ticket").update(estado="anulada")
        pedido = self.pedido(fecha, **cambios_pedido)
        solicitud = m.SolicitudAutorizacion.objects.create(
            origen="ticket", pedido=pedido, financiador=self.financiador, afiliado=self.afiliado, comun=self.comun,
            cantidad_solicitada=cantidad, justificacion="Pedido de prueba", creado_por=self.mesa)
        return solicitud

    def detalle(self, obj, usuario=None):
        self.client.force_authenticate(usuario or self.operador)
        respuesta = self.client.get(f"{self.url}{obj.pk}/?financiador={self.financiador.pk}")
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        return respuesta.data

    def validaciones(self, obj):
        return self.detalle(obj)["validaciones"]

    def item(self, datos, clave):
        encontrados = [i for i in datos["items"] + datos["documentacion"] if i["clave"] == clave]
        self.assertEqual(len(encontrados), 1, (clave, datos))
        return encontrados[0]

    def baja(self, fecha, codigo):
        fin_cobertura.precargar_reglas_ostel(financiador=self.financiador, usuario=self.admin_fin)
        self.afiliado.regimen = "dependencia"
        self.afiliado.save(update_fields=["regimen"])
        vigencias.finalizar_afiliacion(usuario=self.admin_fin, afiliado=self.afiliado, motivo="Baja de prueba",
                                       fecha=fecha, motivo_codigo=codigo)

    def capitar(self):
        contrato = m.ContratoCapitado.objects.create(
            financiador=self.financiador, institucion=self.institucion, zona="Zona A", vigente_desde=INICIO,
            creado_por=self.admin_fin)
        contrato.prestaciones.add(self.comun)
        return contrato


@override_settings(STORAGES=ALMACENAMIENTOS)
class PanelValidacionesTests(ValidacionesSetup, APITestCase):
    def test_a1_despido_ventana_de_tres_meses_posterior_a_la_baja(self):
        self.baja(D(2026, 3, 15), "03")  # despido: fin de mes + 3 meses = 30/06/2026
        dentro = self.item(self.validaciones(self.de_ticket(D(2026, 6, 20))), "afiliacion")
        self.assertEqual(dentro["nivel"], "ok")
        self.assertIn("Afiliación vigente al 20/06/2026", dentro["texto"])
        fuera = self.item(self.validaciones(self.de_ticket(D(2026, 7, 5), cantidad=2)), "afiliacion")
        self.assertEqual(fuera["nivel"], "error")

    def test_a2_cambio_de_obra_social_vigente_hasta_fin_de_mes_de_la_baja(self):
        self.baja(D(2026, 5, 10), "38")
        self.assertEqual(self.item(self.validaciones(self.de_ticket(D(2026, 5, 31))), "afiliacion")["nivel"], "ok")
        self.assertEqual(self.item(self.validaciones(self.de_ticket(D(2026, 6, 1), cantidad=2)), "afiliacion")["nivel"], "error")

    def test_baja_sin_fin_calculado_posterior_a_la_solicitud_no_la_afecta(self):
        # R3: sin regla de fin de cobertura, la baja corta desde su registro, no hacia atrás.
        self.afiliado.finalizado_en = timezone.now()
        self.afiliado.save(update_fields=["finalizado_en"])
        self.assertEqual(self.item(self.validaciones(self.de_ticket(self.hoy - timedelta(days=3))), "afiliacion")["nivel"], "ok")
        self.assertEqual(self.item(self.validaciones(self.de_ticket(self.hoy, cantidad=2)), "afiliacion")["nivel"], "error")

    def test_a3_futuro_afiliado_en_tramite_aparece_con_cobertura_y_marca(self):
        self.afiliado.estado_tramite = "pendiente"
        self.afiliado.desde = self.hoy + timedelta(days=20)
        self.afiliado.save(update_fields=["estado_tramite", "desde"])
        datos = self.validaciones(self.de_ticket())
        self.assertTrue(datos["en_tramite"])
        afiliacion = self.item(datos, "afiliacion")
        self.assertNotEqual(afiliacion["nivel"], "error")
        self.assertIn("En trámite", afiliacion["texto"])
        self.assertEqual(self.validaciones(self.de_ticket(cantidad=1))["en_tramite"], True)

    def test_afiliado_completo_no_lleva_la_marca_en_tramite(self):
        datos = self.validaciones(self.de_ticket())
        self.assertFalse(datos["en_tramite"])
        self.assertEqual(datos["fecha_solicitud"], str(self.hoy))

    def test_a4_ocho_de_diez_unidades_usadas_advierte_el_tope(self):
        self.regla.cupo = 10
        self.regla.save(update_fields=["cupo"])
        self.externo(8)
        datos = self.validaciones(self.de_ticket())
        tope = self.item(datos, "tope")
        self.assertEqual(tope["nivel"], "advertencia")
        self.assertEqual(tope["texto"], "Tope anual: 8 de 10 unidades usadas · disponibles 2")
        self.assertGreaterEqual(datos["advertencias"], 1)

    def test_tope_holgado_no_advierte_y_sin_cupo_se_omite(self):
        self.assertEqual(self.item(self.validaciones(self.de_ticket()), "tope")["nivel"], "ok")
        self.regla.cupo = None
        self.regla.save(update_fields=["cupo"])
        claves = [i["clave"] for i in self.validaciones(self.de_ticket(cantidad=2))["items"]]
        self.assertNotIn("tope", claves)

    def test_plan_coseguro_y_requiere_autorizacion(self):
        datos = self.validaciones(self.de_ticket())
        self.assertEqual([i["clave"] for i in datos["items"]],
                         ["afiliacion", "plan", "tope", "coseguro", "requiere_autorizacion", "capitacion"])
        self.assertEqual(self.item(datos, "plan")["texto"], "El plan cubre la prestación (cobertura 80 %)")
        self.assertEqual(self.item(datos, "coseguro")["texto"], "Coseguro: 20 %")
        self.assertEqual(self.item(datos, "requiere_autorizacion")["nivel"], "ok")
        self.regla.requiere_autorizacion = False
        self.regla.save(update_fields=["requiere_autorizacion"])
        sin = self.item(self.validaciones(self.de_ticket(cantidad=2)), "requiere_autorizacion")
        self.assertEqual((sin["nivel"], sin["texto"]), ("advertencia", "No requiere autorización para el plan"))

    def test_a6_indicacion_emitida_hace_31_dias_aparece_vencida(self):
        solicitud = self.de_ticket(fecha_indicacion=self.hoy - timedelta(days=31))
        self.adjunto(solicitud.pedido, "indicacion_medica")
        vencida = self.item(self.validaciones(solicitud), "indicacion")
        self.assertEqual(vencida["nivel"], "advertencia")
        self.assertTrue(vencida["texto"].endswith("vencida"))

    def test_indicacion_vigente_y_faltantes_de_documentacion(self):
        solicitud = self.de_ticket(fecha_indicacion=self.hoy - timedelta(days=5))
        self.adjunto(solicitud.pedido, "indicacion_medica")
        datos = self.validaciones(solicitud)
        self.assertEqual(self.item(datos, "indicacion")["nivel"], "ok")
        self.assertEqual(self.item(datos, "medico")["nivel"], "ok")
        self.assertEqual(self.item(datos, "diagnostico")["nivel"], "ok")
        self.assertNotIn("M54.5", json.dumps(datos))
        incompleta = self.de_ticket(cantidad=2, matricula="", diagnostico_cie10="")
        datos = self.validaciones(incompleta)
        self.assertEqual(self.item(datos, "indicacion")["texto"], "Falta la fecha de emisión o la indicación médica")
        self.assertEqual([self.item(datos, c)["nivel"] for c in ("medico", "diagnostico")], ["advertencia"] * 2)

    def test_cud_vigente_vencido_y_sin_cud(self):
        self.assertNotIn("cud", [i["clave"] for i in self.validaciones(self.de_ticket())["items"]])
        m.SaludPadron.objects.create(afiliado=self.afiliado, cud=True, cud_numero="123", cud_vencimiento=self.hoy + timedelta(days=10))
        self.assertEqual(self.item(self.validaciones(self.de_ticket()), "cud")["nivel"], "ok")
        m.SaludPadron.objects.filter(afiliado=self.afiliado).update(cud_vencimiento=self.hoy - timedelta(days=1))
        cud = self.item(self.validaciones(self.de_ticket(cantidad=2)), "cud")
        self.assertEqual(cud["nivel"], "advertencia")
        self.assertTrue(cud["texto"].startswith("CUD vencido el "))

    def test_solicitud_sin_pedido_toma_la_fecha_de_creacion_y_no_evalua_documentacion(self):
        obj = self.solicitud()
        datos = self.validaciones(obj)
        self.assertEqual(datos["fecha_solicitud"], str(self.hoy))
        self.assertEqual(datos["advertencias"], 0)
        self.assertEqual({d["nivel"] for d in datos["documentacion"]}, {"info"})


@override_settings(STORAGES=ALMACENAMIENTOS)
class GuardasTests(ValidacionesSetup, APITestCase):
    def derivar(self, obj, area, **extra):
        return self.post(obj, "derivar", self.operador, area=area, motivo="Pase de prueba", **extra)

    def con_advertencia(self):
        self.regla.requiere_autorizacion = False
        self.regla.save(update_fields=["requiere_autorizacion"])
        return self.de_ticket()

    def test_derivar_sin_advertencias_funciona_como_antes(self):
        obj = self.solicitud()
        respuesta = self.derivar(obj, "medica")
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(respuesta.data["etapa"], "medica")
        self.assertEqual(respuesta.data["historial"][-1]["motivo_advertencia"], "")

    def test_advertencia_exige_motivo_al_area_profesional_y_queda_en_el_historial(self):
        obj = self.con_advertencia()
        sin = self.derivar(obj, "medica")
        self.assertEqual(sin.status_code, 400)
        self.assertIn("Indicá el motivo para seguir con advertencias.", json.dumps(sin.data, ensure_ascii=False))
        con = self.derivar(obj, "medica", motivo_advertencia="El plan lo autoriza por excepción")
        self.assertEqual(con.status_code, 200, con.data)
        paso = con.data["historial"][-1]
        self.assertEqual(paso["motivo_advertencia"], "El plan lo autoriza por excepción")
        evento = m.EventoAutorizacion.objects.filter(solicitud=obj, accion="derivar").get()
        self.assertIn("requiere_autorizacion", evento.peticion["advertencias"])

    def test_derivar_a_gerencia_o_administrativa_no_exige_motivo(self):
        obj = self.con_advertencia()
        self.assertEqual(self.derivar(obj, "gerencia").status_code, 200)

    def test_reintento_exacto_con_motivo_devuelve_la_misma_solicitud(self):
        obj = self.con_advertencia()
        clave = str(uuid4())
        datos = dict(revision=obj.revision, clave=clave, area="medica", motivo="Pase", motivo_advertencia="Por excepción")
        self.client.force_authenticate(self.operador)
        url = f"{self.url}{obj.pk}/derivar/?financiador={self.financiador.pk}"
        self.assertEqual(self.client.post(url, datos, format="json").status_code, 200)
        self.assertEqual(self.client.post(url, datos, format="json").status_code, 200)
        self.assertEqual(m.EventoAutorizacion.objects.filter(solicitud=obj, accion="derivar").count(), 1)

    def test_a5_capitada_sin_rechazo_no_va_al_area_profesional_pero_si_a_gerencia(self):
        self.capitar()
        obj = self.de_ticket()
        self.assertTrue(self.validaciones(obj)["solo_gerencia"])
        bloqueada = self.derivar(obj, "medica", motivo_advertencia="Intento")
        self.assertEqual(bloqueada.status_code, 400)
        self.assertIn("sólo Gerencia puede liberarla (R7)", json.dumps(bloqueada.data, ensure_ascii=False))
        self.assertEqual(self.derivar(obj, "gerencia").status_code, 200)

    def test_a5_con_rechazo_conformado_adjunto_ya_deriva_al_area_profesional(self):
        self.capitar()
        obj = self.de_ticket()
        self.adjunto(obj.pedido, "rechazo_conformado")
        datos = self.validaciones(obj)
        self.assertFalse(datos["solo_gerencia"])
        self.assertEqual(self.item(datos, "rechazo_conformado")["nivel"], "ok")
        respuesta = self.derivar(obj, "medica", motivo_advertencia="Capitada con rechazo conformado")
        self.assertEqual(respuesta.status_code, 200, respuesta.data)

    def test_gerencia_que_autoriza_libera_la_capitada(self):
        self.capitar()
        obj = self.de_ticket()
        self.assertEqual(self.derivar(obj, "gerencia").status_code, 200)
        self.assertEqual(self.post(obj, "resolver-gerencia", self.gerente, **self.autorizar(cantidad=1)).status_code, 200)
        self.assertFalse(self.validaciones(obj)["solo_gerencia"])

    def test_resolver_aprobar_aplica_las_mismas_guardas(self):
        self.membresia.auditoria_administrativa = True
        self.membresia.save(update_fields=["auditoria_administrativa"])
        obj = self.con_advertencia()
        obj.cantidad_solicitada = 3
        obj.institucion, obj.convenio = self.institucion, self.convenio
        obj.save(update_fields=["cantidad_solicitada", "institucion", "convenio"])
        datos = self.aprobacion(revision=obj.revision, clave=str(uuid4()))
        datos = {k: (str(v) if k.startswith("vigencia") else v) for k, v in datos.items()}
        self.client.force_authenticate(self.operador)
        url = f"{self.url}{obj.pk}/resolver/?financiador={self.financiador.pk}"
        sin = self.client.post(url, datos, format="json")
        self.assertEqual(sin.status_code, 400, sin.data)
        self.assertIn("Indicá el motivo para seguir con advertencias.", json.dumps(sin.data, ensure_ascii=False))
        datos.update(clave=str(uuid4()), motivo_advertencia="Aprobada por excepción documentada")
        con = self.client.post(url, datos, format="json")
        self.assertEqual(con.status_code, 200, con.data)
        self.assertEqual(con.data["historial"][-1]["motivo_advertencia"], "Aprobada por excepción documentada")


@override_settings(STORAGES=ALMACENAMIENTOS)
class IntakeTests(ValidacionesSetup, APITestCase):
    def datos(self, **cambios):
        datos = {"ticket": self.ticket.pk, "afiliado": self.afiliado.pk, "tipo_pedido": "ambulatoria",
                 "fecha_solicitud": str(self.hoy), "medico_solicitante": "Dra. Ficticia", "matricula": "MN 1",
                 "diagnostico_cie10": "M54.5", "prestaciones": json.dumps([{"comun": self.comun.pk, "cantidad": 1}]),
                 "clave": str(uuid4())}
        datos.update(cambios)
        return datos

    def crear(self, **cambios):
        self.client.force_authenticate(self.mesa)
        return self.client.post(f"{self.url}desde-ticket/?financiador={self.financiador.pk}", self.datos(**cambios),
                                format="multipart")

    def test_acepta_un_pedido_fechado_dentro_de_la_ventana_posterior_a_la_baja(self):
        self.baja(D(2026, 3, 15), "03")
        rechazado = self.crear(fecha_solicitud="2026-07-05")
        self.assertEqual(rechazado.status_code, 400)
        self.assertIn("La afiliación no está vigente en este financiador.", json.dumps(rechazado.data, ensure_ascii=False))
        aceptado = self.crear(fecha_solicitud="2026-06-20", fecha_indicacion="2026-06-10", indicacion_medica=pdf())
        self.assertEqual(aceptado.status_code, 201, aceptado.data)
        pedido = m.PedidoAutorizacion.objects.get(pk=aceptado.data["pedido"]["id"])
        self.assertEqual(pedido.fecha_indicacion, D(2026, 6, 10))

    def test_fecha_de_indicacion_no_puede_ser_futura_ni_posterior_a_la_solicitud(self):
        futura = self.crear(fecha_indicacion=str(self.hoy + timedelta(days=1)))
        self.assertEqual(futura.status_code, 400)
        posterior = self.crear(fecha_solicitud=str(self.hoy - timedelta(days=3)), fecha_indicacion=str(self.hoy - timedelta(days=1)))
        self.assertEqual(posterior.status_code, 400)

    def test_rechazo_conformado_es_un_adjunto_administrativo_del_pedido(self):
        respuesta = self.crear(rechazo_conformado=pdf("rechazo.pdf"))
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertEqual([a.tipo for a in m.AdjuntoPedidoAutorizacion.objects.all()], ["rechazo_conformado"])
        self.assertNotIn("rechazo_conformado", m.AdjuntoPedidoAutorizacion.CLINICOS)

    def test_opciones_ticket_informa_las_prestaciones_que_no_requieren_autorizacion(self):
        libre = m.PrestacionComun.objects.create(codigo="LIB", nombre="Control libre", categoria="consultas")
        self.nueva_regla(prestacion=libre, requiere_autorizacion=False, vigente_desde=INICIO)
        self.client.force_authenticate(self.mesa)
        respuesta = self.client.get(f"{self.url}opciones-ticket/?financiador={self.financiador.pk}&ticket={self.ticket.pk}&afiliado={self.afiliado.pk}")
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(respuesta.data["sin_autorizacion"], [{"id": libre.pk, "nombre": "Control libre", "codigo": "LIB"}])
        self.assertEqual([p["id"] for p in respuesta.data["prestaciones"]], [self.comun.pk])
