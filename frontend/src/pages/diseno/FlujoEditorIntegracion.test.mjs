import test from "node:test";
import assert from "node:assert/strict";
import { configAlCambiarMetodo, metodoDe, mostrarGuardarRespuesta, mostrarObligatorio } from "./FlujoEditorIntegracion.js";

test("GET conserva «guardar la respuesta» y «detener el caso»", () => {
  const cfg = { metodo: "GET", guardar_en: 4, obligatorio: true };
  assert.equal(mostrarGuardarRespuesta(cfg), true);
  assert.equal(mostrarObligatorio(cfg), true);
  assert.equal(mostrarGuardarRespuesta({}), true, "sin método es GET");
});

test("POST oculta guardar_en y obligatorio (enviar y seguir)", () => {
  const cfg = { metodo: "POST" };
  assert.equal(mostrarGuardarRespuesta(cfg), false);
  assert.equal(mostrarObligatorio(cfg), false);
  assert.equal(metodoDe({ metodo: "post" }), "POST");
  assert.equal(mostrarGuardarRespuesta({ metodo: "post" }), false);
});

test("pasar a POST limpia guardar_en, ruta y obligatorio; volver a GET no toca nada más", () => {
  assert.deepEqual(configAlCambiarMetodo("POST"), { metodo: "POST", guardar_en: null, ruta: null, obligatorio: false });
  assert.deepEqual(configAlCambiarMetodo("GET"), { metodo: "GET" });
});

test("el modo FHIR sigue mostrando «detener el caso» y no ofrece guardar la respuesta", () => {
  assert.equal(mostrarObligatorio({ fhir: "Patient", metodo: "GET" }), true);
  assert.equal(mostrarGuardarRespuesta({ fhir: "Patient" }), false);
});
