"""Transporte de integraciones: egreso acotado y sin redirecciones (AUD-005).

Lo usan el nodo de integración del motor, el padrón FHIR, RENAPER y el
catálogo geográfico. Antes de abrir un socket:

1. Sólo `http`/`https` (en producción, sólo `https`) y sólo los puertos de
   `EGRESO_PUERTOS_PERMITIDOS`.
2. Resuelve el nombre UNA vez y exige que TODAS las direcciones sean públicas,
   salvo las redes que infraestructura habilitó en `EGRESO_REDES_PERMITIDAS`.
   Loopback, red privada, link-local (metadatos 169.254.169.254), CGNAT,
   multicast y reservadas quedan afuera, también escritas como IPv4 mapeada en
   IPv6.
3. Conecta a esa IP ya validada. No hay segunda consulta DNS que un rebinding
   pueda aprovechar; en HTTPS el certificado se verifica contra el nombre
   original (SNI incluido).
4. Ignora los proxies del entorno: un `HTTP_PROXY` no puede desviar el pedido
   por fuera de la validación.
5. No sigue redirects: un destino autorizado no puede mandar a otro.

El error de bloqueo (`DestinoBloqueado`) es un `URLError`, así que los callers
que ya tratan la falta de conexión lo manejan igual, y su mensaje no incluye URL,
host ni IP: la URL puede llevar datos personales en la query.
"""
import http.client
import ipaddress
import socket
import ssl
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import (
    HTTPHandler,
    HTTPRedirectHandler,
    HTTPSHandler,
    OpenerDirector,
    ProxyHandler,
    HTTPDefaultErrorHandler,
    HTTPErrorProcessor,
)

from django.conf import settings


class DestinoBloqueado(URLError):
    """La política de egreso rechazó el destino. El mensaje nunca lo nombra."""

    def __init__(self, motivo):
        super().__init__(f"Destino bloqueado por la política de egreso: {motivo}.")


class _SinRedirecciones(HTTPRedirectHandler):
    def http_error_302(self, request, respuesta, codigo, motivo, encabezados):
        # Rechazar antes de interpretar Location o construir otro Request.
        # No conservar URL, encabezados, cuerpo ni un socket abierto en el error.
        respuesta.close()
        raise HTTPError("", codigo, "Redirección rechazada.", None, None)

    http_error_301 = http_error_302
    http_error_303 = http_error_302
    http_error_307 = http_error_302
    http_error_308 = http_error_302


def _redes_habilitadas():
    redes = []
    for texto in getattr(settings, "EGRESO_REDES_PERMITIDAS", None) or []:
        try:
            redes.append(ipaddress.ip_network(str(texto).strip(), strict=False))
        except ValueError:
            # Una red mal escrita no se ignora en silencio: se cierra todo hasta
            # que infraestructura la corrija.
            raise DestinoBloqueado("configuración de redes habilitadas inválida") from None
    return redes


_NAT64 = ipaddress.ip_network("64:ff9b::/96")


def _ip_permitida(ip, redes):
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if any(ip.version == red.version and ip in red for red in redes):
        return True
    if isinstance(ip, ipaddress.IPv6Address) and (ip.is_site_local or ip in _NAT64):
        # Explícitos: según la versión de Python, `is_global` no siempre los excluye.
        return False
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def _validar_url(url):
    partes = urlsplit(url)
    esquema = (partes.scheme or "").lower()
    if esquema not in ("http", "https"):
        raise DestinoBloqueado("esquema no permitido")
    if esquema != "https" and getattr(settings, "ENTORNO", "") == "produccion":
        raise DestinoBloqueado("en producción sólo se permite https")
    try:
        puerto = partes.port or (443 if esquema == "https" else 80)
    except ValueError:
        raise DestinoBloqueado("puerto inválido") from None
    puertos = getattr(settings, "EGRESO_PUERTOS_PERMITIDOS", (80, 443))
    if puertos is not None and puerto not in puertos:
        raise DestinoBloqueado("puerto no permitido")
    host = partes.hostname
    if not host:
        raise DestinoBloqueado("destino sin host")
    return host, puerto


def _resolver(host, puerto):
    """Una sola resolución; todas las direcciones deben pasar la política."""
    redes = _redes_habilitadas()
    try:
        respuestas = socket.getaddrinfo(host, puerto, 0, socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as error:
        raise URLError("No se pudo resolver el destino.") from error
    direcciones = []
    for familia, tipo, proto, _canon, direccion in respuestas:
        try:
            ip = ipaddress.ip_address(direccion[0].split("%", 1)[0])
        except ValueError:
            raise DestinoBloqueado("dirección no interpretable") from None
        if not _ip_permitida(ip, redes):
            # Una respuesta mixta (pública + interna) se rechaza entera: elegir
            # la pública dejaría al atacante decidir con el orden de la lista.
            raise DestinoBloqueado("el destino resuelve a una red no permitida")
        direcciones.append((familia, tipo, proto, direccion))
    if not direcciones:
        raise URLError("No se pudo resolver el destino.")
    return direcciones


def _conectar(direcciones, timeout):
    ultimo = None
    for familia, tipo, proto, direccion in direcciones:
        sock = socket.socket(familia, tipo, proto)
        try:
            if isinstance(timeout, (int, float)):
                sock.settimeout(timeout)
            sock.connect(direccion)
            return sock
        except OSError as error:
            ultimo = error
            sock.close()
    raise ultimo or OSError("Sin direcciones para conectar.")


class _HTTPFijada(http.client.HTTPConnection):
    direcciones = ()

    def connect(self):
        self.sock = _conectar(self.direcciones, self.timeout)


class _HTTPSFijada(http.client.HTTPSConnection):
    direcciones = ()

    def connect(self):
        sock = _conectar(self.direcciones, self.timeout)
        # Certificado y SNI contra el nombre pedido, no contra la IP.
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def _clase_fijada(base, direcciones):
    return type(base.__name__, (base,), {"direcciones": tuple(direcciones)})


class _HTTPFijadoHandler(HTTPHandler):
    def __init__(self, direcciones):
        super().__init__()
        self._clase = _clase_fijada(_HTTPFijada, direcciones)

    def http_open(self, pedido):
        return self.do_open(self._clase, pedido)


class _HTTPSFijadoHandler(HTTPSHandler):
    def __init__(self, direcciones):
        super().__init__(context=ssl.create_default_context())
        self._clase = _clase_fijada(_HTTPSFijada, direcciones)

    def https_open(self, pedido):
        return self.do_open(self._clase, pedido, context=self._context)


def abrir_sin_redirecciones(pedido, timeout):
    """Mismo Request y timeout de siempre, con la política de egreso aplicada."""
    host, puerto = _validar_url(pedido.full_url)
    direcciones = _resolver(host, puerto)
    opener = OpenerDirector()
    # Armado a mano y no con build_opener: sin FileHandler/FTPHandler/DataHandler
    # y con un ProxyHandler vacío que anula los proxies del entorno.
    for handler in (ProxyHandler({}), _HTTPFijadoHandler(direcciones),
                    _HTTPSFijadoHandler(direcciones), HTTPDefaultErrorHandler(),
                    _SinRedirecciones(), HTTPErrorProcessor()):
        opener.add_handler(handler)
    return opener.open(pedido, timeout=timeout)
