import test from "node:test";
import assert from "node:assert/strict";
import { textoConteo, rangoPagina, totalPaginas } from "./paginacion.js";

const afiliado = ["afiliado", "afiliados"];

test("sin resultados el conteo sigue visible", () => {
  assert.equal(textoConteo({ pagina: 1, tamanio: 25, total: 0, etiqueta: afiliado }), "Mostrando 0 de 0 afiliados");
});

test("una sola página muestra el rango completo", () => {
  assert.equal(textoConteo({ pagina: 1, tamanio: 25, total: 7, etiqueta: afiliado }), "Mostrando 1–7 de 7 afiliados");
});

test("un único resultado usa singular y no repite el rango", () => {
  assert.equal(textoConteo({ pagina: 1, tamanio: 25, total: 1, etiqueta: afiliado }), "Mostrando 1 de 1 afiliado");
});

test("la última página parcial recorta el rango al total", () => {
  assert.equal(textoConteo({ pagina: 3, tamanio: 25, total: 60, etiqueta: afiliado }), "Mostrando 51–60 de 60 afiliados");
});

test("página intermedia", () => {
  assert.equal(textoConteo({ pagina: 2, tamanio: 25, total: 60, etiqueta: afiliado }), "Mostrando 26–50 de 60 afiliados");
});

test("rangoPagina y totalPaginas", () => {
  assert.deepEqual(rangoPagina({ pagina: 3, tamanio: 25, total: 60 }), { desde: 51, hasta: 60 });
  assert.deepEqual(rangoPagina({ pagina: 1, tamanio: 25, total: 0 }), { desde: 0, hasta: 0 });
  assert.equal(totalPaginas({ total: 0, tamanio: 25 }), 1);
  assert.equal(totalPaginas({ total: 60, tamanio: 25 }), 3);
  assert.equal(totalPaginas({ total: 50, tamanio: 25 }), 2);
});
