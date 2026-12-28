import assert from "node:assert/strict";
import test from "node:test";

import { conComa, decimal, desvioDe, leerDecimal, rangoDe, unidadDe, valorDe } from "./laboratorio.js";

test("un decimal se muestra con coma y sin ceros de relleno", () => {
  assert.deepEqual(["5.400000", "120.000000", "0.050000", null].map(decimal), ["5,4", "120", "0,05", ""]);
});

test("un número con punto de miles se rechaza en vez de adivinar", () => {
  assert.equal(leerDecimal("126,5").valor, "126.5");
  assert.equal(leerDecimal("126.5").valor, "126.5");
  assert.match(leerDecimal("126.500").error, /dos formas/);
  assert.ok(leerDecimal("12a").error);
});

test("el rango del laboratorio usa la misma coma que el valor y no pierde el comparador", () => {
  assert.equal(rangoDe({ rango_texto: "3.80-5.20" }), "3,80-5,20");
  assert.equal(rangoDe({ rango_texto: "<0.5" }), "<0,5");
  assert.equal(conComa("Ver nota 1.2"), "Ver nota 1.2");
  assert.equal(conComa("150.000 - 450.000"), "150.000 - 450.000");
  assert.equal(conComa("4.000-10.000"), "4.000-10.000");
  assert.equal(conComa("0.500-1.200"), "0,500-1,200");
  assert.equal(conComa("7.350-7.450"), "7,350-7,450");
  assert.equal(conComa("1.005-1.030"), "1,005-1,030");
  assert.equal(rangoDe({ rango_texto: "", rango_minimo: "70.000000", rango_maximo: "110.000000" }), "70 a 110");
  assert.equal(valorDe({ valor_numerico: "0.500000", comparador: "<" }), "<0,5");
});

test("crítico se dice sólo si lo marcó el laboratorio", () => {
  assert.equal(desvioDe({ fuera_de_rango: "alto", critico: true }).texto, "Crítico alto");
  assert.equal(desvioDe({ fuera_de_rango: "alto", critico: false }).texto, "Alto");
  assert.equal(desvioDe({ fuera_de_rango: null, critico: false }), null);
  assert.equal(desvioDe({ fuera_de_rango: "", critico: false }), null);
});

test("la unidad se muestra legible sin cambiar las demás", () => {
  assert.deepEqual(["10*12/L", "10^12/L", "10*6/uL", "10^3/uL", "m[IU]/L", "{INR}", "mg/dL", "%", ""].map(unidadDe),
    ["×10¹²/L", "×10¹²/L", "×10⁶/µL", "×10³/µL", "mUI/L", "INR", "mg/dL", "%", ""]);
});
