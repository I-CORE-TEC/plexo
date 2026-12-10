"""Bandeja de autorizaciones: motivo sin acciones, conteos y orden por vencimiento."""
from datetime import timedelta
from uuid import uuid4

from django.utils import timezone
from rest_framework.test import APITestCase

from . import models as m
from .test_autorizaciones import AutorizacionSetup


class BandejaAutorizacionesTests(AutorizacionSetup, APITestCase):
    def detalle(self, obj, usuario=None, **params):
        self.client.force_authenticate(usuario or self.operador)
        return self.client.get(f"{self.url}{obj.pk}/", {"financiador": self.financiador.pk, **params})

    def otra(self, base):
        """Otra solicitud abierta del mismo caso: la restricción es por intento."""
        copia = m.SolicitudAutorizacion.objects.get(pk=base.pk)
        copia.pk = None
        copia.intento = uuid4()
        copia.save()
        return copia

    def vencer(self, obj, dias=-1):
        m.SolicitudAutorizacion.objects.filter(pk=obj.pk).update(plazo_respuesta=timezone.now() + timedelta(days=dias))

    def test_motivo_sin_acciones_es_nulo_si_puede_resolver(self):
        obj = self.solicitud()
        datos = self.detalle(obj).data
        self.assertTrue(datos["puede_resolver"])
        self.assertIsNone(datos["motivo_sin_acciones"])

    def test_motivo_plazo_vencido(self):
        obj = self.solicitud()
        self.vencer(obj)
        datos = self.detalle(obj).data
        self.assertFalse(datos["puede_resolver"])
        self.assertEqual(datos["motivo_sin_acciones"], "plazo_vencido")

    def test_motivo_estado_terminal(self):
        obj = self.solicitud()
        m.SolicitudAutorizacion.objects.filter(pk=obj.pk).update(estado="rechazada")
        self.assertEqual(self.detalle(obj).data["motivo_sin_acciones"], "estado_terminal")

    def test_motivo_sin_permiso_prevalece_sobre_plazo(self):
        obj = self.solicitud()
        self.membresia.resuelve_autorizaciones = False
        self.membresia.save(update_fields=["resuelve_autorizaciones"])
        self.assertEqual(self.detalle(obj).data["motivo_sin_acciones"], "sin_permiso")
        self.vencer(obj)
        self.assertEqual(self.detalle(obj).data["motivo_sin_acciones"], "sin_permiso")

    def test_motivo_ambito_desde_la_institucion(self):
        obj = self.solicitud()
        self.client.force_authenticate(self.usuario)
        datos = self.client.get(f"{self.url}{obj.pk}/", {"institucion": self.institucion.pk}).data
        self.assertEqual(datos["motivo_sin_acciones"], "ambito")

    def test_la_lista_expone_puede_resolver_y_motivo(self):
        obj = self.solicitud()
        self.vencer(obj)
        self.client.force_authenticate(self.operador)
        fila = self.client.get(self.url, {"financiador": self.financiador.pk, "estado": "pendiente"}).data["results"][0]
        self.assertFalse(fila["puede_resolver"])
        self.assertEqual(fila["motivo_sin_acciones"], "plazo_vencido")

    def test_conteos_por_pestana_y_vencidas(self):
        en_plazo = self.solicitud()
        vencida = self.otra(en_plazo)
        self.vencer(vencida)
        self.vencer(en_plazo, dias=2)
        observada = self.otra(en_plazo)
        m.SolicitudAutorizacion.objects.filter(pk=observada.pk).update(estado="observada")
        cerrada = self.otra(en_plazo)
        m.SolicitudAutorizacion.objects.filter(pk=cerrada.pk).update(estado="anulada")
        self.client.force_authenticate(self.operador)
        respuesta = self.client.get(self.url + "conteos/", {"financiador": self.financiador.pk})
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(dict(respuesta.data), {"pendiente": 2, "observada": 1, "resueltas": 1, "todas": 4,
            "vencidas_abiertas": 1, "pendiente_en_plazo": 1, "observada_en_plazo": 1})
        self.assertEqual(respuesta.data["pendiente"] + respuesta.data["observada"],
            respuesta.data["pendiente_en_plazo"] + respuesta.data["observada_en_plazo"] + respuesta.data["vencidas_abiertas"])

    def test_conteos_aceptan_filtros_de_la_lista_salvo_estado(self):
        base = self.solicitud()
        m.SolicitudAutorizacion.objects.filter(pk=base.pk).update(urgente=True)
        m.SolicitudAutorizacion.objects.filter(pk=self.otra(base).pk).update(urgente=False)
        self.client.force_authenticate(self.operador)
        respuesta = self.client.get(self.url + "conteos/", {"financiador": self.financiador.pk, "urgente": "true", "estado": "anulada"})
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual((respuesta.data["pendiente"], respuesta.data["todas"]), (1, 1))

    def test_conteos_respetan_el_ambito_del_financiador(self):
        self.solicitud()
        ajena = m.Financiador.objects.create(nombre="Otra mutual", tipo="mutual")
        self.client.force_authenticate(self.operador)
        self.assertEqual(self.client.get(self.url + "conteos/", {"financiador": ajena.pk}).status_code, 403)
        self.assertEqual(self.client.get(self.url + "conteos/").status_code, 400)

    def test_orden_de_pendientes_por_vencimiento_con_nulos_al_final(self):
        sin_plazo = self.solicitud()
        lejos = self.otra(sin_plazo)
        cerca = self.otra(sin_plazo)
        m.SolicitudAutorizacion.objects.filter(pk=sin_plazo.pk).update(plazo_respuesta=None)
        self.vencer(lejos, dias=5)
        self.vencer(cerca, dias=1)
        self.client.force_authenticate(self.operador)
        ids = [f["id"] for f in self.client.get(self.url, {"financiador": self.financiador.pk, "estado": "pendiente"}).data["results"]]
        self.assertEqual(ids, [cerca.pk, lejos.pk, sin_plazo.pk])
