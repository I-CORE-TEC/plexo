from datetime import date

from apps.financiadores.models import Afiliado, Financiador
from apps.portal.tests_red import RedBase

from .models import PrestacionSurge, VersionPrestacionSurge, VersionRequisitosSurge


class IngresoSurgeTests(RedBase):
    url = "/api/mi/surge/ingreso/"

    def setUp(self):
        super().setUp()
        self.financiador = Financiador.objects.create(nombre="Financiador sintético", tipo="obra_social")
        self.afiliado = Afiliado.objects.create(
            financiador=self.financiador,
            nombre="Afiliado sintético",
            numero="A-77",
            documento="34521521",
            desde=date(2025, 1, 1),
        )

    def verificar(self, documento="34.521.521", numero="A-77"):
        return self.api.post(self.url, {"documento": documento, "numero_afiliado": numero}, format="json")

    def test_valida_afiliacion_propia_activa_en_el_padron(self):
        respuesta = self.verificar()
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(respuesta.data, {"financiador": self.financiador.nombre, "prestaciones": []})

    def test_documento_ajeno_numero_incorrecto_y_baja_devuelven_mismo_mensaje(self):
        ajeno = self.verificar(documento="30111222")
        incorrecto = self.verificar(numero="A-78")
        self.afiliado.cobertura_habilitada = False
        self.afiliado.save(update_fields=["cobertura_habilitada"])
        baja = self.verificar()
        self.assertEqual((ajeno.status_code, incorrecto.status_code, baja.status_code), (403, 403, 403))
        self.assertEqual(ajeno.data, incorrecto.data)
        self.assertEqual(incorrecto.data, baja.data)

    def test_exige_sesion_del_portal_y_limita_intentos_por_cuenta(self):
        anonimo = self.client.post(self.url, {"documento": "34521521", "numero_afiliado": "A-77"})
        self.assertEqual(anonimo.status_code, 401)
        for _ in range(10):
            self.assertEqual(self.verificar(numero="Incorrecto").status_code, 403)
        self.assertEqual(self.verificar().status_code, 429)

    def test_catalogo_y_formulario_solo_exponen_la_configuracion_publicada_del_afiliado(self):
        from django.contrib.auth import get_user_model

        usuarios = get_user_model()
        actor = usuarios.objects.create(email="configuracion-surge@example.test", is_superuser=True)
        prestacion = PrestacionSurge.objects.create(codigo="terapia", nombre="Terapia")
        borrador = PrestacionSurge.objects.create(codigo="borrador", nombre="Borrador privado")
        datos = {
            "grupo": "Terapias", "categoria": "tratamiento", "tipo": "uso_unico",
            "norma_origen": "Sintética", "vigente_desde": date(2025, 1, 1),
            "campos": [
                {"clave": "pedido", "tipo": "numero", "responsable": "afiliado"},
                {"clave": "autorizado", "tipo": "numero", "responsable": "auditor"},
            ],
        }
        VersionPrestacionSurge.objects.create(prestacion=borrador, **datos)
        version = VersionPrestacionSurge.objects.create(prestacion=prestacion, **datos)
        base = VersionPrestacionSurge.publicar(version.pk, actor)
        requisitos = VersionRequisitosSurge.objects.create(
            base=base, financiador=self.financiador,
            documentos_extra=[{"clave": "orden", "formatos": ["application/pdf"], "obligatorio": True}],
        )
        VersionRequisitosSurge.publicar(requisitos.pk, actor)
        ingreso = self.verificar()
        self.assertEqual([p["id"] for p in ingreso.data["prestaciones"]], [prestacion.pk])
        url = f"/api/mi/surge/prestaciones/{prestacion.pk}/"
        entrada = {"documento": "34521521", "numero_afiliado": "A-77"}
        respuesta = self.api.post(url, entrada, format="json")
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(respuesta.data["version"], 1)
        self.assertEqual([c["clave"] for c in respuesta.data["campos"]], ["pedido"])
        self.assertEqual([d["clave"] for d in respuesta.data["documentos"]], ["orden"])
        self.assertEqual(
            self.api.post(f"/api/mi/surge/prestaciones/{borrador.pk}/", entrada, format="json").status_code,
            404,
        )
        self.afiliado.cobertura_habilitada = False
        self.afiliado.save(update_fields=["cobertura_habilitada"])
        self.assertEqual(self.api.post(url, entrada, format="json").status_code, 403)

    def test_presenta_una_vez_y_descarga_en_privado_con_auditoria(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from uuid import uuid4

        from django.contrib.auth import get_user_model
        from django.core.files.storage import FileSystemStorage
        from django.core.files.uploadedfile import SimpleUploadedFile

        from apps.auditoria.models import AccesoClinico
        from .models import ParametrosSurge, SolicitudSurge

        actor = get_user_model().objects.create(email="presentacion-surge@example.test", is_superuser=True)
        ParametrosSurge.objects.create(
            dias_habiles_auditor=5, dias_responder_observacion=10,
            dias_confirmar_o_apelar=7, apelaciones_por_item=1, meses_presentar_reintegro=18,
        )
        prestacion = PrestacionSurge.objects.create(codigo="demo-adjunto", nombre="Terapia de prueba")
        borrador = VersionPrestacionSurge.objects.create(
            prestacion=prestacion, grupo="Pruebas", categoria="tratamiento", tipo="uso_unico",
            norma_origen="Sintética", vigente_desde=date(2025, 1, 1),
            campos=[{"clave": "pedido", "tipo": "numero", "responsable": "afiliado", "obligatorio": True}],
            documentos=[{"clave": "orden", "formatos": ["application/pdf"], "obligatorio": True}],
        )
        version = VersionPrestacionSurge.publicar(borrador.pk, actor)
        url = "/api/mi/surge/solicitudes/"
        clave = uuid4()
        datos = {
            "documento": "34521521", "numero_afiliado": "A-77", "version_id": version.pk,
            "clave_envio": str(clave), "campo_pedido": "4", "vence_documento_orden": "2025-01-01",
        }
        with TemporaryDirectory() as temporal:
            storage = FileSystemStorage(location=temporal)
            with patch("apps.surge.solicitudes.almacenamiento", return_value=storage), patch(
                "apps.surge.portal.almacenamiento", return_value=storage
            ):
                def enviar(bytes_archivo, cantidad="4"):
                    return self.api.post(url, {
                        **datos, "campo_pedido": cantidad,
                        "documento_orden": SimpleUploadedFile("orden.pdf", bytes_archivo, "application/pdf"),
                    }, format="multipart")

                invalido = enviar(b"<html>")
                self.assertEqual(invalido.status_code, 400, invalido.data)
                creado = enviar(b"%PDF-1.4\n%%EOF\n")
                self.assertEqual(creado.status_code, 201, creado.data)
                self.assertEqual(creado.data["estado"], "Pendiente")
                self.assertEqual(enviar(b"%PDF-1.4\n%%EOF\n").status_code, 200)
                self.assertEqual(enviar(b"%PDF-1.4\n%%EOF\n", "5").status_code, 409)
                self.assertEqual(SolicitudSurge.objects.count(), 1)
                solicitud = SolicitudSurge.objects.get()
                adjunto = solicitud.adjuntos.get()
                self.assertEqual(adjunto.vencimiento, date(2025, 1, 1))
                self.assertEqual(solicitud.version, version)
                self.assertEqual(self.api.get(url).data[0]["numero"], creado.data["numero"])
                destino = f"/api/mi/surge/adjuntos/{adjunto.pk}/"
                descarga = self.api.get(destino)
                self.assertEqual(descarga.status_code, 200)
                self.assertEqual(b"".join(descarga.streaming_content), b"%PDF-1.4\n%%EOF\n")
                self.assertTrue(AccesoClinico.objects.filter(
                    cuenta_paciente=self.cuenta_, recurso="surge-adjuntos", objeto_id=str(adjunto.pk),
                ).exists())
                ajena = self.cliente(self.validada(email="ajena-surge@ejemplo.test", documento="30111222"))
                self.assertEqual(ajena.get(url).data, [])
                self.assertEqual(ajena.get(destino).status_code, 404)
