import test from "node:test";
import assert from "node:assert/strict";
import { areasBandeja, cuerpoDecision, decisionValida, destinosDerivar, resumenArea, textoPlural } from "./circuito.js";

const circuito = {
  areas: [{ id: "administrativa", nombre: "Auditoría Administrativa", bandeja_visible: true }, { id: "medica", nombre: "Auditoría Médica", bandeja_visible: false }, { id: "gerencia", nombre: "Gerencia", bandeja_visible: true }],
  destinos_derivar: ["medica", "gerencia", { id: "odontologica", nombre: "Odontología" }],
};
test("la bandeja sólo ofrece áreas visibles", () => {
  assert.deepEqual(areasBandeja(circuito).map((a) => a.id), ["administrativa", "gerencia"]);
  assert.deepEqual(areasBandeja(null), []);
});
test("los destinos de derivación excluyen la etapa actual y llevan nombre", () => {
  assert.deepEqual(destinosDerivar(circuito, "medica"), [{ id: "gerencia", nombre: "Gerencia" }, { id: "odontologica", nombre: "Odontología" }]);
});
test("el resumen del área usa singular y plural", () => {
  assert.equal(resumenArea({ pendiente: 1, observada: 0, con_alerta: 0, plazo_area_vencido: 1 }), "1 solicitud en el área · 0 con alerta · 1 con plazo vencido");
  assert.equal(resumenArea({ pendiente: 2, observada: 1, con_alerta: 2, plazo_area_vencido: 0 }), "3 solicitudes en el área · 2 con alerta · 0 con plazo vencido");
  assert.equal(resumenArea({}), "");
  assert.equal(textoPlural(2, "a", "b"), "2 b");
});
test("autorizar exige cantidad dentro de lo solicitado y vigencia ordenada", () => {
  const base = { decision: "autorizar", motivo: "ok", cantidad_aprobada: "2", vigencia_desde: "2026-01-01", vigencia_hasta: "2026-02-01" };
  assert.equal(decisionValida(base, 3), true);
  assert.equal(decisionValida({ ...base, cantidad_aprobada: "4" }, 3), false);
  assert.equal(decisionValida({ ...base, vigencia_hasta: "2025-12-01" }, 3), false);
  assert.equal(decisionValida({ ...base, motivo: " " }, 3), false);
});
test("rechazar exige motivo de la lista; observar sólo motivo", () => {
  assert.equal(decisionValida({ decision: "rechazar", motivo: "x", motivo_rechazo: "" }, 1), false);
  assert.equal(decisionValida({ decision: "rechazar", motivo: "x", motivo_rechazo: "sin_cobertura" }, 1), true);
  assert.equal(decisionValida({ decision: "observar", motivo: "x" }, 1), true);
  assert.equal(decisionValida({ decision: "", motivo: "x" }, 1), false);
});
test("el cuerpo sólo lleva los campos de la decisión", () => {
  const f = { decision: "autorizar", motivo: " ok ", motivo_rechazo: "sin_cobertura", cantidad_aprobada: "2", vigencia_desde: "2026-01-01", vigencia_hasta: "2026-02-01" };
  assert.deepEqual(cuerpoDecision(f), { decision: "autorizar", motivo: "ok", cantidad_aprobada: 2, vigencia_desde: "2026-01-01", vigencia_hasta: "2026-02-01" });
  assert.deepEqual(cuerpoDecision({ ...f, decision: "rechazar" }), { decision: "rechazar", motivo: "ok", motivo_rechazo: "sin_cobertura" });
  assert.deepEqual(cuerpoDecision({ ...f, decision: "observar" }), { decision: "observar", motivo: "ok" });
});
