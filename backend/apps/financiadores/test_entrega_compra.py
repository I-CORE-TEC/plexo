from datetime import timedelta
from unittest.mock import patch

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.accounts import credenciales
from apps.accounts.models import CorreoInstitucionalOutbox, Usuario
from . import models as m
from .test_ordenes_compra import OrdenesCompraSetup
from .test_prescripciones_autorizacion import ALMACENAMIENTOS_CLINICOS, PDF


class EntregaCompraSetup(OrdenesCompraSetup):
    def setUp(self):
        super().setUp()
        politica = patch("apps.accounts.correo_outbox.politica", return_value={})
        politica.start()
        self.addCleanup(politica.stop)
        self.tesorero = Usuario.objects.create_user("pagos@example.test", "clave", nombre="Tesorería")
        m.MembresiaFinanciador.objects.create(
            financiador=self.financiador, usuario=self.tesorero, rol="operador", tesoreria_proveedores=True,
        )
        self.parametros = m.ParametrosCompras.objects.create(financiador=self.financiador, minimo_presupuestos=1)
        self.ruta = f"{self.base}{self.caso_compra.pk}/"

    def orden(self, anticipado=False):
        total = self.cotizar(self.proveedores[0], 100)
        self.assertEqual(total.status_code, 201, total.data)
        seleccion = self.seleccionar(total.data["id"], motivo_eleccion="precio")
        self.assertEqual(seleccion.status_code, 200, seleccion.data)
        modalidad = "anticipado" if anticipado else "cuenta_corriente"
        orden = self.emitir(seleccion.data["id"], modalidad=modalidad, plazo_pago=None if anticipado else 15)
        self.assertEqual(orden.status_code, 200, orden.data)
        return orden.data["id"]

    def facturar(self, usuario=None, **extra):
        orden = self.caso_compra.ordenes.get(anulada_en__isnull=True)
        datos = {
            "cuit_proveedor": orden.datos_emitidos["cuit"], "producto": orden.datos_emitidos["producto"],
            "cantidad": orden.datos_emitidos["cantidad"], "fecha": self.hoy.isoformat(), "trazable": "false",
            "tipo": "factura", "letra": "B", "punto_venta": "1", "numero": "12", "importe": orden.total,
            "cae": "12345678901234", "pdf": SimpleUploadedFile("factura.pdf", PDF, content_type="application/pdf"),
        }
        return self.post("factura-proveedor", {**datos, **extra}, usuario=usuario or self.cargador, formato="multipart")

    def constancia(self, factura_id, usuario=None, numero="PAGO-FICTICIO-1"):
        return self.post("registrar-pago", {
            "factura_id": factura_id, "fecha": self.hoy.isoformat(), "numero_orden_pago": numero,
            "comprobante": SimpleUploadedFile("comprobante.pdf", PDF, content_type="application/pdf"),
        }, usuario=usuario or self.tesorero, formato="multipart")


@override_settings(STORAGES=ALMACENAMIENTOS_CLINICOS)
class EntregaCompraTests(EntregaCompraSetup, APITestCase):
    def test_entrega_enviada_con_pdf_y_aviso_con_punto_de_retiro(self):
        self.afiliado.email = "afiliado@example.test"
        self.afiliado.save(update_fields=["email"])
        orden = self.orden()
        respuesta = self.post("emitir-entrega", {"orden_id": orden})
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        entrega = m.AutorizacionEntregaCompra.objects.get(pk=respuesta.data["id"])
        self.assertEqual(entrega.vence, self.hoy + timedelta(days=30))
        self.assertEqual(entrega.orden.caso.estado, "para_retirar")
        self.assertIsNone(getattr(entrega, "tarea_aviso", None))
        trabajos = CorreoInstitucionalOutbox.objects.all()
        self.assertEqual(trabajos.count(), 2)
        self.assertEqual(trabajos[0].solicitud, {"tipo": "entrega-proveedor", "entrega_id": entrega.pk})
        self.assertEqual(self.post("emitir-entrega", {"orden_id": orden}).data["id"], entrega.pk)
        self.assertEqual(trabajos.count(), 2)
        with patch.object(credenciales, "exigir_configuracion_correo"):
            for trabajo in trabajos:
                self.assertEqual(credenciales.procesar_solicitud_correo(trabajo.solicitud), "enviado")
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(mail.outbox[0].to, [self.proveedores[0].correo_ordenes])
        pdf = mail.outbox[0].attachments[0].content
        self.assertIn(b"Droga de prueba", pdf)
        self.assertIn(b"Medicamento de prueba", pdf)
        self.assertIn(b"Jefatura de Compras", pdf)
        self.assertEqual(mail.outbox[1].to, ["afiliado@example.test"])
        self.assertIn("Lugar de entrega ficticio", mail.outbox[1].body)
        self.assertNotIn(self.afiliado.documento, mail.outbox[1].body)

    def test_pago_anticipado_retiene_avisos_y_tesoreria_habilita_tarea_manual(self):
        orden = self.orden(anticipado=True)
        respuesta = self.post("emitir-entrega", {"orden_id": orden})
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        entrega = m.AutorizacionEntregaCompra.objects.get(pk=respuesta.data["id"])
        self.assertEqual(entrega.orden.caso.estado, "esperando_pago")
        self.assertIsNone(entrega.aviso_publicado_en)
        self.assertFalse(CorreoInstitucionalOutbox.objects.exists())
        pago = {"orden_id": orden, "fecha": self.hoy.isoformat()}
        self.assertEqual(self.post("pago-anticipado", pago).status_code, 403)
        self.assertEqual(self.post("pago-anticipado", pago, usuario=self.tesorero).status_code, 400)
        factura = self.facturar()
        self.assertEqual(factura.status_code, 200, factura.data)
        self.assertEqual(self.post("enviar-a-pago", {"factura_id": factura.data["id"]}).status_code, 200)
        constancia = self.constancia(factura.data["id"])
        self.assertEqual(constancia.status_code, 200, constancia.data)
        self.assertEqual(self.constancia(factura.data["id"]).data["id"], constancia.data["id"])
        entrega.refresh_from_db()
        self.assertEqual(entrega.retiro_desde, self.hoy)
        self.assertEqual(entrega.orden.caso.estado, "para_retirar")
        self.assertEqual(CorreoInstitucionalOutbox.objects.count(), 1)
        self.assertEqual(m.TareaAvisoEntregaCompra.objects.count(), 1)
        fila = self.client.get(self.base).data["results"][0]
        self.assertTrue(fila["aviso_manual_pendiente"])
        aviso = {"entrega_id": entrega.pk, "medio": "telefono"}
        self.assertEqual(self.post("aviso-entrega", aviso, usuario=self.cargador).status_code, 200)
        tarea = m.TareaAvisoEntregaCompra.objects.get(entrega=entrega)
        self.assertEqual(tarea.avisado_por, self.cargador)
        self.assertEqual(tarea.medio, "telefono")
        self.assertIsNotNone(tarea.avisado_en)
        self.assertFalse(self.client.get(self.base).data["results"][0]["aviso_manual_pendiente"])

    def test_dia_31_renueva_y_conserva_historial(self):
        orden = self.orden()
        inicial = self.post("emitir-entrega", {"orden_id": orden}).data
        vigente = m.AutorizacionEntregaCompra.objects.get(pk=inicial["id"])
        with patch.object(timezone, "localdate", return_value=self.hoy + timedelta(days=31)):
            ficha = self.client.get(f"{self.ruta}entrega/").data
            self.assertTrue(ficha["entrega"]["vencida"])
            self.assertTrue(ficha["puede_renovar"])
            renovada = self.post("emitir-entrega", {"orden_id": orden, "anterior_id": vigente.pk})
            self.assertEqual(renovada.status_code, 200, renovada.data)
            self.assertNotEqual(renovada.data["numero"], inicial["numero"])
            self.assertEqual(renovada.data["vence"], (self.hoy + timedelta(days=61)).isoformat())
        vigente.refresh_from_db()
        self.assertIsNotNone(vigente.cerrada_en)
        self.assertEqual(self.client.get(f"{self.ruta}entrega/").data["historial"][0]["id"], vigente.pk)
        self.assertEqual(vigente.renovacion.anterior_id, vigente.pk)

    def test_vence_y_jefatura_puede_anular_el_caso_con_documentos_conservados(self):
        orden = self.orden()
        inicial = self.post("emitir-entrega", {"orden_id": orden}).data
        with patch.object(timezone, "localdate", return_value=self.hoy + timedelta(days=31)):
            self.assertTrue(self.client.get(self.ruta).data["puede_anular"])
            anulada = self.post("anular", {"motivo": "desistimiento"})
            self.assertEqual(anulada.status_code, 200, anulada.data)
        self.assertEqual(m.CasoCompra.objects.get(pk=self.caso_compra.pk).estado, "anulado")
        entrega = m.AutorizacionEntregaCompra.objects.get(pk=inicial["id"])
        self.assertIsNotNone(entrega.cerrada_en)
        self.assertIsNotNone(entrega.orden.anulada_en)
        with patch.object(credenciales, "exigir_configuracion_correo"):
            self.assertEqual(credenciales.procesar_solicitud_correo(entrega.correo_proveedor.solicitud), "descartado")

    def pdf_entrega(self, entrega):
        from .entrega_compra import documento_entrega
        return documento_entrega(entrega)

    def test_pdf_incluye_forma_de_pago_y_quien_autorizo(self):
        self.jefe.nombre, self.jefe.apellido = "Marta", "Gómez"
        self.jefe.save(update_fields=["nombre", "apellido"])
        orden = self.orden()
        entrega = m.AutorizacionEntregaCompra.objects.get(pk=self.post("emitir-entrega", {"orden_id": orden}).data["id"])
        pdf = self.pdf_entrega(entrega)
        self.assertIn(b"Forma de pago: Cuenta corriente", pdf)
        self.assertIn("15 días".encode("cp1252"), pdf)
        self.assertIn("Autorizada por: Marta Gómez · Jefatura de Compras".encode("cp1252"), pdf)
        self.assertNotIn(b"Aprobaci", pdf)
        self.jefe.apellido = "Renombrada"
        self.jefe.save(update_fields=["apellido"])
        self.assertIn("Autorizada por: Marta Gómez".encode("cp1252"), self.pdf_entrega(entrega))
        entrega.datos_emitidos.pop("autorizada_por")
        self.assertIn("Autorizada por: Marta Renombrada".encode("cp1252"), self.pdf_entrega(entrega))

    def test_pdf_sin_nombre_usa_el_correo_como_autorizante(self):
        self.jefe.nombre = self.jefe.apellido = ""
        self.jefe.save(update_fields=["nombre", "apellido"])
        orden = self.orden(anticipado=True)
        seleccion = m.OrdenCompra.objects.get(pk=orden).seleccion
        seleccion.decidida_por = self.gerente
        seleccion.save(update_fields=["decidida_por"])
        self.gerente.nombre = self.gerente.apellido = ""
        self.gerente.save(update_fields=["nombre", "apellido"])
        entrega = m.AutorizacionEntregaCompra.objects.get(pk=self.post("emitir-entrega", {"orden_id": orden}).data["id"])
        self.assertEqual((entrega.datos_emitidos["firma"], entrega.datos_emitidos["autorizada_por"]), (self.jefe.email, self.jefe.email))
        pdf = self.pdf_entrega(entrega)
        self.assertIn(f"Autorizada por: {self.jefe.email} · Jefatura de Compras".encode("cp1252"), pdf)
        self.assertIn(f"Aprobación de Gerencia: {self.gerente.email}".encode("cp1252"), pdf)
        entrega.datos_emitidos.pop("autorizada_por")
        self.assertIn(f"Autorizada por: {self.jefe.email}".encode("cp1252"), self.pdf_entrega(entrega))

    def test_pdf_pago_anticipado_y_aprobacion_de_gerencia(self):
        orden = self.orden(anticipado=True)
        seleccion = m.OrdenCompra.objects.get(pk=orden).seleccion
        seleccion.decidida_por = self.gerente
        seleccion.save(update_fields=["decidida_por"])
        self.gerente.nombre, self.gerente.apellido = "Raúl", "Díaz"
        self.gerente.save(update_fields=["nombre", "apellido"])
        entrega = m.AutorizacionEntregaCompra.objects.get(pk=self.post("emitir-entrega", {"orden_id": orden}).data["id"])
        pdf = self.pdf_entrega(entrega)
        self.assertIn(b"Forma de pago: Pago anticipado", pdf)
        self.assertIn("Aprobación de Gerencia: Raúl Díaz".encode("cp1252"), pdf)

    def test_renovacion_muestra_al_usuario_que_renueva(self):
        otro = Usuario.objects.create_user("otro-jefe@example.test", "clave", nombre="Lucía", apellido="Pérez")
        self.designar(otro, "jefe")
        orden = self.orden()
        inicial = self.post("emitir-entrega", {"orden_id": orden}).data
        with patch.object(timezone, "localdate", return_value=self.hoy + timedelta(days=31)):
            renovada = self.post("emitir-entrega", {"orden_id": orden, "anterior_id": inicial["id"]}, usuario=otro)
            self.assertEqual(renovada.status_code, 200, renovada.data)
        entrega = m.AutorizacionEntregaCompra.objects.get(pk=renovada.data["id"])
        self.assertIn("Autorizada por: Lucía Pérez".encode("cp1252"), self.pdf_entrega(entrega))

    def test_historial_conserva_quien_emitio_la_oc_y_la_ae(self):
        orden = self.orden()
        entrega = self.post("emitir-entrega", {"orden_id": orden}).data
        historial = self.client.get(self.ruta).data["historial"]
        por_accion = {e["accion"]: e for e in historial}
        self.assertEqual(por_accion["orden_emitida"]["usuario"], self.jefe.nombre)
        self.assertEqual(por_accion["entrega_emitida"]["usuario"], self.jefe.nombre)
        self.assertEqual(por_accion["entrega_emitida"]["motivo"], entrega["numero"])
        self.assertTrue(por_accion["orden_emitida"]["motivo"])
