import test from "node:test";
import assert from "node:assert/strict";
import { cuerpoRegla, etiquetaCalculo, etiquetaMotivo, etiquetaRegimen, resumenFinPrestacional, separarReglas, validarRegla } from "./finCobertura.js";

test("etiqueta del cálculo de una regla", () => {
  assert.equal(etiquetaCalculo({ calculo: "mismo_dia", meses: 0 }), "El mismo día");
  assert.equal(etiquetaCalculo({ calculo: "fin_de_mes", meses: 0 }), "Fin de mes");
  assert.equal(etiquetaCalculo({ calculo: "fin_de_mes_mas_n", meses: 3 }), "Fin de mes + 3 meses");
  assert.equal(etiquetaCalculo({ calculo: "fin_de_mes_mas_n", meses: 1 }), "Fin de mes + 1 mes");
  assert.equal(etiquetaCalculo({ calculo: "segun_motivo_notificado", meses: 0 }), "Según el motivo notificado");
});

test("etiquetas de motivo y régimen vacíos significan cualquiera", () => {
  const motivos = [{ codigo: "04", descripcion: "Renuncia" }];
  assert.equal(etiquetaMotivo("", motivos), "Cualquier motivo");
  assert.equal(etiquetaMotivo("04", motivos), "04 · Renuncia");
  assert.equal(etiquetaMotivo("99", motivos), "99");
  const regimenes = [{ valor: "dependencia", etiqueta: "Relación de dependencia" }];
  assert.equal(etiquetaRegimen("", regimenes), "Cualquier régimen");
  assert.equal(etiquetaRegimen("dependencia", regimenes), "Relación de dependencia");
  assert.equal(etiquetaRegimen("pasivo", regimenes), "Pasivo");
  assert.equal(etiquetaRegimen("otro", regimenes), "otro");
});

test("separa las reglas vigentes del historial, más nuevo primero", () => {
  const reglas = [
    { id: 1, vigente_hasta: "2026-03-01", creado: "2026-01-01T10:00:00Z" },
    { id: 2, vigente_hasta: null, creado: "2026-03-01T10:00:00Z" },
    { id: 3, vigente_hasta: null, creado: "2026-02-01T10:00:00Z" },
  ];
  const { vigentes, historial } = separarReglas(reglas);
  assert.deepEqual(vigentes.map((r) => r.id), [2, 3]);
  assert.deepEqual(historial.map((r) => r.id), [2, 3, 1]);
  assert.deepEqual(separarReglas(undefined), { vigentes: [], historial: [] });
});

test("validación del formulario de regla", () => {
  const base = { motivo: "", regimen: "", calculo: "fin_de_mes", meses: "", vigente_desde: "2026-01-01", motivo_cambio: "Alta" };
  assert.deepEqual(validarRegla(base), {});
  assert.ok(validarRegla({ ...base, motivo_cambio: " " }).motivo_cambio);
  assert.ok(validarRegla({ ...base, motivo_cambio: "x".repeat(256) }).motivo_cambio);
  assert.ok(validarRegla({ ...base, calculo: "" }).calculo);
  assert.ok(validarRegla({ ...base, calculo: "fin_de_mes_mas_n", meses: "" }).meses);
  assert.ok(validarRegla({ ...base, calculo: "fin_de_mes_mas_n", meses: "0" }).meses);
  assert.ok(validarRegla({ ...base, calculo: "fin_de_mes_mas_n", meses: "121" }).meses);
  assert.deepEqual(validarRegla({ ...base, calculo: "fin_de_mes_mas_n", meses: "3" }), {});
});

test("cuerpo del POST: meses sólo para fin de mes + N y regla sólo al editar", () => {
  const form = { motivo: "04", regimen: "dependencia", calculo: "fin_de_mes_mas_n", meses: "3", vigente_desde: "2026-01-01", motivo_cambio: " Ajuste " };
  assert.deepEqual(cuerpoRegla(form, 7), { regla: 7, motivo: "04", regimen: "dependencia", calculo: "fin_de_mes_mas_n", meses: 3, vigente_desde: "2026-01-01", motivo_cambio: "Ajuste" });
  assert.deepEqual(cuerpoRegla({ ...form, calculo: "mismo_dia", vigente_desde: "" }), { motivo: "04", regimen: "dependencia", calculo: "mismo_dia", meses: 0, motivo_cambio: "Ajuste" });
});

test("resumen del fin prestacional en la ficha", () => {
  assert.equal(resumenFinPrestacional({ fin_prestacional: null }), null);
  assert.equal(resumenFinPrestacional(undefined), null);
  const regla = { motivo: "04", motivo_descripcion: "Renuncia", regimen: "dependencia", calculo: "fin_de_mes_mas_n", meses: 3 };
  assert.deepEqual(resumenFinPrestacional({ fin_prestacional: "2026-06-30", fin_prestacional_origen: "regla", fin_prestacional_regla: regla }),
    { fecha: "30/06/2026", regla: "Fin de mes + 3 meses (04 · Renuncia)", aviso: null });
  assert.deepEqual(resumenFinPrestacional({ fin_prestacional: "2026-03-31", fin_prestacional_origen: "defecto", fin_prestacional_regla: null }),
    { fecha: "31/03/2026", regla: "Fin de mes (por defecto)", aviso: "motivo sin regla configurada" });
  assert.deepEqual(resumenFinPrestacional({ fin_prestacional: "2026-06-30", fin_prestacional_origen: "titular", fin_prestacional_regla: regla }),
    { fecha: "30/06/2026", regla: "Fin de mes + 3 meses (04 · Renuncia)", aviso: "Heredado del titular" });
});

test("régimen legible aunque el backend informe el valor crudo", () => {
  assert.equal(etiquetaRegimen("dependencia", [{ valor: "dependencia", etiqueta: "dependencia" }]), "Relación de dependencia");
  assert.equal(etiquetaRegimen("monotributo"), "Monotributo");
  assert.equal(etiquetaRegimen("adherente"), "Adherente");
});

test("reglas vigentes ordenadas por motivo y luego régimen", () => {
  const reglas = [
    { id: 3, motivo: "", regimen: "monotributo", vigente_hasta: null, creado: "2026-01-03" },
    { id: 2, motivo: "20", regimen: "dependencia", vigente_hasta: null, creado: "2026-01-02" },
    { id: 1, motivo: "02", regimen: "", vigente_hasta: null, creado: "2026-01-01" },
  ];
  assert.deepEqual(separarReglas(reglas).vigentes.map((r) => r.id), [1, 2, 3]);
});
