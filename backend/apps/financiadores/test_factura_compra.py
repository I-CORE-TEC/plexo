from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from openpyxl import load_workbook
from rest_framework.test import APITestCase

from apps.accounts.models import CorreoInstitucionalOutbox
from . import models as m
from .test_entrega_compra import EntregaCompraSetup
from .test_prescripciones_autorizacion import ALMACENAMIENTOS_CLINICOS, PDF


@override_settings(STORAGES=ALMACENAMIENTOS_CLINICOS)
class FacturaCompraTests(EntregaCompraSetup, APITestCase):
    def enviar(self, factura_id, usuario=None):
        return self.post("enviar-a-pago", {"factura_id": factura_id}, usuario=usuario)

    def remito(self, **extra):
        orden = self.caso_compra.ordenes.get(anulada_en__isnull=True)
        datos = {
            "cuit_proveedor": orden.datos_emitidos["cuit"], "producto": orden.datos_emitidos["producto"],
            "cantidad": orden.datos_emitidos["cantidad"], "fecha": self.hoy.isoformat(), "numero": "REMITO-FICTICIO",
            "trazable": "false", "pdf": SimpleUploadedFile("remito.pdf", PDF, content_type="application/pdf"),
        }
        return self.post("remito", {**datos, **extra}, usuario=self.cargador, formato="multipart")

    def estado(self):
        return m.CasoCompra.objects.get(pk=self.caso_compra.pk).estado

    def descargar_pagos(self):
        self.client.force_authenticate(self.tesorero)
        respuesta = self.client.get(f"{self.base}archivo-pagos/")
        self.assertEqual(respuesta.status_code, 200)
        libro = load_workbook(BytesIO(b"".join(respuesta.streaming_content)), read_only=True)
        return list(libro.active.values)

    def test_diferencia_revision_exportacion_y_pago(self):
        orden = self.orden()
        self.assertEqual(self.post("emitir-entrega", {"orden_id": orden}).status_code, 200)
        remito = self.remito()
        self.assertEqual(remito.status_code, 200, remito.data)
        self.assertEqual(self.estado(), "entregado")
        factura = self.facturar(importe="32100.00")
        self.assertEqual(factura.status_code, 200, factura.data)
        self.assertEqual(self.estado(), "factura_observada")
        self.assertEqual(self.enviar(factura.data["id"]).status_code, 400)
        ficha = self.client.get(f"{self.ruta}factura-pago/").data
        self.assertEqual(ficha["control"]["filas"][-1]["diferencia_importe"], "32000.00")
        revision = self.post("revisar-factura", {
            "factura_id": factura.data["id"], "decision": "aceptar", "motivo": "Ajuste verificado por Compras",
        })
        self.assertEqual(revision.status_code, 200, revision.data)
        self.assertEqual(self.enviar(factura.data["id"]).status_code, 200)
        self.assertEqual(self.estado(), "enviado_a_pago")
        pendientes = self.descargar_pagos()
        self.assertEqual(len(pendientes), 2)
        self.assertEqual(pendientes[1][3], 32100)
        pago = self.constancia(factura.data["id"])
        self.assertEqual(pago.status_code, 200, pago.data)
        self.assertEqual(self.estado(), "pagado")
        self.assertEqual(len(self.descargar_pagos()), 1)
        ficha = self.client.get(f"{self.ruta}factura-pago/").data
        self.assertEqual(ficha["factura"]["pago"]["numero_orden_pago"], "PAGO-FICTICIO-1")
        descarga = self.client.get(f"{self.ruta}documentos/pago/{pago.data['id']}/pdf/")
        self.assertEqual(b"".join(descarga.streaming_content), PDF)

    def test_separa_carga_envio_y_exportacion(self):
        orden = self.orden()
        self.post("emitir-entrega", {"orden_id": orden})
        self.remito()
        factura = self.facturar(usuario=self.jefe)
        self.assertEqual(factura.status_code, 200, factura.data)
        self.assertEqual(self.enviar(factura.data["id"]).status_code, 403)
        self.assertEqual(self.constancia(factura.data["id"], usuario=self.jefe).status_code, 403)
        self.client.force_authenticate(self.jefe)
        self.assertEqual(self.client.get(f"{self.base}archivo-pagos/").status_code, 403)

    def test_anticipado_sin_remito_y_control_despues_del_pago(self):
        orden = self.orden(anticipado=True)
        self.post("emitir-entrega", {"orden_id": orden})
        factura = self.facturar()
        self.assertEqual(factura.status_code, 200, factura.data)
        self.assertEqual(self.enviar(factura.data["id"]).status_code, 200)
        self.assertEqual(self.estado(), "enviado_a_pago")
        self.assertEqual(CorreoInstitucionalOutbox.objects.count(), 0)
        pago = self.constancia(factura.data["id"])
        self.assertEqual(pago.status_code, 200, pago.data)
        self.assertEqual(self.estado(), "para_retirar")
        remito = self.remito(cantidad=2)
        self.assertEqual(remito.status_code, 200, remito.data)
        self.assertEqual(self.estado(), "factura_observada")
        ficha = self.client.get(f"{self.ruta}factura-pago/").data
        self.assertFalse(ficha["control"]["remito_pendiente"])
        self.assertFalse(next(f for f in ficha["control"]["filas"] if f["campo"] == "cantidad")["coincide"])
        self.assertEqual(ficha["factura"]["pago"]["id"], pago.data["id"])
        self.assertEqual(len(self.descargar_pagos()), 1)

    def test_recupero_exige_identificacion_y_traza_o_aceptacion(self):
        pedido = self.caso_compra.pedido
        pedido.tiene_recupero = True
        pedido.save(update_fields=["tiene_recupero"])
        orden = self.orden(anticipado=True)
        self.post("emitir-entrega", {"orden_id": orden})
        factura = self.facturar(trazable="true")
        self.assertEqual(factura.status_code, 200, factura.data)
        ficha = self.client.get(f"{self.ruta}factura-pago/").data
        self.assertEqual(len(ficha["control"]["advertencias"]), 2)
        self.assertEqual(self.enviar(factura.data["id"]).status_code, 400)
        observada = self.post("revisar-factura", {
            "factura_id": factura.data["id"], "decision": "nota_credito", "motivo": "Corregir identificación del afiliado",
        })
        self.assertEqual(observada.status_code, 200, observada.data)
        self.assertEqual(self.estado(), "factura_observada")
        rechazada = self.post("revisar-factura", {
            "factura_id": factura.data["id"], "decision": "rechazar", "motivo": "Presentar factura corregida",
        })
        self.assertEqual(rechazada.status_code, 200, rechazada.data)
        nueva = self.facturar(identificacion_afiliado=self.afiliado.numero, trazable="true",
                              trazabilidad='[{"gtin":"00012345600012","serie":"SERIE-FICTICIA"}]')
        self.assertEqual(nueva.status_code, 200, nueva.data)
        self.assertEqual(self.enviar(nueva.data["id"]).status_code, 200)

    def test_protesis_implantable_exige_certificado(self):
        pedido = self.caso_compra.pedido
        pedido.tipo_producto = "protesis"
        pedido.droga = ""
        pedido.descripcion_tecnica = "Prótesis de prueba"
        pedido.save(update_fields=["tipo_producto", "droga", "descripcion_tecnica"])
        self.proveedores[0].rubros = ["protesis"]
        self.proveedores[0].save(update_fields=["rubros"])
        orden = self.orden()
        self.post("emitir-entrega", {"orden_id": orden})
        self.assertEqual(self.remito(implantable="true").status_code, 400)
        certificado = SimpleUploadedFile("certificado.pdf", PDF, content_type="application/pdf")
        remito = self.remito(implantable="true", certificado=certificado)
        self.assertEqual(remito.status_code, 200, remito.data)
        self.assertTrue(remito.data["tiene_certificado"])
