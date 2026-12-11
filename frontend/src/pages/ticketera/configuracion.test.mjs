import assert from "node:assert/strict";
import test from "node:test";

import {
  areasDestino,
  cuerpoArea,
  cuerpoMotivo,
  formularioArea,
  formularioMotivo,
  idUsuario,
  miembrosDisponibles,
  puedeDesactivarArea,
  puedeEditarActivoMotivo,
  validarArea,
  validarMotivo,
} from "./configuracion.js";

test("idUsuario lee solo el id de usuario", () => {
  assert.equal(idUsuario({ id: 7, usuario: 31 }), 31);
  assert.equal(idUsuario({ usuario: 0 }), 0);
  assert.equal(idUsuario({ id: 7 }), undefined);
});

test("miembrosDisponibles excluye a quienes ya integran el área y ordena por nombre", () => {
  const miembros = [
    { usuario: 11, nombre: "Zoe" },
    { usuario: 12, nombre: "ana" },
    { usuario: 13, nombre: "Beto" },
    { usuario: 14, nombre: "Carla" },
  ];
  const r = miembrosDisponibles(miembros, [{ usuario: 14 }, { usuario: "13" }]);
  assert.deepEqual(r.map((m) => m.nombre), ["ana", "Zoe"]);
});

test("cuerpoArea recorta el nombre y envía el conjunto completo de integrantes", () => {
  const cuerpo = cuerpoArea({
    nombre: "  Tesorería ",
    activa: true,
    integrantes: [
      { usuario: 11, nombre: "Zoe", email: "z@x", rol: "admin", referente: true },
      { usuario: 12, nombre: "Ana", referente: false },
    ],
    otro: "ignorado",
  });
  assert.deepEqual(cuerpo, {
    nombre: "Tesorería",
    activa: true,
    integrantes: [
      { usuario: 11, referente: true },
      { usuario: 12, referente: false },
    ],
  });
});

test("formularioArea copia el área y formularioArea() sin área parte vacío y activo", () => {
  assert.deepEqual(formularioArea(), { nombre: "", activa: true, integrantes: [] });
  const f = formularioArea({
    id: 3, nombre: "Mesa", activa: true, es_mesa_entradas: true,
    integrantes: [{ usuario: 11, nombre: "Zoe", email: "z@x", rol: "admin", referente: 1 }],
  });
  assert.equal(f.nombre, "Mesa");
  assert.equal(f.integrantes[0].referente, true);
});

test("validarArea exige nombre", () => {
  assert.deepEqual(validarArea({ nombre: "   " }), { nombre: "Ingresá el nombre del área." });
  assert.deepEqual(validarArea({ nombre: "Compras" }), {});
});

test("cuerpoMotivo normaliza tipos a números ordenados y área a número", () => {
  assert.deepEqual(
    cuerpoMotivo({ nombre: " Consulta ", tipos: ["3", 1, "2"], area_destino: "9", activo: false }),
    { nombre: "Consulta", tipos: [1, 2, 3], area_destino: 9, activo: false },
  );
});

test("formularioMotivo parte activo y vacío, o copia el motivo", () => {
  assert.deepEqual(formularioMotivo(), { nombre: "", tipos: [], area_destino: "", activo: true });
  const f = formularioMotivo({ id: 1, nombre: "Otros", tipos: [1, 2], area_destino: 5, activo: true, es_otros: true });
  assert.deepEqual(f, { nombre: "Otros", tipos: [1, 2], area_destino: "5", activo: true });
});

test("validarMotivo devuelve un mensaje por cada regla incumplida", () => {
  assert.deepEqual(validarMotivo({ nombre: " ", tipos: [], area_destino: "" }), {
    nombre: "Ingresá el nombre del motivo.",
    tipos: "Elegí al menos un tipo de solicitante.",
    area_destino: "Elegí el área destino.",
  });
  assert.deepEqual(validarMotivo({ nombre: "Ok", tipos: [1], area_destino: "4" }), {});
});

test("puedeDesactivarArea es falso para la mesa de entradas", () => {
  assert.equal(puedeDesactivarArea({ es_mesa_entradas: true }), false);
  assert.equal(puedeDesactivarArea({ es_mesa_entradas: false }), true);
  assert.equal(puedeDesactivarArea(null), true);
});

test("puedeEditarActivoMotivo es falso para Otros", () => {
  assert.equal(puedeEditarActivoMotivo({ es_otros: true }), false);
  assert.equal(puedeEditarActivoMotivo({ es_otros: false }), true);
  assert.equal(puedeEditarActivoMotivo(null), true);
});

test("areasDestino lista solo activas por nombre y conserva la actual aunque esté inactiva", () => {
  const areas = [
    { id: 1, nombre: "Tesorería", activa: true },
    { id: 2, nombre: "Compras", activa: false },
    { id: 3, nombre: "Auditoría", activa: true },
  ];
  assert.deepEqual(areasDestino(areas).map((a) => a.id), [3, 1]);
  assert.deepEqual(areasDestino(areas, "2").map((a) => a.id), [3, 2, 1]);
});
