"""Asociación con el PACS y acceso temporal al visor (#516). Datos sintéticos."""
import json
import threading
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Membresia, SesionInstitucional, Usuario
from apps.auditoria.models import AccesoClinico
from apps.instituciones.models import Institucion
from apps.registros.models import Ciudadano, Estudio, HistoriaClinica

from . import pacs, servicios
from .models import AccesoVisor, ReferenciaDicom

E = ReferenciaDicom.Estado
UID, UID_2 = "1.2.826.0.1.1", "1.2.826.0.1.2"


def encontrado(uid=UID, **cambios):
    datos = dict(uid=uid, modalidad="CT", descripcion="TC de prueba", fecha=date(2026, 12, 1), documento="30111222",
                 apellido="Prueba", nombre="Ana", nacimiento=date(1980, 5, 1))
    return pacs.EstudioPacs(**{**datos, **cambios})


class _Mundo(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = Institucion.objects.create(nombre="Hospital A")
        cls.b = Institucion.objects.create(nombre="Hospital B")
        cls.medica = cls._usuario("medica", cls.a, Membresia.Rol.MEDICO)
        cls.admin = cls._usuario("admin", cls.a, Membresia.Rol.ADMIN_INSTITUCION)
        cls.reportes = cls._usuario("reportes", cls.a, Membresia.Rol.REPORTES)
        cls.medico_b = cls._usuario("medicob", cls.b, Membresia.Rol.MEDICO)
        cls.ana = Ciudadano.objects.create(institucion=cls.a, nombre="Ana", apellido="Prueba", documento="30111222",
                                           fecha_nacimiento=date(1980, 5, 1))
        historia = HistoriaClinica.objects.create(ciudadano=cls.ana)
        cls.estudio = Estudio.objects.create(historia=historia, tipo="TC", fecha=date(2026, 12, 1))
        cls.otro = Estudio.objects.create(historia=historia, tipo="RX", fecha=date(2026, 12, 2))

    @staticmethod
    def _usuario(nombre, institucion, rol):
        u = Usuario.objects.create_user(email=f"{nombre}@example.test", password="clave-larga-1", nombre=nombre)
        Membresia.objects.create(usuario=u, institucion=institucion, rol=rol)
        return u

    def setUp(self):
        ajustes = override_settings(IMAGENES_INSTITUCION_ID=self.a.pk, IMAGENES_PACS_URL="http://pacs.invalid/dicom-web",
                                    IMAGENES_VISOR_URL="https://visor.example.test")
        ajustes.enable()
        self.addCleanup(ajustes.disable)
        self.catalogo = {UID: encontrado(), UID_2: encontrado(UID_2)}
        for nombre, falso in (("por_uid", lambda uid: self.catalogo.get(uid)),
                              ("por_documento", lambda d: [e for e in self.catalogo.values() if e.documento == d])):
            parche = mock.patch.object(pacs, nombre, side_effect=falso)
            setattr(self, nombre, parche.start())
            self.addCleanup(parche.stop)

    def api(self, usuario):
        c = APIClient()
        c.force_authenticate(usuario)
        return c

    def asociar(self, usuario=None, uid=UID, estudio=None):
        return self.api(usuario or self.medica).post(
            "/api/imagenes/", {"estudio": (estudio or self.estudio).pk, "study_uid": uid}, format="json")


class AsociacionTests(_Mundo):
    def test_candidatos_sin_datos_del_paciente(self):
        self.asociar()
        self.catalogo["1.9"] = encontrado("1.9", apellido="Gómez")
        r = self.api(self.medica).get("/api/imagenes/candidatos/", {"estudio": self.estudio.pk})
        self.assertEqual([(x["study_uid"], x["ya_asociado"], len(x["diferencias"])) for x in r.json()],
                         [(UID, True, 0), (UID_2, False, 0), ("1.9", False, 1)])
        self.assertNotIn("Gómez", r.content.decode())
        self.assertTrue(AccesoClinico.objects.filter(ciudadano=self.ana, tipo="listado").exists())

    def test_con_imagenes_confirmadas_el_estudio_deja_de_estar_pendiente(self):
        self.asociar()
        self.estudio.refresh_from_db()
        self.assertTrue(self.estudio.realizado)
        self.catalogo[UID_2] = encontrado(UID_2, documento="1")
        pk = self.asociar(uid=UID_2, estudio=self.otro).json()["id"]
        self.otro.refresh_from_db()
        self.assertFalse(self.otro.realizado)
        self.api(self.admin).post(f"/api/imagenes/{pk}/revisar/", {"confirmar": True, "motivo": "DNI mal tipeado"}, format="json")
        self.otro.refresh_from_db()
        self.assertTrue(self.otro.realizado)
        # Ya resuelta, no hay motivo para volver a ver los datos de la otra persona.
        self.assertEqual(self.api(self.admin).get(f"/api/imagenes/{pk}/comparar/").status_code, 409)
        self.api(self.admin).post(f"/api/imagenes/{pk}/revisar/", {"confirmar": False, "motivo": "Era de otro"}, format="json")
        self.otro.refresh_from_db()
        self.assertFalse(self.otro.realizado)

    def test_quien_revisa_compara_los_datos(self):
        self.catalogo[UID] = encontrado(apellido="Gómez")
        url = f"/api/imagenes/{self.asociar().json()['id']}/comparar/"
        AccesoClinico.objects.all().delete()
        r = self.api(self.admin).get(url)
        self.assertEqual((r.json()["recibido"]["apellido"], r.json()["ficha"]["apellido"]), ("Gómez", "Prueba"))
        self.assertEqual(AccesoClinico.objects.get().ciudadano, self.ana)
        # Los datos de otra persona sólo los ve quien tiene que decidir.
        self.assertEqual(self.api(self.medica).get(url).status_code, 403)
        self.assertEqual(self.api(self.medico_b).get(url).status_code, 404)
        self.catalogo.clear()
        self.assertEqual(self.api(self.admin).get(url).status_code, 503)

    def test_coincide_queda_asociada(self):
        r = self.asociar()
        self.assertEqual((r.status_code, r.json()["estado"], r.json()["modalidad"]), (201, "confirmada", "CT"))
        # Ni el mismo estudio DICOM en otro estudio, ni otro en este.
        self.assertEqual(self.asociar(estudio=self.otro).status_code, 409)
        self.assertEqual(self.asociar(uid=UID_2).status_code, 409)

    def test_no_coincide_queda_para_revision_y_no_se_abre(self):
        self.catalogo[UID] = encontrado(documento="99", apellido="Gómez")
        r = self.asociar().json()
        self.assertEqual((r["estado"], len(r["diferencias"])), ("revision", 2))
        self.assertNotIn("Gómez", json.dumps(r, ensure_ascii=False))
        url = f"/api/imagenes/{r['id']}/"
        self.assertEqual(self.api(self.medica).post(url + "abrir/").status_code, 409)
        cuerpo = {"confirmar": True, "motivo": "Se corrigió el nombre"}
        self.assertEqual(self.api(self.medica).post(url + "revisar/", cuerpo, format="json").status_code, 403)
        c = self.api(self.admin)
        self.assertEqual(c.post(url + "revisar/", {"confirmar": True}, format="json").status_code, 400)
        r = c.post(url + "revisar/", cuerpo, format="json").json()
        self.assertEqual((r["estado"], r["motivo"]), ("confirmada", "Se corrigió el nombre"))
        # Una asociación equivocada se descarta y libera los dos lados.
        self.assertEqual(c.post(url + "revisar/", {"confirmar": False, "motivo": "Era de otro"}, format="json").status_code, 200)
        self.assertEqual(self.asociar(estudio=self.otro).status_code, 201)
        self.assertEqual(ReferenciaDicom.objects.count(), 2)

    def test_uid_inexistente(self):
        self.assertEqual(self.asociar(uid="1.2.3").status_code, 400)

    def test_quien_puede(self):
        for usuario in (self.reportes, self.medico_b):
            self.assertIn(self.asociar(usuario).status_code, (403, 404))
            r = self.api(usuario).get("/api/imagenes/candidatos/", {"estudio": self.estudio.pk})
            self.assertIn(r.status_code, (403, 404))
        self.assertFalse(ReferenciaDicom.objects.exists())
        self.assertEqual(self.api(self.medica).get("/api/imagenes/candidatos/", {"estudio": "x"}).status_code, 404)

    def test_sin_configurar_no_aparece(self):
        c = self.api(self.medica)
        self.assertTrue(c.get("/api/imagenes/disponible/", {"institucion": self.a.pk}).json()["disponible"])
        self.assertFalse(c.get("/api/imagenes/disponible/", {"institucion": self.b.pk}).json()["disponible"])
        with override_settings(IMAGENES_PACS_URL=""):
            self.assertFalse(c.get("/api/imagenes/disponible/", {"institucion": self.a.pk}).json()["disponible"])
            self.assertEqual(self.asociar().status_code, 503)

    def test_sin_indicar_institucion_el_servidor_es_de_la_primera(self):
        c = self.api(self.medica)
        def ve(institucion):
            return c.get("/api/imagenes/disponible/", {"institucion": institucion.pk}).json()["disponible"]
        with override_settings(IMAGENES_INSTITUCION_ID=0):
            self.assertEqual((ve(self.a), ve(self.b)), (True, False))
            # Desactivarla no le pasa sus imágenes a la siguiente.
            Institucion.objects.filter(pk=self.a.pk).update(activa=False, estado=Institucion.Estado.INACTIVA)
            self.assertEqual((ve(self.a), ve(self.b)), (True, False))

    def test_pacs_caido_avisa_y_la_ficha_sigue(self):
        pk = self.asociar().json()["id"]
        self.por_uid.side_effect = self.por_documento.side_effect = pacs.PacsNoDisponible
        c = self.api(self.medica)
        r = c.post(f"/api/imagenes/{pk}/abrir/")
        self.assertEqual(r.status_code, 503)
        self.assertIn("La historia clínica sigue disponible", r.json()["detail"])
        self.assertEqual(c.get("/api/imagenes/candidatos/", {"estudio": self.estudio.pk}).status_code, 503)
        self.assertEqual(c.get("/api/imagenes/", {"ciudadano": self.ana.pk}).json()["count"], 1)
        self.assertEqual(c.get(f"/api/historias-clinicas/{self.estudio.historia_id}/").status_code, 200)


class VisorTests(_Mundo):
    def abrir(self, usuario=None, uid=UID, estudio=None, cliente=None):
        ref = ReferenciaDicom.objects.filter(study_uid=uid).first() or ReferenciaDicom.objects.create(
            estudio=estudio or self.estudio, study_uid=uid, estado=E.CONFIRMADA, asociada_por=self.medica)
        return (cliente or self.api(usuario or self.medica)).post(f"/api/imagenes/{ref.pk}/abrir/")

    def canjear(self, respuesta):
        partes = urlsplit(respuesta.json()["url"])
        return self.client.get("/api/visor/canje/?" + partes.query)

    def autorizado(self, uid=UID, cliente=None):
        return (cliente or self.client).get("/api/visor/autorizar/", HTTP_X_ESTUDIO_UID=uid).status_code == 204

    def test_recorrido(self):
        self.assertFalse(self.autorizado())
        AccesoClinico.objects.all().delete()
        r = self.abrir()
        self.assertEqual(urlsplit(r.json()["url"])[:3], ("https", "visor.example.test", "/abrir"))
        # La respuesta no dice dónde está el PACS.
        self.assertNotIn("pacs.invalid", r.content.decode())
        acceso = AccesoClinico.objects.get()
        self.assertEqual((acceso.usuario, acceso.ciudadano, acceso.detalle),
                         (self.medica, self.ana, "apertura del visor de imágenes"))
        canje = self.canjear(r)
        self.assertEqual((canje.status_code, canje["Location"]), (302, f"/viewer?StudyInstanceUIDs={UID}"))
        galleta = canje.cookies[servicios.nombre_cookie(UID)]
        self.assertTrue(galleta["httponly"] and galleta["secure"])
        self.assertEqual((galleta["samesite"], galleta["path"]), ("Strict", "/dicom-web/"))
        self.assertTrue(self.autorizado())
        # No queda guardado ni el ticket ni la cookie.
        guardado = AccesoVisor.objects.get()
        self.assertNotIn(galleta.value, (guardado.cookie_hash, guardado.ticket_hash))

    def test_el_enlace_copiado_no_sirve(self):
        r = self.abrir()
        self.assertEqual(self.canjear(r).status_code, 302)
        ladron = self.client_class()
        self.assertEqual(ladron.get("/api/visor/canje/?" + urlsplit(r.json()["url"]).query).status_code, 403)
        self.assertFalse(self.autorizado(cliente=ladron))

    def test_ticket_vencido_o_inventado(self):
        r = self.abrir()
        AccesoVisor.objects.update(ticket_vence=timezone.now())
        self.assertEqual(self.canjear(r).status_code, 403)
        for ruta in ("/api/visor/canje/", "/api/visor/canje/?ticket=x"):
            self.assertEqual(self.client.get(ruta).status_code, 403)

    def test_no_sirve_para_otro_estudio(self):
        self.canjear(self.abrir())
        self.abrir(uid=UID_2, estudio=self.otro)
        self.assertFalse(self.autorizado(UID_2))
        # Ni renombrando la cookie.
        self.client.cookies[servicios.nombre_cookie(UID_2)] = self.client.cookies[servicios.nombre_cookie(UID)].value
        self.assertFalse(self.autorizado(UID_2))
        self.assertFalse(self.autorizado("*"))
        self.assertFalse(self.autorizado(""))

    def test_dos_estudios_a_la_vez(self):
        self.canjear(self.abrir())
        self.canjear(self.abrir(uid=UID_2, estudio=self.otro))
        self.assertTrue(self.autorizado(UID) and self.autorizado(UID_2))

    def test_deja_de_servir(self):
        cortes = {
            "vence": lambda: AccesoVisor.objects.update(vence=timezone.now()),
            "pierde el rol": lambda: Membresia.objects.filter(usuario=self.medica).update(activo=False),
            "cuenta inactiva": lambda: Usuario.objects.filter(pk=self.medica.pk).update(is_active=False),
            "asociación descartada": lambda: ReferenciaDicom.objects.update(estado=E.RECHAZADA),
        }
        for nombre, cortar in cortes.items():
            with self.subTest(nombre):
                from django.db import transaction
                with transaction.atomic():
                    self.canjear(self.abrir())
                    self.assertTrue(self.autorizado())
                    cortar()
                    self.assertFalse(self.autorizado())
                    transaction.set_rollback(True)

    def test_cerrar_sesion_cierra_el_visor(self):
        c = APIClient()
        token = c.post("/api/auth/token/", {"email": self.medica.email, "password": "clave-larga-1"}, format="json").json()
        c.credentials(HTTP_AUTHORIZATION=f"Bearer {token['access']}")
        self.canjear(self.abrir(cliente=c))
        self.assertIsNotNone(AccesoVisor.objects.get().sesion)
        self.assertTrue(self.autorizado())
        SesionInstitucional.objects.update(revocada_at=timezone.now())
        self.assertFalse(self.autorizado())

    def test_quien_no_puede_abrir(self):
        for usuario in (self.reportes, self.medico_b):
            self.assertIn(self.abrir(usuario).status_code, (403, 404))
        self.assertFalse(AccesoVisor.objects.exists())

    def test_limpia_permisos_viejos(self):
        self.abrir()
        AccesoVisor.objects.update(creado=timezone.now() - timedelta(days=2))
        self.abrir()
        self.assertEqual(AccesoVisor.objects.count(), 1)


class _PacsFalso(BaseHTTPRequestHandler):
    respuesta, codigo, pedidos = b"[]", 200, []

    def do_GET(self):
        type(self).pedidos.append((self.path, self.headers.get("Authorization")))
        self.send_response(self.codigo)
        self.send_header("Location", "http://otro.invalid/")
        self.end_headers()
        self.wfile.write(self.respuesta)

    def log_message(self, *args):
        pass


class ClientePacsTests(TestCase):
    def setUp(self):
        class Falso(_PacsFalso):
            pedidos = []
        self.falso = Falso
        servidor = HTTPServer(("127.0.0.1", 0), Falso)
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)
        ajustes = override_settings(IMAGENES_PACS_URL=f"http://127.0.0.1:{servidor.server_port}/dicom-web",
                                    IMAGENES_PACS_USUARIO="plexo", IMAGENES_PACS_CLAVE="c", IMAGENES_PACS_TIMEOUT=2)
        ajustes.enable()
        self.addCleanup(ajustes.disable)

    def test_lee_la_respuesta(self):
        self.falso.respuesta = json.dumps([{
            "0020000D": {"vr": "UI", "Value": [UID]}, "00080061": {"vr": "CS", "Value": ["CT", "SR"]},
            "00080020": {"vr": "DA", "Value": ["20261201"]}, "00100020": {"vr": "LO", "Value": ["30111222"]},
            "00100010": {"vr": "PN", "Value": [{"Alphabetic": "PRUEBA^ANA^MARIA"}]}, "00100030": {"vr": "DA"},
        }, {"0020000D": {"vr": "UI", "Value": ["no-es-uid"]}}]).encode()
        e, = pacs.por_documento("30111222")
        self.assertEqual((e.uid, e.modalidad, e.fecha, e.apellido, e.nombre, e.nacimiento),
                         (UID, "CT/SR", date(2026, 12, 1), "PRUEBA", "ANA MARIA", None))
        ruta, autorizacion = self.falso.pedidos[0]
        self.assertEqual(parse_qs(urlsplit(ruta).query)["PatientID"], ["30111222"])
        self.assertTrue(autorizacion.startswith("Basic "))

    def test_no_manda_comodines(self):
        self.assertEqual((pacs.por_documento("*"), pacs.por_documento(""), pacs.por_uid("1.*")), ([], [], None))
        self.assertEqual(self.falso.pedidos, [])

    def test_fallas(self):
        for codigo, respuesta in ((500, b""), (401, b""), (302, b""), (200, b"<html>"), (200, b'{"a": 1}'), (200, b"[1]")):
            with self.subTest(codigo=codigo, respuesta=respuesta):
                self.falso.codigo, self.falso.respuesta = codigo, respuesta
                with self.assertLogs("apps.imagenes.pacs", "WARNING") as log, self.assertRaises(pacs.PacsNoDisponible):
                    pacs.por_documento("30111222")
                self.assertNotIn("30111222", "".join(log.output))
        with override_settings(IMAGENES_PACS_URL="http://127.0.0.1:1/x"), self.assertRaises(pacs.PacsNoDisponible):
            pacs.por_uid(UID)
