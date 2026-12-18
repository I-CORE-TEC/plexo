import test from "node:test";
import assert from "node:assert/strict";
import {
  areasDerivables, areasFiltro, claveOrganizacion, consultaOrganizacion, parametrosOrganizacion, descripcionEvento, etiqueta, etiquetaTomado, motivosPara, parametrosBandeja,
  pestanasVisibles, tamanoLegible, textoTomado, tonoEstado, validarAdjuntos,
} from "./logicaTicketera.js";

const MB = 1024 * 1024;
const config = { max_bytes: 10 * MB, extensiones: ["pdf", "jpg", "png"], max_por_envio: 2 };
const archivo = (name, size = 100) => ({ name, size });

test("motivosPara deja sólo los motivos que admiten el tipo de solicitante", () => {
  const motivos = [{ id: 1, tipos: [1, 2] }, { id: 2, tipos: [3] }, { id: 3, tipos: [2] }];
  assert.deepEqual(motivosPara(motivos, 2).map((m) => m.id), [1, 3]);
  assert.deepEqual(motivosPara(motivos, "3").map((m) => m.id), [2]);
  assert.deepEqual(motivosPara(motivos, null), []);
  assert.deepEqual(motivosPara(undefined, 1), []);
});

test("validarAdjuntos acepta archivos válidos y no devuelve mensajes", () => {
  assert.deepEqual(validarAdjuntos([archivo("a.pdf"), archivo("B.PNG")], config), []);
  assert.deepEqual(validarAdjuntos([], config), []);
});

test("validarAdjuntos rechaza exceso de archivos, tamaño y extensión con mensajes en español", () => {
  const cantidad = validarAdjuntos([archivo("a.pdf"), archivo("b.pdf"), archivo("c.pdf")], config);
  assert.equal(cantidad.length, 1);
  assert.match(cantidad[0], /2 archivos/);
  const grande = validarAdjuntos([archivo("enorme.pdf", 11 * MB)], config);
  assert.match(grande[0], /enorme\.pdf/);
  assert.match(grande[0], /10 MB/);
  const tipo = validarAdjuntos([archivo("virus.exe"), archivo("sin-extension")], config);
  assert.equal(tipo.length, 2);
  assert.match(tipo[0], /virus\.exe/);
  assert.match(tipo[0], /PDF, JPG, PNG/);
});

test("validarAdjuntos sin configuración no inventa límites", () => {
  assert.deepEqual(validarAdjuntos([archivo("a.xyz", 999 * MB)], undefined), []);
});

test("tamanoLegible elige la unidad", () => {
  assert.equal(tamanoLegible(0), "0 B");
  assert.equal(tamanoLegible(512), "512 B");
  assert.equal(tamanoLegible(2048), "2 KB");
  assert.equal(tamanoLegible(1.5 * MB), "1,5 MB");
  assert.equal(tamanoLegible(10 * MB), "10 MB");
  assert.equal(tamanoLegible(null), "—");
});

test("tonoEstado asigna un tono por estado", () => {
  assert.equal(tonoEstado("recibido"), "info");
  assert.equal(tonoEstado("en_analisis"), "amber");
  assert.equal(tonoEstado("esperando_dato"), "amber");
  assert.equal(tonoEstado("solucionado"), "green");
  assert.equal(tonoEstado("otro"), "neutral");
});

test("etiqueta traduce con el catálogo y cae al valor crudo", () => {
  const lista = [{ valor: "papel", etiqueta: "Papel" }];
  assert.equal(etiqueta(lista, "papel"), "Papel");
  assert.equal(etiqueta(lista, "fax"), "fax");
  assert.equal(etiqueta(undefined, "fax"), "fax");
  assert.equal(etiqueta(lista, null), "—");
});

test("descripcionEvento redacta cada tipo del historial", () => {
  const contexto = { estados: [{ valor: "recibido", etiqueta: "Recibido" }, { valor: "en_analisis", etiqueta: "En análisis" }] };
  assert.equal(descripcionEvento({ tipo: "alta" }, contexto), "Ticket creado");
  assert.equal(descripcionEvento({ tipo: "cambio_estado", estado_anterior: "recibido", estado_nuevo: "en_analisis" }, contexto), "Estado: Recibido → En análisis");
  assert.equal(
    descripcionEvento({ tipo: "derivacion", area_anterior: { nombre: "Tesorería" }, area_nueva: { nombre: "Compras" }, detalle: "Es de compras" }, contexto),
    "Derivado de Tesorería a Compras. Es de compras",
  );
  assert.equal(descripcionEvento({ tipo: "derivacion", area_anterior: null, area_nueva: { nombre: "Compras" } }, contexto), "Derivado a Compras");
  assert.equal(descripcionEvento({ tipo: "comentario" }, contexto), "Comentario agregado");
  assert.equal(descripcionEvento({ tipo: "comentario", interno: true }, contexto), "Comentario interno agregado");
  assert.equal(descripcionEvento({ tipo: "adjunto", detalle: "factura.pdf" }, contexto), "Adjunto agregado: factura.pdf");
  assert.equal(descripcionEvento({ tipo: "adjunto" }, contexto), "Adjunto agregado");
  assert.equal(descripcionEvento({ tipo: "prioridad", detalle: "alta" }, contexto), "Prioridad: alta");
  assert.equal(descripcionEvento({ tipo: "raro" }, contexto), "raro");
});

test("parametrosBandeja arma sólo los filtros con valor", () => {
  assert.deepEqual(parametrosBandeja({}), {});
  assert.deepEqual(
    parametrosBandeja({ estado: "recibido", area: "3", prioridad: "", desde: "2026-01-01", hasta: "2026-02-01", search: "  T-00012 ", page: 2, page_size: 10, otro: "x" }),
    { estado: "recibido", area: "3", desde: "2026-01-01", hasta: "2026-02-01", search: "T-00012", page: 2, page_size: 10 },
  );
});

test("pestanasVisibles respeta los permisos del servidor", () => {
  assert.deepEqual(pestanasVisibles({ areas: [], ve_todas_las_areas: false, configurar: false }), ["mios"]);
  assert.deepEqual(pestanasVisibles({ areas: [{ id: 1 }], configurar: false }), ["mios", "bandeja"]);
  assert.deepEqual(pestanasVisibles({ areas: [], ve_todas_las_areas: true, configurar: true }), ["mios", "bandeja", "configuracion"]);
  assert.deepEqual(pestanasVisibles(undefined), ["mios"]);
});

test("areasFiltro usa todas las áreas o sólo las del usuario", () => {
  const contexto = { areas: [{ id: 1 }, { id: 2 }], permisos: { ve_todas_las_areas: true, areas: [{ id: 1 }] } };
  assert.deepEqual(areasFiltro(contexto).map((a) => a.id), [1, 2]);
  assert.deepEqual(areasFiltro({ ...contexto, permisos: { ve_todas_las_areas: false, areas: [{ id: 1 }] } }).map((a) => a.id), [1]);
  assert.deepEqual(areasFiltro({}), []);
});

test("areasDerivables excluye el área actual", () => {
  const contexto = { areas: [{ id: 1, nombre: "A" }, { id: 2, nombre: "B" }] };
  assert.deepEqual(areasDerivables(contexto, 1).map((a) => a.id), [2]);
  assert.deepEqual(areasDerivables(contexto, undefined).map((a) => a.id), [1, 2]);
});

test("parametrosBandeja pasa el filtro tomado", () => {
  assert.deepEqual(parametrosBandeja({ tomado: "no", estado: "" }), { tomado: "no" });
});

test("etiquetaTomado y textoTomado distinguen tomado de sin tomar", () => {
  const fmt = (iso) => `<${iso}>`;
  const tomado = { tomado_por: { id: 1, nombre: "Ana" }, tomado_en: "T1", en_area_desde: "T0" };
  assert.equal(etiquetaTomado(tomado), "Tomado por Ana");
  assert.equal(textoTomado(tomado, fmt), "Tomado por Ana el <T1>");
  const libre = { tomado_por: null, tomado_en: null, en_area_desde: "T0" };
  assert.equal(etiquetaTomado(libre), "Sin tomar");
  assert.equal(textoTomado(libre, fmt), "Sin tomar · en el área desde <T0>");
  assert.equal(textoTomado({}, fmt), "Sin tomar");
});

test("parametrosOrganizacion usa el tipo como clave y nunca cruza financiador con institución", () => {
  assert.deepEqual(parametrosOrganizacion({ tipo: "financiador", id: 5 }), { financiador: 5 });
  assert.deepEqual(parametrosOrganizacion({ tipo: "institucion", id: 5 }), { institucion: 5 });
});

test("claveOrganizacion distingue un financiador de una institución con el mismo id", () => {
  assert.notEqual(claveOrganizacion({ tipo: "financiador", id: 5 }), claveOrganizacion({ tipo: "institucion", id: 5 }));
  assert.equal(claveOrganizacion({ tipo: "institucion", id: 5 }), "institucion:5");
});

test("consultaOrganizacion arma el query string que preserva la organización", () => {
  assert.equal(consultaOrganizacion({ tipo: "institucion", id: 7 }), "institucion=7");
  assert.equal(consultaOrganizacion({ tipo: "financiador", id: 3 }, { vista: "bandeja" }), "financiador=3&vista=bandeja");
});
