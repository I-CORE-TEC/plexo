import test from "node:test";
import assert from "node:assert/strict";
import {
  MENSAJE_SOLO_GERENCIA, bloqueadoSoloGerencia, cuerpoMotivoAdvertencia, destinosPermitidos, etiquetaNivel,
  motivoAdvertenciaCompleto, requiereMotivoAdvertencia,
} from "./validacionesSolicitud.js";

const val = (extra = {}) => ({ fecha_solicitud: "2026-12-01", en_tramite: false, advertencias: 0, solo_gerencia: false, items: [], documentacion: [], ...extra });
const destinos = [{ id: "medica", nombre: "Auditoría Médica" }, { id: "gerencia", nombre: "Gerencia" }, { id: "administrativa", nombre: "Administrativa" }];

test("etiquetaNivel traduce cada nivel a texto y tolera niveles desconocidos", () => {
  assert.equal(etiquetaNivel("ok"), "Cumple");
  assert.equal(etiquetaNivel("advertencia"), "Advertencia");
  assert.equal(etiquetaNivel("error"), "No cumple");
  assert.equal(etiquetaNivel("info"), "Informativo");
  assert.equal(etiquetaNivel("otro"), "Informativo");
});

test("requiereMotivoAdvertencia sólo con advertencias y destino profesional o aprobar", () => {
  assert.equal(requiereMotivoAdvertencia(val({ advertencias: 2 }), "medica"), true);
  assert.equal(requiereMotivoAdvertencia(val({ advertencias: 1 }), "servicio_social"), true);
  assert.equal(requiereMotivoAdvertencia(val({ advertencias: 1 }), "aprobar"), true);
  assert.equal(requiereMotivoAdvertencia(val({ advertencias: 1 }), "gerencia"), false);
  assert.equal(requiereMotivoAdvertencia(val({ advertencias: 1 }), "administrativa"), false);
  assert.equal(requiereMotivoAdvertencia(val({ advertencias: 0 }), "medica"), false);
  assert.equal(requiereMotivoAdvertencia(undefined, "medica"), false);
});

test("destinosPermitidos quita las áreas profesionales sólo si es solo_gerencia", () => {
  assert.deepEqual(destinosPermitidos(destinos, val({ solo_gerencia: true })).map((d) => d.id), ["gerencia", "administrativa"]);
  assert.equal(destinosPermitidos(destinos, val()).length, 3);
  assert.equal(destinosPermitidos(destinos, undefined).length, 3);
});

test("bloqueadoSoloGerencia aplica a áreas profesionales y a aprobar", () => {
  const v = val({ solo_gerencia: true });
  assert.equal(bloqueadoSoloGerencia(v, "odontologica"), true);
  assert.equal(bloqueadoSoloGerencia(v, "aprobar"), true);
  assert.equal(bloqueadoSoloGerencia(v, "gerencia"), false);
  assert.equal(bloqueadoSoloGerencia(val(), "medica"), false);
  assert.match(MENSAJE_SOLO_GERENCIA, /sólo Gerencia puede liberarla/);
});

test("motivoAdvertenciaCompleto exige texto no vacío sólo cuando hace falta", () => {
  const v = val({ advertencias: 1 });
  assert.equal(motivoAdvertenciaCompleto(v, "medica", "  "), false);
  assert.equal(motivoAdvertenciaCompleto(v, "medica", "Urgencia"), true);
  assert.equal(motivoAdvertenciaCompleto(v, "gerencia", ""), true);
});

test("cuerpoMotivoAdvertencia envía el motivo recortado sólo cuando aplica", () => {
  const v = val({ advertencias: 1 });
  assert.deepEqual(cuerpoMotivoAdvertencia(v, "medica", " Urgencia "), { motivo_advertencia: "Urgencia" });
  assert.deepEqual(cuerpoMotivoAdvertencia(v, "gerencia", "Urgencia"), {});
  assert.deepEqual(cuerpoMotivoAdvertencia(val(), "medica", "x"), {});
});
