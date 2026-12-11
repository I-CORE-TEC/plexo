"""Adjuntos de la ticketera: validación, almacenamiento privado y descarga con permiso (S10, S28)."""
import os

from django.test import TestCase, override_settings

from .models import AdjuntoTicket, Ticket
from .test_api_base import BASE, PDF, SOPORTE, ApiBase, pdf

TICKETS = f"{BASE}/tickets/"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 16


class SubidaTests(ApiBase, TestCase):
    def alta(self, archivos, rol="miembro", **extra):
        cuerpo = {"financiador": self.fin.pk, "motivo": self.motivos[SOPORTE].pk, "descripcion": "Adjunto", **extra}
        if archivos is not None:
            cuerpo["archivos"] = archivos
        return self.cliente(rol).post(TICKETS, cuerpo, format="multipart")

    def test_alta_con_archivos_los_guarda_y_los_devuelve_en_el_detalle(self):
        r = self.alta([pdf("constancia.pdf"), pdf("foto.png", PNG, "image/png")])
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual([(a["nombre"], a["tamano"], a["content_type"]) for a in r.data["adjuntos"]],
                         [("constancia.pdf", len(PDF), "application/pdf"), ("foto.png", len(PNG), "image/png")])
        self.assertEqual(set(r.data["adjuntos"][0]), {"id", "nombre", "tamano", "content_type", "creado"})
        guardados = self.archivos_guardados()
        self.assertEqual(len(guardados), 2)
        for ruta in guardados:
            self.assertIn(os.path.join("uploads", "ticketera", str(self.fin.pk)), ruta)
        registro = AdjuntoTicket.objects.get(pk=r.data["adjuntos"][0]["id"])
        self.assertEqual(len(registro.sha256), 64)
        self.assertTrue(registro.ruta.startswith(f"uploads/ticketera/{self.fin.pk}/") and registro.ruta.endswith(".pdf"))

    def test_sin_archivos_no_hay_adjuntos(self):
        r = self.alta(None)
        self.assertEqual((r.status_code, r.data["adjuntos"]), (201, []))

    def test_rechazos_con_mensaje_claro_y_sin_archivos_guardados(self):
        casos = [
            ([pdf("x.exe", b"MZ", "application/octet-stream")],
             "El archivo «x.exe» no es de un tipo permitido (PDF, JPG, JPEG, PNG, WEBP)."),
            ([pdf("x.txt", b"hola", "text/plain")], "El archivo «x.txt» no es de un tipo permitido (PDF, JPG, JPEG, PNG, WEBP)."),
            ([pdf("x.pdf", b"hola, no soy un pdf")], "El contenido del archivo «x.pdf» no coincide con su tipo."),
            ([pdf("x.pdf", PNG, "image/png")], "La extensión del archivo «x.pdf» no coincide con su tipo."),
            ([pdf("x.pdf", b"")], "El archivo «x.pdf» está vacío."),
            ([pdf("x.pdf", PDF, "application/zip")], "El archivo «x.pdf» no es de un tipo permitido (PDF, JPG, JPEG, PNG, WEBP)."),
        ]
        for archivos, mensaje in casos:
            with self.subTest(mensaje=mensaje):
                r = self.alta(archivos)
                self.assertEqual((r.status_code, r.data), (400, {"detail": mensaje}))
        self.assertEqual(self.archivos_guardados(), [])
        self.assertEqual(Ticket.objects.count(), 0)

    @override_settings(TICKETERA_ADJUNTO_MAX_BYTES=2048)
    def test_archivo_demasiado_grande(self):
        r = self.alta([pdf("grande.pdf", PDF + b"0" * 4096)])
        self.assertEqual((r.status_code, r.data), (400, {"detail": "El archivo «grande.pdf» supera el máximo de 2 KB."}))
        self.assertEqual(self.archivos_guardados(), [])

    def test_el_limite_por_defecto_se_expresa_en_mb(self):
        with override_settings(TICKETERA_ADJUNTO_MAX_BYTES=10 * 1024 * 1024):
            r = self.alta([pdf("enorme.pdf", PDF + b"0" * (10 * 1024 * 1024))])
        self.assertEqual((r.status_code, r.data), (400, {"detail": "El archivo «enorme.pdf» supera el máximo de 10 MB."}))

    def test_demasiados_archivos(self):
        r = self.alta([pdf(f"a{i}.pdf") for i in range(6)])
        self.assertEqual((r.status_code, r.data), (400, {"detail": "Podés adjuntar hasta 5 archivos por envío."}))
        self.assertEqual(self.archivos_guardados(), [])
        self.assertEqual(self.alta([pdf(f"a{i}.pdf") for i in range(5)]).status_code, 201)

    @override_settings(TICKETERA_ADJUNTO_TIPOS=("pdf",))
    def test_los_tipos_permitidos_son_configurables(self):
        r = self.alta([pdf("foto.png", PNG, "image/png")])
        self.assertEqual((r.status_code, r.data), (400, {"detail": "El archivo «foto.png» no es de un tipo permitido (PDF)."}))
        self.assertEqual(self.alta([pdf("ok.pdf")]).status_code, 201)

    def test_un_archivo_invalido_entre_varios_no_deja_guardados_a_los_validos(self):
        r = self.alta([pdf("bueno.pdf"), pdf("malo.pdf", b"hola")])
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.archivos_guardados(), [])

    def test_si_el_motor_rechaza_no_quedan_archivos_huerfanos(self):
        # Alta a nombre de terceros sin ser de la mesa de entradas: 403 del motor.
        r = self.alta([pdf()], canal="papel", solicitante_nombre="Clínica", tipo_solicitante=self.tipos["otro"].pk)
        self.assertEqual(r.status_code, 403)
        # Datos que el motor rechaza (descripción vacía): 400.
        r = self.alta([pdf()], descripcion="")
        self.assertEqual(r.status_code, 400)
        # Comentario sobre un ticket solucionado: 400.
        ticket = self.ticket(estado="solucionado")
        r = self.cliente(self.solicitante).post(f"{TICKETS}{ticket.pk}/comentarios/", {"texto": "Gracias", "archivos": [pdf()]},
                                                format="multipart")
        self.assertEqual(r.status_code, 400)
        # Comentario de quien no puede operar el área: 403.
        ticket = self.ticket()
        r = self.cliente("auditor").post(f"{TICKETS}{ticket.pk}/comentarios/", {"texto": "x", "archivos": [pdf()]},
                                         format="multipart")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.archivos_guardados(), [])
        self.assertEqual(AdjuntoTicket.objects.count(), 0)

    def test_comentario_y_pedido_de_dato_con_adjuntos(self):
        ticket = self.ticket(estado="en_analisis")
        pedido = self.cliente("operador").post(f"{TICKETS}{ticket.pk}/pedir-dato/",
                                               {"texto": "Mandá el comprobante", "archivos": [pdf("modelo.pdf")]},
                                               format="multipart")
        self.assertEqual(pedido.status_code, 200, pedido.content)
        respuesta = self.cliente(self.solicitante).post(f"{TICKETS}{ticket.pk}/comentarios/",
                                                        {"texto": "Acá va", "archivos": [pdf("comprobante.pdf")]},
                                                        format="multipart")
        self.assertEqual(respuesta.status_code, 200, respuesta.content)
        detalle = respuesta.data
        self.assertEqual(detalle["adjuntos"], [])  # los del alta; estos viajan en su comentario
        self.assertEqual([[a["nombre"] for a in c["adjuntos"]] for c in detalle["comentarios"]],
                         [["modelo.pdf"], ["comprobante.pdf"]])
        self.assertIn("adjunto", [e["tipo"] for e in detalle["historial"]])


class DescargaTests(ApiBase, TestCase):
    def setUp(self):
        super().setUp()
        self.alta = self.cliente(self.solicitante).post(TICKETS, {
            "financiador": self.fin.pk, "motivo": self.motivos[SOPORTE].pk, "descripcion": "Con adjunto",
            "archivos": [pdf("constancia.pdf")]}, format="multipart")
        self.ticket_id = self.alta.data["id"]
        self.adjunto = AdjuntoTicket.objects.get(ticket_id=self.ticket_id)
        self.url = f"{BASE}/adjuntos/{self.adjunto.pk}/descargar/"

    def test_descarga_con_acceso_devuelve_los_bytes(self):
        for quien in (self.solicitante, "operador", "auditor", "admin", "superusuario"):
            with self.subTest(quien=getattr(quien, "email", quien)):
                r = self.cliente(quien).get(self.url)
                self.assertEqual(r.status_code, 200)
                self.assertEqual(b"".join(r.streaming_content), PDF)
                self.assertEqual(r["Content-Type"], "application/pdf")
                self.assertEqual(r["Cache-Control"], "private, no-store")
                self.assertIn('attachment; filename="constancia.pdf"', r["Content-Disposition"])

    def test_sin_acceso_al_ticket_la_descarga_es_404(self):
        for quien in ("miembro", "mesa", self.ajeno):
            with self.subTest(quien=getattr(quien, "email", quien)):
                self.assertEqual(self.cliente(quien).get(self.url).status_code, 404)
        self.assertEqual(self.cliente("admin").get(f"{BASE}/adjuntos/999999/descargar/").status_code, 404)
        self.assertEqual(self.cliente("admin").get(f"{BASE}/adjuntos/abc/descargar/").status_code, 404)

    def test_sin_sesion_no_se_descarga(self):
        from rest_framework.test import APIClient
        self.assertIn(APIClient().get(self.url).status_code, (401, 403))

    def test_adjunto_de_un_comentario_interno_no_lo_descarga_el_solicitante(self):
        ticket = Ticket.objects.get(pk=self.ticket_id)
        interno = self.cliente("operador").post(f"{TICKETS}{ticket.pk}/comentarios/", {
            "texto": "Para el área", "interno": "true", "archivos": [pdf("interno.pdf")]}, format="multipart")
        self.assertEqual(interno.status_code, 200, interno.content)
        adjunto = AdjuntoTicket.objects.get(nombre="interno.pdf")
        url = f"{BASE}/adjuntos/{adjunto.pk}/descargar/"
        self.assertEqual(self.cliente(self.solicitante).get(url).status_code, 404)
        self.assertEqual(self.cliente("operador").get(url).status_code, 200)
        self.assertEqual(self.cliente("admin").get(url).status_code, 200)
        detalle = self.cliente(self.solicitante).get(f"{TICKETS}{ticket.pk}/").data
        self.assertEqual(detalle["comentarios"], [])
        self.assertEqual([a["nombre"] for a in detalle["adjuntos"]], ["constancia.pdf"])

    def test_archivo_faltante_en_el_almacenamiento_es_404(self):
        os.remove(self.archivos_guardados()[0])
        self.assertEqual(self.cliente("admin").get(self.url).status_code, 404)

    def test_el_adjunto_no_sale_por_las_rutas_clinicas_ni_por_media(self):
        admin = self.cliente("admin")
        self.assertEqual(admin.get(f"/api/archivos/descargar/{self.adjunto.ruta}").status_code, 404)
        self.assertEqual(admin.get(f"/media/{self.adjunto.ruta}").status_code, 404)

