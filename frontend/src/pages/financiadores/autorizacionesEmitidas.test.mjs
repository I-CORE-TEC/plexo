import test from "node:test";
import assert from "node:assert/strict";
import { consultaEmitidas, textoPrestaciones, textoVigencia } from "./autorizacionesEmitidas.js";

test("la consulta incluye sólo filtros con valor", () => {
  const q = consultaEmitidas({ financiador: 7, search: " perez ", desde: "2026-01-01", hasta: "", page: 2, pageSize: 10 });
  assert.equal(q.get("financiador"), "7");
  assert.equal(q.get("search"), "perez");
  assert.equal(q.get("desde"), "2026-01-01");
  assert.equal(q.has("hasta"), false);
  assert.equal(q.get("page"), "2");
  assert.equal(q.get("page_size"), "10");
});

test("prestaciones como código, nombre y cantidad", () => {
  assert.deepEqual(textoPrestaciones([{ codigo: "420101", nombre: "Consulta", cantidad: 3 }]), ["420101 · Consulta × 3"]);
  assert.deepEqual(textoPrestaciones(undefined), []);
});

test("vigencia dd/mm/aaaa al dd/mm/aaaa", () => {
  assert.equal(textoVigencia("2026-12-01", "2027-01-30"), "01/12/2026 al 30/01/2027");
  assert.equal(textoVigencia(null, null), "—");
});
