import test from "node:test";
import assert from "node:assert/strict";
import { areasBandeja, cuerpoDecision, decisionValida, decisionesCircuito, destinosDerivar, destinosSegunProducto, resumenArea, textoPlural, valoresGerencia } from "./circuito.js";
import { compraCompleta, cuerpoCompra, envioConCompra } from "../pedidoCompra.js";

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

test("medicamentos y prótesis sólo se derivan a Auditoría Médica (#389)", () => {
  const destinos = destinosDerivar(circuito, "administrativa");
  assert.deepEqual(destinosSegunProducto(destinos, true).map((d) => d.id), ["medica"]);
  assert.deepEqual(destinosSegunProducto(destinos, false).map((d) => d.id), ["medica", "gerencia", "odontologica"]);
});
test("para compras la marca de Gerencia reemplaza a derivar a Gerencia", () => {
  assert.deepEqual(decisionesCircuito("dictaminar", "medica", true), ["autorizar", "observar", "rechazar"]);
  assert.deepEqual(decisionesCircuito("dictaminar", "medica", false), ["autorizar", "observar", "rechazar", "derivar_gerencia"]);
  assert.deepEqual(decisionesCircuito("resolver_gerencia", "gerencia", true), ["autorizar", "rechazar"]);
});
test("Gerencia parte de la cantidad y vigencia de Auditoría Médica", () => {
  assert.deepEqual(valoresGerencia({ cantidad: 3, vigencia_desde: "2026-12-21", vigencia_hasta: "2027-01-20" }),
    { cantidad_aprobada: "3", vigencia_desde: "2026-12-21", vigencia_hasta: "2027-01-20" });
  assert.deepEqual(valoresGerencia(null), {});
});
test("el recupero es obligatorio y con resolución si es sí", () => {
  assert.equal(compraCompleta({ tipo_producto: "protesis", tiene_recupero: "" }), false);
  assert.equal(compraCompleta({ tipo_producto: "protesis", tiene_recupero: "si", resolucion_recupero: " " }), false);
  assert.equal(compraCompleta({ tipo_producto: "protesis", tiene_recupero: "si", resolucion_recupero: "Res. 1" }), true);
  assert.equal(compraCompleta({ tipo_producto: "protesis", tiene_recupero: "no" }), true);
});
test("el pedido viaja en JSON salvo que haya PDF para adjuntar", () => {
  const compra = { tipo_producto: "protesis", tiene_recupero: "no", cuir: "", periodos: [{ fecha_retiro: "2026-12-21", cantidad: "2" }] };
  assert.deepEqual(cuerpoCompra(compra), { tipo_producto: "protesis", tiene_recupero: false, cuir: "", amparo_limite: null, diagnostico_codigo: "", periodos: [{ fecha_retiro: "2026-12-21", cantidad: 2 }] });
  assert.equal(envioConCompra({ decision: "autorizar" }, compra).multipart, false);
  const envio = envioConCompra({ decision: "autorizar" }, compra, { receta_papel: new Blob(["%PDF"]) });
  assert.equal(envio.multipart, true);
  assert.equal(JSON.parse(envio.cuerpo.get("compra")).tiene_recupero, false);
  assert.ok(envio.cuerpo.get("receta_papel"));
  assert.equal(envioConCompra({}, { ...compra, cuir: "X" }, { receta_papel: new Blob(["%PDF"]) }).multipart, false);
});
