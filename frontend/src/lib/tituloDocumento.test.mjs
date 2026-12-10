import test from "node:test";
import assert from "node:assert/strict";
import { tituloDocumento } from "./tituloDocumento.js";

test("arma «Sección · Sistema»", () => {
  assert.equal(tituloDocumento("Autorizaciones", "PLEXO"), "Autorizaciones · PLEXO");
});

test("sin sección o igual al nombre del sistema, queda sólo el sistema", () => {
  assert.equal(tituloDocumento("", "PLEXO"), "PLEXO");
  assert.equal(tituloDocumento(null, "PLEXO"), "PLEXO");
  assert.equal(tituloDocumento("PLEXO", "PLEXO"), "PLEXO");
});

test("recorta espacios de la sección", () => {
  assert.equal(tituloDocumento("  Padrón de afiliados ", "OSTEL"), "Padrón de afiliados · OSTEL");
});
