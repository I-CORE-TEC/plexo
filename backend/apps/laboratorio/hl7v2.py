"""
Lectura de mensajes HL7 v2 `ORU^R01`, sin tocar la base.

La separación de segmentos, componentes y escapes la hace la librería `hl7`
(python-hl7). Acá está sólo lo que significa cada campo para PLEXO.

Ninguna excepción ni motivo de este módulo copia contenido del mensaje: los
motivos son códigos estables con un texto fijo, porque terminan en la bandeja,
en el ACK y en los logs.
"""
import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

import hl7
from django.utils import timezone
from hl7.ack import AckError
from hl7.exceptions import HL7Exception

MOTIVOS = {
    # Rechazos al recibir: el laboratorio se entera por el ACK.
    "ilegible": "El mensaje no se pudo leer como HL7 v2.",
    "codificacion": "La codificación de caracteres no es la declarada o no se admite.",
    "tipo_no_admitido": "Sólo se reciben mensajes ORU^R01.",
    "mensaje_de_prueba": "El mensaje está marcado como de prueba (MSH-11) y este entorno sólo admite producción.",
    "sin_identificador": "Falta el identificador del mensaje (MSH-10).",
    "institucion_no_habilitada": "La institución de destino (MSH-6) no está habilitada para este laboratorio.",
    "identificador_repetido": "Ya se recibió otro mensaje distinto con el mismo identificador (MSH-10).",
    "varios_pacientes": "El mensaje trae más de un paciente.",
    "sin_paciente": "Falta el segmento del paciente (PID).",
    "sin_informe": "Falta el segmento del informe (OBR).",
    # Dudas al procesar: van a la bandeja.
    "paciente_sin_documento": "El mensaje no trae un documento que se pueda reconocer.",
    "paciente_no_encontrado": "No hay ningún paciente con ese documento en la institución.",
    "paciente_no_coincide": "Hay un paciente con ese documento, pero sus otros datos no coinciden.",
    "informe_sin_numero": "El informe no trae número (OBR-3) y no se podría reconocer una corrección.",
    "informe_de_otro_paciente": "Ese número de informe ya está cargado a otro paciente.",
    "sin_resultados": "El mensaje no trae ningún resultado que se pueda incorporar.",
    "linea_repetida": "El informe repite un mismo análisis con valores distintos.",
    "valor_distinto": "Ya hay un resultado final distinto y el mensaje no está marcado como corrección.",
    "retiro_de_resultado": "El laboratorio pide retirar un resultado ya cargado.",
    "error_interno": "Falló el procesamiento. El mensaje está guardado y se puede reprocesar.",
}

# Códigos de la tabla HL7 0357 para el segmento ERR.
_CODIGO_ERR = {
    "tipo_no_admitido": 200, "mensaje_de_prueba": 202, "sin_identificador": 101,
    "sin_paciente": 100, "sin_informe": 100, "identificador_repetido": 205,
    "institucion_no_habilitada": 103,
}
_RECHAZO_DE_TIPO = {"tipo_no_admitido", "mensaje_de_prueba"}

_CODIFICACIONES = {
    "UNICODE UTF-8": "utf-8", "UTF-8": "utf-8", "UTF8": "utf-8",
    "8859/1": "iso8859-1", "ISO-8859-1": "iso8859-1", "8859/15": "iso8859-15", "ISO-8859-15": "iso8859-15",
    "ASCII": "ascii",
}
# Tipos de PID-3.5 que se leen como DNI salvo que el prestador defina otros.
TIPOS_DOCUMENTO = ("DNI", "NI", "NNARG")

# HL7 usa punto decimal; muchos laboratorios escriben coma. Se acepta salvo que
# pueda ser separador de miles: «1,234» no se adivina.
_CIFRA = r"[+-]?(?:\d{1,14}(?:\.\d{1,6})?|\d{1,14},(?:\d{1,2}|\d{4,6})|0,\d{3})"
_NUMERO = re.compile(rf"^(<=|>=|<|>)?\s*({_CIFRA})$")
_ENTRE = re.compile(rf"^\s*({_CIFRA})\s*(?:-|–|a)\s*({_CIFRA})\s*$")
# «150.000» es 150 para HL7 y ciento cincuenta mil para muchos laboratorios.
_MILES = re.compile(r"[+-]?[1-9]\d{0,2}\.\d{3}")
# De más a menos grave: si OBX-8 trae varias marcas, se conserva la primera de estas.
_MARCAS = ("HH", "LL", ">", "<", "AA", "H", "L", "A", "N")


class MensajeInvalido(Exception):
    """El mensaje no se acepta. `motivo` es una clave de `MOTIVOS`."""

    def __init__(self, motivo):
        super().__init__(motivo)
        self.motivo = motivo


@dataclass
class Paciente:
    documento: str = ""
    apellido: str = ""
    nombre: str = ""
    nacimiento: date | None = None


@dataclass
class Linea:
    """Un OBX con valor."""

    codigo: str
    sistema: str
    analisis: str
    loinc: str
    subid: str
    estado: str
    numerico: Decimal | None
    comparador: str
    texto: str
    unidad: str
    rango: str
    minimo: Decimal | None
    maximo: Decimal | None
    bandera: str
    fecha: datetime | None
    nota: str = ""
    de_texto: bool = False

    @property
    def clave(self):
        return f"{self.codigo}|{self.sistema}|{self.subid}"[:240]


@dataclass
class Informe:
    """Un OBR con sus OBX."""

    numero: str
    panel: str
    nombre: str
    estado: str
    fecha: datetime | None
    nota: str = ""
    lineas: list = field(default_factory=list)
    # Códigos de análisis que el laboratorio pide retirar (OBX-11 D o W).
    retiros: list = field(default_factory=list)
    # Qué no se incorporó, sin copiar valores.
    omitidos: list = field(default_factory=list)


def _decimal(cifra):
    return Decimal(cifra.replace(",", "."))


def _con_miles(texto):
    """El rango puede estar escrito con puntos de miles, y nada en él lo aclara."""
    cifras = re.findall(r"\d+(?:[.,]\d+)?", texto or "")
    miles = [c for c in cifras if _MILES.fullmatch(c)]
    if not miles or any(c not in miles and re.search("[.,]", c) for c in cifras):
        return False
    # pH «7.350-7.450», densidad «1.005-1.030»: mismo entero de una cifra y sin
    # terminar en 00. Un rango de miles no se escribe así.
    angosto = len(cifras) == 2 and len({c[:2] for c in miles}) == 1 and miles[0][1] == "."
    return not (angosto and len(miles) == 2 and any(not c.endswith("00") for c in miles))


def rango_de(texto):
    """(mínimo, máximo) de un rango escrito; (None, None) si no es numérico."""
    if _con_miles(texto):
        return None, None
    entre = _ENTRE.match(texto or "")
    if entre:
        minimo, maximo = _decimal(entre[1]), _decimal(entre[2])
        return (minimo, maximo) if minimo <= maximo else (None, None)
    limite = _NUMERO.match((texto or "").strip())
    if limite and limite[1]:
        return (None, _decimal(limite[2])) if limite[1][0] == "<" else (_decimal(limite[2]), None)
    return None, None


def fecha_hora(texto):
    """Fecha HL7 con zona, o None. Sin zona declarada es hora local del sistema."""
    try:
        valor = hl7.parse_datetime((texto or "").strip())
        if valor is None:
            return None
        return valor if timezone.is_aware(valor) else timezone.make_aware(valor)
    except (ValueError, OverflowError):
        return None


def _normalizar(contenido):
    """Sin envoltorio MLLP y con CR como único fin de segmento."""
    contenido = contenido.strip(b"\x0b\x1c\r\n \t")
    if contenido.startswith(b"\xef\xbb\xbf"):
        contenido = contenido[3:]
    return re.sub(rb"[\r\n]+", b"\r", contenido)


def huella(contenido):
    """Identifica el contenido sin MSH-7: un reenvío puede cambiar sólo la hora."""
    normal = _normalizar(contenido)
    msh, _, resto = normal.partition(b"\r")
    if msh.startswith(b"MSH") and len(msh) > 3:
        campos = msh.split(msh[3:4])
        if len(campos) > 6:
            campos[6] = b""
        msh = msh[3:4].join(campos)
    return hashlib.sha256(msh + b"\r" + resto).hexdigest()


# MSH-1 y MSH-2: los separadores no pueden ser letras ni números, ni repetirse. Si
# lo fueran, la respuesta se armaría con ellos y el laboratorio no la podría leer.
_CABECERA = re.compile(rb"MSH([^\w\s])[^\w\s]{3,5}\1")


class Mensaje:
    """Un ORU^R01 leído. Construirlo valida la estructura mínima."""

    def __init__(self, contenido, codificacion="utf-8"):
        self._m = None
        normal = _normalizar(contenido)
        cabecera = _CABECERA.match(normal)
        # `cabecera[0]` es «MSH|^~\&|»: separador de campo y los de MSH-2.
        separadores = cabecera[0][3:-1] if cabecera else b""
        if not cabecera or len(set(separadores)) != len(separadores) or b"\x00" in normal:
            raise MensajeInvalido("ilegible")
        # MSH-18 se lee en latin-1, que nunca falla, para saber cómo leer el resto.
        msh = normal.split(b"\r", 1)[0].decode("latin-1").split(chr(normal[3]))
        declarada = msh[17].split(msh[1][1:2] or "~")[0].strip().upper() if len(msh) > 17 else ""
        self.codificacion = _CODIFICACIONES.get(declarada) if declarada else codificacion
        # La cabecera se conserva aunque el resto falle, para poder responder el ACK.
        try:
            self._m = hl7.parse(normal.split(b"\r", 1)[0].decode("latin-1"))
        except (HL7Exception, ValueError, IndexError):
            raise MensajeInvalido("ilegible") from None
        if self.codificacion is None:
            raise MensajeInvalido("codificacion")
        try:
            self._m = hl7.parse(normal.decode(self.codificacion))
        except (UnicodeDecodeError, LookupError):
            raise MensajeInvalido("codificacion") from None
        except (HL7Exception, ValueError, IndexError):
            raise MensajeInvalido("ilegible") from None

    # --- acceso a campos ---------------------------------------------------- #
    def _texto(self, valor):
        """
        El valor con sus escapes resueltos. Lo que no se reconoce queda como vino.

        No se usa `unescape` de la librería: descarta en silencio lo que no
        entiende, escribe el campo entero en el log y repite sin tope.
        """
        def resolver(escape):
            codigo = escape[1]
            if codigo in simples:
                return simples[codigo]
            if codigo[:1] == "X" and re.fullmatch(r"(?:[0-9A-Fa-f]{2})+", codigo[1:]):
                try:
                    return bytes.fromhex(codigo[1:]).decode(self.codificacion)
                except UnicodeDecodeError:
                    pass
            return escape[0]

        s = self._m.separators
        simples = {"F": s[1], "R": s[2], "S": s[3], "T": s[4], "E": self._m.esc, "H": "", "N": "",
                   ".br": "\n", ".sp": "\n", ".ce": "\n", ".fi": "", ".nf": ""}
        esc = re.escape(self._m.esc)
        texto = re.sub(f"{esc}([^{esc}]*){esc}", resolver, str(valor or ""))
        return texto.replace("\r", "\n").replace("\x00", "").strip()

    def _dato(self, segmento, campo, *, n=1, rep=1, comp=1, sub=1):
        # Se baja a mano: `extract_field` resuelve los escapes por su cuenta.
        try:
            nodo = self._m.segments(segmento)[n - 1](campo)
        except (IndexError, KeyError, HL7Exception):
            return ""
        for posicion in (rep, comp, sub):
            if isinstance(nodo, str):
                # Una hoja antes de tiempo sólo responde por la primera posición.
                if posicion != 1:
                    return ""
            elif posicion > len(nodo):
                return ""
            else:
                nodo = nodo[posicion - 1]
        # «""» es el valor nulo de HL7: borrar lo que había. Para leer, es vacío.
        texto = self._texto(nodo)
        return "" if texto == '""' else texto

    def _entero(self, segmento, campo, n):
        """El campo completo con sus separadores, para tipos que no se interpretan."""
        try:
            return self._texto(self._m.segments(segmento)[n - 1](campo))
        except (IndexError, KeyError, HL7Exception):
            return ""

    def _repeticiones(self, segmento, campo, n=1):
        try:
            return len(self._m.segments(segmento)[n - 1](campo))
        except (IndexError, KeyError, HL7Exception):
            return 0

    # --- cabecera ------------------------------------------------------------ #
    @property
    def control_id(self):
        return self._dato("MSH", 10)[:199]

    @property
    def receptor(self):
        return self._dato("MSH", 6)

    @property
    def fecha(self):
        return fecha_hora(self._dato("MSH", 7))

    def validar(self, *, admite_pruebas):
        """Lo que se puede contestar en el momento. Lanza `MensajeInvalido`."""
        if (self._dato("MSH", 9), self._dato("MSH", 9, comp=2)) != ("ORU", "R01"):
            raise MensajeInvalido("tipo_no_admitido")
        if not self.control_id:
            raise MensajeInvalido("sin_identificador")
        if self._dato("MSH", 11) != "P" and not admite_pruebas:
            raise MensajeInvalido("mensaje_de_prueba")
        pacientes = sum(1 for s in self._m if str(s(0)) == "PID")
        if pacientes > 1:
            raise MensajeInvalido("varios_pacientes")
        if not pacientes:
            raise MensajeInvalido("sin_paciente")
        if not any(str(s(0)) == "OBR" for s in self._m):
            raise MensajeInvalido("sin_informe")

    def ack(self, codigo, motivo=""):
        """La respuesta HL7. El texto del error es fijo: no repite el mensaje."""
        error = AckError(code=_CODIGO_ERR.get(motivo, 207), text=MOTIVOS[motivo]) if motivo else None
        return str(self._m.create_ack(codigo, application="PLEXO", error=error))

    # --- paciente ------------------------------------------------------------ #
    def paciente(self, tipos=()):
        """Datos de PID. `documento` vacío si no hay uno solo reconocible."""
        aceptados = {t.strip().upper() for t in (tipos or TIPOS_DOCUMENTO)}
        documentos = {
            self._dato("PID", 3, rep=rep)
            for rep in range(1, self._repeticiones("PID", 3) + 1)
            if self._dato("PID", 3, rep=rep, comp=5).upper() in aceptados
        } - {""}
        nacimiento = fecha_hora(self._dato("PID", 7)) if len(self._dato("PID", 7)) >= 8 else None
        return Paciente(
            documento=documentos.pop() if len(documentos) == 1 else "",
            apellido=self._dato("PID", 5), nombre=self._dato("PID", 5, comp=2),
            nacimiento=nacimiento.date() if nacimiento else None,
        )

    # --- informes ------------------------------------------------------------ #
    def informes(self):
        informes, contador = [], {"OBR": 0, "OBX": 0, "NTE": 0}
        ultima, anterior_obx = None, False
        for segmento in self._m:
            nombre = str(segmento(0))
            if nombre in contador:
                contador[nombre] += 1
            n = contador.get(nombre, 0)
            if nombre == "OBR":
                informes.append(self._informe(n))
                ultima, anterior_obx = None, False
            elif nombre == "OBX" and informes:
                ultima, anterior_obx = self._linea(n, informes[-1]), True
            elif nombre == "NTE" and informes:
                nota = "\n".join(filter(None, (
                    self._dato("NTE", 3, n=n, rep=r) for r in range(1, self._repeticiones("NTE", 3, n) + 1))))
                destino = ultima if anterior_obx else informes[-1]
                if nota and destino is not None:
                    destino.nota = f"{destino.nota}\n{nota}".strip()
                elif nota:
                    informes[-1].omitidos.append("un comentario de un resultado no incorporado")
        return informes

    def _informe(self, n):
        codigo = self._dato("OBR", 4, n=n)
        return Informe(
            numero=self._dato("OBR", 3, n=n)[:199], panel=codigo[:80],
            nombre=(self._dato("OBR", 4, n=n, comp=2) or codigo)[:150],
            estado=self._dato("OBR", 25, n=n).upper()[:1],
            fecha=fecha_hora(self._dato("OBR", 7, n=n)),
        )

    def _linea(self, n, informe):
        """Agrega el OBX `n` al informe. Devuelve la línea, o None si no entró."""
        dato = lambda campo, **k: self._dato("OBX", campo, n=n, **k)  # noqa: E731
        codigo, nombre, sistema = dato(3), dato(3, comp=2), dato(3, comp=3)
        alterno, nombre_alt, sistema_alt = dato(3, comp=4), dato(3, comp=5), dato(3, comp=6)
        loinc = codigo if sistema.upper() == "LN" else alterno if sistema_alt.upper() == "LN" else ""
        if sistema.upper() == "LN" and nombre_alt:
            # El nombre que usa el laboratorio, no el oficial de LOINC en inglés.
            nombre = nombre_alt
        # La identidad es el código propio del laboratorio si lo manda.
        if sistema.upper() == "LN" and alterno:
            codigo, sistema = alterno, sistema_alt
        estado = (dato(11) or informe.estado or "F").upper()[:1]
        etiqueta = f"línea {n}"
        if estado in ("D", "W"):
            informe.retiros.append(f"{codigo}|{sistema}|{dato(4)}"[:240])
            return None
        if estado in ("X", "I", "O", "N", "U"):
            informe.omitidos.append(f"{etiqueta}: sin valor (estado {estado})")
            return None

        tipo = dato(2).upper()
        numerico, comparador, texto = None, "", ""
        if tipo == "NM":
            leido = _NUMERO.match(dato(5))
            # HL7 pide punto decimal, salvo que el rango muestre que son miles.
            if leido and not (_MILES.fullmatch(leido[2]) and _con_miles(self._entero("OBX", 7, n))):
                numerico, comparador = _decimal(leido[2]), leido[1] or ""
            else:
                texto = dato(5)
        elif tipo == "SN":
            leido = _NUMERO.match(dato(5, comp=2))
            signo = dato(5, comp=1)
            miles = leido and _MILES.fullmatch(leido[2]) and _con_miles(self._entero("OBX", 7, n))
            if leido and not miles and not leido[1] and signo in ("", "=", "<", "<=", ">", ">=") and not dato(5, comp=3):
                numerico, comparador = _decimal(leido[2]), signo.replace("=", "") if signo == "=" else signo
            else:
                texto = " ".join(filter(None, (dato(5, comp=c) for c in range(1, 5))))
        elif tipo in ("ST", "TX", "FT", "DT", "TM", "TS", "DTM", "IS", "ID"):
            texto = "\n".join(filter(None, (
                self._dato("OBX", 5, n=n, rep=r) for r in range(1, self._repeticiones("OBX", 5, n) + 1))))
        elif tipo in ("CE", "CWE", "CNE", "CF"):
            texto = "; ".join(filter(None, (
                dato(5, rep=r, comp=2) or dato(5, rep=r, comp=9) or dato(5, rep=r)
                for r in range(1, self._repeticiones("OBX", 5, n) + 1))))
        else:
            informe.omitidos.append(f"{etiqueta}: tipo de dato no admitido")
            return None
        if numerico is None and not texto:
            informe.omitidos.append(f"{etiqueta}: sin valor")
            return None

        rango = self._entero("OBX", 7, n)[:200]
        minimo, maximo = rango_de(rango)
        marcas = {dato(8, rep=r).upper() for r in range(1, self._repeticiones("OBX", 8, n) + 1)} - {""}
        linea = Linea(
            codigo=codigo[:80], sistema=sistema[:80], loinc=loinc[:20], subid=dato(4)[:60], estado=estado,
            analisis=(nombre or nombre_alt or codigo or "Sin nombre")[:200],
            numerico=numerico, comparador=comparador, texto=texto, unidad=(dato(6) or dato(6, comp=2))[:80],
            rango=rango, minimo=minimo, maximo=maximo,
            bandera=next((m for m in _MARCAS if m in marcas), min(marcas, default=""))[:20],
            fecha=fecha_hora(dato(14)) or informe.fecha,
            de_texto=tipo in ("ST", "TX", "FT"),
        )
        anterior = informe.lineas[-1] if informe.lineas else None
        if anterior and linea.de_texto and anterior.de_texto and anterior.clave == linea.clave:
            # Un texto largo suele venir partido en varios OBX iguales.
            anterior.texto = f"{anterior.texto}\n{linea.texto}"
            return anterior
        informe.lineas.append(linea)
        return linea


def ack_sin_mensaje(motivo):
    """Respuesta para lo que ni siquiera tiene una cabecera legible."""
    ahora = timezone.localtime().strftime("%Y%m%d%H%M%S")
    return (f"MSH|^~\\&|PLEXO||||{ahora}||ACK|{hl7.generate_message_control_id()}|P|2.5\r"
            f"MSA|AE|\rERR|||207|E||||{MOTIVOS[motivo]}\r")


def codigo_ack(motivo):
    """AR: el mensaje no es de los que se reciben. AE: es, pero tiene un error."""
    return "AR" if motivo in _RECHAZO_DE_TIPO else "AE"
