import assert from "node:assert/strict";
import test from "node:test";

import { claveDeOperacion } from "./claveOperacion.js";

const RUTA = "/movimientos-stock/ingreso/";

test("la misma ruta y contenido reutilizan la clave", () => {
  const memoria = new Map();
  const a = claveDeOperacion(memoria, RUTA, { insumo: 1, cantidad: 5 });
  const b = claveDeOperacion(memoria, RUTA, { insumo: 1, cantidad: 5 });
  assert.equal(a, b);
});

test("un contenido distinto genera una clave nueva", () => {
  const memoria = new Map();
  const a = claveDeOperacion(memoria, RUTA, { insumo: 1, cantidad: 5 });
  const b = claveDeOperacion(memoria, RUTA, { insumo: 1, cantidad: 6 });
  assert.notEqual(a, b);
});

test("el mismo contenido en otra ruta genera una clave nueva", () => {
  const memoria = new Map();
  const datos = { insumo: 1, cantidad: 5 };
  const a = claveDeOperacion(memoria, RUTA, datos);
  const b = claveDeOperacion(memoria, "/movimientos-stock/baja/", datos);
  assert.notEqual(a, b);
});

test("después de limpiar la memoria la operación idéntica es nueva", () => {
  const memoria = new Map();
  const datos = { insumo: 1, cantidad: 5 };
  const a = claveDeOperacion(memoria, RUTA, datos);
  memoria.clear();
  const b = claveDeOperacion(memoria, RUTA, datos);
  assert.notEqual(a, b);
});

test("el generador por defecto produce un UUID v4", () => {
  const clave = claveDeOperacion(new Map(), RUTA, { x: 1 });
  assert.match(clave, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
});
