import test from "node:test";
import assert from "node:assert/strict";
import { Fragment, createElement as h } from "react";
import { aplanarOpciones, normalizar, filtrarGrupos, etiquetaDe, opcionesPlanas } from "./opcionesSelect.js";

test("normalizar ignora mayúsculas, acentos y espacios de los bordes", () => {
  assert.equal(normalizar("  Cárdiología "), "cardiologia");
  assert.equal(normalizar(null), "");
});

test("aplana option sueltas, arrays, fragments y condicionales falsos", () => {
  const hijos = [
    h("option", { key: "a", value: "" }, "Todos"),
    false,
    null,
    [h("option", { key: "b", value: 2 }, "Dos"), h("option", { key: "c", value: "3", disabled: true }, "Tres")],
    h(Fragment, { key: "f" }, h("option", { value: "4" }, "Cuatro")),
  ];
  const grupos = aplanarOpciones(hijos);
  assert.equal(grupos.length, 1);
  assert.equal(grupos[0].etiqueta, null);
  assert.deepEqual(grupos[0].opciones, [
    { value: "", label: "Todos", disabled: false },
    { value: "2", label: "Dos", disabled: false },
    { value: "3", label: "Tres", disabled: true },
    { value: "4", label: "Cuatro", disabled: false },
  ]);
});

test("optgroup arma un grupo con su etiqueta y respeta disabled", () => {
  const grupos = aplanarOpciones([
    h("option", { key: "x", value: "x" }, "Suelta"),
    h("optgroup", { key: "g", label: "Grupo A", disabled: true }, h("option", { value: "1" }, "Uno")),
    h("option", { key: "y", value: "y" }, "Otra suelta"),
  ]);
  assert.deepEqual(grupos.map((g) => g.etiqueta), [null, "Grupo A", null]);
  assert.equal(grupos[1].opciones[0].disabled, true);
});

test("sin value usa el texto; el texto concatena hijos mixtos", () => {
  const [g] = aplanarOpciones(h("option", null, "Plan ", 5, " · ", h("b", null, "Oro")));
  assert.deepEqual(g.opciones[0], { value: "Plan 5 · Oro", label: "Plan 5 · Oro", disabled: false });
});

test("filtra sin distinguir acentos ni mayúsculas y descarta grupos vacíos", () => {
  const grupos = aplanarOpciones([
    h("optgroup", { key: "1", label: "Médicos" }, h("option", { value: "1" }, "Cardiología"), h("option", { value: "2" }, "Pediatría")),
    h("optgroup", { key: "2", label: "Otros" }, h("option", { value: "3" }, "Administración")),
  ]);
  const f = filtrarGrupos(grupos, "CARDIO");
  assert.equal(f.length, 1);
  assert.deepEqual(opcionesPlanas(f).map((o) => o.value), ["1"]);
  assert.equal(filtrarGrupos(grupos, "zzz").length, 0);
  assert.equal(opcionesPlanas(filtrarGrupos(grupos, "")).length, 3);
});

test("etiquetaDe busca por valor como texto y devuelve vacío si no existe", () => {
  const grupos = aplanarOpciones([h("option", { key: "a", value: 7 }, "Siete")]);
  assert.equal(etiquetaDe(grupos, 7), "Siete");
  assert.equal(etiquetaDe(grupos, "7"), "Siete");
  assert.equal(etiquetaDe(grupos, "9"), "");
  assert.equal(etiquetaDe(grupos, undefined), "");
});
