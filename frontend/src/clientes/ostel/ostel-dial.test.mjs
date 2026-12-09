// Geometría pura del <ostel-dial>: se prueba sin DOM.
import test from "node:test";
import assert from "node:assert/strict";

import { puntosDial } from "./ostel-dial.js";

test("el dial tiene 10 puntos", () => {
  assert.equal(puntosDial(40, "loading", 0, 5).length, 10);
  assert.equal(puntosDial(40, "progress", 3, 5).length, 10);
});

test("avance: value/max define cuántos puntos están encendidos", () => {
  const encendidos = (v, m) => puntosDial(40, "progress", v, m).filter((p) => p.on).length;
  assert.equal(encendidos(2, 5), 4);
  assert.equal(encendidos(0, 5), 0);
  assert.equal(encendidos(5, 5), 10);
});

test("value se acota a [0, max]", () => {
  const encendidos = (v) => puntosDial(40, "progress", v, 5).filter((p) => p.on).length;
  assert.equal(encendidos(99), 10);
  assert.equal(encendidos(-3), 0);
});

test("en carga ningún punto queda encendido de forma fija", () => {
  assert.equal(puntosDial(40, "loading", 3, 5).filter((p) => p.on).length, 0);
});

test("radio de centros R = S/2,312 y diámetro del punto 0,312·R", () => {
  const S = 56;
  const R = S / 2.312;
  for (const p of puntosDial(S, "loading", 0, 5)) {
    assert.ok(Math.abs(Math.hypot(p.cx - S / 2, p.cy - S / 2) - R) < 0.01);
    assert.ok(Math.abs(p.r - (0.312 * R) / 2) < 0.01);
  }
});
