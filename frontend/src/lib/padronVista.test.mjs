import test from "node:test";
import assert from "node:assert/strict";
import { crearVistaPadron, tieneCriteriosExplicitos, aplicarVistaPadron } from "./padronVista.js";

test("the saved view keeps ordered columns and filters only, including an explicit all-status", () => {
  const params = new URLSearchParams("financiador=7&columnas=nombre,numero,plan&estado=todos&documento=123&flt_provincia=2&search=ana&page=4&ordering=-numero");
  assert.deepEqual(crearVistaPadron(params), {
    columnas: ["nombre", "numero", "plan"],
    filtros: { estado: "todos", documento: "123", flt_provincia: "2" },
  });
});

test("explicit navigation criteria take precedence over a saved view", () => {
  for (const criteria of ["estado=todos", "search=ana", "page=2", "page_size=50", "ordering=-numero", "documento=123", "flt_ciudad=9"]) {
    assert.equal(tieneCriteriosExplicitos(new URLSearchParams(`financiador=7&${criteria}`)), true, criteria);
  }
  assert.equal(tieneCriteriosExplicitos(new URLSearchParams("financiador=7")), false);
  assert.equal(tieneCriteriosExplicitos(new URLSearchParams("financiador=7&vista=financiadores")), false);
});

test("restoring a view replaces only columns and filters without losing navigation context", () => {
  const next = aplicarVistaPadron(new URLSearchParams("financiador=7"), {
    columnas: ["nombre", "numero", "plan"], filtros: { estado: "todos", flt_provincia: "2" },
  });
  assert.equal(next.toString(), "financiador=7&columnas=nombre%2Cnumero%2Cplan&estado=todos&flt_provincia=2");
});

test("restoration removes every previous filter without skipping adjacent keys", () => {
  const next = aplicarVistaPadron(new URLSearchParams("financiador=7&plan=1&estado=todos&documento=123&flt_provincia=2"), {
    columnas: ["nombre", "numero"], filtros: { estado: "vigentes" },
  });
  assert.equal(next.toString(), "financiador=7&columnas=nombre%2Cnumero&estado=vigentes");
});
