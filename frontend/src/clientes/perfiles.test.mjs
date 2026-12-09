import test from "node:test";
import assert from "node:assert/strict";

import { PERFILES, PERFIL_BASE, resolverPerfil } from "./perfiles.js";

test("sin valor resuelve el perfil base", () => {
  assert.equal(PERFIL_BASE, "plexo");
  for (const v of [undefined, null, "", "   "]) {
    assert.equal(resolverPerfil(v), PERFILES.plexo);
  }
});

test("resuelve perfiles por clave exacta, con espacios recortados", () => {
  assert.equal(resolverPerfil("ostel"), PERFILES.ostel);
  assert.equal(resolverPerfil(" ostel "), PERFILES.ostel);
  assert.equal(resolverPerfil("plexo"), PERFILES.plexo);
});

test("un valor desconocido falla con mensaje visible", () => {
  for (const v of ["acme", "OSTEL"]) {
    assert.throws(
      () => resolverPerfil(v),
      (e) => e.message.includes(`VITE_CLIENTE="${v}"`) && e.message.includes("plexo, ostel"),
    );
  }
});

test("el perfil base conserva el nombre y no tiene favicon ni dial", () => {
  assert.equal(PERFILES.plexo.nombre, "PLEXO");
  assert.equal(PERFILES.plexo.favicon, null);
  assert.equal(PERFILES.plexo.dial, false);
  assert.equal(PERFILES.ostel.dial, true);
});
