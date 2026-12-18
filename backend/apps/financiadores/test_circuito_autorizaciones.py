"""Circuito entre áreas de autorizaciones (#383): etapas, dictamen, Gerencia y cierre."""
from datetime import datetime, timedelta
from uuid import uuid4

from django.utils import timezone
from rest_framework.test import APITestCase

from apps.accounts.models import Usuario
from . import models as m
from .etapas import sumar_dias_habiles
from .test_autorizaciones import AutorizacionSetup


class CircuitoSetup(AutorizacionSetup):
    def setUp(self):
        super().setUp()
        # El operador base es Auditoría Administrativa.
        self.membresia.auditoria_administrativa = True
        self.membresia.save(update_fields=["auditoria_administrativa"])
        self.medico = self.miembro("medica@financiador.local", auditoria_medica=True)
        self.social = self.miembro("social@financiador.local", auditoria_servicio_social=True)
        self.gerente = self.miembro("gerencia@financiador.local", auditoria_gerencia=True)
        self.gerente_y_admin = self.miembro("doble@financiador.local", auditoria_gerencia=True, auditoria_administrativa=True)

    def miembro(self, email, **designaciones):
        usuario = Usuario.objects.create_user(email, "x", nombre=email.split("@")[0].title())
        m.MembresiaFinanciador.objects.create(financiador=self.financiador, usuario=usuario, rol="operador",
                                              resuelve_autorizaciones=True, **designaciones)
        return usuario

    def post(self, obj, accion, usuario, **datos):
        self.client.force_authenticate(usuario)
        obj.refresh_from_db()
        cuerpo = {"revision": obj.revision, "clave": str(uuid4()), **datos}
        return self.client.post(f"{self.url}{obj.pk}/{accion}/?financiador={self.financiador.pk}", cuerpo, format="json")

    def autorizar(self, cantidad=3):
        return {"decision": "autorizar", "motivo": "Indicación pertinente", "cantidad_aprobada": cantidad,
                "vigencia_desde": str(self.hoy), "vigencia_hasta": str(self.hoy + timedelta(days=30))}

    def bandeja(self, usuario, **filtros):
        self.client.force_authenticate(usuario)
        return self.client.get(self.url, {"financiador": self.financiador.pk, **filtros})


class CircuitoApiTests(CircuitoSetup, APITestCase):
    def test_administrativa_medica_gerencia_cierre_con_historial_completo(self):
        obj = self.solicitud()
        self.assertEqual((obj.etapa, obj.estado), ("administrativa", "pendiente"))
        r = self.post(obj, "derivar", self.operador, area="medica", motivo="Práctica: corresponde a Auditoría Médica")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((r.data["etapa"], r.data["situacion"]), ("medica", "En auditoría profesional · Auditoría Médica"))
        r = self.post(obj, "dictaminar", self.medico, decision="derivar_gerencia", motivo="Excepción por caso particular")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["etapa"], "gerencia")
        r = self.post(obj, "resolver-gerencia", self.gerente, **self.autorizar(cantidad=2))
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((r.data["etapa"], r.data["estado"], r.data["situacion"]), ("cierre", "pendiente", "En cierre"))
        r = self.post(obj, "cerrar", self.operador, motivo="Expediente completo", numero_externo="AUT-2026-0001")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((r.data["estado"], r.data["cantidad_aprobada"], r.data["cierre"]), ("aprobada", 2, "autorizada_parcial"))
        self.assertTrue(r.data["autorizada_parcial"])
        self.assertEqual(r.data["situacion"], "Autorizada parcial")
        pasos = [(h["accion"], h["etapa_anterior"], h["etapa"], h["usuario_nombre"], h["motivo"]) for h in r.data["historial"]]
        self.assertEqual(pasos, [
            ("solicitar", "", "administrativa", self.usuario.nombre_completo, "Orden para tres atenciones"),
            ("derivar", "administrativa", "medica", self.operador.nombre_completo, "Práctica: corresponde a Auditoría Médica"),
            ("dictaminar", "medica", "gerencia", self.medico.nombre_completo, "Excepción por caso particular"),
            ("resolver_gerencia", "gerencia", "cierre", self.gerente.nombre_completo, "Indicación pertinente"),
            ("cerrar", "cierre", "cierre", self.operador.nombre_completo, "Expediente completo"),
        ])
        self.assertTrue(all(h["creado"] for h in r.data["historial"]))
        self.assertEqual([d["area"] for d in r.data["dictamenes"]], ["medica", "gerencia"])

    def test_dictamen_autorizar_no_aprueba_hasta_el_cierre(self):
        obj = self.solicitud()
        self.post(obj, "derivar", self.operador, area="medica", motivo="Práctica")
        r = self.post(obj, "dictaminar", self.medico, **self.autorizar())
        self.assertEqual(r.status_code, 200, r.data)
        obj.refresh_from_db()
        self.assertEqual((obj.estado, obj.etapa, obj.cantidad_aprobada, obj.vigencia_desde), ("pendiente", "cierre", 0, None))
        self.assertFalse(m.UsoAutorizacion.objects.exists())
        # El médico no cierra ni puede usar la resolución en un paso.
        self.assertEqual(self.post(obj, "cerrar", self.medico, motivo="Intento").status_code, 403)
        self.assertEqual(self.post(obj, "resolver", self.operador, decision="aprobar", motivo="Directo", evidencia="x",
                                   cantidad_aprobada=3, vigencia_desde=str(self.hoy), vigencia_hasta=str(self.hoy)).status_code, 400)
        r = self.post(obj, "cerrar", self.operador, motivo="Completo")
        self.assertEqual((r.status_code, r.data["estado"], r.data["cierre"]), (200, "aprobada", "autorizada"))
        self.assertEqual(r.data["evidencia"], "Dictamen de Auditoría Médica: Indicación pertinente")

    def test_observada_vuelve_al_area_que_observo(self):
        obj = self.solicitud()
        self.post(obj, "derivar", self.operador, area="medica", motivo="Práctica")
        r = self.post(obj, "dictaminar", self.medico, decision="observar", motivo="Falta un estudio que avale")
        self.assertEqual((r.data["estado"], r.data["etapa_observo"], r.data["situacion"]), ("observada", "medica", "Observada por Auditoría Médica"))
        self.client.force_authenticate(self.usuario)
        obj.refresh_from_db()
        r = self.client.post(f"{self.url}{obj.pk}/reenviar/?institucion={self.institucion.pk}", {
            "revision": obj.revision, "justificacion": "Se adjunta el estudio", "clave": str(uuid4())}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        obj.refresh_from_db()
        self.assertEqual((obj.estado, obj.etapa, obj.etapa_observo), ("pendiente", "medica", ""))
        self.assertIsNotNone(obj.plazo_etapa)

    def test_observada_por_administrativa_vuelve_a_administrativa(self):
        obj = self.solicitud()
        r = self.post(obj, "resolver", self.operador, decision="observar", motivo="Falta la orden")
        self.assertEqual(r.status_code, 200, r.data)
        self.client.force_authenticate(self.usuario)
        r = self.client.post(f"{self.url}{obj.pk}/reenviar/?institucion={self.institucion.pk}", {
            "revision": 2, "justificacion": "Orden adjunta", "clave": str(uuid4())}, format="json")
        self.assertEqual((r.status_code, r.data["etapa"], r.data["estado"]), (200, "administrativa", "pendiente"))

    def test_quien_deriva_a_gerencia_no_resuelve_como_gerencia(self):
        obj = self.solicitud()
        r = self.post(obj, "derivar", self.gerente_y_admin, area="gerencia", motivo="Sin cobertura: excepción")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["acciones_circuito"], [])
        self.client.force_authenticate(self.gerente)
        self.assertEqual(self.client.get(f"{self.url}{obj.pk}/", {"financiador": self.financiador.pk}).data["acciones_circuito"], ["resolver_gerencia"])
        r = self.post(obj, "resolver-gerencia", self.gerente_y_admin, decision="rechazar", motivo="No corresponde")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.data["detail"], "Quien derivó la solicitud a Gerencia no puede resolverla como Gerencia.")
        obj.refresh_from_db()
        self.assertEqual(obj.etapa, "gerencia")

    def test_bandeja_por_area_separa_medica_y_servicio_social(self):
        obj = self.solicitud()
        self.post(obj, "derivar", self.operador, area="medica", motivo="Práctica")
        self.assertEqual(self.bandeja(self.medico, area="medica").data["count"], 1)
        self.assertEqual(self.bandeja(self.social, area="medica").status_code, 403)
        self.assertEqual(self.bandeja(self.medico, area="servicio_social").status_code, 403)
        self.assertEqual(self.bandeja(self.social, area="servicio_social").data["count"], 0)
        # Administrativa es dueña de la solicitud y ve todas las áreas.
        self.assertEqual(self.bandeja(self.operador, area="medica").data["count"], 1)
        self.assertEqual(self.bandeja(self.operador, area="administrativa").data["count"], 0)
        self.client.force_authenticate(self.social)
        circuito = self.client.get(self.url + "circuito/", {"financiador": self.financiador.pk}).data
        visibles = {a["id"] for a in circuito["areas"] if a["bandeja_visible"]}
        self.assertEqual(visibles, {"servicio_social"})
        self.assertEqual(circuito["areas_designadas"], ["servicio_social"])

    def test_bandeja_ordena_por_alerta_y_plazo_y_filtra_tipo_y_mias(self):
        primera = self.solicitud()
        segunda = self.solicitud(prestacion=self.otra_prestacion(), clave=uuid4())
        tercera = self.solicitud(prestacion=self.otra_prestacion(), clave=uuid4())
        ahora = timezone.now()
        m.SolicitudAutorizacion.objects.filter(pk=primera.pk).update(plazo_etapa=ahora + timedelta(days=1))
        m.SolicitudAutorizacion.objects.filter(pk=segunda.pk).update(plazo_etapa=ahora - timedelta(days=1))
        m.SolicitudAutorizacion.objects.filter(pk=tercera.pk).update(plazo_etapa=ahora + timedelta(days=5), urgente=True)
        filas = self.bandeja(self.operador, area="administrativa").data["results"]
        self.assertEqual([f["id"] for f in filas], [tercera.pk, segunda.pk, primera.pk])
        self.assertEqual([f["alerta"] for f in filas], ["Urgente", "", ""])
        self.assertTrue(filas[1]["plazo_texto"].startswith("Plazo vencido"))
        self.client.force_authenticate(self.operador)
        conteos = self.client.get(self.url + "conteos/", {"financiador": self.financiador.pk, "area": "administrativa"}).data
        self.assertEqual((conteos["con_alerta"], conteos["plazo_area_vencido"]), (1, 1))
        self.assertEqual(self.bandeja(self.operador, area="administrativa", tipo="medicamento").data["count"], 0)
        self.assertEqual(self.bandeja(self.operador, area="administrativa", tipo="practica").data["count"], 3)
        self.post(primera, "derivar", self.operador, area="medica", motivo="Práctica")
        self.assertEqual(self.bandeja(self.medico, mias="true").data["count"], 0)
        self.post(primera, "dictaminar", self.medico, decision="observar", motivo="Falta estudio")
        self.assertEqual([f["id"] for f in self.bandeja(self.medico, mias="true").data["results"]], [primera.pk])

    def otra_prestacion(self):
        from apps.finanzas.models import Prestacion
        nueva = Prestacion.objects.create(institucion=self.institucion, nodo=self.nodo, nombre=f"Práctica {uuid4().hex[:6]}",
                                          codigo=uuid4().hex[:8], **self.campos_prestacion())
        m.VinculoPrestacion.objects.create(prestacion=nueva, comun=self.comun)
        return nueva

    def campos_prestacion(self):
        campos = {}
        for campo in ("precio", "moneda", "tipo"):
            if hasattr(self.prestacion, campo):
                campos[campo] = getattr(self.prestacion, campo)
        return campos

    def test_servicio_social_deriva_a_integracion_y_cierra_como_derivada(self):
        obj = self.solicitud()
        self.post(obj, "derivar", self.operador, area="servicio_social", motivo="Discapacidad")
        self.assertEqual(self.post(obj, "dictaminar", self.medico, decision="integracion", motivo="x").status_code, 403)
        r = self.post(obj, "dictaminar", self.social, decision="integracion", motivo="Pedido de integración escolar")
        self.assertEqual((r.status_code, r.data["etapa"]), (200, "cierre"))
        r = self.post(obj, "cerrar", self.operador, motivo="Pasa al Módulo 5")
        self.assertEqual((r.data["estado"], r.data["cierre"], r.data["situacion"]), ("anulada", "derivada_integracion", "Derivada a Integración"))

    def test_rechazo_exige_motivo_de_lista_y_cierra_rechazada(self):
        obj = self.solicitud()
        self.post(obj, "derivar", self.operador, area="medica", motivo="Práctica")
        self.assertEqual(self.post(obj, "dictaminar", self.medico, decision="rechazar", motivo="No corresponde").status_code, 400)
        r = self.post(obj, "dictaminar", self.medico, decision="rechazar", motivo="No corresponde", motivo_rechazo="Motivo inventado")
        self.assertEqual(r.status_code, 400)
        # La lista sale de Parámetros de auditoría (#385): un motivo agregado por el financiador vale.
        motivos = m.motivos_auditoria_iniciales()
        motivos["rechazo"].append("Prestador fuera de la red")
        m.ParametrosAuditoria.objects.create(financiador=self.financiador, motivos=motivos)
        r = self.post(obj, "dictaminar", self.medico, decision="rechazar", motivo="No corresponde", motivo_rechazo="Prestador fuera de la red")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["dictamenes"][-1]["motivo_rechazo_texto"], "Prestador fuera de la red")
        r = self.post(obj, "cerrar", self.operador, motivo="Nota de negativa")
        self.assertEqual((r.data["estado"], r.data["cierre"]), ("rechazada", "rechazada"))

    def test_acciones_exigen_designacion_y_permiso_de_resolver(self):
        obj = self.solicitud()
        sin_resolver = Usuario.objects.create_user("lectura@financiador.local", "x")
        m.MembresiaFinanciador.objects.create(financiador=self.financiador, usuario=sin_resolver, rol="operador",
                                              auditoria_administrativa=True)
        self.assertEqual(self.post(obj, "derivar", sin_resolver, area="medica", motivo="x").status_code, 403)
        self.assertEqual(self.post(obj, "derivar", self.medico, area="medica", motivo="x").status_code, 403)
        self.post(obj, "derivar", self.operador, area="medica", motivo="Práctica")
        self.assertEqual(self.post(obj, "dictaminar", self.social, **self.autorizar()).status_code, 403)
        self.assertEqual(self.post(obj, "dictaminar", self.operador, **self.autorizar()).status_code, 403)

    def test_con_circuito_en_uso_solo_administrativa_resuelve_en_un_paso(self):
        obj = self.solicitud()
        self.client.force_authenticate(self.medico)
        detalle = self.client.get(f"{self.url}{obj.pk}/", {"financiador": self.financiador.pk}).data
        self.assertEqual((detalle["puede_resolver"], detalle["motivo_sin_acciones"]), (False, "sin_permiso"))
        r = self.post(obj, "resolver", self.medico, decision="rechazar", motivo="Directo")
        self.assertEqual(r.status_code, 403)
        obj.refresh_from_db()
        self.assertEqual((obj.estado, obj.revision), ("pendiente", 1))
        self.client.force_authenticate(self.operador)
        self.assertTrue(self.client.get(f"{self.url}{obj.pk}/", {"financiador": self.financiador.pk}).data["puede_resolver"])
        self.assertEqual(self.post(obj, "resolver", self.operador, decision="rechazar", motivo="Sin cobertura").status_code, 200)

    def test_sin_circuito_en_uso_la_resolucion_en_un_paso_no_cambia(self):
        m.MembresiaFinanciador.objects.filter(financiador=self.financiador).update(auditoria_administrativa=False)
        obj = self.solicitud()
        self.assertEqual(self.post(obj, "resolver", self.medico, decision="rechazar", motivo="Directo").status_code, 200)

    def test_administrativa_inactiva_no_pone_en_uso_el_circuito(self):
        m.MembresiaFinanciador.objects.filter(financiador=self.financiador).update(auditoria_administrativa=False)
        self.gerente_y_admin.is_active = False
        self.gerente_y_admin.save(update_fields=["is_active"])
        m.MembresiaFinanciador.objects.filter(usuario=self.gerente_y_admin).update(auditoria_administrativa=True)
        obj = self.solicitud()
        self.assertEqual(self.post(obj, "resolver", self.medico, decision="rechazar", motivo="Directo").status_code, 200)

    def test_anular_en_un_area_termina_en_cierre_sin_plazo(self):
        obj = self.solicitud()
        self.assertEqual(self.post(obj, "derivar", self.operador, area="medica", motivo="Práctica").status_code, 200)
        obj.refresh_from_db()
        from .autorizaciones import anular
        anular(solicitud=obj, usuario=self.usuario, revision=obj.revision, motivo="Orden desistida", clave=uuid4())
        obj.refresh_from_db()
        self.assertEqual((obj.estado, obj.etapa, obj.plazo_etapa), ("anulada", "cierre", None))
        evento = obj.historial.get(accion="anular")
        self.assertEqual((evento.etapa_anterior, evento.etapa), ("medica", "cierre"))

    def test_reintento_exacto_no_duplica_el_pase(self):
        obj = self.solicitud()
        datos = {"revision": obj.revision, "clave": str(uuid4()), "area": "medica", "motivo": "Práctica"}
        self.client.force_authenticate(self.operador)
        url = f"{self.url}{obj.pk}/derivar/?financiador={self.financiador.pk}"
        self.assertEqual(self.client.post(url, datos, format="json").status_code, 200)
        self.assertEqual(self.client.post(url, datos, format="json").status_code, 200)
        self.assertEqual(obj.historial.filter(accion="derivar").count(), 1)

    def test_plazo_del_area_es_parametro_en_dias_habiles(self):
        viernes = timezone.make_aware(datetime(2026, 12, 18, 10, 0))
        self.assertEqual(sumar_dias_habiles(viernes, 2).date().isoformat(), "2026-12-22")
        plazos = m.plazos_area_iniciales() | {"medica": 5}
        m.ParametrosAuditoria.objects.create(financiador=self.financiador, plazo_respuesta_areas=plazos)
        obj = self.solicitud()
        self.assertEqual(timezone.localdate(obj.plazo_etapa), sumar_dias_habiles(timezone.localtime(obj.etapa_desde), 2).date())
        self.post(obj, "derivar", self.operador, area="medica", motivo="Práctica")
        obj.refresh_from_db()
        self.assertEqual(timezone.localdate(obj.plazo_etapa), sumar_dias_habiles(timezone.localtime(obj.etapa_desde), 5).date())

    def test_lectura_clinica_solo_para_areas_profesionales(self):
        from .permisos import puede_consultar_prescripciones
        self.assertTrue(puede_consultar_prescripciones(self.medico, self.financiador.pk))
        self.assertTrue(puede_consultar_prescripciones(self.social, self.financiador.pk))
        self.assertFalse(puede_consultar_prescripciones(self.gerente, self.financiador.pk))
        self.assertFalse(puede_consultar_prescripciones(self.operador, self.financiador.pk))
        odontologo = self.miembro("odonto@financiador.local", auditoria_odontologica=True)
        self.assertTrue(puede_consultar_prescripciones(odontologo, self.financiador.pk))


class DesignacionesCircuitoTests(CircuitoSetup, APITestCase):
    def test_admin_designa_y_revoca_areas_con_auditoria(self):
        admin = Usuario.objects.create_user("admin@financiador.local", "x", nombre="Admin")
        m.MembresiaFinanciador.objects.create(financiador=self.financiador, usuario=admin, rol="admin")
        self.client.force_authenticate(admin)
        base = f"/api/financiadores/{self.financiador.pk}/usuarios/"
        datos = {"email": self.medico.email, "nombre": "Medica", "rol": "operador", "auditoria_odontologica": True, "auditoria_gerencia": True}
        r = self.client.post(base, datos, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertTrue(r.data["auditoria_odontologica"] and r.data["auditoria_gerencia"])
        self.assertFalse(r.data["auditoria_servicio_social"])
        fila = next(x for x in self.client.get(base).data if x["email"] == self.medico.email)
        self.assertTrue(fila["auditoria_odontologica"])
        evento = m.EventoCobertura.objects.filter(accion="membresia_financiador").latest("pk")
        self.assertIn("auditoria_odontologica=True", evento.motivo)
        r = self.client.post(base, {**datos, "auditoria_gerencia": False}, format="json")
        self.assertFalse(r.data["auditoria_gerencia"])

    def test_operador_no_designa_areas(self):
        self.client.force_authenticate(self.operador)
        r = self.client.post(f"/api/financiadores/{self.financiador.pk}/usuarios/",
                             {"email": self.social.email, "nombre": "S", "rol": "operador", "auditoria_gerencia": True}, format="json")
        self.assertEqual(r.status_code, 403)
