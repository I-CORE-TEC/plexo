import test from "node:test";
import assert from "node:assert/strict";
import {
  agregarMotivo, cuerpoParametros, estadoContrato, etiquetaDictamen, resumenImportacion,
  puedeImportar, validarMotivos, validarParametros,
} from "./parametrosAuditoria.js";

const base = { vigencia_indicacion_dias: "30", vigencia_autorizacion_dias: "30", plazo_posteriori_dias_habiles: "1", plazo_respuesta_areas: { medica: "2", gerencia: "0" } };

test("parámetros válidos no devuelven errores y se convierten a números", () => {
  assert.deepEqual(validarParametros(base), {});
  const cuerpo = cuerpoParametros(base);
  assert.equal(cuerpo.vigencia_autorizacion_dias, 30);
  assert.deepEqual(cuerpo.plazo_respuesta_areas, { medica: 2, gerencia: 0 });
});

test("valida los rangos de cada plazo", () => {
  const errores = validarParametros({ ...base, vigencia_indicacion_dias: "0", vigencia_autorizacion_dias: "366", plazo_posteriori_dias_habiles: "31", plazo_respuesta_areas: { medica: "61", gerencia: "x" } });
  assert.ok(errores.vigencia_indicacion_dias);
  assert.ok(errores.vigencia_autorizacion_dias);
  assert.ok(errores.plazo_posteriori_dias_habiles);
  assert.ok(errores["area:medica"]);
  assert.ok(errores["area:gerencia"]);
  assert.ok(validarParametros({ ...base, vigencia_indicacion_dias: "1.5" }).vigencia_indicacion_dias);
  assert.ok(validarParametros({ ...base, vigencia_indicacion_dias: "" }).vigencia_indicacion_dias);
});

test("agregarMotivo recorta, rechaza vacíos y duplicados sin distinguir mayúsculas", () => {
  assert.deepEqual(agregarMotivo(["Urgencia"], "  Amparo ").lista, ["Urgencia", "Amparo"]);
  assert.ok(agregarMotivo([], "   ").error);
  assert.ok(agregarMotivo(["Urgencia"], "URGENCIA").error);
  assert.ok(agregarMotivo([], "x".repeat(161)).error);
  assert.ok(agregarMotivo(Array.from({ length: 50 }, (_, i) => `m${i}`), "otro").error);
});

test("validarMotivos detecta vacíos, duplicados, largo y cantidad", () => {
  assert.equal(validarMotivos(["a", "b"]), "");
  assert.ok(validarMotivos(["a", " "]));
  assert.ok(validarMotivos(["a", "A"]));
  assert.ok(validarMotivos(["x".repeat(161)]));
  assert.ok(validarMotivos(Array.from({ length: 51 }, (_, i) => `m${i}`)));
});

test("estadoContrato distingue vigente, vencido e inactivo", () => {
  assert.deepEqual(estadoContrato({ activo: true, vigente: true }), { tone: "green", label: "Vigente" });
  assert.deepEqual(estadoContrato({ activo: true, vigente: false }), { tone: "amber", label: "Vencido" });
  assert.deepEqual(estadoContrato({ activo: false, vigente: false }), { tone: "gray", label: "Inactivo" });
});

test("resumenImportacion redacta los conteos", () => {
  const texto = resumenImportacion({ nuevas: 3, equivalencias: 1, existentes: 2, errores: 0 });
  assert.match(texto, /3 nuevas/);
  assert.match(texto, /1 equivalencia\b/);
  assert.match(texto, /2 ya cargadas/);
  assert.match(texto, /sin errores/);
  assert.match(resumenImportacion({ nuevas: 0, equivalencias: 0, existentes: 0, errores: 2 }), /2 filas con error/);
});

test("puedeImportar exige vista previa sin errores, administración y versión", () => {
  const vista = { resumen: { errores: 0 } };
  assert.equal(puedeImportar({ vista, admin: true, version: "2026" }), true);
  assert.equal(puedeImportar({ vista, admin: false, version: "2026" }), false);
  assert.equal(puedeImportar({ vista: { resumen: { errores: 1 } }, admin: true, version: "2026" }), false);
  assert.equal(puedeImportar({ vista: null, admin: true, version: "2026" }), false);
  assert.equal(puedeImportar({ vista, admin: true, version: " " }), false);
});

test("etiquetaDictamen para la regla de cobertura", () => {
  assert.equal(etiquetaDictamen({ requiere_autorizacion: false }), "");
  assert.equal(etiquetaDictamen({ requiere_autorizacion: true, sin_dictamen: true }), "Dictamen: Administrativa");
  assert.equal(etiquetaDictamen({ requiere_autorizacion: true, area_dictamen: "" }), "Dictamen: Auditoría Médica");
  assert.equal(etiquetaDictamen({ requiere_autorizacion: true, area_dictamen: "servicio_social" }), "Dictamen: Servicio Social");
});

test("alternarPrestacion agrega y quita por id sin duplicar", async () => {
  const { alternarPrestacion } = await import("./parametrosAuditoria.js");
  const a = { id: 1, codigo: "A", nombre: "Uno" };
  const b = { id: 2, codigo: "B", nombre: "Dos" };
  assert.deepEqual(alternarPrestacion([a], b), [a, b]);
  assert.deepEqual(alternarPrestacion([a, b], a), [b]);
  assert.deepEqual(alternarPrestacion([], a), [a]);
});
