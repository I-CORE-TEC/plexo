"""#15: la traza de cobertura y autorización nunca transporta importes."""
import json
from decimal import Decimal

from rest_framework.test import APITestCase

from apps.casos.models import EventoCaso

from . import autorizaciones as a, models as m
from .cobertura import liberar
from .test_autorizaciones import AutorizacionSetup

PALABRAS_DE_DINERO = ("importe", "precio", "monto", "arancel", "copago", "total", "cobrar")
VALORES_DE_DINERO = ("100.00", "80.00", "20.00", "100,00", "80,00", "20,00")


class TrazaSinImportesTests(AutorizacionSetup, APITestCase):
    def assertSinDinero(self, fila, donde):
        for campo, valor in fila.items():
            self.assertFalse(any(p in campo.lower() for p in PALABRAS_DE_DINERO), f"{donde}: campo {campo}")
            self.assertNotIsInstance(valor, Decimal, f"{donde}: {campo}")
            texto = json.dumps(valor, default=str)
            for importe in VALORES_DE_DINERO:
                self.assertNotIn(importe, texto, f"{donde}: {campo}={texto}")

    def test_eventos_de_cobertura_no_tienen_campos_ni_valores_de_importe(self):
        nombres = {f.name for f in m.EventoCobertura._meta.get_fields()}
        self.assertFalse([n for n in nombres if any(p in n for p in PALABRAS_DE_DINERO)])
        self.assertEqual(self.evaluar()["importe_total"], "100.00")  # la regla tiene precio
        reserva = self.reservar(acepta=True)
        liberar(reserva=reserva, usuario=self.admin, motivo="Todavía no se realizó", no_realizada=True)
        eventos = list(m.EventoCobertura.objects.filter(accion__in=["seleccionar_afiliacion", "reservar_cobertura", "liberar_reserva"]))
        self.assertEqual({e.accion for e in eventos}, {"seleccionar_afiliacion", "reservar_cobertura", "liberar_reserva"})
        for evento in eventos:
            self.assertSinDinero(
                {k: v for k, v in evento.__dict__.items() if not k.startswith("_")}, f"EventoCobertura {evento.accion}")

    def test_historial_de_autorizacion_y_traza_clinica_no_muestran_importes(self):
        sol = self.solicitud()
        a.resolver(solicitud=sol, usuario=self.operador, **self.aprobacion())
        for evento in m.EventoCobertura.objects.filter(accion__startswith="autorizacion_"):
            self.assertSinDinero({k: v for k, v in evento.__dict__.items() if not k.startswith("_")}, evento.accion)
        eventos_caso = EventoCaso.objects.filter(caso=self.caso, titulo__startswith="Autorización")
        self.assertTrue(eventos_caso.exists())
        for evento in eventos_caso:
            self.assertSinDinero({"titulo": evento.titulo, "detalle": evento.detalle}, "EventoCaso")
        self.client.force_authenticate(self.usuario)
        for url in (f"{self.url}?institucion={self.institucion.pk}", f"{self.url}{sol.pk}/?institucion={self.institucion.pk}"):
            respuesta = self.client.get(url)
            self.assertEqual(respuesta.status_code, 200, url)
            cuerpo = respuesta.content.decode()
            for importe in VALORES_DE_DINERO:
                self.assertNotIn(importe, cuerpo)
