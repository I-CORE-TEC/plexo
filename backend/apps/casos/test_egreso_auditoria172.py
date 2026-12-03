"""AUD-005: política de egreso del transporte de integraciones.

Sin red: la resolución DNS y el socket están simulados. Ningún test abre una
conexión real ni consulta un DNS real.
"""
import os
import socket
from unittest.mock import patch
from urllib.request import Request

from django.test import SimpleTestCase, TestCase, override_settings

from apps import http_seguro
from apps.casos import motor
from apps.casos.models import Caso, EventoCaso
from apps.fhir import cliente
from apps.flujos.models import Flujo, Nodo, VersionFlujo
from apps.instituciones.models import Institucion
from apps.registros.models import Ciudadano

PUBLICA = "93.184.216.34"


def _respuesta_dns(*ips):
    def resolver(host, puerto, *args, **kwargs):
        resultado = []
        for ip in ips:
            familia = socket.AF_INET6 if ":" in ip else socket.AF_INET
            direccion = (ip, puerto, 0, 0) if familia == socket.AF_INET6 else (ip, puerto)
            resultado.append((familia, socket.SOCK_STREAM, 6, "", direccion))
        return resultado
    return resolver


class _SocketFalso:
    """Registra a dónde se conectaría y corta ahí: nunca sale a la red."""
    creados = []

    def __init__(self, familia, tipo, proto):
        self.destino = None
        _SocketFalso.creados.append(self)

    def settimeout(self, valor):
        pass

    def bind(self, direccion):
        pass

    def connect(self, destino):
        self.destino = destino
        raise ConnectionRefusedError("sintético")

    def close(self):
        pass


@override_settings(EGRESO_REDES_PERMITIDAS=[], EGRESO_PUERTOS_PERMITIDOS=(80, 443), ENTORNO="desarrollo")
class PoliticaEgresoTests(SimpleTestCase):
    def setUp(self):
        _SocketFalso.creados = []
        sockets = patch("socket.socket", _SocketFalso)
        sockets.start()
        self.addCleanup(sockets.stop)

    def abrir(self, url, *ips):
        with patch("socket.getaddrinfo", side_effect=_respuesta_dns(*ips)) as dns:
            try:
                http_seguro.abrir_sin_redirecciones(Request(url), timeout=1)
            except OSError as error:
                return error, dns
        self.fail("el transporte no debería completar un pedido sin red")

    def test_rangos_internos_se_rechazan_antes_de_abrir_un_socket(self):
        bloqueadas = [
            "127.0.0.1", "10.1.2.3", "172.16.0.5", "192.168.1.1", "169.254.169.254",
            "100.64.0.1", "0.0.0.0", "224.0.0.1", "::1", "fe80::1", "fd00::1",
            "::ffff:127.0.0.1", "::ffff:169.254.169.254", "fec0::1", "64:ff9b::a00:1",
        ]
        for ip in bloqueadas:
            with self.subTest(ip=ip):
                error, _ = self.abrir("http://padron.example.test/Patient?identifier=PII_DNI", ip)
                self.assertIsInstance(error, http_seguro.DestinoBloqueado)
                self.assertEqual(_SocketFalso.creados, [])
                for privado in ("PII_DNI", "padron.example.test", ip):
                    self.assertNotIn(privado, str(error))

    def test_respuesta_mixta_publica_y_privada_se_rechaza_entera(self):
        error, _ = self.abrir("http://padron.example.test/", PUBLICA, "127.0.0.1")
        self.assertIsInstance(error, http_seguro.DestinoBloqueado)
        self.assertEqual(_SocketFalso.creados, [])

    def test_resuelve_una_vez_y_conecta_a_la_ip_validada_ignorando_proxies(self):
        proxies = {"HTTP_PROXY": "http://10.0.0.9:3128", "http_proxy": "http://10.0.0.9:3128",
                   "NO_PROXY": "", "no_proxy": ""}
        with patch.dict(os.environ, proxies):
            error, dns = self.abrir("http://padron.example.test/fhir", PUBLICA)
        self.assertNotIsInstance(error, http_seguro.DestinoBloqueado)
        self.assertEqual(dns.call_count, 1)
        self.assertEqual(dns.call_args.args[:2], ("padron.example.test", 80))
        self.assertEqual([s.destino for s in _SocketFalso.creados], [(PUBLICA, 80)])

    def test_redes_habilitadas_por_infraestructura_se_permiten(self):
        with self.settings(EGRESO_REDES_PERMITIDAS=["10.20.0.0/16"]):
            error, _ = self.abrir("https://padron.interno.test/", "10.20.3.4")
        self.assertNotIsInstance(error, http_seguro.DestinoBloqueado)
        self.assertEqual([s.destino for s in _SocketFalso.creados], [("10.20.3.4", 443)])

    def test_red_habilitada_mal_escrita_cierra_todo(self):
        with self.settings(EGRESO_REDES_PERMITIDAS=["no-es-un-cidr"]):
            error, _ = self.abrir("https://padron.example.test/", PUBLICA)
        self.assertIsInstance(error, http_seguro.DestinoBloqueado)
        self.assertEqual(_SocketFalso.creados, [])

    def test_esquemas_distintos_de_http_se_rechazan_sin_resolver(self):
        for url in ("file:///etc/passwd", "ftp://padron.example.test/x", "gopher://padron.example.test/"):
            with self.subTest(url=url):
                error, dns = self.abrir(url, PUBLICA)
                self.assertIsInstance(error, http_seguro.DestinoBloqueado)
                self.assertEqual(dns.call_count, 0)

    def test_en_produccion_solo_https(self):
        with self.settings(ENTORNO="produccion"):
            error, dns = self.abrir("http://padron.example.test/", PUBLICA)
            self.assertIsInstance(error, http_seguro.DestinoBloqueado)
            self.assertEqual(dns.call_count, 0)
            error, _ = self.abrir("https://padron.example.test/", PUBLICA)
            self.assertNotIsInstance(error, http_seguro.DestinoBloqueado)

    def test_puertos_fuera_de_la_lista_se_rechazan(self):
        error, dns = self.abrir("http://padron.example.test:5432/", PUBLICA)
        self.assertIsInstance(error, http_seguro.DestinoBloqueado)
        self.assertEqual(dns.call_count, 0)
        with self.settings(EGRESO_PUERTOS_PERMITIDOS=None):
            error, _ = self.abrir("http://padron.example.test:5432/", PUBLICA)
        self.assertNotIsInstance(error, http_seguro.DestinoBloqueado)
        self.assertEqual([s.destino for s in _SocketFalso.creados], [(PUBLICA, 5432)])


@override_settings(INTEGRACIONES_PERMITIDAS=["padron.example.test"], EGRESO_REDES_PERMITIDAS=[],
                   EGRESO_PUERTOS_PERMITIDOS=(80, 443), ENTORNO="desarrollo")
class EgresoIntegracionMotorTests(TestCase):
    def setUp(self):
        _SocketFalso.creados = []
        for objetivo, valor in (("socket.socket", _SocketFalso),
                                ("socket.getaddrinfo", _respuesta_dns("169.254.169.254"))):
            parche = patch(objetivo, valor)
            parche.start()
            self.addCleanup(parche.stop)
        institucion = Institucion.objects.create(nombre="Institución egreso sintética")
        flujo = Flujo.objects.create(institucion=institucion, titulo="Flujo sintético")
        version = VersionFlujo.objects.create(flujo=flujo, numero=1)
        paciente = Ciudadano.objects.create(institucion=institucion, nombre="Paciente", documento="12345678")
        self.caso = Caso.objects.create(institucion=institucion, version=version, ciudadano=paciente)
        self.url = "https://padron.example.test/datos?dni=PII_DNI"

    def test_host_habilitado_que_resuelve_a_metadatos_falla_controlado(self):
        self.assertTrue(motor._host_permitido(self.url))
        nodo = Nodo.objects.create(version=self.caso.version, tipo="integracion", titulo="Consulta", config={"url": self.url})
        motor._llamar_externo(self.caso, nodo)
        evento = EventoCaso.objects.filter(caso=self.caso).last()
        self.assertIn("Integración fallida", evento.titulo)
        self.assertEqual(_SocketFalso.creados, [])
        for privado in ("PII_DNI", "169.254.169.254", "padron.example.test"):
            self.assertNotIn(privado, evento.detalle)

    def test_cliente_fhir_trata_el_bloqueo_como_sin_conexion(self):
        paciente, motivo = cliente.buscar_paciente_con_motivo("https://padron.example.test/fhir", "DNI_SINTETICO")
        self.assertIsNone(paciente)
        self.assertEqual(motivo, "sin_conexion")
        self.assertEqual(_SocketFalso.creados, [])
