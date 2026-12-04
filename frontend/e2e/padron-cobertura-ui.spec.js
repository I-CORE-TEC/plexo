import { expect, test } from "@playwright/test";

const lista = (results) => ({ count: results.length, next: null, previous: null, results });
const instituciones = [{ id: 1, nombre: "Hospital Central", tipo: "Hospital" }, { id: 2, nombre: "Hospital Norte", tipo: "Hospital" }];
const afiliacion = { id: 10, financiador_id: 4, financiador_nombre: "Mutual Actual", plan_id: 5, plan_nombre: "Plan Familiar", numero: "000071", desde: "2026-09-01", seleccionable: true, motivo: "" };
const cobertura = (afiliaciones = [afiliacion]) => ({ habilitada: true, estado: afiliaciones.length > 1 ? "multiple" : afiliaciones.length ? "vigente" : "sin_padron", afiliaciones });
const paciente = (datos = {}) => ({ id: 7, nombre: "Ana", apellido: "de Prueba", documento: "00123456", institucion: 1, consentimiento: null, cobertura_administrativa: cobertura(), ...datos });

async function preparar(page, opciones = {}) {
  const estado = { pacientes: opciones.pacientes || [paciente()], configuracionError: opciones.configuracionError || false, errorBusqueda: false };
  const escrituras = [];
  const lecturas = [];
  await page.addInitScript((institucion) => {
    sessionStorage.setItem("salud.access", "token-ficticio-interceptado");
    localStorage.setItem("salud.institucion", JSON.stringify(institucion));
  }, instituciones[0]);
  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (!url.pathname.startsWith("/api/")) return route.continue();
    const path = url.pathname.replace(/^\/api/, "");
    if (request.method() === "POST" || request.method() === "PATCH") {
      const body = request.postDataJSON();
      escrituras.push({ path, body, method: request.method() });
      if (path === "/ciudadanos/") {
        const creado = paciente({ ...body, id: 99, cobertura_administrativa: opciones.habilitada === false ? { habilitada: false, estado: "no_habilitada", afiliaciones: [] } : cobertura([]) });
        estado.pacientes.push(creado);
        return route.fulfill({ status: 201, json: creado });
      }
      if (path === "/ciudadanos/7/") {
        Object.assign(estado.pacientes[0], body);
        return route.fulfill({ json: estado.pacientes[0] });
      }
      return route.fulfill({ status: 404, json: { detail: "Escritura no prevista" } });
    }
    lecturas.push(path + url.search);
    if (path === "/usuarios/me/") return route.fulfill({ json: { id: 30, nombre_completo: "Admisión de prueba", email: "admision@example.test", capacidades_por_institucion: { 1: opciones.capacidades || ["padron_admision"], 2: ["padron_admision"] }, roles_por_institucion: { 1: ["administrativo"], 2: ["administrativo"] }, financiadores: [] } });
    if (path === "/instituciones/") return route.fulfill({ json: lista(instituciones) });
    if (path === "/notificaciones/resumen/") return route.fulfill({ json: { no_leidas: 0, items: [] } });
    if (path === "/concesiones-financieras/mias/") return route.fulfill({ json: { superusuario: false, concesiones: [] } });
    if (path === "/flujos/") return route.fulfill({ json: lista(opciones.flujos || []) });
    if (path === "/mis-tareas/") return route.fulfill({ json: opciones.misTareas || { iniciar: [], tareas: [], filas: [], esperando: [], puestos: [] } });
    if (path === "/ciudadanos/configuracion-cobertura/") {
      if (estado.configuracionError) return route.fulfill({ status: 503, json: { detail: "Configuración temporalmente no disponible" } });
      return route.fulfill({ json: { institucion: Number(url.searchParams.get("institucion")), habilitada: opciones.habilitada !== false } });
    }
    if (path === "/ciudadanos/") {
      if (opciones.interceptarLista && await opciones.interceptarLista({ route, url })) return;
      if (estado.errorBusqueda && url.searchParams.has("search")) return route.fulfill({ status: 503, json: { detail: "Búsqueda no disponible" } });
      const resultados = estado.pacientes.filter((c) => c.institucion === Number(url.searchParams.get("institucion")) && (!url.searchParams.get("search") || `${c.nombre} ${c.apellido} ${c.documento}`.toLowerCase().includes(url.searchParams.get("search").toLowerCase())));
      return route.fulfill({ json: lista(resultados) });
    }
    if (/^\/ciudadanos\/\d+\/$/.test(path)) {
      const encontrado = estado.pacientes.find((c) => c.id === Number(path.split("/")[2]) && c.institucion === Number(url.searchParams.get("institucion")));
      return route.fulfill(encontrado ? { json: encontrado } : { status: 404, json: { detail: "Paciente no encontrado en este hospital" } });
    }
    return route.fulfill({ json: lista([]) });
  });
  return { estado, escrituras, lecturas };
}

test("Admisión ve afiliaciones actuales múltiples y legado separado sin acceder a historia clínica", async ({ page }, testInfo) => {
  const segunda = { ...afiliacion, id: 11, financiador_id: 6, financiador_nombre: "Obra Social Vigente", plan_nombre: "Plan Integral", numero: "000090" };
  const { lecturas, escrituras } = await preparar(page, { pacientes: [paciente({ cobertura_administrativa: cobertura([afiliacion, segunda]) })] });
  await page.goto("/pacientes/7");
  const resumen = page.getByRole("region", { name: "Cobertura administrativa" });
  await expect(resumen.getByText("Varias afiliaciones vigentes", { exact: true })).toBeVisible();
  await expect(resumen.getByText("Mutual Actual · Plan Familiar", { exact: true })).toBeVisible();
  await expect(resumen.getByText("Obra Social Vigente · Plan Integral", { exact: true })).toBeVisible();
  await expect(resumen.getByText("000071", { exact: true })).toBeVisible();
  await expect(resumen.getByText(/Vigente desde 01\/09\/2026/)).toHaveCount(2);
  await expect(resumen.getByText("Cobertura declarada (dato anterior, sin verificar)")).toBeVisible();
  await expect(resumen.getByText(/La afiliación de cada caso se elige al ingresar; no autoriza cargos/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Abrir historia" })).toHaveCount(0);
  expect(lecturas.some((p) => /historias-clinicas|\/cobertura\//.test(p))).toBe(false);
  expect(escrituras).toHaveLength(0);
  await page.screenshot({ path: testInfo.outputPath("cobertura-administrativa-escritorio.png"), fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.reload();
  await expect(resumen).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await resumen.screenshot({ path: testInfo.outputPath("cobertura-administrativa-movil.png") });
});

test("listado y buscador común muestran la afiliación vigente y nada del texto libre eliminado (#13)", async ({ page }) => {
  await preparar(page, { pacientes: [paciente(), paciente({ id: 8, nombre: "Beatriz", cobertura_administrativa: undefined })] });
  await page.goto("/pacientes");
  await expect(page.getByRole("cell", { name: "Mutual Actual · Plan Familiar", exact: true })).toBeVisible();
  await expect(page.getByText(/^Declarada:/)).toHaveCount(0);
  await page.getByRole("combobox", { name: "Buscar paciente por nombre o documento", exact: true }).fill("Beatriz");
  await page.getByRole("listbox").getByText("Beatriz de Prueba", { exact: true }).click();
  await expect(page.getByRole("region", { name: "Cobertura administrativa" })).toContainText("Sin verificación de afiliación");
});

test("el alta del padrón copia documento o nombre de la búsqueda y enfoca el campo correcto", async ({ page }) => {
  await preparar(page);
  await page.goto("/pacientes");

  for (const [texto, nombre, apellido, documento, foco] of [
    ["30.123.456", "", "", "30.123.456", "Documento"],
    ["30123456", "", "", "30123456", "Documento"],
    ["FIC000123", "", "", "FIC000123", "Documento"],
    ["Pérez", "Pérez", "", "", "Nombre *"],
    ["Juan Pérez", "Juan", "Pérez", "", "Nombre *"],
  ]) {
    await page.getByRole("searchbox", { name: "Buscar paciente" }).fill(texto);
    await expect(page.getByText("Ningún paciente coincide")).toBeVisible();
    await page.getByRole("button", { name: "+ Registrar paciente" }).click();
    await expect(page.getByLabel("Nombre *")).toHaveValue(nombre);
    await expect(page.getByLabel("Apellido")).toHaveValue(apellido);
    await expect(page.getByLabel("Documento (opcional para NN)")).toHaveValue(documento);
    await expect(page.getByLabel(foco === "Documento" ? "Documento (opcional para NN)" : foco)).toBeFocused();
    await page.getByRole("button", { name: "Cancelar" }).click();
  }

  await page.getByRole("searchbox", { name: "Buscar paciente" }).fill("");
  await page.getByRole("button", { name: "+ Registrar paciente" }).click();
  await expect(page.getByLabel("Nombre *")).toHaveValue("");
  await expect(page.getByLabel("Documento (opcional para NN)")).toHaveValue("");
});

test("el padrón encuentra un DNI guardado sin puntos al buscarlo con puntos", async ({ page }) => {
  const { lecturas } = await preparar(page, { pacientes: [paciente({ documento: "30123456" })] });
  await page.goto("/pacientes");
  await page.getByRole("searchbox", { name: "Buscar paciente" }).fill("30.123.456");
  await expect.poll(() => lecturas.some((ruta) => ruta.startsWith("/ciudadanos/") && ruta.includes("search=30123456"))).toBe(true);
  await expect(page.getByRole("row", { name: /Ana de Prueba/ })).toBeVisible();
});

test("un caso nuevo precarga el DNI en Documento, sin crear otro paciente", async ({ page }) => {
  const { escrituras, lecturas } = await preparar(page, {
    pacientes: [],
    capacidades: ["padron_admision", "casos_operar"],
    flujos: [{ id: 3, titulo: "Guardia", institucion: 1, origen_inicio: "manual", versiones: [{ id: 5, estado: "publicada", etiqueta: "v1" }] }],
  });
  await page.goto("/bandeja");
  await page.getByRole("button", { name: "Nuevo caso", exact: true }).click();
  const modal = page.getByRole("dialog", { name: "Nuevo caso" });
  await modal.getByRole("searchbox", { name: "Buscar paciente" }).fill("30.123.456");
  await expect(modal.getByText("Sin coincidencias para «30.123.456»")).toBeVisible();
  await modal.getByRole("button", { name: "+ Crear nuevo" }).click();
  await expect(modal.getByLabel("Nombre *")).toHaveValue("");
  await expect(modal.getByLabel("Documento")).toHaveValue("30.123.456");
  await expect(modal.getByLabel("Documento")).toBeFocused();
  expect(lecturas.some((ruta) => ruta.startsWith("/ciudadanos/") && ruta.includes("search=30123456"))).toBe(true);
  expect(escrituras).toHaveLength(0);
});

test("ingresar paciente a guardia precarga el DNI en Documento", async ({ page }) => {
  const { escrituras } = await preparar(page, {
    pacientes: [],
    capacidades: ["padron_admision", "casos_operar"],
    misTareas: { iniciar: [{ version_id: 5, flujo_titulo: "Guardia", area_nombre: "Guardia", paso: "Ingreso" }] },
  });
  await page.goto("/directorio");
  await page.getByRole("button", { name: "Ingresar paciente" }).click();
  const modal = page.getByRole("dialog", { name: "Ingresar paciente · Guardia" });
  await modal.getByRole("searchbox", { name: "Buscar paciente" }).fill("30.123.456");
  await expect(modal.getByText("Sin coincidencias para «30.123.456»")).toBeVisible();
  await modal.getByRole("button", { name: "+ Crear nuevo" }).click();
  await expect(modal.getByLabel("Nombre *")).toHaveValue("");
  await expect(modal.getByLabel("Documento")).toHaveValue("30.123.456");
  await expect(modal.getByLabel("Documento")).toBeFocused();
  expect(escrituras).toHaveLength(0);
});

test("el alta única de pacientes precarga el documento buscado", async ({ page }) => {
  await preparar(page, { capacidades: ["padron_admision", "historia_clinica"] });
  await page.goto("/pacientes");
  await page.getByRole("searchbox", { name: "Buscar paciente" }).fill("30.123.456");
  await page.getByRole("button", { name: "+ Registrar paciente" }).click();
  await expect(page.getByLabel("Nombre *")).toHaveValue("");
  await expect(page.getByLabel("Documento (opcional para NN)")).toHaveValue("30.123.456");
});

test("alta habilitada omite el texto de obra social y conserva los datos personales", async ({ page }) => {
  const { escrituras } = await preparar(page);
  await page.goto("/pacientes?nuevo=1");
  await page.getByLabel("Nombre *", { exact: true }).fill("Paciente Nuevo");
  await expect(page.getByText(/Las declaraciones nuevas se registran en la cobertura del caso/)).toBeVisible();
  await expect(page.getByLabel("Cobertura declarada (sin verificar)")).toHaveCount(0);
  await page.getByRole("button", { name: "Registrar paciente" }).click();
  await expect(page).toHaveURL(/\/pacientes\/99$/);
  expect(escrituras[0].body).toMatchObject({ institucion: 1, nombre: "Paciente Nuevo" });
  expect(escrituras[0].body).not.toHaveProperty("obra_social");
});

test("hospital no habilitado no ofrece cargar texto de obra social (#13)", async ({ page }) => {
  const { escrituras } = await preparar(page, { habilitada: false });
  await page.goto("/pacientes?nuevo=1");
  await page.getByLabel("Nombre *", { exact: true }).fill("Nuevo Sin Texto");
  await expect(page.getByLabel("Financiador (opcional)")).toHaveCount(0);
  await page.getByRole("button", { name: "Registrar paciente" }).click();
  await expect(page).toHaveURL(/\/pacientes\/99$/);
  expect(escrituras[0].body).not.toHaveProperty("obra_social");
  await expect(page.getByRole("region", { name: "Cobertura administrativa" })).toContainText("Cobertura estructurada no habilitada en este hospital");
});

test("editar datos no envía ni muestra texto de obra social (#13)", async ({ page }) => {
  const { escrituras } = await preparar(page);
  await page.goto("/pacientes/7");
  await page.getByRole("button", { name: "Editar datos", exact: true }).click();
  await expect(page.getByLabel("Cobertura declarada (sin verificar)")).toHaveCount(0);
  await page.getByLabel("Domicilio", { exact: true }).fill("Calle de prueba 123");
  await page.getByRole("button", { name: "Guardar", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Datos actualizados");
  expect(escrituras[0].body).toMatchObject({ domicilio: "Calle de prueba 123" });
  expect(escrituras[0].body).not.toHaveProperty("obra_social");
});

test("editar en un hospital no habilitado tampoco ofrece el texto de obra social (#13)", async ({ page }) => {
  const { escrituras } = await preparar(page, { habilitada: false, pacientes: [paciente({ cobertura_administrativa: { habilitada: false, estado: "no_habilitada", afiliaciones: [] } })] });
  await page.goto("/pacientes/7");
  await page.getByRole("button", { name: "Editar datos", exact: true }).click();
  await expect(page.getByLabel("Cobertura declarada (sin verificar)")).toHaveCount(0);
  await page.getByLabel("Domicilio", { exact: true }).fill("Otra calle 45");
  await page.getByRole("button", { name: "Guardar", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Datos actualizados");
  expect(escrituras[0].body).not.toHaveProperty("obra_social");
});

test("un error de configuración se muestra, bloquea el alta y permite reintentar", async ({ page }) => {
  const { estado, escrituras } = await preparar(page, { configuracionError: true });
  await page.goto("/pacientes?nuevo=1");
  await page.getByLabel("Nombre *", { exact: true }).fill("Paciente Seguro");
  await expect(page.getByRole("alert")).toContainText("No se pudo consultar la configuración de cobertura");
  await expect(page.getByRole("button", { name: "Registrar paciente" })).toBeDisabled();
  expect(escrituras).toHaveLength(0);
  estado.configuracionError = false;
  await page.getByRole("button", { name: "Reintentar", exact: true }).click();
  await expect(page.getByRole("button", { name: "Registrar paciente" })).toBeEnabled();
});

test("cambiar de hospital consulta su configuración y descarta el formulario anterior", async ({ page }) => {
  const { estado, lecturas, escrituras } = await preparar(page);
  await page.goto("/pacientes?nuevo=1");
  await page.getByLabel("Nombre *", { exact: true }).fill("Nombre del hospital anterior");
  await expect(page.getByRole("button", { name: "Registrar paciente" })).toBeEnabled();
  await page.getByRole("button", { name: "Cancelar", exact: true }).click();
  await page.getByRole("button", { name: /Hospital Central Hospital$/ }).click();
  await page.getByRole("button", { name: "Hospital Norte Hospital", exact: true }).click();
  estado.configuracionError = true;
  await page.getByRole("link", { name: "Pacientes", exact: true }).click();
  await page.getByRole("button", { name: "+ Registrar paciente", exact: true }).click();
  await expect(page.getByLabel("Nombre *", { exact: true })).toHaveValue("");
  await page.getByLabel("Nombre *", { exact: true }).fill("Paciente del nuevo hospital");
  await expect(page.getByRole("alert")).toContainText("No se pudo consultar la configuración de cobertura");
  await expect(page.getByRole("button", { name: "Registrar paciente" })).toBeDisabled();
  expect(lecturas).toContain("/ciudadanos/configuracion-cobertura/?institucion=2");
  expect(escrituras).toHaveLength(0);
});

test("el buscador descarta la respuesta tardía del hospital anterior y muestra errores del nuevo", async ({ page }) => {
  let liberarAnterior;
  const esperaAnterior = new Promise((resolve) => { liberarAnterior = resolve; });
  let pidioAnterior = false;
  const { estado } = await preparar(page, {
    interceptarLista: async ({ route, url }) => {
      if (url.searchParams.get("institucion") === "1" && url.searchParams.get("search") === "Ana") {
        pidioAnterior = true;
        await esperaAnterior;
        await route.fulfill({ json: lista([paciente()]) });
        return true;
      }
      return false;
    },
  });
  await page.goto("/pacientes");
  await page.getByRole("combobox", { name: "Buscar paciente por nombre o documento", exact: true }).fill("Ana");
  await expect.poll(() => pidioAnterior).toBe(true);
  await page.getByRole("combobox", { name: "Buscar paciente por nombre o documento", exact: true }).press("Escape");
  await page.getByRole("button", { name: /Hospital Central Hospital$/ }).click();
  await page.getByRole("button", { name: "Hospital Norte Hospital", exact: true }).click();
  await expect(page).toHaveURL(/\/inicio$/);
  estado.errorBusqueda = true;
  await page.getByRole("combobox", { name: "Buscar paciente por nombre o documento", exact: true }).fill("Ana nueva");
  await expect(page.getByRole("listbox").getByRole("alert")).toContainText("No se pudo buscar al paciente");
  liberarAnterior();
  await expect(page.getByRole("listbox")).not.toContainText("Mutual Actual");
  estado.errorBusqueda = false;
  await page.getByRole("button", { name: "Reintentar", exact: true }).click();
  await expect(page.getByRole("listbox")).toContainText("Sin pacientes");
});
