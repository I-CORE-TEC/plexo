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
        self.assertEqual(respuesta.data["financiador"], self.financiador.nombre)
        self.assertEqual(respuesta.data["prestaciones"], [])

    def test_constancia_solo_para_la_misma_sesion_y_afiliacion_vigente(self):
        url = "/api/mi/surge/reanudar/"
        datos = {"constancia": self.verificar().data["constancia"]}
        self.assertEqual(self.api.post(url, datos).status_code, 200)
        self.assertEqual(self.cliente(self.cuenta_).post(url, datos).status_code, 403)
        self.assertEqual(self.api.post(url, {"documento": "34521521", "numero_afiliado": "A-77"}).status_code, 400)
        self.afiliado.cobertura_habilitada = False
        self.afiliado.save(update_fields=["cobertura_habilitada"])
        self.assertEqual(self.api.post(url, datos).status_code, 403)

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

    def test_navegar_no_consume_el_cupo_de_envios(self):
        from django.core.cache import caches
        from time import time

        datos = {"constancia": self.verificar().data["constancia"]}
        url = "/api/mi/surge/solicitudes/"
        cache = caches["portal"]
        clave = f"throttle_portal_surge_formulario_cuenta_{self.cuenta_.pk}"
        cache.set(clave, [time()] * 39, 3600)
        self.assertEqual(self.api.get(url).status_code, 200)
        self.assertEqual(self.api.get(url + "999/").status_code, 404)
        self.assertEqual(self.api.post("/api/mi/surge/reanudar/", datos).status_code, 200)
        self.assertEqual(self.api.post("/api/mi/surge/prestaciones/999/", datos).status_code, 404)
        self.assertEqual(len(cache.get(clave)), 39)
        self.assertEqual(self.api.post(url, {}).status_code, 400)
        self.assertEqual(self.api.post(url, {}).status_code, 429)
        self.assertEqual(self.api.get(url).status_code, 200)
        cache.set(f"throttle_portal_surge_lectura_cuenta_{self.cuenta_.pk}", [time()] * 60, 60)
        self.assertEqual(self.api.get(url).status_code, 429)
        self.assertEqual(self.verificar().status_code, 200)

    def test_catalogo_y_formulario_solo_exponen_la_configuracion_publicada_del_afiliado(self):
        from django.contrib.auth import get_user_model

        usuarios = get_user_model()
        actor = usuarios.objects.create(email="configuracion-surge@example.test", is_superuser=True)
        prestacion = PrestacionSurge.objects.create(codigo="terapia", nombre="Terapia")
        borrador = PrestacionSurge.objects.create(codigo="borrador", nombre="Borrador privado")
        datos = {
            "grupo": "Terapias", "categoria": "tratamiento", "tipo": "uso_unico",
            "norma_origen": "Sintética", "vigente_desde": date(2025, 1, 1),
            "reglas": {"secciones": [{"id": "trat", "titulo": "Tratamiento", "orden": ["campos"]}]},
            "campos": [
                {"clave": "pedido", "tipo": "numero", "responsable": "afiliado", "seccion": "trat"},
                {"clave": "autorizado", "tipo": "numero", "responsable": "auditor"},
                {"clave": "territorio", "tipo": "texto", "responsable": "afiliado", "canal": "app", "seccion": "trat"},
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
        self.assertEqual(self.api.post(url, {"constancia": ingreso.data["constancia"]}).status_code, 200)
        self.assertEqual(respuesta.data["version"], 1)
        self.assertEqual(respuesta.data["secciones"][0]["orden"], ["campos"])
        self.assertEqual(respuesta.data["secciones"][0]["titulo"], "Tratamiento")
        self.assertEqual(respuesta.data["campos"][0]["seccion"], "trat")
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
            "constancia": self.verificar().data["constancia"], "version_id": version.pk,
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
                listado = self.api.get(url).data[0]
                self.assertEqual(listado["numero"], creado.data["numero"])
                self.assertEqual(listado["presentada_en"], solicitud.creada_en)
                detalle = f"{url}{solicitud.pk}/"
                resumen = self.api.get(detalle).data["presentacion"]
                self.assertEqual(resumen["archivos"], [{"id": adjunto.pk, "etiqueta": "Orden"}])
                self.assertEqual(resumen["secciones"][0]["campos"][0]["valor"], "4")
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
                self.assertEqual(ajena.get(detalle).status_code, 404)

    def test_presenta_filas_y_seleccion_multiple(self):
        from uuid import uuid4
        from django.contrib.auth import get_user_model
        from .models import ParametrosSurge, SolicitudSurge
        from .test_constructor import diseno

        actor = get_user_model().objects.create(email="constructor@example.test", is_superuser=True)
        ParametrosSurge.objects.create(
            dias_habiles_auditor=5, dias_responder_observacion=10, dias_confirmar_o_apelar=7,
            apelaciones_por_item=1, meses_presentar_reintegro=18,
        )
        prestacion = PrestacionSurge.objects.create(codigo="demo-filas", nombre="Ejemplo")
        borrador = VersionPrestacionSurge.objects.create(
            prestacion=prestacion, grupo="Pruebas", categoria="tratamiento", tipo="uso_unico",
            norma_origen="Sintética", vigente_desde=date(2025, 1, 1), **diseno(),
        )
        version = VersionPrestacionSurge.publicar(borrador.pk, actor)
        datos = {
            "documento": "34521521", "numero_afiliado": "A-77", "version_id": version.pk,
            "clave_envio": str(uuid4()), "campo_practicas": ["Otra", "Kinesiología"], "filas_terapias": "2",
            "fila_0_campo_cantidad": "2", "fila_1_campo_cantidad": "12", "fila_0_campo_motivo": "descartar",
            "fila_1_campo_motivo": "ejemplo", "campo_interno": "descartar", "campo_instrucciones": "descartar",
        }
        url = "/api/mi/surge/solicitudes/"
        self.assertEqual(self.api.post(url, datos, format="multipart").status_code, 400)
        resultado = self.api.post(url, {**datos, "campo_detalle": "completo"}, format="multipart")
        self.assertEqual(resultado.status_code, 201, resultado.data)
        respuestas = SolicitudSurge.objects.get().respuestas
        self.assertEqual(respuestas["campo_practicas"], ["Otra", "Kinesiología"])
        self.assertEqual(respuestas["fila_1_campo_motivo"], "ejemplo")
        self.assertNotIn("descartar", respuestas.values())
        detalle = self.api.get(f"{url}{resultado.data['id']}/").data["presentacion"]
        self.assertEqual([s["titulo"] for s in detalle["secciones"]], [
            "Datos", "Terapias · Fila 1", "Terapias · Fila 2", "Detalle",
        ])
        self.assertEqual([c["valor"] for s in detalle["secciones"] for c in s["campos"]],
                         [["Otra", "Kinesiología"], "2", "12", "ejemplo", "completo"])

    def test_al_vencer_la_version_nueva_no_reaparece_la_anterior(self):
        from unittest.mock import patch
        from uuid import uuid4
        from django.contrib.auth import get_user_model
        from .models import ParametrosSurge, SolicitudSurge

        from apps.financiadores.models import MembresiaFinanciador
        from rest_framework.test import APIClient

        actor = get_user_model().objects.create(email="versiones@example.test", is_superuser=True)
        admin = get_user_model().objects.create_user("admin-versiones@example.test", nombre="Administración")
        MembresiaFinanciador.objects.create(financiador=self.financiador, usuario=admin, rol="admin")
        financiador = APIClient()
        financiador.force_authenticate(admin)
        requisitos = f"/api/surge/financiadores/{self.financiador.pk}/requisitos/"
        ParametrosSurge.objects.create(
            dias_habiles_auditor=5, dias_responder_observacion=10, dias_confirmar_o_apelar=7,
            apelaciones_por_item=1, meses_presentar_reintegro=18,
        )
        prestacion = PrestacionSurge.objects.create(codigo="kine", nombre="Kinesiología")

        def publicar(desde, hasta):
            version = VersionPrestacionSurge.objects.create(
                prestacion=prestacion, grupo="Terapias", categoria="tratamiento", tipo="uso_unico",
                vigente_desde=desde, vigente_hasta=hasta, norma_origen="Sintética",
                campos=[{"clave": "pedido", "tipo": "numero", "etiqueta": "Sesiones", "responsable": "afiliado"}],
            )
            return VersionPrestacionSurge.publicar(version.pk, actor)

        v1 = publicar(date(2026, 1, 1), date(2026, 12, 31))
        v2 = publicar(date(2026, 7, 1), date(2026, 10, 31))
        v3 = publicar(date(2026, 12, 1), None)
        formulario = f"/api/mi/surge/prestaciones/{prestacion.pk}/"
        url = "/api/mi/surge/solicitudes/"
        datos = {"documento": self.afiliado.documento, "numero_afiliado": self.afiliado.numero}
        pedido = {**datos, "version_id": v1.pk, "campo_pedido": "5"}
        with patch("django.utils.timezone.localdate", return_value=date(2026, 6, 30)):
            creada = self.api.post(url, {**pedido, "clave_envio": str(uuid4())}, format="json")
            self.assertEqual(creada.status_code, 201, creada.data)
        for fecha, esperada in (
            (date(2026, 6, 30), v1), (date(2026, 7, 1), v2), (date(2026, 10, 31), v2),
            (date(2026, 11, 1), None), (date(2026, 12, 1), v3),
        ):
            with self.subTest(fecha=fecha), patch("django.utils.timezone.localdate", return_value=fecha):
                self.assertEqual(prestacion.version_vigente(), esperada)
                catalogo = self.verificar().data["prestaciones"]
                self.assertEqual(len(catalogo), 1 if esperada else 0)
                bases = financiador.get(requisitos)
                self.assertEqual(bases.status_code, 200)
                self.assertEqual([base["id"] for base in bases.data], [esperada.pk] if esperada else [])
                respuesta = self.api.post(formulario, datos)
                if esperada:
                    self.assertEqual(respuesta.data["version_id"], esperada.pk)
                else:
                    self.assertEqual(respuesta.status_code, 404)
                    intento = self.api.post(url, {**pedido, "clave_envio": str(uuid4())}, format="json")
                    self.assertEqual(intento.status_code, 409)
                    self.assertEqual(self.api.get(f"{url}{creada.data['id']}/").status_code, 200)
        self.assertEqual(SolicitudSurge.objects.get().version_id, v1.pk)
