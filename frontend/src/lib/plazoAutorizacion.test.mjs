import test from "node:test";
import assert from "node:assert/strict";
import { esAbierta, estadoPlazo, textoSinAcciones } from "./plazoAutorizacion.js";

// 2026-09-16 15:00 en Buenos Aires (UTC-3) = 18:00Z.
const ahora = new Date("2026-09-16T18:00:00Z");

test("sin plazo no hay etiqueta", () => {
  assert.equal(estadoPlazo(null, ahora), "sin_plazo");
  assert.equal(estadoPlazo("", ahora), "sin_plazo");
  assert.equal(estadoPlazo("no-es-fecha", ahora), "sin_plazo");
});

test("un plazo pasado o exactamente ahora está vencido", () => {
  assert.equal(estadoPlazo("2026-09-16T17:59:00Z", ahora), "vencida");
  assert.equal(estadoPlazo("2026-09-16T18:00:00Z", ahora), "vencida");
});

test("vence hoy hasta las 23:59 de Buenos Aires aunque en UTC ya sea otro día", () => {
  assert.equal(estadoPlazo("2026-09-16T18:01:00Z", ahora), "hoy");
  assert.equal(estadoPlazo("2026-09-17T02:59:00Z", ahora), "hoy");
  assert.equal(estadoPlazo("2026-09-17T03:00:00Z", ahora), "a_tiempo");
});

test("un plazo de otro día está a tiempo", () => {
  assert.equal(estadoPlazo("2026-09-18T12:00:00Z", ahora), "a_tiempo");
});

test("sólo pendiente y observada están abiertas", () => {
  assert.deepEqual(["pendiente", "observada", "aprobada", "anulada"].map(esAbierta), [true, true, false, false]);
});

test("el texto del motivo nombra el permiso, el plazo y el ámbito", () => {
  const fecha = (v) => `<${v}>`;
  assert.equal(textoSinAcciones("plazo_vencido", "X", fecha), "El plazo de respuesta venció el <X>; la solicitud no puede resolverse.");
  assert.match(textoSinAcciones("sin_permiso", null, fecha), /«Resuelve autorizaciones».*administrador del financiador.*Usuarios/);
  assert.match(textoSinAcciones("estado_terminal", null, fecha), /ya fue resuelta/);
  assert.match(textoSinAcciones("ambito", null, fecha), /financiador/);
  assert.match(textoSinAcciones(null, null, fecha), /sólo para consulta/);
});
