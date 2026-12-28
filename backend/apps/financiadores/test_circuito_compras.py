"""Medicamentos, prótesis y órtesis en el circuito entre áreas (#389, F5 y R18).

Siempre pasan por Auditoría Médica, que indica recupero y si requiere Gerencia;
el caso de compra se crea al cerrar, nunca al dictaminar.
"""
import json
from datetime import timedelta
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework.test import APITestCase

from . import models as m
from .test_circuito_autorizaciones import CircuitoSetup
from .test_prescripciones_autorizacion import ALMACENAMIENTOS_CLINICOS, PDF

PRODUCTO = {
    "tipo_producto": "protesis", "descripcion_tecnica": "Prótesis de cadera ficticia",
    "tiene_recupero": True, "resolucion_recupero": "Resolución ficticia",
    "cuir": "RECETA-FICTICIA", "matricula_numero": "00001", "matricula_tipo": "nacional",
}


@override_settings(STORAGES=ALMACENAMIENTOS_CLINICOS)
class CircuitoComprasTests(CircuitoSetup, APITestCase):
    def setUp(self):
        super().setUp()
        self.comun.tipo_producto_compra = "protesis"
        self.comun.save(update_fields=["tipo_producto_compra"])

    def en_medica(self):
        obj = self.solicitud()
        r = self.post(obj, "derivar", self.operador, area="medica", motivo="Prótesis: siempre a Auditoría Médica")
        self.assertEqual(r.status_code, 200, r.data)
        return obj

    def autorizar_compra(self, cantidad=3, **compra):
        return {**self.autorizar(cantidad), "compra": {**PRODUCTO, **compra}}

    def assert_sin_compra(self):
        self.assertFalse(m.PedidoCompraAutorizado.objects.exists())
        self.assertFalse(m.CasoCompra.objects.exists())

    def test_se_deriva_siempre_a_auditoria_medica(self):
        obj = self.solicitud()
        for area in ("odontologica", "servicio_social", "gerencia"):
            r = self.post(obj, "derivar", self.operador, area=area, motivo="Intento")
            self.assertEqual(r.status_code, 400, area)
            self.assertIn("Auditoría Médica", str(r.data))
        r = self.post(obj, "derivar", self.operador, area="medica", motivo="Prótesis")
        self.assertEqual((r.status_code, r.data["etapa"]), (200, "medica"))

    def test_con_circuito_administrativa_no_aprueba_en_un_paso_pero_puede_rechazar(self):
        obj = self.solicitud()
        self.client.force_authenticate(self.operador)
        detalle = self.client.get(f"{self.url}{obj.pk}/", {"financiador": self.financiador.pk}).data
        self.assertTrue(detalle["compra_por_circuito"])
        r = self.post(obj, "resolver", self.operador, decision="aprobar", motivo="Directo", evidencia="x",
                      cantidad_aprobada=3, vigencia_desde=str(self.hoy), vigencia_hasta=str(self.hoy + timedelta(days=30)),
                      compra=PRODUCTO)
        self.assertEqual(r.status_code, 400)
        self.assertIn("Auditoría Médica", str(r.data))
        self.assert_sin_compra()
        r = self.post(obj, "resolver", self.operador, decision="rechazar", motivo="Afiliado sin cobertura")
        self.assertEqual((r.status_code, r.data["estado"]), (200, "rechazada"))

    def test_autorizar_exige_datos_de_compra_y_recupero(self):
        obj = self.en_medica()
        r = self.post(obj, "dictaminar", self.medico, **self.autorizar())
        self.assertEqual(r.status_code, 400)
        sin_recupero = {k: v for k, v in PRODUCTO.items() if k != "tiene_recupero"}
        r = self.post(obj, "dictaminar", self.medico, **{**self.autorizar(), "compra": sin_recupero})
        self.assertEqual(r.status_code, 400)
        r = self.post(obj, "dictaminar", self.medico, **self.autorizar_compra(resolucion_recupero=""))
        self.assertEqual(r.status_code, 400)
        self.assertIn("resolución", str(r.data))
        r = self.post(obj, "dictaminar", self.medico, decision="derivar_gerencia", motivo="Excepción")
        self.assertEqual(r.status_code, 400)
        self.assertIn("marca de Gerencia", str(r.data))
        # Los datos de compra sólo acompañan a «autorizar».
        r = self.post(obj, "dictaminar", self.medico, decision="observar", motivo="Falta estudio", compra=PRODUCTO)
        self.assertEqual(r.status_code, 400)
        obj.refresh_from_db()
        self.assertEqual((obj.etapa, obj.dictamenes.count()), ("medica", 0))

    def test_protesis_autorizada_no_crea_caso_hasta_el_cierre(self):
        obj = self.en_medica()
        cuerpo = self.autorizar_compra(requiere_gerencia=False)
        clave = str(uuid4())
        self.client.force_authenticate(self.medico)
        obj.refresh_from_db()
        ruta = f"{self.url}{obj.pk}/dictaminar/?financiador={self.financiador.pk}"
        for _ in range(2):  # reintento exacto con la misma clave
            r = self.client.post(ruta, {**cuerpo, "revision": obj.revision, "clave": clave}, format="json")
            self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((r.data["etapa"], r.data["estado"]), ("cierre", "pendiente"))
        self.assertEqual(obj.dictamenes.count(), 1)
        self.assert_sin_compra()
        self.assertNotIn("RECETA-FICTICIA", json.dumps([h["peticion"] for h in obj.historial.values("peticion")]))
        self.assertNotIn("compra", r.data["dictamenes"][0])
        self.assertEqual(r.data["compra_dictaminada"]["tiene_recupero"], True)
        r = self.post(obj, "cerrar", self.operador, motivo="Expediente completo")
        self.assertEqual((r.status_code, r.data["estado"]), (200, "aprobada"), r.data)
        pedido = m.PedidoCompraAutorizado.objects.get(solicitud=obj)
        self.assertEqual((pedido.tipo_producto, pedido.tiene_recupero, pedido.cuir), ("protesis", True, "RECETA-FICTICIA"))
        caso = pedido.casos_compra.get()
        self.assertEqual((caso.estado, caso.cantidad, caso.fecha_retiro, caso.requiere_gerencia), ("por_cotizar", 3, self.hoy, False))
        self.assertTrue(m.LegajoSurge.objects.filter(caso=caso).exists())
        self.assertEqual(list(caso.historial.values_list("usuario", flat=True)), [self.operador.pk])

    def test_con_marca_de_gerencia_el_caso_se_crea_despues_de_que_gerencia_aprueba(self):
        obj = self.en_medica()
        r = self.post(obj, "dictaminar", self.medico, **self.autorizar_compra(requiere_gerencia=True))
        self.assertEqual((r.status_code, r.data["etapa"]), (200, "gerencia"), r.data)
        self.assertEqual(r.data["compra_dictaminada"]["requiere_gerencia"], True)
        self.assert_sin_compra()
        # Gerencia aprueba lo dictaminado: cantidad y vigencia de Auditoría Médica.
        r = self.post(obj, "resolver-gerencia", self.gerente, **self.autorizar(cantidad=2))
        self.assertEqual(r.status_code, 400)
        r = self.post(obj, "resolver-gerencia", self.gerente, **self.autorizar())
        self.assertEqual((r.status_code, r.data["etapa"]), (200, "cierre"), r.data)
        self.assert_sin_compra()
        r = self.post(obj, "cerrar", self.operador, motivo="Aprobado por Gerencia")
        self.assertEqual((r.status_code, r.data["estado"]), (200, "aprobada"), r.data)
        caso = m.CasoCompra.objects.get(pedido__solicitud=obj)
        self.assertTrue(caso.requiere_gerencia)

    def test_reintento_y_datos_clinicos_fuera_del_historial_y_del_detalle(self):
        obj = self.en_medica()
        obj.refresh_from_db()
        revision, clave = obj.revision, str(uuid4())
        cuerpo = self.autorizar_compra(requiere_gerencia=True, matricula_numero="MAT-SECRETA", diagnostico_sistema="CIE-10",
                                       diagnostico_codigo="Z99", diagnostico_descripcion="DIAGNOSTICO-SECRETO")
        self.assertEqual(self.post(obj, "dictaminar", self.medico, revision=revision, clave=clave, **cuerpo).status_code, 200)
        r = self.post(obj, "dictaminar", self.medico, revision=revision, clave=clave, **self.autorizar_compra())
        self.assertEqual(r.status_code, 400)
        self.assertIn("clave ya fue utilizada", str(r.data))
        self.assertEqual(obj.dictamenes.count(), 1)
        secretos = ("DIAGNOSTICO-SECRETO", "RECETA-FICTICIA", "MAT-SECRETA", "Z99")
        historial = json.dumps(list(m.EventoAutorizacion.objects.values_list("peticion", flat=True)), default=str)
        self.client.force_authenticate(self.gerente)
        detalle = self.client.get(f"{self.url}{obj.pk}/", {"financiador": self.financiador.pk}).data
        self.assertEqual(detalle["compra_dictaminada"]["requiere_gerencia"], True)
        for secreto in secretos:
            self.assertNotIn(secreto, historial)
            self.assertNotIn(secreto, json.dumps(detalle, default=str))
        self.assert_sin_compra()

    def test_quien_marca_gerencia_no_la_resuelve(self):
        medico_gerente = self.miembro("medico-gerente@financiador.local", auditoria_medica=True, auditoria_gerencia=True)
        obj = self.en_medica()
        r = self.post(obj, "dictaminar", medico_gerente, **self.autorizar_compra(requiere_gerencia=True))
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.post(obj, "resolver-gerencia", medico_gerente, **self.autorizar()).status_code, 403)

    def test_rechazo_cierra_con_negativa_y_sin_caso(self):
        obj = self.en_medica()
        r = self.post(obj, "dictaminar", self.medico, decision="rechazar", motivo="No corresponde",
                      motivo_rechazo=self.motivo_rechazo())
        self.assertEqual((r.status_code, r.data["etapa"]), (200, "cierre"), r.data)
        r = self.post(obj, "cerrar", self.operador, motivo="Se notifica la negativa")
        self.assertEqual((r.status_code, r.data["estado"]), (200, "rechazada"), r.data)
        self.assertEqual(m.ComprobanteAutorizacion.objects.get(solicitud=obj).tipo, "negativa")
        self.assert_sin_compra()

    def test_gerencia_rechaza_lo_marcado_y_no_hay_caso(self):
        obj = self.en_medica()
        self.post(obj, "dictaminar", self.medico, **self.autorizar_compra(requiere_gerencia=True))
        r = self.post(obj, "resolver-gerencia", self.gerente, decision="rechazar", motivo="No se aprueba")
        self.assertEqual(r.status_code, 200, r.data)
        r = self.post(obj, "cerrar", self.operador, motivo="Negativa")
        self.assertEqual((r.status_code, r.data["estado"]), (200, "rechazada"), r.data)
        self.assert_sin_compra()

    def test_devuelta_desde_el_cierre_aplica_el_ultimo_dictamen(self):
        obj = self.en_medica()
        self.post(obj, "dictaminar", self.medico, **self.autorizar_compra())
        r = self.post(obj, "derivar", self.operador, area="medica", motivo="Revisar períodos")
        self.assertEqual((r.status_code, r.data["etapa"]), (200, "medica"), r.data)
        periodos = [{"fecha_retiro": str(self.hoy), "cantidad": 1}, {"fecha_retiro": str(self.hoy + timedelta(days=15)), "cantidad": 2}]
        r = self.post(obj, "dictaminar", self.medico, **self.autorizar_compra(tiene_recupero=False, periodos=periodos))
        self.assertEqual(r.status_code, 200, r.data)
        self.post(obj, "cerrar", self.operador, motivo="Completo")
        pedido = m.PedidoCompraAutorizado.objects.get(solicitud=obj)
        self.assertFalse(pedido.tiene_recupero)
        self.assertEqual(list(pedido.casos_compra.order_by("periodo").values_list("cantidad", flat=True)), [1, 2])
        self.assertFalse(m.LegajoSurge.objects.exists())

    def test_receta_en_papel_por_multipart_llega_al_pedido(self):
        obj = self.en_medica()
        self.client.force_authenticate(self.medico)
        obj.refresh_from_db()
        compra = {**PRODUCTO, "cuir": ""}
        cuerpo = {**self.autorizar(), "compra": json.dumps(compra), "revision": obj.revision, "clave": str(uuid4()),
                  "receta_papel": SimpleUploadedFile("receta.pdf", PDF, content_type="application/pdf")}
        r = self.client.post(f"{self.url}{obj.pk}/dictaminar/?financiador={self.financiador.pk}", cuerpo, format="multipart")
        self.assertEqual(r.status_code, 200, r.data)
        self.post(obj, "cerrar", self.operador, motivo="Completo")
        self.assertTrue(m.PedidoCompraAutorizado.objects.get(solicitud=obj).receta_papel_ruta.startswith("compras/"))

    def test_sin_circuito_sigue_la_aprobacion_en_un_paso_de_361(self):
        m.MembresiaFinanciador.objects.filter(financiador=self.financiador).update(auditoria_administrativa=False)
        self.membresia.refresh_from_db()
        self.membresia.auditoria_medica = True
        self.membresia.save(update_fields=["auditoria_medica"])
        obj = self.solicitud()
        r = self.post(obj, "resolver", self.operador, decision="aprobar", motivo="Directo", evidencia="Orden",
                      cantidad_aprobada=3, vigencia_desde=str(self.hoy), vigencia_hasta=str(self.hoy + timedelta(days=30)),
                      compra=PRODUCTO)
        self.assertEqual((r.status_code, r.data["estado"]), (200, "aprobada"), r.data)
        self.assertEqual(m.CasoCompra.objects.filter(pedido__solicitud=obj).count(), 1)

    def motivo_rechazo(self):
        from .etapas import motivos_rechazo
        return next(iter(motivos_rechazo(self.financiador.pk)))

