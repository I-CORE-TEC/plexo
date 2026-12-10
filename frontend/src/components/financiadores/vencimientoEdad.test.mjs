import assert from "node:assert/strict";
import test from "node:test";
import { avisoCambioTitular, avisoVencimientoEdad } from "./vencimientoEdad.js";

test("vencimiento por edad: vencido y próximo con fecha y motivo, sin aviso en el resto", () => {
  assert.deepEqual(avisoVencimientoEdad({ estado: "vencido", vence: "2026-12-09", motivo: "06" }), {
    tono: "error", titulo: "Vencido por edad", detalle: "desde 09/12/2026 · motivo 06", texto: "Vencido por edad (desde 09/12/2026 · motivo 06)",
  });
  assert.equal(avisoVencimientoEdad({ estado: "proximo", vence: "2027-01-15", motivo: null }).texto, "Próximo a vencer por edad (el 15/01/2027)");
  for (const v of [{ estado: "vigente" }, { estado: "sin_dato" }, null, undefined]) assert.equal(avisoVencimientoEdad(v), null);
});

test("cambio de titular: vence con fecha, vencido si ya pasó, sin aviso si no hay fecha", () => {
  const hoy = new Date(2026, 11, 9);
  assert.equal(avisoCambioTitular("2027-03-09", hoy).texto, "Vence por cambio de titular: 09/03/2027");
  assert.equal(avisoCambioTitular("2027-03-09", hoy).tono, "amber");
  assert.equal(avisoCambioTitular("2026-12-09", hoy).texto, "Vencido por cambio de titular (desde 09/12/2026)");
  assert.equal(avisoCambioTitular("2026-01-01", hoy).tono, "error");
  for (const v of [null, undefined, ""]) assert.equal(avisoCambioTitular(v, hoy), null);
});
