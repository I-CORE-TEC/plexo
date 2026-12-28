import test from "node:test";
import assert from "node:assert/strict";
import { cuerpoEleccion, etiquetasPrestador, formatoArancel, motivoEleccionValido, textoComprobante } from "./prestadorSugerido.js";

test("el primero es el sugerido y no pide motivo", () => {
  assert.equal(motivoEleccionValido(0, "", ""), true);
  assert.deepEqual(etiquetasPrestador({ en_zona: true }, 0), ["Sugerido", "En la zona"]);
  assert.deepEqual(etiquetasPrestador({ en_zona: false }, 0), ["Sugerido"]);
});

test("cualquier otro exige motivo de la lista", () => {
  assert.equal(motivoEleccionValido(1, "", ""), false);
  assert.equal(motivoEleccionValido(1, "   ", ""), false);
  assert.equal(motivoEleccionValido(2, "Cercanía", ""), true);
  assert.deepEqual(etiquetasPrestador({ en_zona: true }, 1), ["En la zona"]);
  assert.deepEqual(etiquetasPrestador({ en_zona: false }, 1), []);
});

test("Otro exige texto", () => {
  assert.equal(motivoEleccionValido(1, "Otro", ""), false);
  assert.equal(motivoEleccionValido(1, "Otro", "  "), false);
  assert.equal(motivoEleccionValido(1, "Otro", "Pidió el afiliado"), true);
});

test("formatea el arancel en pesos argentinos", () => {
  assert.match(formatoArancel("200.00"), /^\$\s?200,00$/);
  assert.match(formatoArancel("1234.5"), /^\$\s?1\.234,50$/);
  assert.equal(formatoArancel(null), "—");
  assert.equal(formatoArancel("x"), "—");
});

test("el cuerpo del primero no lleva motivo; el de otro sí", () => {
  const base = { revision: 3, clave: "k" };
  assert.deepEqual(cuerpoEleccion({ ...base, institucion: 9, posicion: 0, motivo: "Cercanía", texto: "x" }), { revision: 3, institucion: 9, clave: "k" });
  assert.deepEqual(cuerpoEleccion({ ...base, institucion: 9, posicion: 1, motivo: "Cercanía", texto: "x" }), { revision: 3, institucion: 9, clave: "k", motivo: "Cercanía" });
  assert.deepEqual(cuerpoEleccion({ ...base, institucion: 9, posicion: 1, motivo: "Otro", texto: " porque sí " }), { revision: 3, institucion: 9, clave: "k", motivo: "Otro", texto: "porque sí" });
});

test("texto del comprobante según el tipo", () => {
  assert.equal(textoComprobante({ tipo: "autorizacion", numero: "AUT-2026-0001" }), "Comprobante AUT-2026-0001");
  assert.equal(textoComprobante({ tipo: "negativa", numero: "" }), "Nota de negativa");
  assert.equal(textoComprobante(null), "");
});
