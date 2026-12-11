"""Pruebas de la interfaz local de auditoría ERIC con valores sintéticos."""

from unittest import TestCase

from .ostel_auditoria_eric import EventoAuditoria, clasificar_eventos


def evento(codigo, *valores):
    return EventoAuditoria(codigo, *(valores or (None,) * 7))


class AuditoriaEricTests(TestCase):
    def test_conserva_eventos_y_los_siete_valores_sin_perder_orden_o_repeticiones(self):
        primero = evento("M", " 001 ", "000007", "BEN", "P", "E", "00", "")
        segundo = evento("N", " 001 ", "000007", "BEN", "P", "E", "00", None)

        resultado = clasificar_eventos((primero, segundo, primero))

        self.assertEqual(resultado, (primero, segundo, primero))
        self.assertEqual([evento.codigo for evento in resultado], ["M", "N", "M"])
        self.assertEqual((primero.tabval, primero.factura, primero.nrobene,
                          primero.nropens, primero.codest, primero.codzon, primero.logico),
                         (" 001 ", "000007", "BEN", "P", "E", "00", ""))
        self.assertIsNone(segundo.logico)

    def test_clasifica_alta_reingreso_y_las_dos_direcciones_de_cada_par(self):
        codigos = ("A", "R", "M", "N", "C", "D")

        resultado = clasificar_eventos(tuple(evento(codigo) for codigo in codigos))

        self.assertEqual(
            [(evento.codigo, evento.categoria) for evento in resultado],
            [("A", "alta"), ("R", "reingreso"),
             ("M", "modificacion_antes"), ("N", "modificacion_despues"),
             ("C", "cambio_antes"), ("D", "cambio_despues")],
        )

    def test_b_se_clasifica_como_eliminacion_logica_y_no_como_baja(self):
        borrado = evento("B")

        resultado, = clasificar_eventos((borrado,))

        self.assertEqual(resultado.categoria, "eliminacion_logica")
        self.assertNotEqual(resultado.categoria, evento("V").categoria)

    def test_f_es_solo_auditoria_futura_y_v_no_afirma_fecha_ni_cobertura(self):
        futuro, vencimiento = clasificar_eventos((evento("F"), evento("V")))

        self.assertEqual(futuro.categoria, "auditoria_futura")
        self.assertEqual(vencimiento.categoria, "baja_o_vencimiento")
        self.assertFalse(hasattr(vencimiento, "fecha"))
        self.assertFalse(hasattr(vencimiento, "cobertura"))

    def test_rechaza_codigos_y_tipos_no_exactos_sin_coercion(self):
        for codigo in ("b", " B", "X", 1):
            with self.subTest(codigo=codigo), self.assertRaises(ValueError):
                evento(codigo)
        with self.assertRaises(TypeError):
            EventoAuditoria("A")
        for valor in (1, False, object()):
            with self.subTest(valor=type(valor).__name__), self.assertRaises(ValueError):
                evento("A", valor, None, None, None, None, None, None)
        with self.assertRaises(ValueError):
            clasificar_eventos((object(),))
        for contenedor in ("", b"", set(), {}):
            with self.subTest(contenedor=type(contenedor).__name__), self.assertRaises(ValueError):
                clasificar_eventos(contenedor)

    def test_repr_y_error_no_exponen_valores_de_auditoria(self):
        secreto_sintetico = "VALOR-SINTETICO-NO-LOGUEAR"
        movimiento = evento("A", secreto_sintetico, None, None, None, None, None, None)

        self.assertNotIn(secreto_sintetico, repr(movimiento))
        with self.assertRaises(ValueError) as error:
            evento("X", secreto_sintetico, None, None, None, None, None, None)
        self.assertNotIn(secreto_sintetico, str(error.exception))
