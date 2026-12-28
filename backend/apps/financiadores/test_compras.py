from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework.test import APITestCase

from . import models as m
from .test_autorizaciones_manuales import ManualSetup
from .test_prescripciones_autorizacion import ALMACENAMIENTOS_CLINICOS, PDF


@override_settings(STORAGES=ALMACENAMIENTOS_CLINICOS)
class CasosCompraTests(ManualSetup, APITestCase):
    def setUp(self):
        super().setUp()
        self.comun.tipo_producto_compra = "medicamento"
        self.comun.save(update_fields=["tipo_producto_compra"])
        self.membresia.auditoria_medica = True
        self.membresia.rol = "admin"
        self.membresia.perfil_compras = "jefe"
        self.membresia.save(update_fields=["rol", "auditoria_medica", "perfil_compras"])
        self.client.force_authenticate(self.operador)
        self.compras = f"/api/financiadores/{self.financiador.pk}/compras/"
        self.producto = {
            "tipo_producto": "medicamento", "droga": "Droga de prueba", "nombre_comercial": "Producto de prueba",
            "tiene_recupero": True, "resolucion_recupero": "Resolución ficticia",
            "cuir": "RECETA-FICTICIA", "matricula_numero": "00001", "matricula_tipo": "provincial",
            "matricula_provincia": "Chaco", "diagnostico_sistema": "CIE-10", "diagnostico_codigo": "Z00",
        }

    def resolver_url(self, obj):
        return f"{self.url}{obj.pk}/resolver/?financiador={obj.financiador_id}"

    def test_aprobacion_exige_recupero_y_autoridad_medica(self):
        solicitud = self.solicitud()
        ruta = self.resolver_url(solicitud)
        self.assertEqual(self.client.post(ruta, self.aprobacion(), format="json").status_code, 400)
        incompleto = {k: v for k, v in self.producto.items() if k != "tiene_recupero"}
        self.assertEqual(self.client.post(ruta, self.aprobacion(compra=incompleto), format="json").status_code, 400)
        self.membresia.auditoria_medica = False
        self.membresia.save(update_fields=["auditoria_medica"])
        self.assertEqual(self.client.post(ruta, self.aprobacion(compra=self.producto), format="json").status_code, 403)
        solicitud.refresh_from_db()
        self.assertEqual(solicitud.estado, "pendiente")
        self.assertFalse(m.CasoCompra.objects.exists())

    def test_tres_periodos_unicos_ficha_y_anulacion(self):
        solicitud = self.solicitud()
        periodos = [{"fecha_retiro": (self.hoy + timedelta(days=i * 31)).isoformat(), "cantidad": 1} for i in range(3)]
        body = self.aprobacion(compra={**self.producto, "periodos": periodos}, vigencia_hasta=self.hoy + timedelta(days=90))
        respuesta = self.client.post(self.resolver_url(solicitud), body, format="json")
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(self.client.post(self.resolver_url(solicitud), body, format="json").status_code, 200)
        pedido = m.PedidoCompraAutorizado.objects.get(solicitud=solicitud)
        self.assertEqual(pedido.cuir, "RECETA-FICTICIA")
        self.assertEqual(pedido.diagnostico_codigo, "Z00")
        self.assertEqual(pedido.casos_compra.count(), 3)
        self.assertNotIn("RECETA-FICTICIA", str(solicitud.historial.last().peticion))
        self.afiliado.fin_prestacional = self.hoy
        self.afiliado.save(update_fields=["fin_prestacional"])
        filas = self.client.get(self.compras, {"recupero": "true", "tipo": "medicamento"}).data["results"]
        self.assertEqual(len(filas), 3)
        self.assertTrue(filas[1]["aviso_cobertura"])
        self.assertTrue(filas[0]["con_recupero"])
        self.assertEqual(filas[0]["estado"], "por_cotizar")
        ruta = f"{self.compras}{filas[0]['id']}/"
        ficha = self.client.get(ruta).data
        self.assertEqual(ficha["matricula_numero"], "00001")
        self.assertNotIn("diagnostico_codigo", ficha)
        body = {"motivo": "desistimiento"}
        for _ in range(2):
            self.assertEqual(self.client.post(f"{ruta}anular/", body, format="json").status_code, 200)
        ficha = self.client.get(ruta).data
        self.assertEqual(ficha["estado"], "anulado")
        self.assertEqual([e["nuevo"] for e in ficha["historial"]], ["por_cotizar", "anulado"])
        self.assertEqual(ficha["historial"][-1]["motivo"], "desistimiento")

    def test_marca_de_gerencia_del_pedido_se_aplica_a_todos_los_casos(self):
        solicitud = self.solicitud()
        periodos = [{"fecha_retiro": (self.hoy + timedelta(days=i * 31)).isoformat(), "cantidad": 1} for i in range(3)]
        body = self.aprobacion(compra={**self.producto, "periodos": periodos, "requiere_gerencia": True},
                               vigencia_hasta=self.hoy + timedelta(days=90))
        self.assertEqual(self.client.post(self.resolver_url(solicitud), body, format="json").status_code, 200)
        casos = m.CasoCompra.objects.filter(pedido__solicitud=solicitud)
        self.assertEqual(casos.count(), 3)
        self.assertTrue(all(c.requiere_gerencia for c in casos))

    def test_amparo_prioritario_con_oficio_privado(self):
        normal = self.solicitud()
        respuesta = self.client.post(self.resolver_url(normal), self.aprobacion(compra=self.producto), format="json")
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        datos = self.datos_http(amparo_limite=(self.hoy + timedelta(days=2)).isoformat(), urgente=False)
        manual = f"{self.url}manual/?financiador={self.financiador.pk}"
        self.assertEqual(self.client.post(manual, datos, format="multipart").status_code, 400)
        datos["oficio"] = SimpleUploadedFile("oficio.pdf", PDF, content_type="application/pdf")
        creada = self.client.post(manual, datos, format="multipart")
        self.assertEqual(creada.status_code, 201, creada.data)
        judicial = m.SolicitudAutorizacion.objects.get(pk=creada.data["id"])
        self.assertTrue(judicial.urgente)
        self.assertTrue(judicial.amparo_oficio_ruta)
        aprobada = self.client.post(self.resolver_url(judicial), self.aprobacion(compra=self.producto), format="json")
        self.assertEqual(aprobada.status_code, 200, aprobada.data)
        casos = self.client.get(self.compras).data["results"]
        self.assertEqual([c["autorizacion"] for c in casos], [judicial.pk, normal.pk])
        self.assertEqual(casos[0]["dias_amparo"], 2)
        ruta = f"{self.compras}{casos[0]['id']}/oficio/"
        adjunto = self.client.get(ruta)
        self.assertEqual(adjunto.status_code, 200)
        self.assertEqual(b"".join(adjunto.streaming_content), PDF)
        self.membresia.rol = "auditor"
        self.membresia.save(update_fields=["rol"])
        self.assertEqual(self.client.get(ruta).status_code, 403)
