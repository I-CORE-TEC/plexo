// Laboratorio e imágenes en la historia (#515, #516, #517). API interceptada, datos sintéticos.
import { expect, test } from "@playwright/test";

const lista = (results) => ({ count: results.length, next: null, previous: null, results });
const resultado = (id, analisis, valor, extra = {}) => ({
  id, estudio: 7, analisis, loinc: null, loinc_detalle: null, valor_numerico: valor, comparador: "", valor_texto: "",
  unidad: "mmol/L", rango_minimo: null, rango_maximo: null, rango_texto: "", bandera: "", fecha_muestra: null, nota: "",
  fecha: "2026-12-20", estado: "preliminar", vigente: true, fuera_de_rango: null, critico: false, corrige: null,
  corregido_por: null, motivo: "", autor_nombre: null, confirmado_por_nombre: null,
  procedencia: { prestador: "Laboratorio Demo", nota_informe: "Muestra hemolizada" }, ...extra,
});
const codigo = (id, numero, nombre, oficial, unidad) => ({
  id, codigo: numero, nombre: oficial, nombre_es: "", nombre_usual: nombre, muestra: "Ser/Plas", unidad_sugerida: unidad, terminos: "",
});
const CODIGOS = [codigo(1, "2345-7", "Glucemia", "Glucose [Mass/volume] in Serum or Plasma", "mg/dL"),
  codigo(2, "2823-3", "Potasio", "Potassium [Moles/volume] in Serum or Plasma", "mmol/L")];

async function preparar(page, { rol = "medico", pacsCaido = false } = {}) {
  const escrituras = [];
  const resultados = [resultado(31, "Potasio", "6.900000", { bandera: "HH", fuera_de_rango: "alto", critico: true }), resultado(32, "Sodio", "138.000000")];
  const estudios = [{ id: 7, tipo: "Ionograma", fecha: "2026-12-20", realizado: true, resultado: "", autor: "Laboratorio Demo" },
    { id: 8, tipo: "Tomografía", fecha: "2026-12-19", realizado: false, resultado: "", autor: "Médica" }];
  await page.addInitScript(() => {
    sessionStorage.setItem("salud.access", "token-ficticio-interceptado");
    localStorage.setItem("salud.institucion", JSON.stringify({ id: 1, nombre: "Hospital Central", tipo: "Hospital" }));
  });
  await page.route("**/api/**", (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (!url.pathname.startsWith("/api/")) return route.continue();
    const path = url.pathname.replace(/^\/api/, "");
    const responder = (json, status = 200) => route.fulfill({ status, json });
    if (req.method() !== "GET") {
      const cuerpo = req.postDataJSON();
      escrituras.push([path, cuerpo]);
      if (path === "/resultados-laboratorio/confirmar-varios/") {
        resultados.forEach((r) => cuerpo.ids.includes(r.id) && Object.assign(r, { estado: "confirmado", confirmado_por_nombre: "Médica Ficticia" }));
        return responder(resultados);
      }
      if (path === "/estudios/") { estudios.push({ id: 9, realizado: true, resultado: "", ...cuerpo }); return responder(estudios.at(-1), 201); }
      if (path === "/resultados-laboratorio/") return responder(resultado(40 + escrituras.length, cuerpo.analisis, cuerpo.valor_numerico, { unidad: cuerpo.unidad, estudio: cuerpo.estudio, procedencia: null }), 201);
      return responder({});
    }
    const respuestas = {
      "/usuarios/me/": { id: 30, nombre_completo: "Persona de prueba", email: "persona@example.test", financiadores: [],
        capacidades_por_institucion: { 1: ["padron_admision", "historia_clinica", "solicitud_estudios", ...(rol === "admin" ? ["config_institucional"] : [])] },
        roles_por_institucion: { 1: [rol] } },
      "/instituciones/": lista([{ id: 1, nombre: "Hospital Central", tipo: "Hospital" }]),
      "/notificaciones/resumen/": { no_leidas: 0, items: [] },
      "/concesiones-financieras/mias/": { superusuario: false, concesiones: [] },
      "/ciudadanos/5/": { id: 5, nombre: "Ana", apellido: "Prueba", documento: "12345678", institucion: 1, fecha_nacimiento: "1980-01-02", cobertura_administrativa: { habilitada: false, afiliaciones: [] } },
      "/historias-clinicas/": lista([{ id: 12, ciudadano: 5, entradas: [], estudios, recetas: [] }]),
      "/resultados-laboratorio/": lista(resultados),
      "/estudios-por-confirmar/": lista([{ id: 7, tipo: "Ionograma", fecha: "2026-12-20", ciudadano: 5, paciente: "Prueba, Ana", origen: "Laboratorio Demo", sin_confirmar: 2, fuera_de_rango: 1, criticos: 1 }]),
      "/imagenes/disponible/": { disponible: true },
      "/imagenes/": lista([{ id: 3, estudio: 8, estado: "a_revisar", diferencias: ["El apellido recibido no coincide con el de la ficha."], descripcion: "TC", modalidades: "CT", fecha: "2026-12-19", asociada_por_nombre: "Médica" }]),
      "/codigos-loinc/": lista(CODIGOS.filter((c) => c.nombre_usual.toLowerCase().includes((url.searchParams.get("search") || "").toLowerCase()))),
    };
    if (path === "/imagenes/3/comparar/") {
      return pacsCaido ? responder({ detail: "No responde", code: "imagenes_no_disponibles" }, 503) : responder({
        recibido: { documento: "99", apellido: "Gómez", nombre: "Ana", nacimiento: "1980-01-02" },
        ficha: { documento: "12345678", apellido: "Prueba", nombre: "Ana", nacimiento: "1980-01-02" } });
    }
    return responder(respuestas[path] ?? lista([]));
  });
  return escrituras;
}

test("de la lista por confirmar al estudio, y se confirma lo que se vio", async ({ page }) => {
  const escrituras = await preparar(page);
  await page.goto("/laboratorio");
  await expect(page.getByText("1 crítico")).toBeInViewport();
  await page.getByText("Ionograma").click();
  const estudio = page.locator("#estudio-7");
  await expect(estudio).toBeFocused();
  await expect(estudio).toContainText("Crítico alto");
  await expect(estudio).toContainText("Comentario del laboratorio: Muestra hemolizada");
  await estudio.getByRole("button", { name: "Confirmar los 2 resultados de Ionograma" }).click();
  const dialogo = page.getByRole("dialog");
  await expect(dialogo).toContainText("Fuera de rango o alterados (1)");
  await dialogo.getByRole("button", { name: "Confirmar los 2" }).click();
  await expect(dialogo).toHaveCount(0);
  expect(escrituras).toEqual([["/resultados-laboratorio/confirmar-varios/", { ids: [31, 32] }]]);
  await expect(estudio.getByText("Confirmado", { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test("cambiar el código reemplaza lo autocompletado y se cargan varios seguidos", async ({ page }) => {
  const escrituras = await preparar(page);
  await page.goto("/pacientes/5?tab=estudios");
  await page.getByRole("button", { name: "Cargar resultado de laboratorio" }).click();
  const dialogo = page.getByRole("dialog");
  const elegir = async (nombre) => {
    await dialogo.getByRole("combobox", { name: "Análisis en el catálogo LOINC" }).fill(nombre);
    await page.getByRole("option", { name: new RegExp(`^${nombre}`) }).click();
  };
  await dialogo.getByLabel("Nombre del estudio").fill("Control");
  await elegir("Glucemia");
  await elegir("Potasio");
  await expect(dialogo.getByLabel("Nombre del análisis")).toHaveValue("Potasio");
  await expect(dialogo.getByLabel("Unidad")).toHaveValue("mmol/L");
  await dialogo.getByLabel("Valor", { exact: true }).fill("4,2");
  await dialogo.getByRole("button", { name: "Cargar y seguir con otro" }).click();
  await expect(dialogo.getByRole("status").first()).toContainText("Potasio 4,2 mmol/L");
  await expect(dialogo.getByRole("combobox", { name: "Análisis en el catálogo LOINC" })).toBeFocused();
  await elegir("Glucemia");
  await dialogo.getByLabel("Valor", { exact: true }).fill("90");
  await dialogo.getByRole("button", { name: "Cargar y cerrar" }).click();
  await expect(dialogo).toHaveCount(0);
  expect(escrituras.map(([ruta]) => ruta)).toEqual(["/estudios/", "/resultados-laboratorio/", "/resultados-laboratorio/"]);
  expect(escrituras.slice(1).map(([, c]) => [Number(c.estudio), c.loinc, c.analisis, c.valor_numerico, c.unidad]))
    .toEqual([[9, 2, "Potasio", "4.2", "mmol/L"], [9, 1, "Glucemia", "90", "mg/dL"]]);
});

for (const pacsCaido of [false, true]) {
  test(`administración revisa imágenes ${pacsCaido ? "sin servidor: sólo puede rechazar" : "comparando los datos"}`, async ({ page }) => {
    const escrituras = await preparar(page, { rol: "admin", pacsCaido });
    await page.goto("/pacientes/5?tab=estudios");
    await expect(page.getByRole("button", { name: /^Confirmar los/ })).toHaveCount(0);
    await page.locator("#estudio-8").getByRole("button", { name: /Revisar/ }).click();
    const dialogo = page.getByRole("dialog");
    if (pacsCaido) await expect(dialogo.getByRole("alert")).toContainText("no responde");
    else await expect(dialogo.getByRole("row", { name: "Apellido Gómez Prueba" })).toBeVisible();
    await dialogo.getByLabel("Motivo de la decisión").fill("Son de otra persona");
    await expect(dialogo.getByRole("button", { name: "Confirmar que son suyas" })).toBeEnabled({ enabled: !pacsCaido });
    await dialogo.getByRole("button", { name: "No son de este paciente" }).click();
    await expect(dialogo).toHaveCount(0);
    expect(escrituras).toEqual([["/imagenes/3/revisar/", { confirmar: false, motivo: "Son de otra persona" }]]);
  });
}
