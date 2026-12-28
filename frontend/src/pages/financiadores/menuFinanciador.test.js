import test from "node:test";
import assert from "node:assert/strict";
import { accesoFinanciador, ICONO_MI_CUENTA, itemsFinanciador, puedeAccederSeccionOculta } from "./menuFinanciador.js";

const plataforma = { capacidades_por_institucion: { global: ["gobierno_plataforma"] } };
const menu = (organizacion, opciones = {}) => itemsFinanciador({ organizacion, plataforma: false, sufijo: "?financiador=7", ...opciones });

test("plataforma sin membresía sólo dispone del catálogo común", () => {
  assert.deepEqual(menu({ rol: null }, { plataforma: true }).map((item) => item.key), ["catalogo"]);
  assert.deepEqual(menu(null, { plataforma: true }).map((item) => item.to), ["/financiadores/catalogo"]);
});

test("el primer admin requiere la capacidad explícita del servidor", () => {
  const organizacion = { rol: null, puede_designar_admin_inicial: true };
  assert.deepEqual(menu(organizacion, { plataforma: true }).map((item) => item.key), ["usuarios", "catalogo"]);
  assert.equal(menu(organizacion).length, 0);
  assert.deepEqual(menu({ rol: null, puede_designar_admin_inicial: "true" }, { plataforma: true }).map((item) => item.key), ["catalogo"]);
});

test("los miembros conservan su rol aunque también pertenezcan a plataforma", () => {
  for (const rol of ["admin", "operador", "auditor"]) {
    const organizacion = { rol };
    const acceso = accesoFinanciador(plataforma, organizacion);
    assert.equal(acceso.admin, rol === "admin");
    assert.equal(acceso.operador, rol !== "auditor");
    const items = menu(organizacion, { plataforma: true, admin: true });
    assert.equal(items.some((item) => item.key === "usuarios"), rol === "admin");
    assert.ok(items.some((item) => item.key === "padron"));
  }
});

test("un argumento admin heredado no concede operaciones sin membresía", () => {
  assert.deepEqual(menu({ rol: null }, { plataforma: true, admin: true }).map((item) => item.key), ["catalogo"]);
  assert.equal(menu({ rol: "desconocido" }).length, 0);
});

test("plataforma con membresía no-admin conserva bootstrap acotado si está habilitado", () => {
  for (const rol of ["operador", "auditor"]) {
    assert.ok(menu({ rol, puede_designar_admin_inicial: true }, { plataforma: true }).some((item) => item.key === "usuarios"));
    assert.equal(accesoFinanciador(plataforma, { rol, puede_designar_admin_inicial: true }).admin, false);
    assert.equal(menu({ rol, puede_designar_admin_inicial: false }, { plataforma: true }).some((item) => item.key === "usuarios"), false);
  }
});

test("superusuario efectivo conserva administración técnica", () => {
  assert.equal(accesoFinanciador({ is_superuser: true }, { rol: "admin" }).admin, true);
  assert.ok(menu({ rol: "admin" }, { plataforma: true }).some((item) => item.key === "usuarios"));
});

test("Ver como usa la identidad efectiva sin sumar al superusuario real", () => {
  const simulado = { is_superuser: false, simulacion: { superusuario: { is_superuser: true } } };
  assert.deepEqual(accesoFinanciador(simulado, { rol: "auditor" }), { plataforma: false, admin: false, operador: false });
  assert.deepEqual(accesoFinanciador(simulado, { rol: "operador" }), { plataforma: false, admin: false, operador: true });
});

test("sin organización no se muestran secciones operativas", () => {
  assert.deepEqual(menu(null), []);
  assert.ok(menu({ rol: "auditor" }).every((item) => item.to.endsWith("?financiador=7")));
});

test("Derechos vive en la ficha, fuera del menú para cada miembro", () => {
  for (const rol of ["admin", "operador", "auditor"]) {
    const keys = menu({ rol }).map((item) => item.key);
    assert.equal(keys.includes("derechos"), false);
    assert.ok(menu({ rol }).find((item) => item.key === "padron").to.endsWith("?financiador=7"));
  }
  assert.equal(menu({ rol: null }).some((item) => item.key === "derechos"), false);
  assert.equal(menu({ rol: "desconocido" }).some((item) => item.key === "derechos"), false);
});

test("la URL de Derechos, fuera del menú, sólo conserva acceso de miembros reconocidos", () => {
  for (const rol of ["admin", "operador", "auditor"]) assert.equal(puedeAccederSeccionOculta({ rol }), true);
  for (const organizacion of [null, {}, { rol: null }, { rol: "desconocido" }]) assert.equal(puedeAccederSeccionOculta(organizacion), false);
});

test("cada ítem visible del menú tiene un ícono distinto, y ninguno usa el de «Mi cuenta»", () => {
  const items = menu({ rol: "admin" }, { plataforma: true });
  assert.ok(items.length > 8);
  const iconos = items.map((item) => item.icon);
  assert.equal(new Set(iconos).size, iconos.length, `íconos repetidos: ${iconos.join(", ")}`);
  assert.ok(!iconos.includes(ICONO_MI_CUENTA));
});

test("Mesa de entradas la ven los tres roles, con el financiador en la ruta, y nadie sin membresía", () => {
  for (const rol of ["admin", "operador", "auditor"]) {
    const item = menu({ rol }).find((entrada) => entrada.key === "tickets");
    assert.equal(item?.label, "Mesa de entradas");
    assert.equal(item.to, "/financiadores/tickets?financiador=7");
    assert.equal(menu({ rol }).map((entrada) => entrada.key)[1], "tickets");
  }
  assert.equal(menu(null).some((entrada) => entrada.key === "tickets"), false);
  assert.equal(menu({ rol: null }).some((entrada) => entrada.key === "tickets"), false);
  assert.equal(menu({ rol: null }, { plataforma: true }).some((entrada) => entrada.key === "tickets"), false);
});

test("Parámetros de auditoría sólo aparece para la administración del financiador", () => {
  const visible = (organizacion, opciones) => menu(organizacion, opciones).some((item) => item.key === "parametros-auditoria");
  assert.equal(visible({ rol: "admin" }), true);
  assert.equal(visible({ rol: "operador" }), false);
  assert.equal(visible({ rol: "auditor" }), false);
  assert.equal(visible({ rol: null }, { plataforma: true }), false);
});

test("Autorizaciones emitidas está disponible para todo miembro, incluido el auditor", () => {
  for (const rol of ["admin", "operador", "auditor"]) {
    const item = menu({ rol }).find((x) => x.key === "autorizaciones-emitidas");
    assert.equal(item?.to, "/financiadores/autorizaciones-emitidas?financiador=7");
  }
  assert.equal(menu({ rol: null }, { plataforma: true }).some((x) => x.key === "autorizaciones-emitidas"), false);
});

test("Auditoría SURGE exige la designación del financiador seleccionado", () => {
  assert.equal(menu({ rol: "admin" }).some((item) => item.key === "auditoria-surge"), false);
  const acceso = menu({ rol: "operador", audita_surge: true }).find((item) => item.key === "auditoria-surge");
  assert.equal(acceso.to, "/financiadores/auditoria-surge?financiador=7");
});

test("Reintegros sólo aparece con un área designada en ese financiador", () => {
  for (const areas of [undefined, null, [], "mesa"]) {
    assert.equal(menu({ rol: "admin", areas_reintegros: areas }).some((item) => item.key === "reintegros"), false);
  }
  const claves = menu({ rol: "auditor", areas_reintegros: ["mesa"] }).map((item) => item.key);
  assert.equal(claves[claves.indexOf("compras") + 1], "reintegros");
});

test("los perfiles exclusivos de SURGE sólo navegan sus bandejas", () => {
  const medico = { rol: "auditor", perfil_surge: "medico", audita_surge: true };
  assert.deepEqual(menu(medico).map(item => item.filtro), ["", "pendiente", "observado", "confirmacion", "apelacion", "resueltas"]);
  assert.equal(puedeAccederSeccionOculta(medico), false);
  const externo = menu({ ...medico, perfil_surge: "externo" });
  assert.deepEqual(externo.map(item => item.filtro), ["apelacion", "mis_resoluciones"]);
  assert.equal(externo[1].to, "/financiadores/surge-resueltas?financiador=7");
});
