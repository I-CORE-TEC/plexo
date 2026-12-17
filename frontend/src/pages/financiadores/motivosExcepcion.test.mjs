import test from "node:test";
import assert from "node:assert/strict";
import { MAX_MOTIVOS, MOTIVOS_INICIALES, agregarMotivo, opcionesMotivos, sugerenciasMotivos } from "./motivosExcepcion.js";

test("las sugerencias unen el catálogo inicial con lo configurado, sin duplicados", () => {
  const todas = sugerenciasMotivos(["urgencia", "Motivo propio"]);
  assert.deepEqual(todas, [...MOTIVOS_INICIALES, "Motivo propio"]);
});
test("filtra ignorando mayúsculas y tildes y excluye los ya elegidos", () => {
  const sugerencias = sugerenciasMotivos([]);
  const opciones = opcionesMotivos({ sugerencias, seleccionados: ["Urgencia"], busqueda: "PROVEEDOR UNICO" });
  assert.deepEqual(opciones.map((o) => o.label), ["Proveedor único"]);
  assert.equal(opcionesMotivos({ sugerencias, seleccionados: ["Urgencia"], busqueda: "" }).some((o) => o.label === "Urgencia"), false);
});
test("ofrece agregar el texto nuevo al final, salvo que coincida exacto", () => {
  const sugerencias = sugerenciasMotivos([]);
  const nuevo = opcionesMotivos({ sugerencias, seleccionados: [], busqueda: "  Urg  " });
  assert.deepEqual(nuevo.map((o) => o.label), ["Urgencia", "Agregar «Urg»"]);
  assert.equal(nuevo.at(-1).motivo, "Urg");
  assert.equal(opcionesMotivos({ sugerencias, seleccionados: [], busqueda: "urgencia" }).some((o) => o.nuevo), false);
  assert.equal(opcionesMotivos({ sugerencias, seleccionados: ["Urgencia"], busqueda: "urgencia" }).length, 0);
});
test("recorta a 160 caracteres y respeta el máximo de motivos", () => {
  const largo = "a".repeat(200);
  assert.equal(opcionesMotivos({ sugerencias: [], seleccionados: [], busqueda: largo }).at(-1).motivo.length, 160);
  const llena = Array.from({ length: MAX_MOTIVOS }, (_, i) => `m${i}`);
  assert.deepEqual(agregarMotivo(llena, "otro"), llena);
  assert.deepEqual(agregarMotivo(["a"], " b "), ["a", "b"]);
  assert.deepEqual(agregarMotivo(["a"], "A"), ["a"]);
});
