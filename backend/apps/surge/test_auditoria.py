from datetime import date
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.utils import timezone
from rest_framework.test import APIClient

from apps.auditoria.models import AccesoClinico
from apps.financiadores.models import Afiliado, Financiador, MembresiaFinanciador
from apps.portal.tests import Base

from .models import AdjuntoSurge, PrestacionSurge, SolicitudSurge, VersionPrestacionSurge


class AuditoriaSurgeTests(Base):
    def setUp(self):
        super().setUp()
        self.usuario = get_user_model().objects.create_user("auditor-surge@example.test", nombre="Auditor")
        self.cliente_institucional = APIClient()
        self.cliente_institucional.force_authenticate(self.usuario)
        self.a = Financiador.objects.create(nombre="Financiador A", tipo="obra_social")
        self.b = Financiador.objects.create(nombre="Financiador B", tipo="obra_social")
        self.membresia = MembresiaFinanciador.objects.create(financiador=self.a, usuario=self.usuario, rol="operador")
        MembresiaFinanciador.objects.create(financiador=self.b, usuario=self.usuario, rol="operador", auditoria_medica=True)
        prestacion = PrestacionSurge.objects.create(codigo="prueba-auditoria", nombre="Sesiones de prueba")
        self.version = VersionPrestacionSurge.objects.create(
            prestacion=prestacion, numero=1, publicada_en=timezone.now(),
            grupo="Terapias", categoria="tratamiento", tipo="uso_unico",
            vigente_desde=date(2025, 1, 1), norma_origen="Sintética",
            campos=[{"clave": "pedido", "tipo": "numero", "responsable": "afiliado", "etiqueta": "Sesiones pedidas"}],
        )
        self.cuenta = self.validada()
        self.propia = self.crear_solicitud(self.a)
        self.ajena = self.crear_solicitud(self.b)

    def crear_solicitud(self, financiador):
        afiliado = Afiliado.objects.create(
            financiador=financiador, nombre=f"Afiliado {financiador.nombre}", numero="A-01",
            documento=self.cuenta.documento, desde=date(2025, 1, 1),
        )
        return SolicitudSurge.objects.create(
            cuenta=self.cuenta, afiliado=afiliado, version=self.version, clave_envio=uuid4(),
            huella_envio="0" * 64, respuestas={"campo_pedido": "10"}, plazo_auditoria=timezone.now(),
        )

    def test_exige_designacion_y_limita_listado_detalle_y_descargas_al_financiador(self):
        base = f"/api/surge/auditoria/{self.a.pk}"
        listado = f"{base}/solicitudes/"
        get = self.cliente_institucional.get
        self.assertEqual(get(listado).status_code, 403)
        self.membresia.auditoria_medica = True
        self.membresia.save()
        respuesta = get(listado, {"buscar": f"SUR-{self.propia.pk}"})
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(respuesta.data["contadores"]["pendientes"], 1)
        self.assertEqual([fila["id"] for fila in respuesta.data["results"]], [self.propia.pk])
        detalle = get(f"{listado}{self.propia.pk}/")
        self.assertEqual(detalle.data["respuestas"][0]["etiqueta"], "Sesiones pedidas")
        self.assertEqual(get(f"{listado}{self.ajena.pk}/").status_code, 404)
        with TemporaryDirectory() as temporal:
            storage = FileSystemStorage(location=temporal)
            with patch("apps.surge.auditoria.almacenamiento", return_value=storage):
                propios = AdjuntoSurge.objects.create(
                    solicitud=self.propia, clave="documento_orden", nombre="orden.pdf",
                    ruta=storage.save("surge/orden.pdf", ContentFile(b"%PDF-1.4")), content_type="application/pdf", tamano=8,
                )
                ajenos = AdjuntoSurge.objects.create(
                    solicitud=self.ajena, clave="documento_orden", nombre="ajena.pdf",
                    ruta="surge/ajena.pdf", content_type="application/pdf", tamano=8,
                )
                self.assertEqual(get(f"{base}/adjuntos/{ajenos.pk}/").status_code, 404)
                descarga = get(f"{base}/adjuntos/{propios.pk}/")
                self.assertEqual(descarga.status_code, 200)
                self.assertEqual(b"".join(descarga.streaming_content), b"%PDF-1.4")
                self.assertTrue(AccesoClinico.objects.filter(
                    usuario=self.usuario, recurso="surge-adjuntos", objeto_id=str(propios.pk),
                ).exists())

    def test_observa_reenvia_autoriza_parcial_y_confirma_con_historial(self):
        from .models import ParametrosSurge

        ParametrosSurge.objects.create(
            dias_habiles_auditor=5, dias_responder_observacion=10,
            dias_confirmar_o_apelar=7, apelaciones_por_item=1, meses_presentar_reintegro=18,
        )
        self.membresia.auditoria_medica = True
        self.membresia.save()
        auditor = self.cliente_institucional
        afiliado = self.cliente(self.cuenta)
        base = f"/api/surge/auditoria/{self.a.pk}/solicitudes/{self.propia.pk}/"
        portal = f"/api/mi/surge/solicitudes/{self.propia.pk}/"
        self.assertEqual(auditor.post(base + "decision/", {"accion": "observar"}).status_code, 400)
        observacion = auditor.post(base + "decision/", {"accion": "observar", "motivo": "Adjuntá la orden."})
        self.assertEqual(observacion.status_code, 200, observacion.data)
        self.assertEqual(observacion.data["estado"], "observado")
        self.assertIsNotNone(observacion.data["plazo_afiliado"])
        self.assertEqual(auditor.post(base + "decision/", {"accion": "rechazar", "motivo": "Prueba"}).status_code, 409)
        self.assertEqual(afiliado.get(portal).data["historial"][0]["motivo"], "Adjuntá la orden.")
        avisos = "/api/mi/surge/observaciones/"
        self.assertEqual(afiliado.get(avisos).data, [{
            "id": self.propia.pk, "prestacion": self.version.prestacion.nombre,
            "plazo_afiliado": observacion.data["plazo_afiliado"],
        }])
        otra = self.cliente(super().cuenta(
            email="otra-surge@example.test", documento="30111222", identidad="validada",
            identidad_via="renaper", identidad_validada_at=timezone.now(), sexo="F",
        ))
        self.assertEqual(otra.get(avisos).data, [])
        self.ajena.estado = SolicitudSurge.Estado.OBSERVADO
        self.ajena.plazo_afiliado = timezone.now()
        self.ajena.save(update_fields=["estado", "plazo_afiliado"])
        respuesta = afiliado.post(portal, {"accion": "reenviar", "motivo": "Aclaro la observación."})
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(respuesta.data["estado_codigo"], "pendiente")
        self.assertEqual(afiliado.get(avisos).data, [])
        self.assertEqual(auditor.post(base + "decision/", {"accion": "autorizar", "cantidad": "4"}).status_code, 400)
        parcial = auditor.post(base + "decision/", {"accion": "autorizar", "cantidad": "4", "motivo": "Evaluación inicial."})
        self.assertEqual(parcial.status_code, 200, parcial.data)
        self.assertEqual(parcial.data["estado"], "confirmacion")
        self.assertEqual(afiliado.get(portal).data["historial"][-1]["cantidades"], {"pedido": "10", "autorizado": "4.0000"})
        pendientes = avisos + "?incluir_confirmaciones=1"
        self.assertEqual(afiliado.get(avisos).data, [])
        self.assertEqual(afiliado.get(pendientes).data, [{
            "id": self.propia.pk, "prestacion": self.version.prestacion.nombre,
            "plazo_afiliado": parcial.data["plazo_afiliado"], "estado_codigo": "confirmacion",
        }])
        self.assertEqual(otra.get(pendientes).data, [])
        bandeja = f"/api/surge/auditoria/{self.a.pk}/solicitudes/"

        def confirmada():
            return auditor.get(bandeja).data["results"][0]["confirmada_por_afiliado"]

        self.assertFalse(confirmada())
        confirmacion = afiliado.post(portal, {"accion": "confirmar"})
        self.assertEqual(afiliado.get(pendientes).data, [])
        self.assertEqual(confirmacion.status_code, 200, confirmacion.data)
        self.assertEqual(confirmacion.data["estado_codigo"], "aceptado")
        self.assertTrue(confirmada())
        resumen = afiliado.get(portal).data["autorizacion"]
        self.assertIsNotNone(resumen["confirmada_en"])
        self.assertEqual(resumen["cantidades"], [{"pedido": "10", "autorizado": "4.0000", "sesiones": True}])
        listado = afiliado.get("/api/mi/surge/solicitudes/").data
        self.assertEqual(next(f for f in listado if f["id"] == self.propia.pk)["autorizacion"], resumen)
        reabierta = auditor.post(base + "decision/", {"accion": "reabrir", "motivo": "Revisión interna."})
        self.assertEqual(reabierta.status_code, 200, reabierta.data)
        self.assertEqual(reabierta.data["estado"], "pendiente")
        self.assertEqual(self.propia.historial.count(), 5)
        self.assertIsNone(afiliado.get(portal).data["autorizacion"])
        self.assertFalse(confirmada())
        completa = auditor.post(base + "decision/", {"accion": "autorizar", "cantidad": "10"})
        self.assertEqual(completa.data["estado"], "aceptado")
        self.assertFalse(confirmada())
        nueva = afiliado.get(portal).data["autorizacion"]
        self.assertIsNone(nueva["confirmada_en"])
        self.assertEqual(nueva["cantidades"][0]["autorizado"], "10.0000")

    def test_autoriza_reduce_y_rechaza_items_de_una_misma_solicitud(self):
        from .models import ParametrosSurge

        ParametrosSurge.objects.create(
            dias_habiles_auditor=5, dias_responder_observacion=10,
            dias_confirmar_o_apelar=7, apelaciones_por_item=1, meses_presentar_reintegro=18,
        )
        self.membresia.auditoria_medica = True
        self.membresia.save()
        nueva = VersionPrestacionSurge.objects.create(
            prestacion=self.version.prestacion, grupo="Terapias", categoria="tratamiento", tipo="uso_unico",
            vigente_desde=date(2025, 1, 1), norma_origen="Sintética",
            items=[{"clave": clave, "nombre": nombre} for clave, nombre in (
                ("kine", "Kinesiología"), ("fono", "Fonoaudiología"), ("otra", "Otra terapia"),
            )],
        )
        actor = get_user_model().objects.create(email="configurar-items@example.test", is_superuser=True)
        version = VersionPrestacionSurge.publicar(nueva.pk, actor)
        portal = self.cliente(self.cuenta)
        url = "/api/mi/surge/solicitudes/"
        datos = {
            "documento": self.cuenta.documento, "numero_afiliado": "A-01", "version_id": version.pk,
            "clave_envio": str(uuid4()), "item_kine": "10", "item_fono": "8", "item_otra": "5",
        }
        creado = portal.post(url, datos, format="json")
        self.assertEqual(creado.status_code, 403)  # El número coincide en dos financiadores.
        self.ajena.afiliado.numero = "A-02"
        self.ajena.afiliado.save(update_fields=["numero"])
        creado = portal.post(url, datos, format="json")
        self.assertEqual(creado.status_code, 201, creado.data)
        solicitud = SolicitudSurge.objects.get(pk=creado.data["id"])
        self.assertEqual(solicitud.respuestas["item_kine"], "10")
        base = f"/api/surge/auditoria/{self.a.pk}/solicitudes/{solicitud.pk}/"
        auditor = self.cliente_institucional
        detalle = auditor.get(base)
        self.assertEqual([item["pedido"] for item in detalle.data["items_pedidos"]], ["10", "8", "5"])
        decisiones = {
            "kine": {"cantidad": "6", "motivo": "Evaluación inicial"},
            "fono": {"cantidad": "8"},
            "otra": {"cantidad": "0", "motivo": "Fuera de cobertura"},
        }
        faltante = auditor.post(base + "decision/", {
            "accion": "autorizar", "decisiones": {**decisiones, "kine": {"cantidad": "6"}},
        }, format="json")
        self.assertEqual(faltante.status_code, 400, faltante.data)
        respuesta = auditor.post(base + "decision/", {"accion": "autorizar", "decisiones": decisiones}, format="json")
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(respuesta.data["estado"], "confirmacion")
        evento = portal.get(f"{url}{solicitud.pk}/").data["historial"][-1]
        self.assertEqual([item["autorizado"] for item in evento["cantidades"]["items"]], ["6.0000", "8.0000", "0.0000"])
        self.assertEqual(evento["cantidades"]["items"][2]["motivo"], "Fuera de cobertura")
        from django.core.files.uploadedfile import SimpleUploadedFile

        portal_detalle = f"{url}{solicitud.pk}/"
        apelables = portal.get(portal_detalle).data["apelaciones_disponibles"]
        self.assertEqual([item["clave"] for item in apelables], ["kine", "otra"])
        sin_adjuntos = portal.post(portal_detalle, {"accion": "apelar", "item_apelado": "kine", "motivo": "Revisión"})
        self.assertEqual(sin_adjuntos.status_code, 400)
        with TemporaryDirectory() as temporal, patch(
            "apps.surge.solicitudes.almacenamiento", return_value=FileSystemStorage(location=temporal),
        ):
            apelada = portal.post(portal_detalle, {
                "accion": "apelar", "item_apelado": "kine", "motivo": "Revisión con informe nuevo",
                "adjuntos": [SimpleUploadedFile("informe.pdf", b"%PDF-1.4", "application/pdf")],
            }, format="multipart")
            self.assertEqual(apelada.status_code, 200, apelada.data)
        self.assertEqual(apelada.data["estado_codigo"], "apelacion")
        self.assertEqual(portal.get("/api/mi/surge/observaciones/?incluir_confirmaciones=1").data, [])
        otro = get_user_model().objects.create_user("otro-auditor@example.test", nombre="Otro auditor")
        MembresiaFinanciador.objects.create(financiador=self.a, usuario=otro, rol="operador", auditoria_medica=True)
        cliente_otro = APIClient()
        cliente_otro.force_authenticate(otro)
        self.assertEqual(cliente_otro.get(base).status_code, 404)
        self.assertEqual([item["clave"] for item in auditor.get(base).data["items_pedidos"]], ["kine"])
        resuelta = auditor.post(base + "decision/", {
            "accion": "autorizar", "decisiones": {"kine": {"cantidad": "7", "motivo": "Informe de seguimiento"}},
        }, format="json")
        self.assertEqual(resuelta.status_code, 200, resuelta.data)
        detalle = portal.get(portal_detalle).data
        self.assertEqual([item["clave"] for item in detalle["apelaciones_disponibles"]], ["otra"])
        self.assertEqual(
            [item["autorizado"] for item in detalle["historial"][-1]["cantidades"]["items"]],
            ["7.0000", "8.0000", "0.0000"],
        )

    def test_aviso_configurable_sale_despues_de_guardar_y_no_incluye_motivo(self):
        from django.core import mail
        from .models import AvisoSurge, EnvioAvisoSurge, ParametrosSurge

        ParametrosSurge.objects.create(
            dias_habiles_auditor=5, dias_responder_observacion=10,
            dias_confirmar_o_apelar=7, apelaciones_por_item=1, meses_presentar_reintegro=18,
        )
        AvisoSurge.objects.create(
            evento=AvisoSurge.Evento.OBSERVADA, activo=True,
            asunto="Actualización de cobertura", plantilla="Estado: {estado}\n{enlace}",
        )
        self.membresia.auditoria_medica = True
        self.membresia.save()
        base = f"/api/surge/auditoria/{self.a.pk}/solicitudes/{self.propia.pk}/"
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            respuesta = self.cliente_institucional.post(base + "decision/", {
                "accion": "observar", "motivo": "Diagnóstico sintético reservado",
            })
            self.assertEqual(respuesta.status_code, 200, respuesta.data)
            self.assertEqual(len(mail.outbox), 0)
            self.assertEqual(self.propia.avisos.get().estado, EnvioAvisoSurge.Estado.PENDIENTE)
        self.assertEqual(len(callbacks), 1)
        self.assertEqual(self.propia.avisos.get().estado, EnvioAvisoSurge.Estado.ENVIADO)
        self.assertEqual(mail.outbox[0].to, [self.cuenta.email])
        self.assertIn("Estado: Observado", mail.outbox[0].body)
        self.assertIn(f"/mi/surge/solicitudes/{self.propia.pk}", mail.outbox[0].body)
        self.assertNotIn("Diagnóstico", mail.outbox[0].body)
        detalle = self.cliente_institucional.get(base)
        self.assertEqual(detalle.data["avisos"][0]["estado"], "Enviado")

    def test_documentos_del_reenvio_quedan_vinculados_a_la_respuesta(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .models import ParametrosSurge

        ParametrosSurge.objects.create(
            dias_habiles_auditor=5, dias_responder_observacion=10,
            dias_confirmar_o_apelar=7, apelaciones_por_item=1, meses_presentar_reintegro=18,
        )
        self.membresia.auditoria_medica = True
        self.membresia.save()
        auditor = self.cliente_institucional
        afiliado = self.cliente(self.cuenta)
        base = f"/api/surge/auditoria/{self.a.pk}/solicitudes/{self.propia.pk}/"
        portal = f"/api/mi/surge/solicitudes/{self.propia.pk}/"
        observado = auditor.post(base + "decision/", {"accion": "observar", "motivo": "Adjuntá la orden."})
        self.assertEqual(observado.status_code, 200, observado.data)

        self.assertEqual(afiliado.get(portal).data["certificados_renovables"], [])
        invalida = afiliado.post(portal, {
            "accion": "reenviar", "motivo": "Ejemplo",
            "certificados": '[{"indice":0,"clave":"documento_cud","vencimiento":"2030-01-01"}]',
            "adjuntos": [SimpleUploadedFile("orden.pdf", b"%PDF-1.4", "application/pdf")],
        }, format="multipart")
        self.assertEqual(invalida.status_code, 400)
        self.assertIn("certificados", invalida.data)

        def reenviar(contenido):
            return afiliado.post(portal, {
                "accion": "reenviar", "motivo": "Adjunto la orden solicitada.",
                "adjuntos": [SimpleUploadedFile("orden.pdf", contenido, "application/pdf")],
            }, format="multipart")

        with TemporaryDirectory() as temporal:
            storage = FileSystemStorage(location=temporal)
            with patch("apps.surge.solicitudes.almacenamiento", return_value=storage), patch(
                "apps.surge.auditoria.almacenamiento", return_value=storage,
            ):
                falso = reenviar(b"<html>")
                self.assertEqual(falso.status_code, 400, falso.data)
                self.propia.refresh_from_db()
                self.assertEqual(self.propia.estado, "observado")
                correcto = reenviar(b"%PDF-1.4")
                self.assertEqual(correcto.status_code, 200, correcto.data)
                self.assertEqual(correcto.data["estado_codigo"], "pendiente")
                respuesta = self.propia.historial.get(accion="reenviar")
                adjunto = respuesta.adjuntos.get()
                self.assertEqual(adjunto.solicitud_id, self.propia.pk)
                self.assertEqual(afiliado.get(portal).data["historial"][-1]["adjuntos"][0]["id"], adjunto.pk)
                self.assertEqual(auditor.get(base).data["historial"][-1]["adjuntos"][0]["nombre"], "orden.pdf")
                descarga = auditor.get(f"/api/surge/auditoria/{self.a.pk}/adjuntos/{adjunto.pk}/")
                self.assertEqual(descarga.status_code, 200)
                self.assertEqual(b"".join(descarga.streaming_content), b"%PDF-1.4")
                self.assertEqual(reenviar(b"%PDF-1.4").status_code, 409)
                self.assertEqual(self.propia.adjuntos.count(), 1)

    def test_auditoria_2_recibe_solo_apelaciones_de_su_financiador(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .models import ParametrosSurge

        ParametrosSurge.objects.create(
            dias_habiles_auditor=5, dias_responder_observacion=10,
            dias_confirmar_o_apelar=7, apelaciones_por_item=1, meses_presentar_reintegro=18,
        )
        self.membresia.auditoria_medica = True
        self.membresia.save()
        usuarios = get_user_model().objects
        administracion = usuarios.create_user("admin-surge@example.test", nombre="Administración")
        externo = usuarios.create_user("externo-surge@example.test", nombre="Auditor externo")
        MembresiaFinanciador.objects.create(financiador=self.a, usuario=administracion, rol="admin")
        MembresiaFinanciador.objects.create(financiador=self.a, usuario=externo, rol="auditor", perfil_surge="externo")
        cliente_admin, cliente_externo = APIClient(), APIClient()
        cliente_admin.force_authenticate(administracion)
        cliente_externo.force_authenticate(externo)
        base = f"/api/surge/auditoria/{self.a.pk}"
        config = f"{base}/circuito-apelaciones/"
        self.assertEqual(cliente_admin.put(config, {"segunda_instancia_activa": True, "integrantes": [externo.pk]}).status_code, 200)
        self.assertEqual(cliente_externo.get(config).status_code, 403)
        self.assertEqual(cliente_externo.get(f"{base}/solicitudes/").data["results"], [])
        original = self.cliente_institucional
        decision = f"{base}/solicitudes/{self.propia.pk}/decision/"
        self.assertEqual(original.post(decision, {"accion": "autorizar", "cantidad": "6", "motivo": "Primera evaluación"}).status_code, 200)
        afiliado = self.cliente(self.cuenta)
        with TemporaryDirectory() as temporal, patch(
            "apps.surge.solicitudes.almacenamiento", return_value=FileSystemStorage(location=temporal),
        ):
            apelacion = afiliado.post(f"/api/mi/surge/solicitudes/{self.propia.pk}/", {
                "accion": "apelar", "item_apelado": "__prestacion__", "motivo": "Informe ampliado",
                "adjuntos": [SimpleUploadedFile("informe.pdf", b"%PDF-1.4", "application/pdf")],
            }, format="multipart")
        self.assertEqual(apelacion.status_code, 200, apelacion.data)
        self.assertEqual(original.post(decision, {"accion": "autorizar", "cantidad": "10"}).status_code, 404)
        resultados = cliente_externo.get(f"{base}/solicitudes/").data["results"]
        self.assertEqual([fila["id"] for fila in resultados], [self.propia.pk])
        self.assertTrue(resultados[0]["segunda_instancia"])
        self.assertEqual(cliente_externo.get(f"/api/surge/auditoria/{self.b.pk}/solicitudes/").status_code, 403)
        sin_integrante = cliente_admin.put(config, {"segunda_instancia_activa": False, "integrantes": []})
        self.assertEqual(sin_integrante.status_code, 400)
        cierre = cliente_externo.post(decision, {"accion": "autorizar", "cantidad": "10"})
        self.assertEqual(cierre.status_code, 200)
        self.assertTrue(cierre.data["volver_a_bandeja"])
        self.assertEqual(cliente_externo.get(f"{base}/solicitudes/{self.propia.pk}/").status_code, 404)
        recibos = cliente_externo.get(f"{base}/solicitudes/?estado=mis_resoluciones").data["results"]
        self.assertEqual(len(recibos), 1)
        self.assertEqual(set(recibos[0]), {"id", "numero", "fecha", "resultado"})
        self.assertEqual(cliente_externo.get(f"/api/financiadores/{self.a.pk}/planes/").status_code, 403)
        self.assertEqual(cliente_externo.get(f"{base}/solicitudes/").data["results"], [])

    def test_pedido_adicional_conserva_expediente_y_reutiliza_documentos_vigentes(self):
        from datetime import timedelta
        from .models import ParametrosSurge

        ParametrosSurge.objects.create(
            dias_habiles_auditor=5, dias_responder_observacion=10,
            dias_confirmar_o_apelar=7, apelaciones_por_item=1, meses_presentar_reintegro=18,
        )
        self.membresia.auditoria_medica = True
        self.membresia.save()
        self.ajena.afiliado.numero = "A-02"
        self.ajena.afiliado.save(update_fields=["numero"])
        actor = get_user_model().objects.create(email="pedidos-surge@example.test", is_superuser=True)
        borrador = VersionPrestacionSurge.objects.create(
            prestacion=self.version.prestacion, grupo="Terapias", categoria="tratamiento", tipo="uso_unico",
            vigente_desde=date(2025, 1, 1), norma_origen="Sintética",
            items=[{"clave": "terapia", "nombre": "Terapia puntual"}],
            documentos=[{"clave": "cud", "formatos": ["application/pdf"], "obligatorio": True}],
        )
        version = VersionPrestacionSurge.publicar(borrador.pk, actor)
        self.propia.version = version
        self.propia.respuestas = {"item_terapia": "10"}
        self.propia.save(update_fields=["version", "respuestas"])
        portal = self.cliente(self.cuenta)
        ingreso = {"documento": self.cuenta.documento, "numero_afiliado": "A-01", "expediente_anterior_id": self.propia.pk}
        formulario = f"/api/mi/surge/prestaciones/{version.prestacion_id}/"
        self.assertEqual(portal.post(formulario, ingreso).status_code, 404)
        self.propia.estado = SolicitudSurge.Estado.ACEPTADO
        self.propia.save(update_fields=["estado"])
        archivo = AdjuntoSurge.objects.create(
            solicitud=self.propia, clave="documento_cud", nombre="cud.pdf", ruta="surge/cud.pdf",
            content_type="application/pdf", tamano=8, vencimiento=timezone.localdate() - timedelta(days=1),
        )
        datos = {**ingreso, "version_id": version.pk, "clave_envio": str(uuid4()), "item_terapia": "3"}
        altas = "/api/mi/surge/solicitudes/"
        self.assertEqual(portal.post(altas, datos).status_code, 400)
        archivo.vencimiento = timezone.localdate() + timedelta(days=1)
        archivo.save(update_fields=["vencimiento"])
        esquema = portal.post(formulario, ingreso)
        self.assertTrue(esquema.data["documentos"][0]["reutilizable"])
        self.assertNotIn("item_terapia", esquema.data["respuestas_previas"])
        creado = portal.post(altas, datos)
        self.assertEqual(creado.status_code, 201, creado.data)
        adicional = SolicitudSurge.objects.get(pk=creado.data["id"])
        self.assertEqual(adicional.expediente_anterior, self.propia)
        self.assertEqual(list(adicional.adjuntos_reutilizados.all()), [archivo])
        self.assertEqual(self.propia.respuestas["item_terapia"], "10")
        self.assertEqual(adicional.respuestas["item_terapia"], "3")
        base = f"/api/surge/auditoria/{self.a.pk}/solicitudes/"
        detalle = self.cliente_institucional.get(f"{base}{adicional.pk}/").data
        self.assertTrue(detalle["adjuntos"][0]["reutilizado"])
        self.assertEqual(detalle["expedientes_vinculados"][0]["id"], self.propia.pk)
        anterior = self.cliente_institucional.get(f"{base}{self.propia.pk}/").data
        self.assertEqual(anterior["expedientes_vinculados"][0]["id"], adicional.pk)

    def test_alertas_de_cantidad_repedido_duplicados_y_certificados_se_pueden_filtrar(self):
        from datetime import timedelta
        from .models import EventoSolicitudSurge

        self.membresia.auditoria_medica = True
        self.membresia.save()
        hoy = timezone.localdate()
        self.propia.estado = SolicitudSurge.Estado.ACEPTADO
        self.propia.save(update_fields=["estado"])
        EventoSolicitudSurge.objects.create(
            solicitud=self.propia, auditor=self.usuario, accion="autorizar",
            estado_anterior="pendiente", estado_resultante="aceptado",
            cantidades={"pedido": "10", "autorizado": "10"},
        )
        repedido = SolicitudSurge.objects.create(
            cuenta=self.cuenta, afiliado=self.propia.afiliado, version=self.version,
            clave_envio=uuid4(), huella_envio="0" * 64, respuestas={"campo_pedido": "12"},
            plazo_auditoria=timezone.now(),
        )
        prestacion = PrestacionSurge.objects.create(codigo="duplicados", nombre="Terapias")
        version = VersionPrestacionSurge.objects.create(
            prestacion=prestacion, grupo="Terapias", categoria="tratamiento", tipo="uso_unico",
            vigente_desde=date(2025, 1, 1), norma_origen="Sintética",
            items=[{"clave": "a", "disciplina": "Kinesiología"}, {"clave": "b", "disciplina": " kinesiología "}],
        )
        con_certificados = SolicitudSurge.objects.create(
            cuenta=self.cuenta, afiliado=self.propia.afiliado, version=version,
            clave_envio=uuid4(), huella_envio="0" * 64,
            respuestas={
                "item_a": "4", "item_b": "6", "profesional_a": "MN 123", "profesional_b": "mn  123",
                "campo_vigente_hasta": (hoy + timedelta(days=10)).isoformat(),
            },
            plazo_auditoria=timezone.now(),
        )
        for clave, fecha in (("rnp", hoy - timedelta(days=1)), ("cud", hoy + timedelta(days=1))):
            AdjuntoSurge.objects.create(
                solicitud=con_certificados, clave=f"documento_{clave}", nombre=f"{clave}.pdf",
                ruta=f"surge/{clave}-alerta.pdf", content_type="application/pdf", tamano=8,
                vencimiento=fecha,
            )
        url = f"/api/surge/auditoria/{self.a.pk}/solicitudes/"
        get = self.cliente_institucional.get
        listado = get(url, {"alerta": "autorizacion_vigente"})
        self.assertEqual(listado.status_code, 200, listado.data)
        self.assertEqual([fila["id"] for fila in listado.data["results"]], [repedido.pk])
        self.assertEqual(
            {alerta["codigo"] for alerta in listado.data["results"][0]["alertas"]},
            {"cantidad_mayor", "autorizacion_vigente"},
        )
        detalle = get(f"{url}{con_certificados.pk}/")
        self.assertEqual(
            {alerta["codigo"] for alerta in detalle.data["alertas"]},
            {"profesional_duplicado", "disciplina_duplicada", "certificado_vencido", "certificado_vence_antes"},
        )
        self.assertEqual(detalle.data["estado"], SolicitudSurge.Estado.PENDIENTE)

    def test_parametros_requisitos_y_decision_ampliada(self):
        from datetime import timedelta

        usuarios = get_user_model().objects
        gestor = usuarios.create_user("gestor-requisitos@example.test", nombre="Gestor")
        config = usuarios.create_user("plazos@example.test", nombre="Configuración", is_superuser=True)
        MembresiaFinanciador.objects.create(financiador=self.a, usuario=gestor, rol="admin")
        gestor_api, config_api = APIClient(), APIClient()
        gestor_api.force_authenticate(gestor)
        config_api.force_authenticate(config)
        url = "/api/surge/configuracion/parametros/"
        plazos = {
            "dias_habiles_auditor": 5, "dias_responder_observacion": 10,
            "dias_confirmar_o_apelar": 7, "apelaciones_por_item": 1, "meses_presentar_reintegro": 18,
        }
        self.assertEqual(gestor_api.put(url, plazos, format="json").status_code, 403)
        self.assertEqual(config_api.put(url, {**plazos, "dias_habiles_auditor": 0}, format="json").status_code, 400)
        self.assertEqual(config_api.put(url, plazos, format="json").status_code, 200)
        self.assertEqual(config_api.get(url).data, plazos)
        requisitos = {
            "base_id": self.version.pk, "publicar": True,
            "requisitos": {"campos_extra": [
                {"clave": "informe", "tipo": "texto", "responsable": "auditor", "obligatorio": True},
            ]},
        }
        destino = f"/api/surge/financiadores/{self.a.pk}/requisitos/"
        self.assertEqual(gestor_api.post(f"/api/surge/financiadores/{self.b.pk}/requisitos/", requisitos, format="json").status_code, 403)
        guardado = gestor_api.post(destino, requisitos, format="json")
        self.assertEqual(guardado.status_code, 200, guardado.data)
        self.propia.requisitos_id = guardado.data["id"]
        self.propia.save(update_fields=["requisitos"])
        self.membresia.auditoria_medica = True
        self.membresia.save()
        hoy = timezone.localdate()
        certificado = AdjuntoSurge.objects.create(
            solicitud=self.propia, clave="documento_cud", nombre="cud.pdf", ruta="surge/vigencia.pdf",
            content_type="application/pdf", tamano=8, vencimiento=hoy + timedelta(days=1),
        )
        ruta = f"/api/surge/auditoria/{self.a.pk}/solicitudes/{self.propia.pk}/"
        auditor = self.cliente_institucional
        self.assertEqual(auditor.post(ruta + "decision/", {"accion": "autorizar", "cantidad": "10"}).status_code, 400)
        decision = auditor.post(ruta + "decision/", {
            "accion": "autorizar", "cantidad": "10", "respuestas": {"campo_informe": "Dato interno"},
        }, format="json")
        self.assertEqual(decision.status_code, 200, decision.data)
        self.propia.refresh_from_db()
        self.assertEqual(self.propia.autorizada_hasta, min(certificado.vencimiento, date(hoy.year, 12, 31)))
        datos_extra = {"item": "__prestacion__", "cantidad": 2, "motivo": "Continuidad", "clave": str(uuid4())}
        self.assertEqual(auditor.post(ruta + "sesiones-extra/", datos_extra, format="json").status_code, 200)
        self.assertEqual(auditor.post(ruta + "sesiones-extra/", datos_extra, format="json").status_code, 200)
        self.assertEqual(self.propia.historial.filter(accion="sesiones_extra").count(), 1)
        historial = self.cliente(self.cuenta).get(f"/api/mi/surge/solicitudes/{self.propia.pk}/").data["historial"]
        self.assertNotIn("campos_auditoria", historial[0]["cantidades"])

    def test_vincula_empadronamiento_existente_y_avisa_una_vez_al_vencer(self):
        from datetime import timedelta
        from django.core import mail
        from apps.financiadores.models import EmpadronamientoSurge
        from .models import AvisoSurge
        from .renovaciones import vencimientos_pendientes

        self.membresia.auditoria_medica = True
        self.membresia.save()
        cronica = VersionPrestacionSurge.objects.create(
            prestacion=self.version.prestacion, grupo="Crónicas", categoria="medicamento", tipo="cronica",
            requiere_reintegro=True, vigente_desde=date(2025, 1, 1), norma_origen="sintética",
            meses_empadronamiento=6,
        )
        self.propia.version = cronica
        self.propia.estado = SolicitudSurge.Estado.ACEPTADO
        self.propia.save(update_fields=["version", "estado"])
        def registro(afiliado):
            return EmpadronamientoSurge.objects.create(
                afiliado=afiliado, diagnostico_sistema="CIE10", diagnostico_codigo="Z00",
                estado=EmpadronamientoSurge.Estado.ACEPTADO,
                estado_fecha=timezone.localdate() - timedelta(days=200), actualizado_por=self.usuario,
            )
        ajeno = registro(self.ajena.afiliado)
        propio = registro(self.propia.afiliado)
        url = f"/api/surge/auditoria/{self.a.pk}/solicitudes/{self.propia.pk}/empadronamiento/"
        api = self.cliente_institucional
        self.assertEqual([fila["id"] for fila in api.get(url).data], [propio.pk])
        self.assertEqual(api.put(url, {"empadronamiento_id": ajeno.pk}).status_code, 404)
        self.assertEqual(api.put(url, {"empadronamiento_id": propio.pk}).status_code, 200)
        AvisoSurge.objects.create(
            evento=AvisoSurge.Evento.VENCIMIENTO, activo=True, asunto="Renovación",
            plantilla="Estado: {estado}\n{enlace}",
        )
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(vencimientos_pendientes(), 1)
            self.assertEqual(vencimientos_pendientes(), 0)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(self.propia.avisos.get().evento, AvisoSurge.Evento.VENCIMIENTO)

    def test_certificados_segun_documentos_y_respuestas_de_la_version(self):
        from .solicitudes import requisitos_certificado

        self.version.documentos = [
            {"clave": "constancia", "tipo_certificado": "cud", "etiqueta": "Certificado de discapacidad",
             "formatos": ["application/pdf"]},
            {"clave": "rnp", "visible_si": {"campo": "pedido", "valor": "12"}, "formatos": ["application/pdf"]},
        ]
        self.assertEqual(requisitos_certificado(self.propia), {
            "documento_constancia": ("CUD", "Certificado de discapacidad"),
        })
        self.propia.respuestas["campo_pedido"] = "12"
        self.assertEqual(set(requisitos_certificado(self.propia)), {"documento_constancia", "documento_rnp"})
        self.version.documentos[1]["tipo_certificado"] = ""
        self.assertNotIn("documento_rnp", requisitos_certificado(self.propia))

    def test_certificado_renovado_en_observacion_habilita_la_autorizacion(self):
        from datetime import timedelta
        from django.core.files.uploadedfile import SimpleUploadedFile
        from .models import ParametrosSurge

        ParametrosSurge.objects.create(
            dias_habiles_auditor=5, dias_responder_observacion=10, dias_confirmar_o_apelar=7,
            apelaciones_por_item=1, meses_presentar_reintegro=18,
        )
        self.membresia.auditoria_medica = True
        self.membresia.save()
        hoy = timezone.localdate()
        AdjuntoSurge.objects.create(
            solicitud=self.propia, clave="documento_rnp", nombre="rnp.pdf", ruta="surge/vencido.pdf",
            content_type="application/pdf", tamano=8, vencimiento=hoy - timedelta(days=1),
        )
        auditor = self.cliente_institucional
        decision = f"/api/surge/auditoria/{self.a.pk}/solicitudes/{self.propia.pk}/decision/"
        autorizar = {"accion": "autorizar", "cantidad": "10"}
        self.assertEqual(auditor.post(decision, autorizar).status_code, 400)
        self.assertEqual(auditor.post(decision, {"accion": "observar", "motivo": "Renová el RNP."}).status_code, 200)
        import json

        with TemporaryDirectory() as temporal, patch(
            "apps.surge.solicitudes.almacenamiento", return_value=FileSystemStorage(location=temporal),
        ):
            afiliado = self.cliente(self.cuenta)
            reenviada = afiliado.post(f"/api/mi/surge/solicitudes/{self.propia.pk}/", {
                "accion": "reenviar", "motivo": "Renovado.",
                "certificados": json.dumps([{"indice": 0, "clave": "documento_rnp",
                                              "vencimiento": (hoy + timedelta(days=1)).isoformat()}]),
                "adjuntos": [SimpleUploadedFile("nuevo.pdf", b"%PDF-1.4", "application/pdf")],
            }, format="multipart")
        self.assertEqual(reenviada.status_code, 200, reenviada.data)
        self.assertEqual(auditor.post(decision, autorizar).status_code, 200)
        self.assertEqual(self.propia.adjuntos.filter(clave="documento_rnp").count(), 2)

    def test_perfil_exclusivo_por_financiador(self):
        admin = get_user_model().objects.create_user("gestion-surge@example.test", nombre="Gestión")
        MembresiaFinanciador.objects.create(financiador=self.a, usuario=admin, rol="admin")
        gestion = APIClient()
        gestion.force_authenticate(admin)
        ruta = f"/api/financiadores/{self.a.pk}"
        datos = {"email": self.usuario.email, "nombre": "Auditor", "rol": "auditor", "perfil_surge": "medico"}
        self.assertEqual(gestion.post(f"{ruta}/usuarios/", datos | {"auditoria_medica": True}).status_code, 400)
        alta = gestion.post(f"{ruta}/usuarios/", datos)
        self.assertEqual(alta.status_code, 201, alta.data)
        cliente = self.cliente_institucional
        lista = cliente.get("/api/financiadores/").data["results"]
        self.assertEqual(lista[0]["perfil_surge"], "medico")
        self.assertTrue(lista[0]["audita_surge"])
        self.assertNotIn("planes_activos", lista[0])
        membresias = cliente.get("/api/usuarios/me/").data["financiadores"]
        self.assertEqual(next(m for m in membresias if m["id"] == self.a.pk)["perfil_surge"], "medico")
        for seccion in ("planes", "usuarios", "facturas", "aranceles"):
            self.assertEqual(cliente.get(f"{ruta}/{seccion}/").status_code, 403, seccion)
        self.assertEqual(cliente.get(f"/api/financiadores/{self.b.pk}/planes/").status_code, 200)
        bandeja = f"/api/surge/auditoria/{self.a.pk}/solicitudes/"
        self.assertEqual(cliente.get(bandeja).status_code, 200)
        self.assertEqual(cliente.get(bandeja + "?estado=mis_resoluciones").status_code, 403)
        self.assertEqual(cliente.get(bandeja + "?estado=resueltas").data["results"], [])
        self.assertEqual(gestion.post(f"{ruta}/usuarios/", datos | {"perfil_surge": "externo"}).status_code, 201)
        self.assertEqual(cliente.get(bandeja).status_code, 403)
        self.assertEqual(cliente.get(f"{ruta}/planes/").status_code, 403)

    def test_tope_informa_sin_bloquear_y_suma_solo_aceptadas_del_periodo(self):
        from decimal import Decimal
        from .models import EventoSolicitudSurge

        self.membresia.auditoria_medica = True
        self.membresia.save()
        base = f"/api/surge/auditoria/{self.a.pk}/solicitudes/"
        cliente = self.cliente_institucional
        hoy = date(2026, 3, 10)

        def crear(fecha, cantidad, anterior=None):
            solicitud = SolicitudSurge.objects.create(
                cuenta=self.cuenta, afiliado=self.propia.afiliado, version=self.version,
                clave_envio=uuid4(), huella_envio="0" * 64, respuestas={"campo_pedido": "20"},
                plazo_auditoria=timezone.now(), estado="aceptado", autorizada_desde=fecha,
                expediente_anterior=anterior,
            )
            EventoSolicitudSurge.objects.create(
                solicitud=solicitud, auditor=self.usuario, accion="autorizar_parcial",
                estado_anterior="pendiente", estado_resultante="confirmacion",
                cantidades={"pedido": "20", "autorizado": str(cantidad)},
            )
            solicitud.historial.update(creado_en=timezone.now().replace(year=fecha.year, month=fecha.month, day=fecha.day, hour=12))
            return solicitud

        inicial = crear(date(2025, 12, 31), 4)
        adicional = crear(date(2026, 2, 28), 3, inicial)
        actual = crear(hoy, 5)
        self.propia.expediente_anterior = adicional
        self.propia.save(update_fields=["expediente_anterior"])
        extra = EventoSolicitudSurge.objects.create(
            solicitud=adicional, auditor=self.usuario, accion="sesiones_extra",
            estado_anterior="aceptado", estado_resultante="aceptado", cantidades={"extra": 2},
        )
        EventoSolicitudSurge.objects.filter(pk=extra.pk).update(creado_en=timezone.now().replace(year=2026, month=3, day=5))
        EventoSolicitudSurge.objects.filter(solicitud=actual).update(cantidades={"items": [
            {"clave": "a", "autorizado": "2"}, {"clave": "b", "autorizado": "3"},
        ]})
        url = f"{base}{self.propia.pk}/"
        fecha_real = timezone.localdate
        with patch("apps.surge.alertas.timezone.localdate", side_effect=lambda valor=None: fecha_real(valor) if valor else hoy):
            self.assertIsNone(cliente.get(url).data["tope"])
            for periodo, total in (("mes", 7), ("anio", 10), ("tratamiento", 9)):
                with self.subTest(periodo=periodo):
                    reglas = {"periodo_tope": periodo, "tope_por_afiliado": 17}
                    VersionPrestacionSurge.objects.filter(pk=self.version.pk).update(reglas=reglas)
                    detalle = cliente.get(url).data
                    self.assertEqual(int(detalle["tope"]["autorizado"]), total)
                    self.assertEqual(int(detalle["tope"]["pedido"]), 10)
                    self.assertEqual(detalle["tope"]["superado"], total + 10 > 17)
                    filtradas = cliente.get(base, {"alerta": "tope_afiliado"}).data["results"]
                    self.assertEqual(self.propia.pk in [fila["id"] for fila in filtradas], total + 10 > 17)
        autorizada = cliente.post(url + "decision/", {"accion": "autorizar", "cantidad": "10"})
        self.assertEqual(autorizada.status_code, 200, autorizada.data)
        self.assertEqual(autorizada.data["estado"], "aceptado")
        tope = cliente.get(url).data["tope"]
        self.assertEqual(Decimal(tope["autorizado"]), 19)
        self.assertEqual(int(tope["pedido"]), 0)

    def test_reglas_rechazan_topes_invalidos(self):
        from django.core.exceptions import ValidationError

        for valor in (0, -2, True, "15", 2.5):
            self.version.reglas = {"tope_por_afiliado": valor}
            with self.assertRaisesMessage(ValidationError, "cantidad entera positiva"):
                self.version.full_clean()
        self.version.reglas = {"tope_por_afiliado": 10, "periodo_tope": "semana"}
        with self.assertRaisesMessage(ValidationError, "período válido"):
            self.version.full_clean()

    def test_bandeja_prioriza_vencimientos_y_orden_manual_antes_de_paginar(self):
        from datetime import timedelta

        self.membresia.auditoria_medica = True
        self.membresia.save()
        ruta = f"/api/surge/auditoria/{self.a.pk}/solicitudes/"
        ahora = timezone.now()

        def crear(estado, dias):
            return SolicitudSurge.objects.create(
                cuenta=self.cuenta, afiliado=self.propia.afiliado, version=self.version, estado=estado,
                clave_envio=uuid4(), huella_envio="0" * 64, auditor_apelacion=self.usuario,
                plazo_auditoria=ahora + timedelta(days=dias),
            )

        def ids(**params):
            respuesta = self.cliente_institucional.get(ruta, params)
            self.assertEqual(respuesta.status_code, 200, respuesta.data)
            self.assertTrue(all(fila["creada_en"] for fila in respuesta.data["results"]))
            return [fila["id"] for fila in respuesta.data["results"]]

        rechazada = crear("rechazado", -10)
        aceptada = crear("aceptado", -8)
        confirmacion = crear("confirmacion", -6)
        observada = crear("observado", -4)
        apelacion = crear("apelacion", -1)
        futura = crear("pendiente", 2)
        for fila, accion in [(aceptada, "autorizar"), (rechazada, "rechazar"), (aceptada, "sesiones_extra")]:
            fila.historial.create(auditor=self.usuario, accion=accion, estado_anterior="pendiente", estado_resultante=fila.estado)
        prioridad = [apelacion.pk, self.propia.pk, futura.pk, observada.pk, confirmacion.pk, rechazada.pk, aceptada.pk]
        self.assertEqual(ids(), prioridad)
        self.assertEqual(ids(orden="invalido"), prioridad)
        self.assertEqual(ids(estado="resueltas"), [rechazada.pk, aceptada.pk])
        self.assertEqual(ids(orden="-plazo_auditoria")[:3], prioridad[:3][::-1])
        self.assertEqual(ids(orden="-creada_en"), sorted(prioridad, reverse=True))
        self.assertEqual(ids(orden="estado")[0], aceptada.pk)
        for campo in ("afiliado", "prestacion", "alertas", "-alertas"):
            self.assertCountEqual(ids(orden=campo), prioridad)
        otras = [crear("pendiente", 3).pk for _ in range(25)]
        self.assertEqual(ids(estado="pendiente", orden="-numero"), otras[::-1])
        self.assertEqual(ids(estado="pendiente", orden="-numero", page=2), [futura.pk, self.propia.pk])
