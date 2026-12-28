"""Mensajes HL7 v2 sintéticos para pruebas. Ninguna persona es real."""


def mensaje(control="MSG1", *, receptor="HOSP-A", documento="30111222", tipo_doc="DNI", apellido="Prueba",
            nombre="Ana", nacimiento="19800501", hora="20261201101500", informe="INF-1", estado_informe="F",
            lineas=None, tipo="ORU^R01", proceso="P", version="2.5", codificacion="UNICODE UTF-8", panel="HEMO^Hemograma^L",
            extra=()):
    lineas = lineas if lineas is not None else [obx()]
    segmentos = [
        f"MSH|^~\\&|LABSIS|LAB|PLEXO|{receptor}|{hora}||{tipo}|{control}|{proceso}|{version}||||||{codificacion}",
        f"PID|1||{documento}^^^RENAPER^{tipo_doc}||{apellido}^{nombre}||{nacimiento}|F",
        f"OBR|1||{informe}|{panel}|||20261201080000||||||||||||||||||{estado_informe}",
        *[f"OBX|{n}|{linea}" for n, linea in enumerate(lineas, 1)], *extra,
    ]
    return ("\r".join(segmentos) + "\r").encode("latin-1" if codificacion == "8859/1" else "utf-8")


def obx(valor="13.5", *, tipo="NM", codigo="HB^Hemoglobina^L", sub="", unidad="g/dL", rango="12-16", bandera="N",
        estado="F"):
    """Lo que va después de `OBX|n|`."""
    return f"{tipo}|{codigo}|{sub}|{valor}|{unidad}|{rango}|{bandera}|||{estado}"
