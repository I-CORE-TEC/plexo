import assert from "node:assert/strict";
import test from "node:test";

import {
  areasDestino,
  cuerpoArea,
  cuerpoMotivo,
  formularioArea,
  formularioMotivo,
  idUsuario,
  marcarCoordinador,
  miembrosDisponibles,
  puedeDesactivarArea,
  puedeEditarActivoMotivo,
  quitarRol,
  renombrarRol,
  validarArea,
  validarDiasAlerta,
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
    roles: [],
    integrantes: [
      { usuario: 11, referente: true, rol_area: null },
      { usuario: 12, referente: false, rol_area: null },
    ],
  });
});

test("un área sin roles (contrato anterior) sigue mapeando integrantes con referente", () => {
  const f = formularioArea({ id: 1, nombre: "Mesa", activa: true, integrantes: [{ usuario: 5, nombre: "Ana", email: "a@x", referente: true }] });
  assert.deepEqual(f.roles, []);
  assert.deepEqual(cuerpoArea(f).integrantes, [{ usuario: 5, referente: true, rol_area: null }]);
});

test("roles e integrantes con rol viajan al cuerpo por nombre", () => {
  const f = formularioArea({
    id: 1, nombre: "Compras", activa: true,
    roles: [{ id: 1, nombre: "NN1", coordinador: false }, { id: 2, nombre: "Coord", coordinador: true }],
    integrantes: [{ usuario: 5, nombre: "Ana", referente: false, rol_area: "Coord" }, { usuario: 6, nombre: "Beto", referente: false, rol_area: null }],
  });
  assert.deepEqual(cuerpoArea({ ...f, roles: [{ nombre: " NN1 ", coordinador: false }, f.roles[1]] }), {
    nombre: "Compras", activa: true,
    roles: [{ nombre: "NN1", coordinador: false }, { nombre: "Coord", coordinador: true }],
    integrantes: [{ usuario: 5, referente: false, rol_area: "Coord" }, { usuario: 6, referente: false, rol_area: null }],
  });
});

test("validarArea: roles con nombre, únicos, un solo coordinador y rol de integrante existente", () => {
  const base = { nombre: "A", integrantes: [] };
  assert.deepEqual(validarArea({ ...base, roles: [{ nombre: " ", coordinador: false }] }), { roles: "Cada rol necesita un nombre." });
  assert.deepEqual(validarArea({ ...base, roles: [{ nombre: "NN1" }, { nombre: "nn1" }] }), { roles: "Los nombres de los roles no se pueden repetir." });
  assert.deepEqual(validarArea({ ...base, roles: [{ nombre: "A", coordinador: true }, { nombre: "B", coordinador: true }] }), { roles: "Solo un rol puede ser el coordinador." });
  assert.deepEqual(validarArea({ ...base, roles: [{ nombre: "A" }], integrantes: [{ usuario: 1, rolArea: "Z" }] }), { integrantes: "Hay integrantes con un rol que ya no existe en el área." });
  assert.deepEqual(validarArea({ ...base, roles: [{ nombre: "A" }], integrantes: [{ usuario: 1, rolArea: "A" }, { usuario: 2, rolArea: "" }] }), {});
});

test("marcarCoordinador deja un único coordinador; renombrar y quitar arrastran a los integrantes", () => {
  const roles = [{ nombre: "A", coordinador: true }, { nombre: "B", coordinador: false }];
  assert.deepEqual(marcarCoordinador(roles, 1, true).map((r) => r.coordinador), [false, true]);
  assert.deepEqual(marcarCoordinador(roles, 0, false).map((r) => r.coordinador), [false, false]);
  const f = { roles, integrantes: [{ usuario: 1, rolArea: "A" }, { usuario: 2, rolArea: "B" }] };
  const r = renombrarRol(f, 0, "Jefe");
  assert.deepEqual(r.integrantes.map((i) => i.rolArea), ["Jefe", "B"]);
  const q = quitarRol(f, 1);
  assert.deepEqual(q.roles.map((x) => x.nombre), ["A"]);
  assert.deepEqual(q.integrantes.map((i) => i.rolArea), ["A", ""]);
});

test("validarDiasAlerta acepta enteros 0..365", () => {
  assert.deepEqual(validarDiasAlerta("0"), { dias: 0 });
  assert.deepEqual(validarDiasAlerta(" 365 "), { dias: 365 });
  for (const malo of ["", "-1", "366", "2,5", "1.5", "abc", null]) assert.ok(validarDiasAlerta(malo).error, String(malo));
});

test("formularioArea copia el área y formularioArea() sin área parte vacío y activo", () => {
  assert.deepEqual(formularioArea(), { nombre: "", activa: true, integrantes: [], roles: [] });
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
