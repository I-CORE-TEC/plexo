"""Reintegros (#508): circuito, permisos y límites de datos a través de la API."""
import shutil
import tempfile
from datetime import date, timedelta
from threading import Barrier, Thread
from unittest.mock import patch
from uuid import uuid4

from django.core import mail
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Usuario
from apps.auditoria.models import AccesoClinico
from apps.financiadores.models import Afiliado, Financiador, MembresiaFinanciador
from apps.portal.models import CuentaPaciente
from apps.portal.tests_red import RedBase

from . import circuito
from .models import Reintegro

PORTAL = "/api/mi/reintegros/"
PDF = b"%PDF-1.4\nsintetico"
PNG = b"\x89PNG\r\n\x1a\nsintetico"
CBU = "2850590940090418135201"
CBU_NUEVO = "0110001330000000000018"
FISCAL = {"cuit_emisor": "20000000001", "punto_venta": "1", "numero_comprobante": "3",
          "cae": "12345678901234", "importe_fiscal": "48000.00", "cbu": CBU}


def pdf(nombre="factura.pdf", contenido=PDF, tipo="application/pdf"):
    return SimpleUploadedFile(nombre, contenido, content_type=tipo)


@override_settings(PORTAL_CORREO_EN_SEGUNDO_PLANO=False)
class ReintegrosBase(RedBase):
    def setUp(self):
        super().setUp()
        carpeta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, carpeta, ignore_errors=True)
        for modulo in ("archivos",):
            parche = patch(f"apps.reintegros.{modulo}.almacenamiento", return_value=FileSystemStorage(location=carpeta))
            parche.start()
            self.addCleanup(parche.stop)
        self.org = Financiador.objects.create(nombre="Obra social sintética", tipo="obra_social")
        self.otra_org = Financiador.objects.create(nombre="Otra obra social", tipo="obra_social")
        self.afiliado = Afiliado.objects.create(
            financiador=self.org, nombre="Marina Ejemplo", numero="DEMO-1", documento="34521521", desde=date(2025, 1, 1))
        self.mesa = self.personal("mesa", reintegros_mesa=True)
        self.administrativa = self.personal("administrativa", auditoria_administrativa=True, resuelve_autorizaciones=True)
        self.medica = self.personal("medica", auditoria_medica=True, resuelve_autorizaciones=True)
        self.gerencia = self.personal("gerencia", auditoria_gerencia=True, resuelve_autorizaciones=True)
        self.autoriza = self.personal("autoriza", reintegros_autorizacion=True)
        self.liquida = self.personal("liquida", reintegros_liquidacion=True)

    def personal(self, nombre, org=None, rol="operador", **designaciones):
        usuario = Usuario.objects.create(email=f"{nombre}@example.test", nombre=nombre.title())
        MembresiaFinanciador.objects.create(usuario=usuario, financiador=org or self.org, rol=rol, **designaciones)
        cliente = APIClient()
        cliente.force_authenticate(usuario)
        cliente.usuario = usuario
        return cliente

    def solicitud(self, **cambios):
        datos = {
            "afiliacion": self.afiliado.pk, "motivo": "No encontré turno en la cartilla", "prestador": "Consultorio Demo",
            "fecha_factura": str(timezone.localdate() - timedelta(days=5)), "numero_factura": "00000003",
            "importe": "48000.00", "acepta_terminos": "true", "clave_envio": str(uuid4()),
            "factura": pdf(), "indicacion": pdf("indicacion.png", PNG, "image/png"), "cbu": pdf("cbu.pdf"),
        } | cambios
        datos.setdefault("terminos_version", self.api.get(PORTAL + "opciones/").data["terminos"]["version"])
        return {k: v for k, v in datos.items() if v is not None}

    def presentar(self, **cambios):
        return self.api.post(PORTAL, self.solicitud(**cambios), format="multipart")

    def nuevo(self, **cambios):
        respuesta = self.presentar(**cambios)
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        return respuesta.data["id"]

    def url(self, pk=None, sufijo="", org=None):
        base = f"/api/reintegros/financiadores/{(org or self.org).pk}/solicitudes/"
        return base if pk is None else f"{base}{pk}/{sufijo}"

    def detalle(self, pk, cliente=None):
        respuesta = (cliente or self.administrativa).get(self.url(pk))
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        return respuesta.data

    def accion(self, cliente, pk, accion, esperado=200, **datos):
        datos = {"revision": self.detalle(pk)["revision"], "clave": str(uuid4()), "accion": accion} | datos
        respuesta = cliente.post(self.url(pk, "acciones/"), datos, format="json")
        self.assertEqual(respuesta.status_code, esperado, respuesta.data)
        return respuesta

    def controlar(self, pk, legible=True, cliente=None):
        for adjunto in self.detalle(pk)["adjuntos"]:
            respuesta = (cliente or self.mesa).post(
                self.url(pk, f"adjuntos/{adjunto['id']}/control/"), {"legible": legible}, format="json")
            self.assertEqual(respuesta.status_code, 200, respuesta.data)

    def en_auditoria(self, **cambios):
        pk = self.nuevo(**cambios)
        self.controlar(pk)
        self.accion(self.mesa, pk, "pasar_auditoria")
        return pk

    def para_autorizar(self):
        pk = self.en_auditoria()
        self.accion(self.administrativa, pk, "guardar_fiscal", **FISCAL)
        self.accion(self.administrativa, pk, "aprobar")
        return pk


class SolicitudAfiliadoTests(ReintegrosBase):
    def test_opciones_solo_ofrece_la_afiliacion_propia_de_un_financiador_habilitado(self):
        Afiliado.objects.create(financiador=self.otra_org, nombre="Marina Ejemplo", numero="X-1",
                                documento="34521521", desde=date(2025, 1, 1))
        datos = self.api.get(PORTAL + "opciones/").data
        self.assertEqual([a["id"] for a in datos["afiliaciones"]], [self.afiliado.pk])
        self.assertEqual({d["clave"]: d["obligatorio"] for d in datos["documentos"]},
                         {"factura": True, "indicacion": True, "cbu": True})
        self.assertTrue(datos["terminos"]["provisorio"])

    def test_presenta_con_numero_estado_y_adjuntos_identificados(self):
        respuesta = self.presentar(otro_1=pdf("estudio.pdf"), nombre_otro_1="Estudio")
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertEqual(respuesta.data["numero"], f"REI-{respuesta.data['id']:06d}")
        self.assertEqual(respuesta.data["estado_etiqueta"], "En Mesa de Entradas")
        self.assertEqual({a["documento"] for a in respuesta.data["adjuntos"]},
                         {"Factura", "Indicación médica", "Certificado de CBU", "Estudio"})
        self.assertIsNotNone(self.detalle(respuesta.data["id"])["terminos_aceptados_en"])

    def test_reintentar_el_mismo_envio_no_duplica_y_otro_contenido_da_conflicto(self):
        clave = str(uuid4())
        primero = self.presentar(clave_envio=clave)
        repetido = self.presentar(clave_envio=clave)
        distinto = self.presentar(clave_envio=clave, importe="1.00")
        self.assertEqual((primero.status_code, repetido.status_code, distinto.status_code), (201, 200, 409))
        self.assertEqual(primero.data["id"], repetido.data["id"])
        self.assertEqual(len(self.api.get(PORTAL).data), 1)

    def test_rechaza_datos_y_archivos_invalidos(self):
        manana = str(timezone.localdate() + timedelta(days=1))
        casos = {
            "motivo": {"motivo": " "}, "fecha_factura": {"fecha_factura": manana}, "importe": {"importe": "0"},
            "indicacion": {"indicacion": None}, "cbu": {"cbu": None}, "acepta_terminos": {"acepta_terminos": "false"},
            "terminos_version": {"terminos_version": "vieja"},
            "factura": {"factura": pdf("factura.docx", b"PK\x03\x04", "application/msword")},
            "nombre_otro_1": {"otro_1": pdf("estudio.pdf")},
        }
        for campo, cambio in casos.items():
            with self.subTest(campo=campo):
                respuesta = self.presentar(**cambio)
                self.assertEqual(respuesta.status_code, 400)
                self.assertIn(campo, respuesta.data)
        self.assertEqual(self.api.get(PORTAL).data, [])

    def test_no_presenta_por_afiliacion_ajena_ni_dada_de_baja(self):
        ajena = Afiliado.objects.create(financiador=self.org, nombre="Otra", numero="DEMO-2",
                                        documento="30111222", desde=date(2025, 1, 1))
        self.assertEqual(self.presentar(afiliacion=ajena.pk).status_code, 403)
        datos = self.solicitud()
        self.afiliado.cobertura_habilitada = False
        self.afiliado.save(update_fields=["cobertura_habilitada"])
        self.assertEqual(self.api.post(PORTAL, datos, format="multipart").status_code, 403)

    def test_otra_cuenta_no_ve_ni_descarga_ni_responde(self):
        pk = self.nuevo()
        adjunto = self.api.get(f"{PORTAL}{pk}/").data["adjuntos"][0]["id"]
        otra = self.cliente(self.validada("otra@correo.test", "30111222"))
        ausente = otra.get(f"{PORTAL}{pk}/")
        self.assertEqual((ausente.status_code, str(ausente.data["detail"])), (404, "No encontramos este trámite."))
        self.assertEqual(otra.post(f"{PORTAL}{pk}/", {}, format="multipart").status_code, 404)
        self.assertEqual(otra.get(f"{PORTAL}adjuntos/{adjunto}/").status_code, 404)
        self.assertEqual(self.api.get(f"{PORTAL}adjuntos/{adjunto}/").status_code, 200)
        self.assertTrue(AccesoClinico.objects.filter(cuenta_paciente=self.cuenta_, recurso="reintegros-adjuntos").exists())


class CircuitoTests(ReintegrosBase):
    def test_circuito_completo_hasta_tesoreria(self):
        pk = self.en_auditoria()
        self.accion(self.administrativa, pk, "guardar_fiscal", **FISCAL)
        self.accion(self.administrativa, pk, "derivar", destino="medica", motivo="Evaluar la indicación")
        self.accion(self.medica, pk, "dictaminar", patologia="Patología reservada", prestacion="Kinesiología",
                    fundamento="Fundamento reservado")
        self.assertEqual(self.detalle(pk)["estado"], "administrativa")
        self.accion(self.administrativa, pk, "aprobar")
        autorizado = self.accion(self.autoriza, pk, "autorizar").data
        self.assertEqual(autorizado["estado"], "liquidacion")
        self.assertRegex(autorizado["autorizacion"]["numero"], r"^AUT-REI-\d{6}$")
        documento = self.liquida.get(self.url(pk, "autorizacion/"))
        self.assertEqual(documento["Content-Type"], "application/pdf")
        contenido = documento.content
        self.assertIn(b"00001-00000003", contenido)
        self.assertIn(CBU[-4:].encode(), contenido)
        self.assertNotIn(CBU.encode(), contenido)
        self.assertEqual(self.api.get(f"{PORTAL}{pk}/").data["estado_etiqueta"], "Autorizado")
        cerrado = self.accion(self.liquida, pk, "cerrar_liquidacion", importe_reconocido="40000.00").data
        self.assertEqual((cerrado["estado"], cerrado["importe_reconocido"]), ("tesoreria", "40000.00"))
        self.assertEqual(self.api.get(f"{PORTAL}{pk}/").data["importe_reconocido"], "40000.00")
        self.accion(self.liquida, pk, "rechazar", 409, motivo="Tarde")

    def test_mesa_no_pasa_a_auditoria_sin_controlar_o_con_un_documento_ilegible(self):
        pk = self.nuevo()
        self.accion(self.mesa, pk, "pasar_auditoria", 400)
        self.controlar(pk, legible=False)
        self.accion(self.mesa, pk, "pasar_auditoria", 400)
        self.controlar(pk)
        self.accion(self.mesa, pk, "pasar_auditoria")

    def test_pedido_de_documentacion_vuelve_al_paso_que_lo_hizo(self):
        pk = self.en_auditoria()
        self.accion(self.administrativa, pk, "pedir_documentacion", 400, documentos=["indicacion"], motivo=" ")
        self.accion(self.administrativa, pk, "pedir_documentacion", 400, documentos=[], motivo="Falta")
        with self.captureOnCommitCallbacks(execute=True):
            self.accion(self.administrativa, pk, "pedir_documentacion", documentos=["indicacion"], motivo="No tiene fecha")
        ficha = self.api.get(f"{PORTAL}{pk}/").data
        self.assertEqual(ficha["pedido"]["motivo"], "No tiene fecha")
        self.assertEqual([d["clave"] for d in ficha["pedido"]["documentos"]], ["indicacion"])
        self.assertEqual(len(mail.outbox), 1)
        self.assertNotIn("No tiene fecha", mail.outbox[0].body)
        url = f"{PORTAL}{pk}/"
        clave = str(uuid4())
        self.assertEqual(self.api.post(url, {"clave": clave}, format="multipart").status_code, 400)
        for _ in range(2):  # El reintento con la misma clave no agrega otro archivo.
            respuesta = self.api.post(url, {"clave": clave, "indicacion": pdf("nueva.pdf"), "comentario": "Va de nuevo"},
                                      format="multipart")
            self.assertEqual(respuesta.status_code, 200, respuesta.data)
        ficha = self.detalle(pk)
        self.assertEqual(ficha["estado"], "administrativa")
        indicaciones = [a for a in ficha["adjuntos"] if a["clave"] == "indicacion"]
        self.assertEqual([(a["nombre"], a["reemplazado"]) for a in indicaciones], [("indicacion.png", True), ("nueva.pdf", False)])

    def test_rechazo_exige_motivo_avisa_y_queda_en_mesa(self):
        pk = self.en_auditoria()
        self.accion(self.administrativa, pk, "rechazar", 400, motivo="  ")
        with self.captureOnCommitCallbacks(execute=True):
            self.accion(self.administrativa, pk, "rechazar", motivo="La factura no corresponde")
        ficha = self.detalle(pk, self.mesa)
        self.assertEqual(ficha["estado"], "rechazado")
        self.assertEqual(ficha["rechazo"]["area"], "administrativa")
        self.assertEqual(ficha["avisos"][-1]["estado"], "enviado")
        self.assertEqual(self.api.get(f"{PORTAL}{pk}/").data["rechazo"]["motivo"], "La factura no corresponde")
        self.assertEqual(ficha["acciones"], [])

    def test_no_aprueba_sin_datos_fiscales_ni_con_datos_invalidos(self):
        pk = self.en_auditoria()
        self.accion(self.administrativa, pk, "aprobar", 400)
        for campo, valor in {"cae": "123", "cuit_emisor": "20123456789", "cbu": "1" * 22, "punto_venta": "0"}.items():
            with self.subTest(campo=campo):
                self.assertIn(campo, self.accion(self.administrativa, pk, "guardar_fiscal", 400, **FISCAL | {campo: valor}).data)

    def test_importe_reconocido_obligatorio_y_no_supera_la_factura(self):
        pk = self.para_autorizar()
        self.accion(self.autoriza, pk, "autorizar")
        for importe in (None, "0", "48000.01"):
            datos = {} if importe is None else {"importe_reconocido": importe}
            self.assertIn("importe_reconocido", self.accion(self.liquida, pk, "cerrar_liquidacion", 400, **datos).data)

    def test_gerencia_devuelve_a_auditoria_administrativa(self):
        pk = self.en_auditoria()
        self.accion(self.administrativa, pk, "derivar", destino="gerencia", motivo="Excepción")
        self.accion(self.gerencia, pk, "devolver", 400, motivo="")
        self.accion(self.gerencia, pk, "devolver", motivo="Se acepta la excepción")
        self.assertEqual(self.detalle(pk)["estado"], "administrativa")

    def test_revision_vieja_da_conflicto_y_la_misma_clave_no_repite(self):
        pk = self.nuevo()
        self.controlar(pk)
        datos = {"accion": "pasar_auditoria", "revision": self.detalle(pk)["revision"], "clave": str(uuid4())}
        url = self.url(pk, "acciones/")
        self.assertEqual(self.mesa.post(url, datos, format="json").status_code, 200)
        self.assertEqual(self.mesa.post(url, datos, format="json").status_code, 200)
        self.assertEqual(self.mesa.post(url, datos | {"accion": "rechazar", "motivo": "x"}, format="json").status_code, 409)
        self.assertEqual(self.mesa.post(url, datos | {"clave": str(uuid4())}, format="json").status_code, 409)
        self.assertEqual([e["accion"] for e in self.detalle(pk)["historial"]], ["presentar", "pasar_auditoria"])

    def test_factura_repetida_avisa_sin_bloquear(self):
        primero = self.en_auditoria()
        self.accion(self.administrativa, primero, "guardar_fiscal", **FISCAL)
        segundo = self.en_auditoria(numero_factura="77")
        self.accion(self.administrativa, segundo, "guardar_fiscal", **FISCAL)
        self.assertEqual([d["id"] for d in self.detalle(segundo)["posibles_duplicados"]], [primero])
        self.accion(self.administrativa, segundo, "aprobar")


class ConcurrenciaTests(TransactionTestCase):
    """Dos decisiones simultáneas sobre la misma revisión: sólo una se registra."""

    def test_dos_decisiones_simultaneas_dejan_una(self):
        org = Financiador.objects.create(nombre="Obra social sintética", tipo="obra_social")
        afiliado = Afiliado.objects.create(financiador=org, nombre="Marina", numero="1", documento="34521521", desde=date(2025, 1, 1))
        cuenta = CuentaPaciente.objects.create(email="marina@correo.test")
        usuarios = [Usuario.objects.create(email=f"mesa{n}@example.test", nombre="Mesa") for n in range(2)]
        for usuario in usuarios:
            MembresiaFinanciador.objects.create(usuario=usuario, financiador=org, rol="operador", reintegros_mesa=True)
        reintegro = Reintegro.objects.create(
            financiador=org, afiliado=afiliado, cuenta=cuenta, clave_envio=uuid4(), huella_envio="x", afiliado_nombre="Marina",
            afiliado_numero="1", afiliado_documento="34521521", motivo="m", prestador="p", fecha_factura=date(2026, 1, 1),
            numero_factura="1", importe=10, terminos_version="t", terminos_aceptados_en=timezone.now())
        largada, resultados = Barrier(2), []

        def decidir(usuario):
            try:
                largada.wait(timeout=10)
                circuito.ejecutar(usuario=usuario, financiador_id=org.pk, reintegro_id=reintegro.pk, accion="rechazar",
                                  revision=1, clave=uuid4(), datos={"motivo": "Simultáneo"})
                resultados.append("ok")
            except circuito.Conflicto:
                resultados.append("conflicto")
            finally:
                connection.close()

        hilos = [Thread(target=decidir, args=(usuario,)) for usuario in usuarios]
        [hilo.start() for hilo in hilos]
        [hilo.join(timeout=20) for hilo in hilos]
        self.assertEqual(sorted(resultados), ["conflicto", "ok"])
        self.assertEqual(reintegro.historial.count(), 1)


class PermisosTests(ReintegrosBase):
    def test_cada_area_actua_solo_en_su_paso(self):
        pk = self.nuevo()
        self.controlar(pk)
        for cliente in (self.administrativa, self.medica, self.gerencia, self.autoriza, self.liquida):
            self.accion(cliente, pk, "pasar_auditoria", 403)
            self.accion(cliente, pk, "rechazar", 403, motivo="No")
        self.assertEqual(self.detalle(pk, self.liquida)["acciones"], [])
        self.assertIn("pasar_auditoria", self.detalle(pk, self.mesa)["acciones"])
        self.accion(self.mesa, pk, "aprobar", 403)

    def test_sin_designacion_o_de_otro_financiador_no_entra(self):
        pk = self.nuevo()
        ajena = self.personal("ajena", self.otra_org, reintegros_mesa=True)
        admin = self.personal("admin", rol="admin")
        root = APIClient()
        root.force_authenticate(Usuario.objects.create_superuser("root@example.test", "x", nombre="Root"))
        for cliente in (ajena, admin, root):
            self.assertEqual(cliente.get(self.url()).status_code, 403)
            self.assertEqual(cliente.get(self.url(pk)).status_code, 403)
        self.assertEqual(ajena.get(self.url(pk, org=self.otra_org)).status_code, 404)

    def test_solo_lectura_no_actua(self):
        pk = self.nuevo()
        lectora = self.personal("lectora", rol="auditor", reintegros_mesa=True)
        self.assertEqual(self.detalle(pk, lectora)["acciones"], [])
        self.accion(lectora, pk, "rechazar", 403, motivo="No")

    def test_evaluacion_clinica_solo_la_ve_y_la_carga_personal_medico(self):
        pk = self.en_auditoria()
        self.accion(self.administrativa, pk, "derivar", destino="medica", motivo="Evaluar")
        datos = {"patologia": "Patología reservada", "prestacion": "Prestación reservada", "fundamento": "Fundamento reservado"}
        self.accion(self.administrativa, pk, "dictaminar", 403, **datos)
        self.accion(self.medica, pk, "dictaminar", 400, **datos | {"fundamento": " "})
        self.accion(self.medica, pk, "dictaminar", **datos)
        self.assertEqual(self.detalle(pk, self.medica)["evaluacion"]["patologia"], "Patología reservada")
        for cliente in (self.mesa, self.administrativa, self.gerencia, self.autoriza, self.liquida):
            respuesta = cliente.get(self.url(pk))
            self.assertNotIn("reservad", respuesta.content.decode())
            self.assertEqual(respuesta.data["evaluacion"]["resultado"], "favorable")
        self.assertNotIn("reservad", self.api.get(f"{PORTAL}{pk}/").content.decode())

    def test_liquidacion_no_descarga_la_indicacion_medica_y_cada_descarga_se_audita(self):
        pk = self.nuevo()
        adjuntos = {a["clave"]: a for a in self.detalle(pk, self.liquida)["adjuntos"]}
        self.assertFalse(adjuntos["indicacion"]["puede_ver"])
        ruta = lambda clave: self.url(pk, f"adjuntos/{adjuntos[clave]['id']}/")
        self.assertEqual(self.liquida.get(ruta("indicacion")).status_code, 403)
        self.assertEqual(self.liquida.get(ruta("factura")).status_code, 200)
        self.assertEqual(self.medica.get(ruta("indicacion")).status_code, 200)
        self.assertEqual(AccesoClinico.objects.filter(recurso="reintegros-adjuntos").count(), 2)

    def test_liquidacion_ve_el_documento_que_pidio_ella_misma(self):
        pk = self.para_autorizar()
        self.accion(self.autoriza, pk, "autorizar")
        self.accion(self.liquida, pk, "pedir_documentacion", documentos=["otro"], motivo="Constancia de la cuenta")
        respuesta = self.api.post(f"{PORTAL}{pk}/", {"clave": str(uuid4()), "otro_1": pdf("constancia.pdf"),
                                  "nombre_otro_1": "Constancia"}, format="multipart")
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        otro = next(a for a in self.detalle(pk, self.liquida)["adjuntos"] if a["clave"] == "otro")
        self.assertTrue(otro["puede_ver"])
        self.assertEqual(self.liquida.get(self.url(pk, f"adjuntos/{otro['id']}/")).status_code, 200)


class DocumentosNuevosTests(ReintegrosBase):
    """Lo que manda el afiliado después de un pedido también se lee y se usa."""

    def responder(self, pk, esperado=200, **archivos):
        respuesta = self.api.post(f"{PORTAL}{pk}/", {"clave": str(uuid4())} | archivos, format="multipart")
        self.assertEqual(respuesta.status_code, esperado, respuesta.data)
        return respuesta

    def en_liquidacion(self):
        pk = self.para_autorizar()
        self.accion(self.autoriza, pk, "autorizar")
        return pk

    def test_un_cbu_nuevo_despues_de_autorizar_vuelve_a_auditoria_y_se_autoriza_otra_vez(self):
        pk = self.en_liquidacion()
        anterior = self.detalle(pk)["autorizacion"]["numero"]
        self.accion(self.liquida, pk, "pedir_documentacion", documentos=["cbu"], motivo="La cuenta está cerrada")
        self.responder(pk, cbu=pdf("cbu-nuevo.pdf"))
        ficha = self.detalle(pk)
        self.assertEqual((ficha["estado"], ficha["autorizacion"]), ("administrativa", None))
        self.assertEqual(self.liquida.get(self.url(pk, "autorizacion/")).status_code, 404)
        self.controlar(pk, cliente=self.administrativa)
        self.accion(self.administrativa, pk, "guardar_fiscal", **FISCAL | {"cbu": CBU_NUEVO})
        self.accion(self.administrativa, pk, "aprobar")
        self.accion(self.autoriza, pk, "autorizar")
        nueva = self.detalle(pk)["autorizacion"]
        self.assertNotEqual(nueva["numero"], anterior)
        self.assertEqual(nueva["datos"]["cbu"], f"Terminado en {CBU_NUEVO[-4:]}")
        self.assertEqual(Reintegro.objects.get(pk=pk).autorizaciones.count(), 2)

    def test_una_factura_nueva_antes_de_autorizar_vuelve_a_auditoria(self):
        pk = self.para_autorizar()
        self.accion(self.autoriza, pk, "pedir_documentacion", documentos=["factura"], motivo="Está cortada")
        self.responder(pk, factura=pdf("entera.pdf"))
        self.assertEqual(self.detalle(pk)["estado"], "administrativa")

    def test_solo_acepta_los_documentos_pedidos(self):
        pk = self.en_liquidacion()
        self.accion(self.liquida, pk, "pedir_documentacion", documentos=["otro"], motivo="Falta la constancia")
        respuesta = self.responder(pk, 400, otro_1=pdf("constancia.pdf"), nombre_otro_1="Constancia", factura=pdf("otra.pdf"))
        self.assertEqual(list(respuesta.data), ["factura"])
        self.assertEqual(self.detalle(pk)["estado"], "documentacion")

    def test_un_documento_nuevo_sin_leer_frena_la_aprobacion_la_autorizacion_y_el_cierre(self):
        pk = self.en_auditoria()
        self.accion(self.administrativa, pk, "guardar_fiscal", **FISCAL)
        pasos = [(self.administrativa, "aprobar", {}), (self.autoriza, "autorizar", {}),
                 (self.liquida, "cerrar_liquidacion", {"importe_reconocido": "100.00"})]
        for cliente, accion, datos in pasos:
            self.accion(cliente, pk, "pedir_documentacion", documentos=["otro"], motivo="Falta un papel")
            self.responder(pk, otro_1=pdf("papel.pdf"), nombre_otro_1="Papel")
            respuesta = self.accion(cliente, pk, accion, 400, **datos)
            self.assertIn("Papel", respuesta.data["adjuntos"][0])
            nuevo = self.detalle(pk)["adjuntos"][-1]["id"]
            self.assertEqual(cliente.post(self.url(pk, f"adjuntos/{nuevo}/control/"), {"legible": True}, format="json").status_code, 200)
            self.accion(cliente, pk, accion, **datos)
        self.assertEqual(self.detalle(pk)["estado"], "tesoreria")

    def test_un_otro_documento_ilegible_se_reemplaza_con_el_nuevo(self):
        pk = self.nuevo(otro_1=pdf("borroso.pdf"), nombre_otro_1="Informe", otro_2=pdf("nota.pdf"), nombre_otro_2="Nota")
        self.controlar(pk)
        borroso = next(a for a in self.detalle(pk)["adjuntos"] if a["nombre"] == "borroso.pdf")
        self.mesa.post(self.url(pk, f"adjuntos/{borroso['id']}/control/"), {"legible": False}, format="json")
        self.accion(self.mesa, pk, "pedir_documentacion", documentos=["otro"], motivo="El informe no se lee")
        self.responder(pk, otro_1=pdf("nitido.pdf"), nombre_otro_1="Informe")
        otros = {a["nombre"]: a for a in self.detalle(pk)["adjuntos"] if a["clave"] == "otro"}
        self.assertEqual({n: a["reemplazado"] for n, a in otros.items()},
                         {"borroso.pdf": True, "nota.pdf": False, "nitido.pdf": False})
        self.mesa.post(self.url(pk, f"adjuntos/{otros['nitido.pdf']['id']}/control/"), {"legible": True}, format="json")
        self.accion(self.mesa, pk, "pasar_auditoria")

    def test_un_otro_documento_que_llego_antes_no_tapa_uno_ilegible(self):
        pk = self.nuevo(otro_1=pdf("informe.pdf"), nombre_otro_1="Informe")
        self.accion(self.mesa, pk, "pedir_documentacion", documentos=["otro"], motivo="Falta la constancia")
        self.responder(pk, otro_1=pdf("constancia.pdf"), nombre_otro_1="Constancia")
        self.controlar(pk)
        informe = next(a for a in self.detalle(pk)["adjuntos"] if a["nombre"] == "informe.pdf")
        self.mesa.post(self.url(pk, f"adjuntos/{informe['id']}/control/"), {"legible": False}, format="json")
        self.assertIn("Informe", self.accion(self.mesa, pk, "pasar_auditoria", 400).data["adjuntos"][0])

    def test_un_solo_reemplazo_no_tapa_dos_ilegibles(self):
        pk = self.nuevo(otro_1=pdf("uno.pdf"), nombre_otro_1="Uno", otro_2=pdf("dos.pdf"), nombre_otro_2="Dos")
        self.controlar(pk, legible=False)
        self.accion(self.mesa, pk, "pedir_documentacion", documentos=["otro"], motivo="No se leen")
        self.responder(pk, otro_1=pdf("uno-bis.pdf"), nombre_otro_1="Uno")
        otros = {a["nombre"]: a["reemplazado"] for a in self.detalle(pk)["adjuntos"] if a["clave"] == "otro"}
        self.assertEqual(otros, {"uno.pdf": True, "dos.pdf": False, "uno-bis.pdf": False})

    def test_liquidacion_conserva_lo_que_pidio_aunque_el_tramite_pase_por_auditoria(self):
        pk = self.en_liquidacion()
        self.accion(self.liquida, pk, "pedir_documentacion", documentos=["cbu", "otro"], motivo="Cuenta y constancia")
        self.responder(pk, cbu=pdf("cbu-nuevo.pdf"), otro_1=pdf("constancia.pdf"), nombre_otro_1="Constancia")
        otro = next(a for a in self.detalle(pk, self.liquida)["adjuntos"] if a["clave"] == "otro")
        self.assertTrue(otro["puede_ver"])
        self.assertEqual(self.liquida.get(self.url(pk, f"adjuntos/{otro['id']}/")).status_code, 200)

    def test_un_documento_fiscal_nuevo_obliga_a_cargar_de_nuevo_sus_datos(self):
        casos = {"cbu": {"cbu"}, "factura": set(FISCAL) - {"cbu"}}
        for documento, vacios in casos.items():
            with self.subTest(documento):
                pk = self.en_auditoria()
                self.accion(self.administrativa, pk, "guardar_fiscal", **FISCAL)
                self.accion(self.administrativa, pk, "pedir_documentacion", documentos=[documento], motivo="Va otro")
                self.responder(pk, **{documento: pdf("nuevo.pdf")})
                self.controlar(pk, cliente=self.administrativa)
                self.assertEqual(set(self.accion(self.administrativa, pk, "aprobar", 400).data), vacios)

    def test_nombre_con_caracter_nulo_se_rechaza(self):
        respuesta = self.presentar(otro_1=pdf("x.pdf"), nombre_otro_1="a\x00b")
        self.assertEqual((respuesta.status_code, list(respuesta.data)), (400, ["nombre_otro_1"]))

    def test_no_controla_un_documento_que_no_puede_ver(self):
        pk = self.en_liquidacion()
        indicacion = next(a for a in self.detalle(pk)["adjuntos"] if a["clave"] == "indicacion")
        ruta = self.url(pk, f"adjuntos/{indicacion['id']}/control/")
        self.assertEqual(self.liquida.post(ruta, {"legible": False}, format="json").status_code, 403)

    def test_la_ficha_que_devuelve_una_accion_queda_auditada(self):
        pk = self.nuevo()
        fichas = AccesoClinico.objects.filter(recurso="reintegros", objeto_id=str(pk))
        datos = {"revision": 1, "clave": str(uuid4()), "accion": "rechazar", "motivo": "No corresponde"}
        for total in (1, 2):  # También el reintento con la misma clave.
            self.assertEqual(self.mesa.post(self.url(pk, "acciones/"), datos, format="json").status_code, 200)
            self.assertEqual(fichas.count(), total)

    def test_descargar_la_autorizacion_queda_auditado(self):
        pk = self.en_liquidacion()
        self.assertEqual(self.liquida.get(self.url(pk, "autorizacion/")).status_code, 200)
        self.assertEqual(AccesoClinico.objects.filter(recurso="reintegros-autorizacion", objeto_id=str(pk)).count(), 1)


class BandejaTests(ReintegrosBase):
    def test_filtra_busca_y_cuenta_por_estado(self):
        uno, dos = self.nuevo(), self.en_auditoria()
        datos = self.mesa.get(self.url()).data
        self.assertEqual((datos["count"], datos["contadores"]["mesa"], datos["contadores"]["administrativa"]), (2, 1, 1))
        ids = lambda **filtros: [f["id"] for f in self.mesa.get(self.url(), filtros).data["results"]]
        self.assertEqual(ids(estado="administrativa"), [dos])
        self.assertEqual(ids(buscar=f"REI-{uno:06d}"), [uno])
        self.assertEqual(ids(buscar="34521521"), [dos, uno])
        self.assertEqual(ids(buscar="marina"), [dos, uno])
        self.assertEqual(ids(desde=str(timezone.localdate() + timedelta(days=1))), [])
        self.assertEqual(self.mesa.get(self.url(), {"desde": "ayer"}).status_code, 400)

    def test_el_financiador_informa_las_areas_para_el_menu(self):
        areas = lambda cliente: cliente.get(f"/api/financiadores/{self.org.pk}/").data["areas_reintegros"]
        self.assertEqual(areas(self.mesa), ["mesa"])
        self.assertEqual(areas(self.personal("sin", rol="admin")), [])

    def test_el_administrador_designa_las_areas_de_reintegros(self):
        admin = self.personal("admin", rol="admin")
        datos = {"email": "nueva@example.test", "nombre": "Nueva", "rol": "operador", "activo": True, "reintegros_mesa": True}
        respuesta = admin.post(f"/api/financiadores/{self.org.pk}/usuarios/", datos, format="json")
        self.assertEqual(respuesta.status_code, 201, respuesta.data)
        self.assertTrue(respuesta.data["reintegros_mesa"])
        self.assertFalse(respuesta.data["reintegros_liquidacion"])
