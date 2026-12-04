import assert from "node:assert/strict";
import test from "node:test";

import { puedeVerEstadoProcesos } from "./estadoProcesos.js";

test("administradores y operación consultan el estado de los procesos", () => {
  assert.equal(puedeVerEstadoProcesos({ is_superuser: true }), true);
  assert.equal(puedeVerEstadoProcesos({ capacidades_por_institucion: { 1: ["reportes"], 2: ["config_institucional"] } }), true);
  assert.equal(puedeVerEstadoProcesos({ capacidades_por_institucion: { global: ["gobierno_plataforma", "reportes"] } }), true);
});

test("el resto no consulta el estado", () => {
  assert.equal(puedeVerEstadoProcesos(null), false);
  assert.equal(puedeVerEstadoProcesos({ capacidades_por_institucion: { 1: ["reportes"] } }), false);
  assert.equal(puedeVerEstadoProcesos({ capacidades_por_institucion: { 1: ["casos_operar", "internacion"] } }), false);
  assert.equal(puedeVerEstadoProcesos({}), false);
});
