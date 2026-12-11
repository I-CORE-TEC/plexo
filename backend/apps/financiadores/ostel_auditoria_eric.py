"""Interfaz pura para eventos de auditoría ERIC ya normalizados.

No lee archivos ni asigna fechas, afiliados o efectos de cobertura. Los siete
valores de auditoría se conservan como texto o nulo y se ocultan en repr.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field


_CATEGORIAS = {
    "A": "alta",
    "B": "eliminacion_logica",
    "M": "modificacion_antes",
    "N": "modificacion_despues",
    "C": "cambio_antes",
    "D": "cambio_despues",
    "R": "reingreso",
    "F": "auditoria_futura",
    "V": "baja_o_vencimiento",
}


@dataclass(frozen=True)
class EventoAuditoria:
    """Un evento y sus siete literales, sin inferir su efecto operativo."""

    codigo: str
    tabval: str | None = field(repr=False)
    factura: str | None = field(repr=False)
    nrobene: str | None = field(repr=False)
    nropens: str | None = field(repr=False)
    codest: str | None = field(repr=False)
    codzon: str | None = field(repr=False)
    logico: str | None = field(repr=False)

    def __post_init__(self):
        if type(self.codigo) is not str or self.codigo not in _CATEGORIAS:
            raise ValueError("Código de auditoría no admitido.")
        if any(type(valor) is not str and valor is not None for valor in (
            self.tabval, self.factura, self.nrobene, self.nropens,
            self.codest, self.codzon, self.logico,
        )):
            raise ValueError("Los valores de auditoría deben ser texto o nulos.")

    @property
    def categoria(self):
        """Clasificación literal; no determina baja efectiva ni cobertura."""
        return _CATEGORIAS[self.codigo]


def clasificar_eventos(eventos: Sequence[EventoAuditoria]) -> tuple[EventoAuditoria, ...]:
    """Valida la colección y conserva exactamente su orden y multiplicidad."""
    if (not isinstance(eventos, Sequence)
            or isinstance(eventos, (str, bytes, bytearray))):
        raise ValueError("Se requiere una secuencia ordenada de eventos de auditoría.")

    resultado = []
    for evento in eventos:
        if type(evento) is not EventoAuditoria:
            raise ValueError("La colección contiene un evento no admitido.")
        resultado.append(evento)
    return tuple(resultado)
