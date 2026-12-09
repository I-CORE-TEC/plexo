import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";
import test from "node:test";

// Guardia de regresión (#172, AUD-053): todo POST de stock de farmacia debe
// llevar `clave`; si no, el servidor responde 400 y la pantalla queda rota.

const RAIZ = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const URL_STOCK = /\/movimientos-stock\/(ingreso|consumo|transferencia|baja|ajuste)\/|\/entregar\//;

function archivos(dir) {
  const salida = [];
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    const ruta = path.join(dir, e.name);
    if (e.isDirectory()) salida.push(...archivos(ruta));
    else if (/\.jsx?$/.test(e.name) && !/\.test\./.test(e.name)) salida.push(ruta);
  }
  return salida;
}

// Texto de la llamada: desde `api.post(` hasta su paréntesis de cierre.
function llamadas(texto) {
  const salida = [];
  let desde = 0;
  for (;;) {
    const i = texto.indexOf("api.post(", desde);
    if (i < 0) return salida;
    const inicio = i + "api.post".length;
    let nivel = 0;
    let fin = inicio;
    for (; fin < texto.length; fin += 1) {
      if (texto[fin] === "(") nivel += 1;
      else if (texto[fin] === ")" && --nivel === 0) break;
    }
    let llamada = texto.slice(i, fin + 1);
    // Si la URL va en una variable (`api.post(ruta, ...)`), se resuelve con la
    // última `const ruta = "..."` anterior a la llamada.
    const id = /^api\.post\(\s*([A-Za-z_$][\w$]*)\s*[,)]/.exec(llamada);
    if (id) {
      const def = new RegExp(String.raw`const\s+${id[1].replace(/\$/g, String.raw`\$`)}\s*=\s*(["'][^"']*["'])`, "g");
      const defs = [...texto.slice(0, i).matchAll(def)];
      if (defs.length) llamada = `${llamada} /* ${id[1]} = ${defs[defs.length - 1][1]} */`;
    }
    salida.push(llamada);
    desde = fin;
  }
}

test("todo POST de stock de farmacia envía la clave de operación", () => {
  const encontradas = [];
  for (const archivo of archivos(RAIZ)) {
    for (const llamada of llamadas(readFileSync(archivo, "utf8"))) {
      if (URL_STOCK.test(llamada)) encontradas.push({ archivo: path.relative(RAIZ, archivo), llamada });
    }
  }
  assert.ok(encontradas.length >= 6, `se esperaban al menos 6 llamadas, se hallaron ${encontradas.length}`);
  const sinClave = encontradas.filter((c) => !c.llamada.includes("clave"));
  assert.deepEqual(sinClave.map((c) => c.archivo + ": " + c.llamada.split("\n")[0]), []);
});
