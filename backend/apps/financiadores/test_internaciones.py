"""Flujo público de internación y separación clínica del informe (#388)."""
from datetime import timedelta
from uuid import uuid4

from django.test import override_settings
from rest_framework.test import APITestCase

from . import models as m
from .test_autorizaciones import AutorizacionSetup
from .test_autorizaciones_ticket import ALMACENAMIENTOS, pdf


class InternacionTests(AutorizacionSetup, APITestCase):
    def setUp(self):
        super().setUp()
        self.ingreso = self.solicitud()
        self.membresia.auditoria_administrativa = True
        self.membresia.auditoria_medica = True
        self.membresia.save(update_fields=["auditoria_administrativa", "auditoria_medica"])
        self.client.force_authenticate(self.operador)
        self.base = "/api/internaciones-financiador/"
        self.ambito = f"?financiador={self.financiador.pk}"
        self.ficha = {
            "ingreso": self.ingreso.pk, "fecha_ingreso": str(self.hoy),
            "tipo_institucion": "publica", "medico_solicitante": "Profesional de prueba",
            "diagnostico_cie10": "J18.9", "capitada": False,
        }

    def post(self, ruta, datos):
        return self.client.post(self.base + ruta + self.ambito, datos, format="json")

    def registrar(self):
        alta = self.post("", self.ficha)
        self.assertEqual(alta.status_code, 201, getattr(alta, "data", alta.status_code))
        return alta.data["id"]

    def test_bandeja_e_informe_separan_consulta_administrativa_y_medica(self):
        pk = self.registrar()
        marca = self.post(f"{pk}/requerir-terreno/", {})
        self.assertEqual(marca.status_code, 200, marca.data)
        bandeja = self.base + "pendientes-terreno/" + self.ambito
        self.assertEqual([r["id"] for r in self.client.get(bandeja).data["results"]], [pk])
        datos = {"fecha_visita": str(self.hoy), "observaciones": "Texto clínico ficticio",
                 "dias_reconocidos": 4}
        informe = self.post(f"{pk}/informe-terreno/", datos)
        self.assertEqual(informe.status_code, 201, informe.data)
        self.assertEqual(self.client.get(bandeja).data["results"], [])
        self.assertEqual(self.post(f"{pk}/informe-terreno/", datos).status_code, 400)

        self.membresia.auditoria_medica = False
        self.membresia.auditoria_administrativa = False
        self.membresia.rol = "auditor"
        self.membresia.auditoria_odontologica = True
        self.membresia.save()
        resumen = self.client.get(self.base + "informes-liquidaciones/" + self.ambito)
        self.assertEqual(resumen.status_code, 200)
        self.assertEqual(resumen.data["results"][0]["informe"]["dias_reconocidos"], 4)
        self.assertNotContains(resumen, "Texto clínico ficticio")
        self.assertNotContains(resumen, "observaciones")
        self.assertNotContains(resumen, "diagnostico_cie10")
        self.assertEqual(self.client.get(self.base + f"{pk}/informe-terreno/" + self.ambito).status_code, 403)
        self.assertEqual(self.post(f"{pk}/informe-terreno/", datos).status_code, 403)

    def test_prorroga_referencia_el_ingreso_y_la_internacion(self):
        pk = self.registrar()
        prorroga = m.SolicitudAutorizacion.objects.get(pk=self.ingreso.pk)
        prorroga.pk = None
        prorroga.intento = uuid4()
        prorroga.save()
        registro = self.post(f"{pk}/prorrogas/", {"solicitud": prorroga.pk})
        self.assertEqual(registro.status_code, 201, registro.data)
        self.assertEqual(registro.data["internacion"], pk)
        self.assertEqual(registro.data["ingreso"], self.ingreso.pk)
        self.assertEqual(registro.data["solicitud"], prorroga.pk)
        self.assertEqual(registro.data["dias_pedidos"], 3)

    def test_alta_no_acepta_fecha_anterior_y_se_refleja_en_la_ficha(self):
        pk = self.registrar()
        ruta = f"{pk}/registrar-alta/"
        self.assertEqual(self.post(ruta, {"fecha_alta": str(self.hoy - timedelta(days=1))}).status_code, 400)
        self.assertEqual(self.post(ruta, {"fecha_alta": str(self.hoy)}).status_code, 200)
        ficha = self.client.get(self.base + f"{pk}/" + self.ambito)
        self.assertEqual(str(ficha.data["fecha_alta"]), str(self.hoy))

    def test_liquidaciones_no_cruza_financiadores(self):
        from apps.accounts.models import Usuario

        self.registrar()
        ajeno = m.Financiador.objects.create(nombre="Otro financiador sintético", tipo="obra_social")
        lector = Usuario.objects.create_user("otro-388@example.test", "x")
        m.MembresiaFinanciador.objects.create(financiador=ajeno, usuario=lector, rol="auditor")
        self.client.force_authenticate(lector)
        ruta = self.base + "informes-liquidaciones/"
        self.assertEqual(self.client.get(ruta + self.ambito).status_code, 403)
        self.assertEqual(self.client.get(ruta + f"?financiador={ajeno.pk}").data["results"], [])

    @override_settings(STORAGES=ALMACENAMIENTOS)
    def test_rechazo_manual_se_carga_y_descarga_solo_desde_la_ficha(self):
        pk = self.registrar()
        ruta = self.base + f"{pk}/rechazo-conformado/" + self.ambito
        self.assertEqual(self.client.post(ruta, {"archivo": pdf()}, format="multipart").status_code, 400)
        self.assertFalse(m.RechazoInternacion.objects.filter(internacion_id=pk).exists())
        m.InternacionFinanciador.objects.filter(pk=pk).update(capitada=True)
        adjunto = self.client.post(ruta, {"archivo": pdf("rechazo.pdf")}, format="multipart")
        self.assertEqual(adjunto.status_code, 201, getattr(adjunto, "data", adjunto.status_code))
        self.assertEqual(self.client.post(ruta, {"archivo": pdf()}, format="multipart").status_code, 400)
        self.assertEqual(m.RechazoInternacion.objects.filter(internacion_id=pk).count(), 1)
        respuesta = self.client.get(ruta)
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta["Content-Type"], "application/pdf")
        self.assertTrue(b"Documento totalmente ficticio" in b"".join(respuesta.streaming_content))
        self.membresia.auditoria_medica = self.membresia.auditoria_administrativa = False
        self.membresia.auditoria_odontologica = True
        self.membresia.save()
        self.assertEqual(self.client.get(ruta).status_code, 403)
        self.assertEqual(self.client.post(ruta, {"archivo": pdf()}, format="multipart").status_code, 403)
