import { expect, test } from "@playwright/test";
import { elegirOpcion, valorDe } from "./helpers/combobox";

const ruta = "/e2e/fixtures/padron-tabla.html";
// El panel abre con todos los grupos plegados: se despliega el que se usa.
const grupo = (page, nombre) => page.getByRole("button", { name: new RegExp(`^${nombre}`) });
async function abrirFiltros(page, nombre = "Afiliación") {
  await page.getByRole("button", { name: /^Filtros/ }).click();
  await grupo(page, nombre).click();
}
const columna = (page, nombre) => page.getByRole("columnheader", { name: `Ordenar por ${nombre}`, exact: false });

test.beforeEach(async ({ page }) => {
  await page.route("**/__fixture_padron_consulta?**", (route) => route.fulfill({ json: {} }));
});

const financiadoresMock = [
  { id: 21, nombre: "Mutual del Río", tipo: "mutual", rol: "admin" },
  { id: 22, nombre: "Obra Social del Norte", tipo: "obra_social", rol: "admin" },
];
const vistaGuardada = { columnas: ["nombre", "numero", "plan"], filtros: { estado: "todos", plan: "31" } };

async function portalPadronMock(page, { userId = 9, vistas = {}, fallaGuardado = false, filtros = { campos: null, especiales: [] } } = {}) {
  const preferencias = [];
  const escrituras = [];
  const consultas = [];
  await page.addInitScript(() => {
    sessionStorage.setItem("salud.access", "token-ficticio-vista");
    sessionStorage.setItem("salud.refresh", "refresh-ficticio-vista");
  });
  await page.route((url) => url.pathname.startsWith("/api/"), async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    const path = url.pathname.replace(/^\/api/, "");
    if (path === "/usuarios/me/") return route.fulfill({ json: {
      id: userId, email: "vista@example.test", nombre_completo: "Persona de prueba", is_superuser: false,
      capacidades_por_institucion: {}, roles_por_institucion: {}, financiadores: financiadoresMock,
    } });
    if (path === "/financiadores/") return route.fulfill({ json: { count: 2, next: null, previous: null, results: financiadoresMock } });
    const match = path.match(/^\/financiadores\/(\d+)\/(.+)\/$/);
    if (!match) return route.fulfill({ status: 404, json: { detail: `Ruta inesperada: ${path}` } });
    const [, id, recurso] = match;
    if (recurso === "padron/vista" && req.method() === "GET") {
      preferencias.push({ userId, financiador: id });
      return route.fulfill({ json: vistas[`${userId}:${id}`] || null });
    }
    if (recurso === "padron/vista" && req.method() === "PUT") {
      const body = req.postDataJSON();
      escrituras.push({ userId, financiador: id, body });
      return fallaGuardado
        ? route.fulfill({ status: 500, json: { detail: "Falla simulada" } })
        : route.fulfill({ json: body });
    }
    if (recurso === "padron/filtros") return route.fulfill({ json: filtros });
    if (recurso === "planes") return route.fulfill({ json: { count: 1, next: null, previous: null, results: [{ id: 31, nombre: "Plan Río", codigo: "BAS", activo: true }] } });
    if (recurso === "catalogo") return route.fulfill({ json: { count: 0, next: null, previous: null, results: [] } });
    if (recurso === "resumen") return route.fulfill({ json: { discrepancias: 0 } });
    if (recurso === "padron") {
      consultas.push({ financiador: id, query: Object.fromEntries(url.searchParams) });
      return route.fulfill({ json: { count: 1, next: null, previous: null, results: [{ id: 45, numero: "00025", documento: "00123456", nombre: "Persona Ficticia", plan: 31, plan_nombre: "Plan Río", desde: "2026-01-01", vigente: true, derecho: "vigentes" }] } });
    }
    return route.fulfill({ json: { count: 0, next: null, previous: null, results: [] } });
  });
  return { preferencias, escrituras, consultas };
}

test("filtros: la lista configurada agrega campos especiales y los filtros ocultos siguen aplicándose", async ({ page }) => {
  const { consultas } = await portalPadronMock(page, { filtros: {
    campos: ["localidad", "categoria_ostel"],
    especiales: [{ key: "categoria_ostel", label: "Categoría OSTEL", type: "choice", options: { activo: "Activo", pasivo: "Pasivo" } }],
  } });
  await page.goto("/financiadores/padron?financiador=21&flt_estado_administrativo=activo");
  await page.getByRole("button", { name: /^Filtros/ }).click();
  await expect(grupo(page, "Domicilio")).toBeVisible();
  await expect(grupo(page, "Identidad")).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Régimen y trabajo/ })).toBeVisible();
  await page.getByRole("button", { name: /^Régimen y trabajo/ }).click();
  await elegirOpcion(page.getByRole("combobox", { name: "Filtrar Categoría OSTEL" }), { label: "Pasivo" });
  await expect(page.getByRole("button", { name: /Quitar filtro Categoría OSTEL: Pasivo/ })).toBeVisible();
  await expect.poll(() => consultas.at(-1)?.query.flt_categoria_ostel).toBe("pasivo");
  await expect.poll(() => consultas.at(-1)?.query.flt_estado_administrativo).toBe("activo");
});

test("vista: la URL explícita domina y el guardado por teclado persiste sólo columnas y filtros", async ({ page }) => {
  const { preferencias, escrituras } = await portalPadronMock(page);
  await page.goto("/financiadores/padron?financiador=21&estado=todos&search=ana&page=3&ordering=-numero&columnas=nombre%2Cnumero%2Cplan");
  await expect(page.getByRole("button", { name: "Guardar vista" })).toBeVisible();
  await expect.poll(() => preferencias.length).toBe(0);
  const guardar = page.getByRole("button", { name: "Guardar vista" });
  await guardar.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("status").filter({ hasText: "Vista guardada." })).toBeVisible();
  expect(escrituras).toEqual([{ userId: 9, financiador: "21", body: {
    columnas: ["nombre", "numero", "plan"], filtros: { estado: "todos" },
  } }]);
  expect(escrituras[0].body).not.toHaveProperty("search");
  expect(escrituras[0].body).not.toHaveProperty("page");
  expect(escrituras[0].body).not.toHaveProperty("ordering");
});

test("vista: la entrada nueva hidrata antes de consultar y cambiar filtros no auto-guarda ni repite GET al volver", async ({ page }) => {
  const { preferencias, escrituras, consultas } = await portalPadronMock(page, { vistas: { "9:21": vistaGuardada } });
  await page.goto("/financiadores/padron?financiador=21");
  await expect(page).toHaveURL(/columnas=nombre%2Cnumero%2Cplan/);
  await expect.poll(() => consultas.length).toBeGreaterThan(0);
  expect(consultas[0].query).toMatchObject({ estado: "todos", plan: "31", columnas: "nombre,numero,plan" });
  expect(preferencias).toHaveLength(1);

  await elegirOpcion(page.getByRole("combobox", { name: "Estado", exact: true }), { label: "Sólo registro administrativo" });
  await page.goBack();
  await expect.poll(() => escrituras.length).toBe(0);
  await expect.poll(() => preferencias.length).toBe(1);
});

test("vista: un borrador de búsqueda prevalece aunque la vista guardada llegue antes del debounce", async ({ page }) => {
  const { consultas, escrituras } = await portalPadronMock(page);
  const rutaVista = "**/api/financiadores/21/padron/vista/";
  let responderVista;
  const liberarVista = new Promise((resolve) => { responderVista = resolve; });
  await page.route(rutaVista, async (route) => {
    await liberarVista;
    await route.fulfill({ json: { ...vistaGuardada, filtros: { estado: "todos", flt_localidad: "Ciudad guardada" } } });
  });
  const inicio = new Date("2026-10-01T12:00:00Z");
  await page.clock.install({ time: inicio });
  const pedidoVista = page.waitForRequest(rutaVista);
  await page.goto("/financiadores/padron?financiador=21");
  await pedidoVista;
  await page.clock.pauseAt(new Date(inicio.getTime() + 60_000));
  const buscar = page.getByRole("searchbox", { name: "Buscar por afiliado, documento o nombre", exact: true });
  await buscar.fill("Búsqueda propia");
  await expect(page.getByText("Aplicando filtros…")).toBeVisible();
  expect(new URL(page.url()).searchParams.has("search")).toBe(false);

  const respuestaVista = page.waitForResponse(rutaVista);
  responderVista();
  await respuestaVista;
  await page.clock.resume();
  await expect.poll(() => consultas.at(-1)?.query.search).toBe("Búsqueda propia");
  await expect(buscar).toHaveValue("Búsqueda propia");
  const rutaAplicada = new URL(page.url()).searchParams;
  expect(rutaAplicada.get("search")).toBe("Búsqueda propia");
  expect(rutaAplicada.has("estado")).toBe(false);
  expect(rutaAplicada.has("flt_localidad")).toBe(false);
  expect(rutaAplicada.has("columnas")).toBe(false);
  expect(consultas.at(-1).query).toMatchObject({ estado: "vigentes" });
  expect(escrituras).toHaveLength(0);
});

test("vista: otra cuenta o financiador sin preferencia conserva defaults; un PUT fallido se anuncia", async ({ page }) => {
  const first = await portalPadronMock(page, { userId: 10, vistas: { "10:21": vistaGuardada }, fallaGuardado: true });
  await page.goto("/financiadores/padron?financiador=21");
  await expect(page).toHaveURL(/columnas=nombre%2Cnumero%2Cplan/);
  await page.getByRole("button", { name: "Guardar vista" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("alert").filter({ hasText: "No se pudo guardar la vista" })).toBeVisible();

  await page.goto("/financiadores/padron?financiador=22");
  await expect.poll(() => first.preferencias.filter((x) => x.financiador === "22").length).toBe(1);
  await expect(page).not.toHaveURL(/columnas=nombre%2Cnumero%2Cplan/);
  expect(first.escrituras).toHaveLength(1);

  const otraCuenta = await page.context().newPage();
  const second = await portalPadronMock(otraCuenta, { userId: 11 });
  await otraCuenta.goto("/financiadores/padron?financiador=21");
  await expect.poll(() => second.preferencias.length).toBe(1);
  await expect(otraCuenta).not.toHaveURL(/columnas=nombre%2Cnumero%2Cplan/);
  expect(second.escrituras).toHaveLength(0);
  await otraCuenta.close();
});

test("vista: toolbar wraps at 320px without horizontal page overflow", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await portalPadronMock(page);
  await page.goto("/financiadores/padron?financiador=21&estado=todos");
  await expect(page.getByRole("button", { name: "Guardar vista" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("toolbar del padrón agrupa acciones al envolver y mantiene Compacta accesible en móvil", async ({ page }) => {
  await portalPadronMock(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/financiadores/padron?financiador=21&estado=todos&flt_localidad=Rosario&columnas=nombre%2Cnumero%2Cplan");
  const boton = (name) => page.getByRole("button", { name: new RegExp(`^${name}`) });
  const controles = [page.getByRole("searchbox", { name: "Buscar por afiliado, documento o nombre" }), page.getByRole("combobox", { name: "Estado" }), page.getByRole("combobox", { name: "Plan" }), boton("Filtros"), boton("Columnas visibles"), boton("Guardar vista"), boton("Exportar"), boton("Compacta")];
  for (const control of controles) await expect(control).toBeVisible();
  await expect(page.getByRole("button", { name: "Quitar filtro Localidad: «Rosario»" })).toBeVisible();
  const centro = async (locator) => locator.evaluate((el) => {
    const r = el.getBoundingClientRect(); return { x: r.x, y: r.y, width: r.width, height: r.height };
  });
  const desktop = await Promise.all(controles.map(centro));
  const centros = desktop.map((r) => r.y + r.height / 2);
  expect(Math.max(...centros) - Math.min(...centros)).toBeLessThan(4);

  await page.setViewportSize({ width: 1360, height: 900 });
  await boton("Filtros").click();
  await expect.poll(async () => {
    const filters = await Promise.all(controles.slice(0, 4).map(centro));
    const actions = await Promise.all(controles.slice(4).map(centro));
    const filtersTop = Math.min(...filters.map((r) => r.y));
    const filtersBottom = Math.max(...filters.map((r) => r.y + r.height));
    const filtersOneRow = Math.max(...filters.map((r) => r.y + r.height / 2)) - Math.min(...filters.map((r) => r.y + r.height / 2)) < 4;
    const actionsOneRow = Math.max(...actions.map((r) => r.y + r.height / 2)) - Math.min(...actions.map((r) => r.y + r.height / 2)) < 4;
    return filtersOneRow && actionsOneRow && Math.min(...actions.map((r) => r.y)) > filtersBottom + 4 && Math.abs(actions[0].x - filters[0].x) < 8 && filtersTop >= 0;
  }).toBe(true);
  await boton("Filtros").click();
  await expect(boton("Filtros")).toHaveAttribute("aria-expanded", "false");

  await page.setViewportSize({ width: 390, height: 844 });
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  const compacta = boton("Compacta");
  const accionesMovil = controles.slice(4, 7).concat(boton("Compacta"));
  for (const control of accionesMovil) {
    const rect = await centro(control);
    expect(rect.x).toBeGreaterThanOrEqual(0);
    expect(rect.x + rect.width).toBeLessThanOrEqual(390);
  }
  await compacta.focus();
  await page.keyboard.press("Enter");
  await expect(boton("Cómoda")).toBeVisible();
  await expect(boton("Guardar vista")).toBeVisible();
  for (const control of controles.slice(4, 7).concat(boton("Cómoda"))) {
    const rect = await centro(control);
    expect(rect.x).toBeGreaterThanOrEqual(0);
    expect(rect.x + rect.width).toBeLessThanOrEqual(390);
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test("columnas por teclado, reload y restaurar conservan identidad y acciones", async ({ page }) => {
  await page.goto(`${ruta}?financiador=21&page=2`);
  const columnas = page.getByRole("button", { name: "Columnas visibles" });
  await expect(columnas).toContainText("10");
  await columnas.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("searchbox", { name: "Buscar columna" })).toBeFocused();
  await expect(page.getByRole("checkbox", { name: "Afiliado", exact: true })).toBeDisabled();
  await expect(page.getByRole("checkbox", { name: "N.º de afiliado", exact: true })).toBeDisabled();
  const localidad = page.getByRole("checkbox", { name: "Localidad", exact: true });
  await localidad.focus();
  await page.keyboard.press("Space");
  await expect(columna(page, "Localidad")).toBeVisible();
  await expect(page).toHaveURL(/columnas=/);
  await page.reload();
  await expect(columna(page, "Localidad")).toBeVisible();
  await expect(columnas).toContainText("11");
  await columnas.click();
  await page.getByRole("checkbox", { name: "Plan registrado", exact: true }).uncheck();
  await expect(columna(page, "Plan")).toHaveCount(0);
  await expect(page.getByRole("columnheader", { name: "Acciones", exact: true })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(columnas).toBeFocused();
  await page.getByRole("button", { name: "Editar Afiliado Ficticio A" }).click();
  await expect(page.getByLabel("Acción realizada")).toHaveText("Editar 1");
  await columnas.click();
  await page.getByRole("button", { name: "Restaurar columnas" }).click();
  await expect(columna(page, "Localidad")).toHaveCount(0);
  await expect(columna(page, "Plan")).toBeVisible();
  await expect(page).toHaveURL(/page=2/);
});

test("reordenar columnas por teclado conserva foco y URL, con nombre fijado primero", async ({ page }) => {
  await page.goto(`${ruta}?columnas=nombre,numero,localidad,plan`);
  await page.getByRole("button", { name: "Columnas visibles" }).click();
  await page.getByText("Orden visible", { exact: true }).click();
  const mover = page.getByRole("button", { name: "Mover Plan registrado hacia arriba" });
  await mover.focus();
  await page.keyboard.press("Space");
  await expect(mover).toBeFocused();
  await expect(page).toHaveURL(/columnas=nombre%2Cnumero%2Cplan%2Clocalidad/);
  const encabezados = await page.getByRole("columnheader").allTextContents();
  expect(encabezados.slice(0, 4)).toEqual(["Afiliado", "N.º de afiliado", "Plan registrado", "Localidad"]);
});

test("orden asc/desc y filtros se comunican al servidor, página1 en URL", async ({ page }) => {
  await page.goto(`${ruta}?financiador=21&page=3&padron_page=3&ordering=numero`);
  await page.getByRole("button", { name: "Ordenar por Afiliado", exact: true }).focus();
  await page.keyboard.press("Enter");
  await expect(columna(page, "Afiliado")).toHaveAttribute("aria-sort", "ascending");
  await expect(page.getByLabel("Consulta aplicada")).toContainText("ordering=nombre");
  expect(new URL(page.url()).searchParams.has("page")).toBe(false);
  expect(new URL(page.url()).searchParams.has("padron_page")).toBe(false);
  await page.getByRole("button", { name: "Ordenar por Afiliado (ascendente)" }).click();
  await expect(columna(page, "Afiliado")).toHaveAttribute("aria-sort", "descending");
  await page.getByRole("button", { name: "Página siguiente" }).click();
  await expect(page).toHaveURL(/page=2/);
  await abrirFiltros(page);
  await page.getByLabel("Filtrar Afiliado", { exact: true }).fill("Zeta");
  await expect(page.getByLabel("Consulta aplicada")).toContainText("flt_nombre=Zeta");
  expect(new URL(page.url()).searchParams.has("page")).toBe(false);
  // No filtra las filas ya cargadas: Portal hará otra consulta al backend.
  await expect(page.getByRole("link", { name: "Afiliado Ficticio A" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: "Quitar filtro Afiliado: «Zeta»" })).toBeVisible();
  await abrirFiltros(page);
  await expect(page.getByLabel("Filtrar Afiliado", { exact: true })).toHaveValue("Zeta");
  await expect(columna(page, "Afiliado")).toHaveAttribute("aria-sort", "descending");
});

test("filtros de columna oculta se ven como chips y se pueden limpiar", async ({ page }) => {
  await page.goto(`${ruta}?page=3&flt_localidad=Río&flt_regimen=dependencia`);
  await expect(page.getByRole("button", { name: /^Filtros/ })).toContainText("2");
  await page.getByRole("button", { name: "Quitar filtro Régimen: Relación de dependencia" }).click();
  expect(new URL(page.url()).searchParams.has("flt_regimen")).toBe(false);
  // La columna no se ve, pero su filtro sigue en el panel.
  await abrirFiltros(page, "Domicilio");
  await expect(page.getByLabel("Filtrar Localidad", { exact: true })).toHaveValue("Río");
  await page.getByLabel("Filtrar Localidad", { exact: true }).fill("");
  await expect.poll(() => new URL(page.url()).searchParams.has("flt_localidad")).toBe(false);
  await expect(page.getByRole("button", { name: /^Quitar filtro/ })).toHaveCount(0);
});

test("filtrar no depende de las columnas visibles; buscar un dato y Escape", async ({ page }) => {
  await page.goto(`${ruta}?columnas=nombre,numero`);
  await abrirFiltros(page);
  await page.getByRole("searchbox", { name: "Buscar filtro" }).fill("nacimiento");
  await page.getByLabel("Fecha de nacimiento desde", { exact: true }).fill("2000-01-01");
  await expect(page.getByLabel("Consulta aplicada")).toContainText("flt_fecha_nacimiento_desde=2000-01-01");
  expect(new URL(page.url()).searchParams.get("columnas")).toBe("nombre,numero");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: "Filtros del padrón" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^Filtros/ })).toBeFocused();
  await page.getByRole("button", { name: "Limpiar todo" }).click();
  expect(new URL(page.url()).searchParams.has("flt_fecha_nacimiento_desde")).toBe(false);
});

test("Estado global único respeta aliases finalizadas/futuras y los limpia al cambiar", async ({ page }) => {
  for (const derecho of ["finalizadas", "futuras"]) {
    await page.goto(`${ruta}?flt_derecho=${derecho}`);
    await expect.poll(() => valorDe(page.getByRole("combobox", { name: "Estado global" }))).toBe(derecho);
    const query = new URLSearchParams(await page.getByLabel("Consulta aplicada").textContent());
    expect(query.get("estado")).toBeNull();
    expect(query.get("flt_derecho")).toBe(derecho);
    await expect(page.getByRole("combobox", { name: "Filtrar Estado", exact: true })).toHaveCount(0);
    await elegirOpcion(page.getByRole("combobox", { name: "Estado global" }), "vigentes");
    await expect.poll(() => new URL(page.url()).searchParams.has("flt_derecho")).toBe(false);
    await expect(page.getByLabel("Consulta aplicada")).toContainText("estado=vigentes");
  }
});

test("ocho letras rápidas producen un GET aplicado y replace, export pendiente", async ({ page }) => {
  await page.clock.install();
  const pedidos = [];
  page.on("request", (r) => { if (r.url().includes("/__fixture_padron_consulta?")) pedidos.push(r); });
  await page.goto(ruta);
  await expect.poll(() => pedidos.length).toBe(1);
  const historial = await page.evaluate(() => history.length);
  await abrirFiltros(page);
  const campo = page.getByLabel("Filtrar Afiliado", { exact: true });
  await campo.pressSequentially("Gonzalez");
  await expect(campo).toHaveValue("Gonzalez");
  await expect(page.getByRole("button", { name: "Exportar ficticio" })).toBeDisabled();
  await expect(page.getByRole("status").filter({ hasText: "Aplicando filtros" })).toBeVisible();
  expect(pedidos).toHaveLength(1);
  await page.clock.runFor(300);
  await expect.poll(() => pedidos.length).toBe(2);
  expect(pedidos.at(-1).method()).toBe("GET");
  expect(new URL(pedidos.at(-1).url()).searchParams.get("flt_nombre")).toBe("Gonzalez");
  await expect(page.getByRole("button", { name: "Exportar ficticio" })).toBeEnabled();
  expect(await page.evaluate(() => history.length)).toBe(historial);
  await expect(page.getByLabel("Notificaciones pendientes")).toHaveText("3");
});

test("borrador conserva orden y otro select cambiados mientras espera", async ({ page }) => {
  await page.clock.install();
  await page.goto(`${ruta}?financiador=21&page=3`);
  await abrirFiltros(page);
  await page.getByLabel("Filtrar Afiliado", { exact: true }).fill("Alfa");
  await page.getByRole("button", { name: "Ordenar por Afiliado", exact: true }).click();
  await page.getByRole("button", { name: "Régimen y trabajo", exact: true }).click();
  await elegirOpcion(page.getByRole("combobox", { name: "Régimen", exact: true }), "monotributo");
  await expect(page.getByLabel("Filtrar Afiliado", { exact: true })).toHaveValue("Alfa");
  await page.clock.runFor(300);
  await expect(page.getByLabel("Consulta aplicada")).toContainText("flt_nombre=Alfa");
  const query = new URLSearchParams(await page.getByLabel("Consulta aplicada").textContent());
  expect(query.get("ordering")).toBe("nombre");
  expect(query.get("regimen")).toBe("monotributo");
  expect(query.get("page")).toBe("1");
});

test("Back cancela borrador y sincroniza el valor aplicado", async ({ page }) => {
  await page.clock.install();
  await page.goto(`${ruta}?flt_nombre=Previo`);
  await abrirFiltros(page);
  await page.getByRole("button", { name: "Ordenar por Afiliado", exact: true }).click();
  await page.getByLabel("Filtrar Afiliado", { exact: true }).fill("No aplicar");
  await page.goBack();
  await expect(page.getByLabel("Filtrar Afiliado", { exact: true })).toHaveValue("Previo");
  await page.clock.runFor(1000);
  await expect(page.getByLabel("Consulta aplicada")).not.toContainText("No+aplicar");
  await expect(page.getByRole("button", { name: "Exportar ficticio" })).toBeEnabled();
});

test("desmontar o cambiar organización cancela timer y pendientes", async ({ page }) => {
  await page.clock.install();
  for (const accion of ["Mostrar u ocultar tabla", "Cambiar organización"]) {
    await page.goto(`${ruta}?financiador=21`);
    await abrirFiltros(page);
    await page.getByLabel("Filtrar Afiliado", { exact: true }).fill("No aplicar");
    await expect(page.getByRole("button", { name: "Exportar ficticio" })).toBeDisabled();
    await page.getByRole("button", { name: accion, exact: true }).click();
    await page.clock.runFor(1000);
    expect(new URL(page.url()).searchParams.has("flt_nombre")).toBe(false);
    await expect(page.getByRole("button", { name: "Exportar ficticio" })).toBeEnabled();
  }
});

test("texto y número comparten un batch; volver al valor aplicado no consulta", async ({ page }) => {
  await page.clock.install();
  const pedidos = [];
  page.on("request", (r) => { if (r.url().includes("/__fixture_padron_consulta?")) pedidos.push(r); });
  await page.goto(`${ruta}?columnas=nombre,numero,titular`);
  await expect.poll(() => pedidos.length).toBe(1);
  await abrirFiltros(page);
  const nombre = page.getByLabel("Filtrar Afiliado", { exact: true });
  await nombre.fill("Descartar");
  await nombre.fill("");
  await page.clock.runFor(300);
  expect(pedidos).toHaveLength(1);
  await expect(page.getByRole("button", { name: "Exportar ficticio" })).toBeEnabled();
  await nombre.fill("Alfa");
  await page.getByRole("button", { name: "Grupo familiar", exact: true }).click();
  await page.getByRole("spinbutton", { name: "Filtrar ID del titular" }).pressSequentially("12345");
  expect(pedidos).toHaveLength(1);
  await page.clock.runFor(300);
  await expect.poll(() => pedidos.length).toBe(2);
  const query = new URL(pedidos.at(-1).url()).searchParams;
  expect(query.get("flt_titular")).toBe("12345");
  expect(query.get("flt_nombre")).toBe("Alfa");
});

test("fecha y select se aplican inmediatamente sin borrar texto pendiente", async ({ page }) => {
  await page.clock.install();
  await page.goto(`${ruta}?columnas=nombre,numero,fecha_nacimiento`);
  await abrirFiltros(page);
  await page.getByLabel("Filtrar Afiliado", { exact: true }).fill("Alfa");
  await page.getByRole("button", { name: "Identidad", exact: true }).click();
  await page.getByLabel("Fecha de nacimiento desde", { exact: true }).fill("2000-01-01");
  await expect(page.getByLabel("Consulta aplicada")).toContainText("flt_fecha_nacimiento_desde=2000-01-01");
  await expect(page.getByLabel("Consulta aplicada")).not.toContainText("flt_nombre");
  await page.clock.runFor(300);
  await expect(page.getByLabel("Consulta aplicada")).toContainText("flt_nombre=Alfa");
});

test("vacío, carga y error accesible conservan controles y reintento", async ({ page }) => {
  await page.goto(`${ruta}?modo=vacio`);
  await expect(page.getByText("Sin afiliados para estos filtros")).toBeVisible();
  await expect(page.getByRole("button", { name: "Columnas visibles" })).toContainText("10");
  await page.goto(`${ruta}?modo=cargando`);
  await expect(page.getByRole("status", { name: "Cargando…" })).toBeVisible();
  await page.goto(`${ruta}?modo=error`);
  await expect(page.getByRole("alert")).toContainText("Consulta rechazada");
  await page.getByRole("button", { name: "Reintentar" }).click();
  await expect(page.getByRole("link", { name: "Afiliado Ficticio A" })).toBeVisible();
});

test("móvil permite elegir, ordenar y paginar sin scroll global", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(ruta);
  await page.getByRole("button", { name: "Columnas visibles" }).click();
  await page.getByRole("checkbox", { name: "Localidad", exact: true }).check();
  await page.getByRole("button", { name: "Cerrar Columnas visibles" }).click();
  await page.getByRole("button", { name: "Ordenar por Localidad", exact: true }).click();
  await expect(columna(page, "Localidad")).toHaveAttribute("aria-sort", "ascending");
  await page.getByRole("button", { name: "Página siguiente" }).click();
  await expect(page).toHaveURL(/page=2/);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("clic en el texto de una columna la marca sin cerrar el panel", async ({ page }) => {
  await page.goto(`${ruta}?columnas=nombre,numero`);
  await page.getByRole("button", { name: "Columnas visibles" }).click();
  const panel = page.getByRole("dialog", { name: "Columnas visibles" });
  await panel.getByText("Localidad", { exact: true }).click();
  await expect(panel).toBeVisible();
  await expect(panel.getByRole("checkbox", { name: "Localidad", exact: true })).toBeChecked();
  await panel.getByText("Documento", { exact: true }).click();
  await expect(columna(page, "Documento")).toBeVisible();
  await expect(panel).toBeVisible();
});

test("Limpiar todo vuelve al padrón entero y descarta lo que se estaba tipeando", async ({ page }) => {
  await page.clock.install();
  await page.goto(`${ruta}?flt_localidad=Río&search=Ana&plan=3`);
  await abrirFiltros(page);
  await page.getByLabel("Filtrar Afiliado", { exact: true }).fill("Zeta");
  await page.getByRole("button", { name: "Limpiar todo", exact: true }).click();
  await page.clock.runFor(1000);
  const url = new URL(page.url()).searchParams;
  for (const clave of ["flt_localidad", "flt_nombre", "search", "plan"]) expect(url.has(clave)).toBe(false);
  await expect(page.getByRole("searchbox", { name: "Buscar por afiliado, documento o nombre" })).toHaveValue("");
  await expect(page.getByLabel("Filtrar Afiliado", { exact: true })).toHaveValue("");
});

test("quitar un chip descarta el borrador del mismo filtro", async ({ page }) => {
  await page.clock.install();
  await page.goto(`${ruta}?flt_nombre=Previo`);
  await abrirFiltros(page);
  await page.getByLabel("Filtrar Afiliado", { exact: true }).fill("Otro");
  await page.getByRole("button", { name: "Quitar filtro Afiliado: «Previo»" }).click();
  await page.clock.runFor(1000);
  expect(new URL(page.url()).searchParams.has("flt_nombre")).toBe(false);
});

test("cerrar el panel no le saca el foco a lo que se tocó después", async ({ page }) => {
  await page.goto(ruta);
  const filtros = page.getByRole("button", { name: /^Filtros/ });
  await filtros.click();
  await expect(page.getByRole("dialog", { name: "Filtros del padrón" })).toBeVisible();
  await filtros.click();
  const buscar = page.getByRole("searchbox", { name: "Buscar por afiliado, documento o nombre" });
  await buscar.click();
  await expect(page.getByRole("dialog", { name: "Filtros del padrón" })).toHaveCount(0);
  await expect(buscar).toBeFocused();
});

test("el botón de columnas anuncia cuántas hay visibles", async ({ page }) => {
  await page.goto(ruta);
  await expect(page.getByRole("button", { name: /^Columnas visibles/ })).toHaveAccessibleName("Columnas visibles (10)");
});

test("el panel abre plegado y «Sin cargar» filtra datos vacíos", async ({ page }) => {
  await page.goto(`${ruta}?flt_localidad=Río`);
  await page.getByRole("button", { name: /^Filtros/ }).click();
  const panel = page.getByRole("dialog", { name: "Filtros del padrón" });
  // Plegado aunque Domicilio tenga un filtro: el conteo lo avisa.
  for (const g of await panel.getByRole("button", { expanded: true }).all()) throw new Error(`grupo abierto: ${await g.textContent()}`);
  await expect(grupo(page, "Domicilio")).toContainText("1");
  await grupo(page, "Contacto").click();
  await panel.getByRole("checkbox", { name: "Teléfono sin cargar" }).check();
  expect(new URL(page.url()).searchParams.get("flt_telefono_vacio")).toBe("true");
  await expect(page.getByRole("button", { name: "Quitar filtro Teléfono: sin cargar" })).toBeVisible();
  await panel.getByRole("checkbox", { name: "Teléfono sin cargar" }).uncheck();
  expect(new URL(page.url()).searchParams.has("flt_telefono_vacio")).toBe(false);
  await panel.getByRole("button", { name: "Limpiar", exact: true }).click();
  expect(new URL(page.url()).searchParams.has("flt_localidad")).toBe(false);
});
