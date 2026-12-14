from datetime import date, timedelta
from io import BytesIO
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from django.utils import timezone
from openpyxl import load_workbook
from pypdf import PdfReader
from rest_framework.test import APITestCase

from apps.documentos_pdf import pdf_una_pagina
from . import models as m, recupero_surge as servicio
from .test_entrega_compra import EntregaCompraSetup
from .test_prescripciones_autorizacion import ALMACENAMIENTOS_CLINICOS


def pdf(nombre, texto):
    return SimpleUploadedFile(f"{nombre}.pdf", pdf_una_pagina([(12, texto)]), content_type="application/pdf")


class PlazosSurgeTests(SimpleTestCase):
    def test_marzo_mas_18_meses_vence_en_septiembre_del_anio_siguiente(self):
        self.assertEqual(servicio.vencimiento_presentacion(date(2026, 3, 31), 18), date(2027, 9, 30))

    def test_seis_meses_desde_fin_de_mes(self):
        self.assertEqual(servicio.sumar_meses(date(2026, 8, 31), 6), date(2027, 2, 28))


@override_settings(STORAGES=ALMACENAMIENTOS_CLINICOS)
class LegajosSurgeTests(EntregaCompraSetup, APITestCase):
    datos_pedido_extra = {
        "tiene_recupero": True, "resolucion_recupero": "Resolución de prueba",
        "diagnostico_sistema": "CIE-10", "diagnostico_codigo": "Z00", "diagnostico_descripcion": "Descripción ficticia",
    }

    def setUp(self):
        super().setUp()
        self.surge_url = f"{self.ruta}surge/"
        self.lista_url = f"/api/financiadores/{self.financiador.pk}/recuperos-surge/"
        self.legajo = self.caso_compra.legajo_surge

    def entrada(self, usuario=None):
        self.client.force_authenticate(usuario or self.jefe)
        respuesta = self.client.get(self.surge_url)
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        return respuesta.data

    def transicion(self, accion, **extra):
        usuario = self.tesorero if accion == "otorgar" else self.jefe
        return self.post("surge/estado", {"accion": accion, **extra}, usuario=usuario)

    def archivo(self, clave, texto):
        respuesta = self.post("surge/documento", {"clave": clave, "pdf": pdf(clave, texto)}, formato="multipart")
        self.assertEqual(respuesta.status_code, 200, respuesta.data)

    def documentos_de_compra(self, *, pagar=True):
        orden_id = self.orden()
        entrega = self.post("emitir-entrega", {"orden_id": orden_id})
        self.assertEqual(entrega.status_code, 200, entrega.data)
        orden = m.OrdenCompra.objects.get(pk=orden_id)
        remito = self.post("remito", {
            "cuit_proveedor": orden.datos_emitidos["cuit"], "producto": orden.datos_emitidos["producto"], "cantidad": 1,
            "fecha": self.hoy.isoformat(), "numero": "R-FICTICIO", "trazable": "false",
            "pdf": pdf("remito", "Remito firmado ficticio"),
        }, formato="multipart")
        self.assertEqual(remito.status_code, 200, remito.data)
        # El monto de este escenario se refleja también en la orden original.
        orden.total = 512000
        orden.save(update_fields=["total"])
        factura = self.facturar(identificacion_afiliado=self.afiliado.numero, importe="512000.00",
                               pdf=pdf("factura", "Factura ficticia del proveedor"))
        self.assertEqual(factura.status_code, 200, factura.data)
        enviada = self.post("enviar-a-pago", {"factura_id": factura.data["id"]})
        self.assertEqual(enviada.status_code, 200, enviada.data)
        if pagar:
            self.pagar(factura.data["id"])
        return factura.data["id"]

    def pagar(self, factura_id):
        respuesta = self.post("registrar-pago", {
            "factura_id": factura_id, "fecha": self.hoy.isoformat(), "numero_orden_pago": "PAGO-FICTICIO",
            "comprobante": pdf("pago", "Constancia de pago ficticia"),
        }, usuario=self.tesorero, formato="multipart")
        self.assertEqual(respuesta.status_code, 200, respuesta.data)

    def completar(self):
        self.post("surge/cronico", {"cronico": False})
        for clave, texto in [
            ("prescripcion", "Prescripcion firmada ficticia"),
            ("resumen_clinico", "Resumen de historia ficticio"),
            ("formulario_patologia", "Formulario ficticio"),
            ("recibo", "Recibo ficticio"),
        ]:
            self.archivo(clave, texto)

    def test_legajo_automatico_requiere_pago_y_compone_pdf_en_orden(self):
        self.assertEqual(self.caso_compra.pedido.casos_compra.filter(legajo_surge__isnull=False).count(), 3)
        factura = self.documentos_de_compra(pagar=False)
        self.completar()
        ficha = self.entrada()
        self.assertEqual(ficha["estado"], "incompleto")
        self.assertFalse(next(r for r in ficha["checklist"] if r["clave"] == "constancia_pago")["completo"])
        self.assertEqual(self.transicion("presentar", numero="SURGE-1", fecha=self.hoy.isoformat()).status_code, 400)
        self.pagar(factura)
        ficha = self.entrada()
        self.assertEqual(ficha["estado"], "listo")
        self.assertEqual(ficha["cuir"], "FICTICIO")
        self.assertEqual(ficha["matricula"], "123")
        self.assertEqual(ficha["diagnostico_codigo"], "Z00")
        descarga = self.client.get(f"{self.surge_url}pdf/")
        self.assertEqual(descarga.status_code, 200, getattr(descarga, "data", None))
        paginas = [p.extract_text() for p in PdfReader(BytesIO(b"".join(descarga.streaming_content))).pages]
        self.assertIn("Legajo de recupero SURGE", paginas[0])
        self.assertIn("Prescripcion firmada ficticia", paginas[1])
        self.assertIn("Constancia de pago ficticia", paginas[-2])
        self.assertIn("Remito firmado ficticio", paginas[-1])
        self.assertNotIn("checklist", self.entrada(self.tesorero))
        self.assertEqual(self.client.get(f"{self.surge_url}pdf/").status_code, 403)

    def test_rechazo_parcial_representacion_tope_y_otorgamiento(self):
        self.documentos_de_compra()
        self.completar()
        m.TopeSurge.objects.create(financiador=self.financiador, prestacion=self.comun, vigente_desde=self.hoy, importe=498300)
        self.assertEqual(self.entrada()["esperado"], "498300.00")
        fecha = self.hoy.isoformat()
        self.assertEqual(self.transicion("presentar", numero="SURGE-1", fecha=fecha).status_code, 200)
        parcial = self.transicion("rechazar_parcial", motivo="Falta constancia adicional")
        self.assertEqual(parcial.data["estado"], "incompleto")
        self.assertTrue(parcial.data["requiere_subsanar"])
        self.assertEqual(self.transicion("presentar", numero="SURGE-2", fecha=fecha).status_code, 400)
        self.assertEqual(self.transicion("subsanar", motivo="Constancia revisada").status_code, 200)
        self.assertEqual(self.transicion("presentar", numero="SURGE-2", fecha=fecha).status_code, 200)
        self.assertEqual(self.transicion("aceptar").status_code, 200)
        otorgado = self.transicion("otorgar", fecha=fecha, importe="498300.00", motivo="Tope aplicado")
        self.assertEqual(otorgado.status_code, 200, otorgado.data)
        self.assertEqual(otorgado.data["no_recuperado"], "13700.00")
        self.assertEqual(otorgado.data["estado"], "otorgado")
        historial = otorgado.data["historial"]
        self.assertEqual([r["datos"]["numero"] for r in historial if r["accion"] == "presentar"], ["SURGE-2", "SURGE-1"])
        lista = self.client.get(self.lista_url, {"estado": "otorgado"})
        self.assertEqual(lista.status_code, 200, lista.data)
        self.assertEqual(lista.data["resumen"]["otorgado"]["otorgado"], "498300.00")
        excel = self.client.get(f"{self.lista_url}exportar/", {"estado": "otorgado"})
        filas = list(load_workbook(BytesIO(b"".join(excel.streaming_content)), read_only=True).active.values)
        self.assertEqual(filas[1][2], "SURGE-2")

    def test_avisos_90_30_7_y_renovacion_de_cronico(self):
        self.assertTrue(self.legajo.cronico)
        resp = self.post("surge/cronico", {
            "cronico": True, "estado": "aceptado", "estado_fecha": self.hoy.isoformat(),
            "ultimo_legajo_medico": self.hoy.isoformat(),
        })
        self.assertEqual(resp.status_code, 200, resp.data)
        renovar = servicio.sumar_meses(self.hoy, 6)
        self.assertEqual(resp.data["renovar_medico"], renovar)
        with patch.object(timezone, "localdate", return_value=renovar):
            self.assertIn("renovacion_medica", {a["tipo"] for a in self.entrada()["avisos"]})
        vence = self.entrada()["vence"]
        for dias in (90, 30, 7):
            with patch.object(timezone, "localdate", return_value=vence - timedelta(days=dias)):
                aviso = next(a for a in self.entrada()["avisos"] if a["tipo"] == "vencimiento")
                self.assertEqual((aviso["dias"], aviso["umbral"]), (dias, dias))
        with patch.object(timezone, "localdate", return_value=vence + timedelta(days=1)):
            self.assertEqual(self.entrada()["estado"], "vencido")
        self.legajo.estado = m.LegajoSurge.Estado.PRESENTADO
        self.legajo.presentado_en = self.hoy
        self.legajo.save(update_fields=["estado", "presentado_en"])
        with patch.object(timezone, "localdate", return_value=self.hoy + timedelta(days=60)):
            self.assertIn({"tipo": "sin_novedad", "dias": 60}, self.entrada()["avisos"])

    def test_admin_configura_checklist_por_patologia_y_mes_real(self):
        datos = {
            "tipo_producto": "medicamento", "diagnostico_sistema": "CIE-10", "diagnostico_codigo": "Z00",
            "requisitos": [{"clave": "formulario_especifico", "titulo": "Formulario de prueba", "obligatorio": True}],
        }
        self.client.force_authenticate(self.cargador)
        self.assertEqual(self.client.put(f"{self.lista_url}checklists/", datos, format="json").status_code, 403)
        self.client.force_authenticate(self.jefe)
        self.assertEqual(self.client.put(f"{self.lista_url}checklists/", datos, format="json").status_code, 200)
        ficha = self.entrada()
        claves = {r["clave"] for r in ficha["checklist"]}
        self.assertIn("formulario_especifico", claves)
        self.assertNotIn("formulario_patologia", claves)
        self.assertIn("constancia_pago", claves)
        resultado = self.post("surge/cronico", {"cronico": False, "ultimo_mes_tratamiento": "2026-03-19"})
        self.assertEqual(resultado.status_code, 200, resultado.data)
        self.assertEqual(resultado.data["ultimo_mes_tratamiento"], date(2026, 3, 1))
        self.assertEqual(resultado.data["vence"], date(2027, 9, 30))
