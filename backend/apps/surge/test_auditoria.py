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
