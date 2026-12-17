import { expect, test } from "@playwright/test";
import { elegirOpcion, opcionesDe } from "./helpers/combobox";

const lista = (results) => ({ count: results.length, next: null, previous: null, results });
const organizaciones = [{ id: 21, nombre: "Mutual del Río", tipo: "mutual", rol: "admin" }, { id: 22, nombre: "Obra Social del Norte", tipo: "obra_social", rol: "admin" }];
const catalogo = [{ id: 3, codigo: "RX", nombre: "Radiografía", categoria: "Imágenes" }];
const actividadBase = { id: 91, fecha: "2026-09-15", hospital: "Hospital Ficticio", nombre: "Ana Ficticia", plan: "Plan Río", prestacion: "Consulta", codigo: "CONS", numero: "00025", documento: "00123456", cantidad: 1, cubiertas: 1, estado: "realizada", discrepancia: false, importe_financiador: "80.00", importe_asignado: "100.00", importe_acuerdos: "20.00", estado_cobro: "resuelta", acceso: "vigente" };
function actividadRespuesta(results = [actividadBase], extra = {}) {
  return {
    ...lista(results),
    resumen: { registros: 3, reservadas: 1, realizadas: 2, liberadas: 0, cantidad_realizada: 2, cubiertas_realizadas: 1, discrepancias: 1, importes_pendientes: 1, importe_asignado: "100.00" },
    opciones: { instituciones: [{ id: 2, nombre: "Hospital Ficticio" }], planes: [{ id: 31, nombre: "Plan Río" }], prestaciones: [{ id: 3, codigo: "CONS", nombre: "Consulta" }] },
    limite_exportacion: 5000,
    generado_en: "2026-09-16T12:00:00Z",
    ...extra,
  };
}

// Actividad: fechas, prestación, búsqueda y discrepancias viven detrás de «Más filtros»;
// el botón suma « (activos)» cuando hay prestación o búsqueda aplicadas.
const masFiltros = (page, activos = false) => page.getByRole("button", { name: activos ? "Más filtros (activos)" : "Más filtros", exact: true });
// Cada registro de actividad abre su detalle en una fila expandible con «Ver».
// La fila de detalle repite el afiliado, así que se distingue por su lista <dl>.
async function detalleActividad(page, nombre, ambito = page) {
  const fila = ambito.getByRole("row").filter({ hasText: nombre });
  await fila.getByRole("button", { name: "Ver", exact: true }).click();
  return fila.filter({ has: page.getByRole("term") });
}
// La celda del plan muestra nombre y código.
const celdaPlan = (page, nombre, codigo) => page.getByRole("cell", { name: `${nombre} Código ${codigo}`, exact: true });

test("actividad aplica filtros en servidor y conserva página, recarga y navegación", async ({ page }) => {
  await escenario(page);
  const consultas = [];
  await page.route("**/api/financiadores/21/actividad/**", (route) => {
    const params = new URL(route.request().url()).searchParams;
    consultas.push(Object.fromEntries(params));
    return route.fulfill({ json: actividadRespuesta([{ ...actividadBase, id: params.get("page") === "2" ? 92 : 91 }], { count: 30, next: params.get("page") === "2" ? null : "?page=2" }) });
  });
  await page.goto("/financiadores/actividad?financiador=21&desde=2026-09-01&hasta=2026-09-30&page=2");
  await expect(page.getByText("30 registros · Página 2 de 3", { exact: true })).toBeVisible();
  await masFiltros(page).click();
  await page.getByLabel("Desde", { exact: true }).fill("2026-08-01");
  await page.getByLabel("Hasta", { exact: true }).fill("2026-08-31");
  await elegirOpcion(page.getByRole("combobox", { name: "Hospital", exact: true }), "2");
  await elegirOpcion(page.getByRole("combobox", { name: "Plan registrado", exact: true }), "31");
  await elegirOpcion(page.getByRole("combobox", { name: "Prestación", exact: true }), "3");
  await elegirOpcion(page.getByRole("combobox", { name: "Estado", exact: true }), "realizada");
  await elegirOpcion(page.getByRole("combobox", { name: "Discrepancias", exact: true }), "true");
  await page.getByLabel("Buscar afiliado o prestación").fill("  00025  ");
  await expect(page.getByRole("button", { name: "Exportar CSV" })).toBeDisabled();
  await page.getByRole("button", { name: "Aplicar filtros" }).click();
  await expect(page.getByText("30 registros · Página 1 de 3", { exact: true })).toBeVisible();
  expect(consultas.at(-1)).toEqual({ desde: "2026-08-01", hasta: "2026-08-31", institucion: "2", plan: "31", prestacion: "3", estado: "realizada", discrepancia: "true", search: "00025", page: "1", page_size: "10" });
  await page.reload();
  await expect(page.getByRole("combobox", { name: "Plan registrado", exact: true })).toHaveAttribute("data-value", "31");
  await masFiltros(page, true).click();
  await expect(page.getByLabel("Buscar afiliado o prestación")).toHaveValue("00025");
  await page.goBack();
  await expect(page.getByText("30 registros · Página 2 de 3", { exact: true })).toBeVisible();
  await expect(masFiltros(page)).toHaveAttribute("aria-expanded", "true");
  await expect(page.getByLabel("Desde", { exact: true })).toHaveValue("2026-09-01");
});

test("actividad usa mes calendario y limpiar conserva todos los períodos al recargar", async ({ page }) => {
  await escenario(page);
  const consultas = [];
  await page.route("**/api/financiadores/21/actividad/**", (route) => {
    consultas.push(Object.fromEntries(new URL(route.request().url()).searchParams));
    return route.fulfill({ json: actividadRespuesta() });
  });
  await page.goto("/financiadores/actividad");
  await expect(page.getByRole("cell", { name: "Hospital Ficticio", exact: true })).toBeVisible();
  const mes = await page.evaluate(() => {
    const ahora = new Date(); const prefijo = `${ahora.getFullYear()}-${String(ahora.getMonth() + 1).padStart(2, "0")}`;
    return { desde: `${prefijo}-01`, hasta: `${prefijo}-${new Date(ahora.getFullYear(), ahora.getMonth() + 1, 0).getDate()}` };
  });
  expect(consultas.at(-1)).toMatchObject(mes);
  await masFiltros(page).click();
  await page.getByRole("button", { name: "Limpiar filtros" }).click();
  await expect(page.getByLabel("Desde", { exact: true })).toHaveValue("");
  await expect.poll(() => consultas.at(-1)).toEqual({ page: "1", page_size: "10" });
  await page.reload();
  await expect(page.getByRole("cell", { name: "Hospital Ficticio", exact: true })).toBeVisible();
  await masFiltros(page).click();
  await expect(page.getByLabel("Hasta", { exact: true })).toHaveValue("");
  expect(consultas.at(-1)).toEqual({ page: "1", page_size: "10" });
  await page.getByRole("button", { name: "Mes actual", exact: true }).click();
  await expect(page.getByLabel("Desde", { exact: true })).toHaveValue(mes.desde);
});

test("actividad filtra sin plan sin enviar un plan contradictorio", async ({ page }) => {
  await escenario(page);
  const consultas = [];
  await page.route("**/api/financiadores/21/actividad/**", (route) => {
    consultas.push(Object.fromEntries(new URL(route.request().url()).searchParams));
    return route.fulfill({ json: actividadRespuesta() });
  });
  await page.goto("/financiadores/actividad?financiador=21&plan=31");
  await elegirOpcion(page.getByRole("combobox", { name: "Plan registrado", exact: true }), "sin_plan");
  await page.getByRole("button", { name: "Aplicar filtros" }).click();
  await expect.poll(() => consultas.at(-1)).toEqual({ sin_plan: "true", page: "1", page_size: "10" });
  await page.reload();
  await expect(page.getByRole("combobox", { name: "Plan registrado", exact: true })).toHaveAttribute("data-value", "sin_plan");
  await elegirOpcion(page.getByRole("combobox", { name: "Plan registrado", exact: true }), "31");
  await page.getByRole("button", { name: "Aplicar filtros" }).click();
  await expect.poll(() => consultas.at(-1)).toEqual({ plan: "31", page: "1", page_size: "10" });
});

test("actividad conserva totales de todas las páginas y diferencia importes pendientes y reservas", async ({ page }, testInfo) => {
  await escenario(page);
  await page.route("**/api/financiadores/21/actividad/**", (route) => {
    const segunda = new URL(route.request().url()).searchParams.get("page") === "2";
    return route.fulfill({ json: actividadRespuesta(segunda ? [
      { ...actividadBase, id: 92, nombre: "Importe pendiente de prueba", importe_asignado: null, importe_financiador: "0.00", importe_acuerdos: "0.00", estado_cobro: "arancel_pendiente" },
      { ...actividadBase, id: 93, nombre: "Reserva de prueba", estado: "reservada", importe_asignado: null, importe_acuerdos: "0.00" },
    ] : [actividadBase], { count: 12, next: segunda ? null : "?page=2" }) });
  });
  await page.goto("/financiadores/actividad");
  const resumen = page.getByLabel("Resumen de actividad");
  await expect(resumen).toContainText("ARS 100,00");
  await resumen.getByText("Ver más indicadores y alcance del importe", { exact: true }).click();
  await expect(resumen).toContainText("no representa un saldo pendiente");
  const detalle = await detalleActividad(page, "Ana Ficticia");
  await expect(detalle.getByText("Incluye ARS 20,00 de acuerdos", { exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("actividad-escritorio.png"), fullPage: true });
  await page.getByRole("button", { name: "Siguiente", exact: true }).click();
  await expect(page.getByText("12 registros · Página 2 de 2", { exact: true })).toBeVisible();
  await expect(resumen).toContainText("ARS 100,00");
  const pendiente = await detalleActividad(page, "Importe pendiente de prueba");
  await expect(pendiente.getByText("Importe pendiente", { exact: true })).toBeVisible();
  await expect(pendiente).not.toContainText("ARS 0,00");
  const reserva = await detalleActividad(page, "Reserva de prueba");
  await expect(reserva).toBeVisible();
  await expect(reserva).not.toContainText("ARS");
  await expect(reserva).not.toContainText("Importe pendiente");
});

test("actividad mantiene filtros y tabla dentro de la pantalla móvil de I-Core Salud", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await escenario(page);
  await page.route("**/api/financiadores/21/actividad/**", (route) => route.fulfill({ json: actividadRespuesta() }));
  await page.goto("/financiadores/actividad");
  await expect(page.getByRole("button", { name: "Exportar CSV", exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: testInfo.outputPath("actividad-movil.png"), fullPage: true });
});

test("auditor exporta todas las páginas con los filtros aplicados y ve errores de descarga", async ({ page }) => {
  const { escrituras } = await escenario(page, { rol: "auditor" });
  const descargas = [];
  await page.route("**/api/financiadores/21/actividad/**", (route) => {
    const params = Object.fromEntries(new URL(route.request().url()).searchParams);
    if (params.formato === "csv") {
      descargas.push(params);
      return route.fulfill(descargas.length === 1 ? { contentType: "text/csv", headers: { "Content-Disposition": 'attachment; filename="actividad-21.csv"' }, body: "Fecha;Hospital\r\n15/09/2026;Hospital Ficticio" } : { status: 403, json: { detail: "El acceso a la actividad fue revocado." } });
    }
    return route.fulfill({ json: actividadRespuesta() });
  });
  await page.goto("/financiadores/actividad?financiador=21&desde=2026-09-01&hasta=2026-09-30&institucion=2&plan=31&prestacion=3&estado=realizada&discrepancia=false&search=00025&page=2");
  const descargado = page.waitForEvent("download");
  await page.getByRole("button", { name: "Exportar CSV", exact: true }).click();
  expect((await descargado).suggestedFilename()).toBe("actividad-21.csv");
  expect(descargas[0]).toEqual({ desde: "2026-09-01", hasta: "2026-09-30", institucion: "2", plan: "31", prestacion: "3", estado: "realizada", discrepancia: "false", search: "00025", formato: "csv" });
  await page.getByRole("button", { name: "Exportar CSV", exact: true }).click();
  await expect(page.getByRole("alert")).toHaveText("El acceso a la actividad fue revocado.");
  expect(escrituras).toEqual([]);
});

test("actividad exige acotar exportaciones grandes y no presenta ceros cuando falla la consulta", async ({ page }) => {
  await escenario(page);
  await page.route("**/api/financiadores/21/actividad/**", (route) => route.fulfill({ json: actividadRespuesta([actividadBase], { count: 5001 }) }));
  await page.goto("/financiadores/actividad");
  await expect(page.getByRole("button", { name: "Exportar CSV", exact: true })).toBeDisabled();
  await expect(page.getByText(/El resultado supera el límite de exportación/)).toBeVisible();
  await page.route("**/api/financiadores/21/actividad/**", (route) => route.fulfill({ status: 403, json: { detail: "Acceso a la actividad revocado" } }));
  await page.reload();
  await expect(page.getByRole("alert")).toContainText("Acceso a la actividad revocado");
  await expect(page.getByLabel("Resumen de actividad")).toHaveCount(0);
  await expect(page.getByText("No hay actividad con estos filtros", { exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Exportar CSV", exact: true })).toHaveCount(0);
});

test("cambiar financiador en actividad separa datos y filtros y vuelve con el navegador", async ({ page }) => {
  await escenario(page);
  const consultasNorte = [];
  await page.route("**/api/financiadores/21/actividad/**", (route) => route.fulfill({ json: actividadRespuesta([actividadBase], { count: 12 }) }));
  await page.route("**/api/financiadores/22/actividad/**", (route) => {
    consultasNorte.push(Object.fromEntries(new URL(route.request().url()).searchParams));
    return route.fulfill({ json: actividadRespuesta([{ ...actividadBase, nombre: "Paciente Norte", numero: "N001", documento: "00999000", plan: "Plan Norte" }], { opciones: { instituciones: [], planes: [], prestaciones: [] } }) });
  });
  await page.goto("/financiadores/actividad?financiador=21&desde=2026-09-01&hasta=2026-09-30&search=00025&page=2");
  await expect(page.getByText("Ana Ficticia", { exact: true })).toBeVisible();
  await elegirOpcion(page.getByRole("combobox", { name: "Financiador", exact: true }), "22");
  await expect(page.getByText("Paciente Norte", { exact: true })).toBeVisible();
  await expect(page.getByText("Ana Ficticia", { exact: true })).toHaveCount(0);
  await masFiltros(page).click();
  await expect(page.getByLabel("Buscar afiliado o prestación")).toHaveValue("");
  expect(consultasNorte.at(-1)).not.toHaveProperty("search");
  expect(consultasNorte.at(-1).page).toBe("1");
  await page.goBack();
  await expect(page.getByText("Ana Ficticia", { exact: true })).toBeVisible();
  await masFiltros(page, true).click();
  await expect(page.getByLabel("Buscar afiliado o prestación")).toHaveValue("00025");
  await expect(page.getByText("12 registros · Página 2 de 2", { exact: true })).toBeVisible();
});
async function escenario(page, { rol = "admin", falloPlanes = false, mixto = false, plataforma = false, designado = false } = {}) {
  const peticiones = [];
  const escrituras = [];
  const planes = { 21: [{ id: 31, codigo: "BAS", nombre: "Plan Río", activo: true }], 22: [{ id: 32, codigo: "NOR", nombre: "Plan Norte", activo: true }] };
  const padron = [{ id: 45, numero: "00025", documento: "00123456", nombre: "Persona Ficticia", plan: 31, desde: "2026-01-01", vigente: true, finalizado_en: null, motivo_finalizacion: "" }];
  await page.addInitScript(() => { sessionStorage.setItem("salud.access", "token-ficticio-mock"); sessionStorage.setItem("salud.refresh", "refresh-ficticio-mock"); });
  if (mixto) await page.addInitScript(() => localStorage.setItem("salud.institucion", JSON.stringify({ id: 2, nombre: "Hospital de prueba" })));
  await page.route("**/api/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url()); const path = url.pathname.replace(/^\/api/, "");
    if (!url.pathname.startsWith("/api/")) return route.continue();
    peticiones.push(path);
    if (path === "/usuarios/me/") return route.fulfill({ json: { id: 9, email: "persona@example.test", nombre_completo: "Operador de prueba", is_superuser: plataforma, capacidades_por_institucion: mixto ? { 2: ["casos_operar", "historia_clinica"] } : {}, roles_por_institucion: mixto ? { 2: ["medico"] } : {}, financiadores: organizaciones.map((o) => ({ ...o, rol, resuelve_autorizaciones: designado, consulta_historia_clinica: designado || rol === "admin" })) } });
    if (path === "/notificaciones/resumen/") return route.fulfill({ json: { no_leidas: 0, items: [] } });
    if (path === "/instituciones/") return route.fulfill({ json: lista([]) });
    if (path === "/autorizaciones-cobertura/") return route.fulfill({ json: lista([]) });
    if (path === "/financiadores/") return route.fulfill({ json: lista(organizaciones.map((o) => ({ ...o, rol, resuelve_autorizaciones: designado, consulta_historia_clinica: designado || rol === "admin" }))) });
    const match = path.match(/^\/financiadores\/(\d+)\/(.+)\/$/);
    if (match) {
      const [, id, recurso] = match;
      if (req.method() === "POST") {
        const body = req.postDataJSON(); escrituras.push({ path, body });
        if (recurso === "planes") { const plan = { id: 99, ...body }; planes[id].push(plan); return route.fulfill({ json: plan }); }
        if (recurso === "editar-plan") { const plan = planes[id].find((p) => p.id === body.plan); Object.assign(plan, { nombre: body.nombre, activo: body.activo }); return route.fulfill({ json: plan }); }
        if (recurso === "finalizar-afiliacion") Object.assign(padron[0], { vigente: false, finalizado_en: "2026-09-15T12:00:00Z", motivo_finalizacion: body.motivo });
        if (recurso === "reactivar-afiliacion") Object.assign(padron[0], { vigente: true, finalizado_en: null, motivo_finalizacion: "", plan: body.plan });
        return route.fulfill({ json: { id: 99, ...body } });
      }
      if (recurso === "planes") return route.fulfill(falloPlanes ? { status: 403, json: { detail: "Acceso revocado" } } : { json: lista(planes[id]) });
      if (recurso === "catalogo") return route.fulfill({ json: lista(catalogo) });
      if (recurso === "resumen") return route.fulfill({ json: { discrepancias: 0 } });
      if (recurso === "padron") return route.fulfill({ json: lista(padron) });
      if (recurso === "actividad") return route.fulfill({ json: actividadRespuesta([], { resumen: { realizadas: 0, discrepancias: 0, importes_pendientes: 0, importe_asignado: "0.00" } }) });
      return route.fulfill({ json: lista([]) });
    }
    return route.fulfill({ status: 404, json: { detail: `Ruta inesperada: ${path}` } });
  });
  return { peticiones, escrituras, planes, padron };
}

test("la entrada abre Inicio y Planes tiene ruta propia", async ({ page }) => {
  await escenario(page);
  await page.goto("/financiadores?financiador=21&origen=prueba");
  await expect(page).toHaveURL(/\/financiadores\/inicio\?financiador=21&origen=prueba$/);
  await expect(page.getByRole("navigation", { name: "Menú del financiador" }).getByRole("link", { name: "Planes", exact: true })).toHaveAttribute("href", "/financiadores/planes?financiador=21");
});

test("Inicio muestra indicadores del financiador y seis meses de actividad", async ({ page }) => {
  await escenario(page);
  const consultas = { actividad: [], autorizaciones: [], padron: [] };
  await page.route("**/api/financiadores/21/padron/**", (route) => {
    consultas.padron.push(Object.fromEntries(new URL(route.request().url()).searchParams));
    return route.fulfill({ json: { ...lista([]), count: 37 } });
  });
  await page.route("**/api/autorizaciones-cobertura/**", (route) => {
    const params = Object.fromEntries(new URL(route.request().url()).searchParams);
    consultas.autorizaciones.push(params);
    const count = params.estado === "pendiente" ? params.urgente ? 2 : 7 : params.urgente ? 1 : 4;
    return route.fulfill({ json: { ...lista([]), count } });
  });
  await page.route("**/api/financiadores/21/actividad/**", (route) => {
    const params = Object.fromEntries(new URL(route.request().url()).searchParams);
    consultas.actividad.push(params);
    return route.fulfill({ json: actividadRespuesta([], { resumen: { realizadas: 8, discrepancias: 2, importes_pendientes: 3, importe_asignado: "1234.50" } }) });
  });
  await page.goto("/financiadores?financiador=21");
  await expect(page).toHaveURL(/\/financiadores\/inicio\?financiador=21$/);
  const tarjetas = page.locator('a[href^="/financiadores/"]').filter({ has: page.locator("h3") });
  await expect(tarjetas).toHaveCount(5);
  await expect(tarjetas.filter({ hasText: "Afiliados vigentes" })).toContainText("37");
  await expect(tarjetas.filter({ hasText: "Afiliados vigentes" })).toContainText("Al día de hoy");
  await expect(tarjetas.filter({ hasText: "Autorizaciones por resolver" })).toContainText("11");
  await expect(tarjetas.filter({ hasText: "Autorizaciones por resolver" })).toContainText("3 urgentes");
  await expect(tarjetas.filter({ hasText: "Prestaciones realizadas" })).toContainText("8");
  await expect(tarjetas.filter({ hasText: "Importe asignado" })).toContainText("ARS 1.234,50");
  await expect(tarjetas.filter({ hasText: "Importe asignado" })).toContainText("No representa un saldo pendiente");
  await expect(tarjetas.filter({ hasText: "Requieren revisión" })).toContainText("5");
  await expect(tarjetas.filter({ hasText: "Requieren revisión" })).toContainText("2 discrepancias y 3 importes pendientes");
  const esperado = await page.evaluate(() => Array.from({ length: 6 }, (_, i) => {
    const hoy = new Date(); const fecha = new Date(hoy.getFullYear(), hoy.getMonth() + i - 5, 1);
    const mes = `${fecha.getFullYear()}-${String(fecha.getMonth() + 1).padStart(2, "0")}`;
    return { desde: `${mes}-01`, hasta: `${mes}-${new Date(fecha.getFullYear(), fecha.getMonth() + 1, 0).getDate()}` };
  }));
  await expect(tarjetas.filter({ hasText: "Prestaciones realizadas" })).toContainText(`1 al ${Number(esperado[5].hasta.slice(-2))} de`);
  expect(consultas.actividad).toHaveLength(6);
  expect(consultas.actividad.map(({ desde, hasta }) => ({ desde, hasta })).sort((a, b) => a.desde.localeCompare(b.desde))).toEqual(esperado);
  expect(consultas.actividad.every((q) => q.page_size === "1")).toBe(true);
  expect(consultas.padron).toEqual([{ estado: "vigentes", page: "1", page_size: "1" }]);
  expect(consultas.autorizaciones).toHaveLength(4);
  expect(consultas.autorizaciones.every((q) => q.financiador === "21" && ["pendiente", "observada"].includes(q.estado) && !q.grupo)).toBe(true);
  await expect(page.getByRole("img", { name: "Prestaciones realizadas por mes" })).toBeVisible();
});

test("Inicio muestra ceros y estado vacío cuando no hay actividad", async ({ page }) => {
  await escenario(page);
  await page.route("**/api/financiadores/21/padron/**", (route) => route.fulfill({ json: lista([]) }));
  await page.goto("/financiadores/inicio?financiador=21");
  const tarjetas = page.locator('a[href^="/financiadores/"]').filter({ has: page.locator("h3") });
  await expect(tarjetas).toHaveCount(5);
  for (const tarjeta of await tarjetas.all()) await expect(tarjeta.locator("strong")).toContainText(/^(0|ARS 0,00)$/);
  await expect(page.getByText("No hay prestaciones realizadas en este período")).toBeVisible();
});

test("Inicio distingue un error de actividad del valor cero y permite reintentar", async ({ page }) => {
  await escenario(page);
  let fallar = true;
  await page.route("**/api/financiadores/21/actividad/**", (route) => route.fulfill(fallar ? { status: 403, json: { detail: "Actividad revocada" } } : { json: actividadRespuesta([], { resumen: { realizadas: 0, discrepancias: 0, importes_pendientes: 0, importe_asignado: "0.00" } }) }));
  await page.goto("/financiadores/inicio?financiador=21");
  await expect(page.getByRole("alert")).toContainText("Actividad revocada");
  await expect(page.locator("a").filter({ hasText: "Prestaciones realizadas" }).locator("strong")).toHaveText("—");
  fallar = false;
  await page.getByRole("alert").getByRole("button", { name: "Reintentar" }).click();
  await expect(page.locator("a").filter({ hasText: "Prestaciones realizadas" }).locator("strong")).toHaveText("0");
});

test("Actividad nombra las prestaciones realizadas", async ({ page }) => {
  await escenario(page);
  await page.goto("/financiadores/actividad?financiador=21");
  await expect(page.getByLabel("Resumen de actividad")).toContainText("Prestaciones realizadas");
});

test("menú institucional y acceso directo respetan el rol de plataforma", async ({ page }) => {
  await escenario(page, { mixto: true, plataforma: true });
  await page.goto("/inicio");
  await expect(page.getByRole("navigation", { name: "Menú principal" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Menú principal" }).getByRole("link", { name: "Financiadores" })).toHaveCount(0);
  await page.goto("/financiadores");
  await expect(page).toHaveURL(/\/directorio\?vista=financiadores$/);
  expect(await page.evaluate(() => localStorage.getItem("salud.institucion"))).toBeNull();
});

test("usuario institucional con financiador abre el portal desde el menú", async ({ page }) => {
  await escenario(page, { mixto: true });
  await page.goto("/inicio");
  await page.getByRole("navigation", { name: "Menú principal" }).getByRole("link", { name: "Financiadores" }).click();
  await expect(page).toHaveURL(/\/financiadores\/inicio$/);
});

test("un financiador sin hospital entra a su portal y configura un plan", async ({ page }) => {
  const { escrituras, peticiones } = await escenario(page);
  await page.goto("/directorio");
  await expect(page).toHaveURL(/\/financiadores\/inicio$/);
  await page.getByRole("link", { name: "Planes", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Planes", exact: true, level: 1 })).toBeVisible();
  await page.getByRole("button", { name: "Nuevo plan", exact: true }).click();
  await page.getByLabel("Código del plan").fill("PLUS");
  await page.getByLabel("Nombre del plan").fill("Plan Plus");
  await page.getByRole("button", { name: "Guardar", exact: true }).click();
  await expect(celdaPlan(page, "Plan Plus", "PLUS")).toBeVisible();
  expect(escrituras).toEqual([{ path: "/financiadores/21/planes/", body: { codigo: "PLUS", nombre: "Plan Plus", tipo: "" } }]);
  expect(peticiones.some((p) => p.includes("casos") || p.includes("historia") || p.includes("concesiones-financieras"))).toBe(false);
});

test("usa el sidebar compartido sin consultar ni mostrar módulos del hospital", async ({ page }) => {
  const { peticiones } = await escenario(page, { mixto: true });
  await page.goto("/financiadores/planes");
  const menu = page.getByRole("navigation", { name: "Menú del financiador" });
  await expect(menu.getByRole("link", { name: "Planes", exact: true })).toHaveAttribute("aria-current", "page");
  await expect(menu.getByRole("link", { name: "Volver al hospital" })).toHaveAttribute("href", "/inicio");
  await expect(menu.getByRole("link", { name: "Historia clínica" })).toHaveCount(0);
  // La campana es personal, no un módulo del hospital: avisa al coordinador de la ticketera (#380).
  await expect(page.getByRole("button", { name: "Notificaciones", exact: true })).toHaveCount(1);
  await expect(page.getByRole("combobox", { name: /Buscar paciente/ })).toHaveCount(0);
  await expect(celdaPlan(page, "Plan Río", "BAS")).toBeVisible();
  expect(peticiones.every((p) => p === "/usuarios/me/" || p === "/notificaciones/resumen/" || p.startsWith("/financiadores/"))).toBe(true);
  await page.getByRole("button", { name: "Colapsar menú", exact: true }).click();
  await expect(page.getByRole("button", { name: "Expandir menú", exact: true })).toBeVisible();
  await menu.getByRole("link", { name: "Aranceles", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Aranceles", exact: true })).toBeVisible();
  await expect(menu.getByRole("link", { name: "Aranceles", exact: true })).toHaveAttribute("aria-current", "page");
});

test("organización y sección se conservan al recargar y al volver", async ({ page }) => {
  await escenario(page);
  await page.goto("/financiadores/planes");
  await elegirOpcion(page.getByRole("combobox", { name: "Financiador", exact: true }), "22");
  await page.getByRole("link", { name: "Aranceles", exact: true }).click();
  await expect(page).toHaveURL(/\/financiadores\/aranceles\?financiador=22$/);
  await page.reload();
  await expect(page.getByRole("combobox", { name: "Financiador", exact: true })).toHaveAttribute("data-value", "22");
  await expect(page.getByRole("heading", { level: 1, name: "Aranceles", exact: true })).toBeVisible();
  await page.goBack();
  await expect(celdaPlan(page, "Plan Norte", "NOR")).toBeVisible();
});

test("auditor no abre usuarios por ruta directa y una organización ajena no se sustituye", async ({ page }) => {
  const { peticiones } = await escenario(page, { rol: "auditor" });
  await page.goto("/financiadores/usuarios");
  await expect(page).toHaveURL(/\/financiadores\/inicio$/);
  await page.getByRole("link", { name: "Planes", exact: true }).click();
  await expect(celdaPlan(page, "Plan Río", "BAS")).toBeVisible();
  expect(peticiones.some((p) => /financiadores\/\d+\/usuarios\//.test(p))).toBe(false);
  await page.goto("/financiadores?financiador=999");
  await expect(page.getByText("No tenés acceso al financiador seleccionado", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Nuevo plan" })).toHaveCount(0);
  await expect(celdaPlan(page, "Plan Río", "BAS")).toHaveCount(0);
});

test("menú móvil navega, se cierra y conserva el tema de Salud", async ({ page }) => {
  await escenario(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/financiadores/planes");
  await page.getByRole("button", { name: "Abrir menú", exact: true }).click();
  await page.getByRole("navigation", { name: "Menú del financiador" }).getByRole("link", { name: "Aranceles", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Aranceles", exact: true })).toBeVisible();
  await expect.poll(() => page.locator("aside").evaluate((el) => el.getBoundingClientRect().right)).toBeLessThanOrEqual(0);
  await page.getByRole("button", { name: "Cambiar a tema oscuro" }).click();
  await expect(page.getByRole("button", { name: "Cambiar a tema claro" })).toBeVisible();
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
});

test("configura porcentaje y cupo calendario sobre una prestación común", async ({ page }) => {
  const { escrituras } = await escenario(page);
  await page.goto("/financiadores/planes");
  await page.getByRole("link", { name: "Reglas de cobertura", exact: true }).click();
  await page.getByRole("button", { name: "Nueva regla de cobertura" }).click();
  const regla = page.getByRole("dialog", { name: "Nueva regla de cobertura" });
  await elegirOpcion(regla.getByRole("combobox", { name: "Plan", exact: true }), "31");
  await elegirOpcion(regla.getByRole("combobox", { name: "Prestación o categoría", exact: true }), "prestacion:3");
  await regla.getByLabel("Porcentaje de cobertura", { exact: true }).fill("80");
  await regla.getByRole("checkbox", { name: "Limitar la cantidad cubierta", exact: true }).check();
  await regla.getByLabel("Cantidad máxima", { exact: true }).fill("6");
  await expect(regla.getByRole("combobox", { name: "Período", exact: true })).toHaveAttribute("data-value", "anio");
  await regla.getByLabel("Vigente desde").fill("2027-01-01");
  await regla.getByRole("button", { name: "Guardar regla", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Registro guardado.");
  expect(escrituras[0].body).toMatchObject({ plan: 31, prestacion: 3, porcentaje: "80", cupo: 6, periodo: "anio", vigente_desde: "2027-01-01" });
});

test("cambiar organización descarta formularios y respuestas de la anterior", async ({ page }) => {
  await escenario(page);
  let liberar;
  const espera = new Promise((resolve) => { liberar = resolve; });
  await page.route("**/api/financiadores/21/planes/**", async (route) => { await espera; await route.fulfill({ json: lista([{ id: 31, codigo: "SECRETO", nombre: "Plan privado Río" }]) }); });
  await page.goto("/financiadores/planes");
  await elegirOpcion(page.getByRole("combobox", { name: "Financiador", exact: true }), "22");
  await expect(celdaPlan(page, "Plan Norte", "NOR")).toBeVisible();
  liberar();
  await expect(page.getByText("Plan privado Río", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Nuevo plan", exact: true }).click();
  await page.getByLabel("Nombre del plan").fill("Borrador de Norte");
  await page.getByRole("button", { name: "Cancelar", exact: true }).click();
  await elegirOpcion(page.getByRole("combobox", { name: "Financiador", exact: true }), "21");
  await page.getByRole("button", { name: "Nuevo plan", exact: true }).click();
  await expect(page.getByLabel("Nombre del plan")).toHaveValue("");
});

test("auditor consulta sin acciones de escritura", async ({ page }) => {
  const { escrituras } = await escenario(page, { rol: "auditor" });
  await page.goto("/financiadores/planes");
  await expect(page.getByText("Sólo lectura", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Nuevo plan" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Usuarios" })).toHaveCount(0);
  await page.getByRole("link", { name: "Padrón de afiliados", exact: true }).click();
  await expect(page.getByRole("cell", { name: "Persona Ficticia", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Editar", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Importar Excel" })).toHaveCount(0);
  expect(escrituras).toEqual([]);
});

test("error de permisos se muestra como error y no como lista vacía", async ({ page }) => {
  await escenario(page, { falloPlanes: true });
  await page.goto("/financiadores/planes");
  await expect(page.getByRole("alert").first()).toContainText("Acceso revocado");
  await expect(page.getByText("Todavía no hay registros", { exact: true })).toHaveCount(0);
});

test("preview importa bloques válidos y conserva detalle rechazado", async ({ page }) => {
  await escenario(page);
  let confirmaciones = 0;
  const lote = { id: 7, tipo: "consumos", estado: "preview", resumen: { total: 3, valida: 2, rechazada: 1, aplicada: 0, revision: 0, error_tecnico: 0 }, filas: [{ fila: 4, estado: "rechazada", errores: ["Afiliado no encontrado."] }] };
  await page.route("**/api/financiadores/21/importaciones/**", async (route) => route.fulfill({ json: route.request().method() === "POST" ? lote : lista([lote]) }));
  await page.route("**/api/financiadores/21/confirmar-importacion/", async (route) => {
    confirmaciones += 1;
    expect(route.request().postDataJSON()).toEqual({ importacion: 7, revisiones_duplicados: {} });
    await route.fulfill({ json: { ...lote, estado: confirmaciones === 2 ? "aplicada" : "preview", resumen: { ...lote.resumen, valida: 2 - confirmaciones, aplicada: confirmaciones } } });
  });
  await page.goto("/financiadores/planes");
  await page.getByRole("link", { name: "Consumos externos" }).click();
  await page.getByRole("button", { name: "Importar Excel" }).click();
  await page.getByLabel("Archivo Excel (.xlsx)").setInputFiles({ name: "consumos.xlsx", mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", buffer: Buffer.from("archivo-ficticio-API-interceptada") });
  await page.getByRole("button", { name: "Revisar archivo" }).click();
  await page.getByRole("button", { name: "Detalle de la fila 4", exact: true }).click();
  await expect(page.getByRole("tooltip")).toContainText("Afiliado no encontrado.");
  await page.getByRole("button", { name: "Cerrar ayuda" }).click();
  expect(confirmaciones).toBe(0);
  await page.getByRole("button", { name: "Importar 2 filas válidas" }).click();
  await expect(page.getByRole("status")).toContainText("Se aplicaron 2 filas");
  expect(confirmaciones).toBe(2);
  // Con el archivo todavía elegido, se descarga la misma planilla con comentarios.
  let anotado;
  await page.route("**/api/financiadores/21/anotar-importacion/", (route) => {
    anotado = route.request().postData();
    return route.fulfill({ contentType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers: { "Content-Disposition": 'attachment; filename="archivo-con-comentarios.xlsx"' }, body: "xlsx-ficticio" });
  });
  const descarga = page.waitForEvent("download");
  await page.getByRole("button", { name: "Ver errores en el archivo" }).click();
  expect((await descarga).suggestedFilename()).toBe("archivo-con-comentarios.xlsx");
  expect(anotado).toMatch(/name="importacion"\r?\n\r?\n7/);
  expect(anotado).toContain("archivo-ficticio-API-interceptada");
});

test("importación recuperable permite revisar duplicados con motivo individual", async ({ page }) => {
  await escenario(page);
  let body;
  const lote = { id: 8, tipo: "consumos", estado: "preview", resumen: { total: 1, valida: 0, rechazada: 0, aplicada: 0, revision: 1, error_tecnico: 0 }, filas: [{ fila: 2, estado: "revision", errores: ["Posible duplicado."] }] };
  await page.route("**/api/financiadores/21/importaciones/**", (route) => route.fulfill({ json: lista([lote]) }));
  await page.route("**/api/financiadores/21/confirmar-importacion/", (route) => { body = route.request().postDataJSON(); return route.fulfill({ json: { ...lote, estado: "aplicada", resumen: { ...lote.resumen, aplicada: 1, revision: 0 }, filas: [] } }); });
  await page.goto("/financiadores/planes");
  await page.getByRole("link", { name: "Consumos externos" }).click();
  await page.getByRole("button", { name: "Importar Excel" }).click();
  await page.getByRole("button", { name: "Importaciones registradas", exact: true }).click();
  await page.getByRole("button", { name: "Importación 8" }).click();
  await expect(page.getByRole("button", { name: "Importar 0 filas válidas" })).toBeDisabled();
  await page.getByLabel("Motivo de revisión de fila 2").fill("Verificado: fueron dos prestaciones distintas.");
  await page.getByRole("button", { name: "Importar filas válidas y revisadas" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Se aplicó 1 fila" })).toBeVisible();
  expect(body.revisiones_duplicados).toEqual({ 2: "Verificado: fueron dos prestaciones distintas." });
});

test("plantilla del sistema revisa una fila rechazada en su diálogo", async ({ page }) => {
  await escenario(page);
  const columnas = ["N.º de afiliado", "Documento", "Nombre y apellido", "Plan", "Vigente desde"];
  let lote = { id: 9, tipo: "padron", version: 1, estado: "preview", columnas, resumen: { total: 1, valida: 0, rechazada: 1, aplicada: 0, revision: 0, error_tecnico: 0, omitida: 0 },
    filas: [{ fila: 2, estado: "rechazada", errores: ["El plan no pertenece al financiador o no está activo."], columnas_error: ["Plan"], datos: {}, original: ["000123", "00123456", "PERSONA FICTICIA", "NOEXISTE", "2020-01-01"] }] };
  let body;
  await page.route("**/api/financiadores/21/importaciones/**", (route) => route.fulfill({ json: route.request().method() === "POST" ? lote : lista([lote]) }));
  await page.route("**/api/financiadores/21/subsanar-importacion/", (route) => {
    body = route.request().postDataJSON();
    lote = { ...lote, resumen: { ...lote.resumen, valida: 1, rechazada: 0 }, filas: [{ ...lote.filas[0], estado: "valida", errores: [], columnas_error: [], revision: 2, original: body.valores }] };
    return route.fulfill({ json: lote });
  });
  await page.goto("/financiadores/padron?financiador=21");
  await page.getByRole("button", { name: "Importar Excel", exact: true }).click();
  await elegirOpcion(page.getByLabel("Formato del archivo", { exact: true }), "sistema");
  await page.getByLabel("Archivo Excel (.xlsx)", { exact: true }).setInputFiles({ name: "padron.xlsx", mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", buffer: Buffer.from("ficticio") });
  await page.getByRole("button", { name: "Revisar archivo", exact: true }).click();
  await expect(page.getByRole("tab", { name: /^A revisar/ })).toHaveAttribute("aria-selected", "true");
  await page.getByRole("button", { name: "Revisar fila", exact: true }).click();
  const revision = page.getByRole("region", { name: "Subsanar fila", exact: true });
  await expect(revision.getByText("Revisá este valor.")).toHaveCount(1);
  await revision.getByRole("textbox", { name: "Plan", exact: true }).fill("");
  await revision.getByLabel("Motivo de la revisión", { exact: true }).fill("Sin plan, verificado");
  await page.getByRole("button", { name: "Guardar y revalidar", exact: true }).click();
  await expect(revision).toHaveCount(0);
  expect(body).toEqual({ importacion: 9, fila: 2, revision: 1, motivo: "Sin plan, verificado", accion: "corregir", valores: ["000123", "00123456", "PERSONA FICTICIA", "", "2020-01-01"] });
  await expect(page.getByRole("button", { name: "Importar 1 fila válida", exact: true })).toBeEnabled();
});

test("portal se adapta a móvil y conserva contexto del financiador", async ({ page }, testInfo) => {
  await escenario(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/financiadores/planes");
  await expect(celdaPlan(page, "Plan Río", "BAS")).toBeVisible();
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true);
  await page.screenshot({ path: testInfo.outputPath("portal-movil.png"), fullPage: true });
});

test("activación exige contraseñas coincidentes y confirma sólo tras respuesta", async ({ page }) => {
  let enviado;
  await page.route("**/api/financiadores/activar/", (route) => { enviado = route.request().postDataJSON(); return route.fulfill({ json: { detail: "Cuenta activada" } }); });
  await page.goto("/financiadores/activar?uid=usuario-ficticio&token=token-ficticio");
  await page.getByLabel("Nueva contraseña").fill("ClaveFicticiaLarga9");
  await page.getByLabel("Confirmar contraseña").fill("OtraClaveFicticia9");
  await page.getByRole("button", { name: "Activar acceso" }).click();
  await expect(page.getByRole("alert")).toHaveText("Las contraseñas no coinciden.");
  expect(enviado).toBeUndefined();
  await page.getByLabel("Confirmar contraseña").fill("ClaveFicticiaLarga9");
  await page.getByRole("button", { name: "Activar acceso" }).click();
  await expect(page.getByRole("status")).toContainText("Tu contraseña se guardó");
  expect(enviado).toMatchObject({ uid: "usuario-ficticio", token: "token-ficticio" });
});

async function hospital(page, { liberar = true, resolver = true, completar = false, recuperables = [] } = {}) {
  const escritos = [];
  const inst = { id: 2, nombre: "Hospital de prueba" };
  const opciones = { configuracion: { activo: true, dias_reserva_antigua: 7 }, permisos: { configurar: true, operar: true, registrar_aceptacion: true, resolver: true }, catalogo, prestaciones: [
    { id: 7, nombre: "Radiografía", comun: 3, version_id: 10 },
    { id: 8, nombre: "Consulta externa", version_id: 20 },
    { id: 9, nombre: "Práctica sin flujo", version_id: null },
  ], casos: [
    { id: 41, titulo: "Caso de prueba", documento: "00123456", version_id: 10 },
    { id: 42, titulo: "Caso sin prestaciones", version_id: 30 },
  ], convenios: [], financiadores: organizaciones };
  const reservas = [{ id: 71, caso: 41, fecha: "2026-01-01", cantidad: 1, estado: "reservada", antigua: true, prestacion_nombre: "Radiografía", puede_liberar: liberar, puede_resolver: false }, { id: 72, caso: 41, fecha: "2026-01-01", cantidad: 1, estado: "realizada", prestacion_nombre: "Consulta", puede_liberar: false, puede_resolver: resolver, distribucion: { estado: "pendiente", importe_paciente: "200.00", importe_financiador: "800.00" } }];
  if (completar) reservas.push({ id: 73, caso: 41, fecha: "2026-01-01", cantidad: 1, estado: "realizada", prestacion_nombre: "Laboratorio", puede_completar: true, puede_completar_arancel: true, distribucion: { estado: "arancel_pendiente", importe_paciente: null } });
  await page.addInitScript((i) => { sessionStorage.setItem("salud.access", "token-ficticio-mock"); localStorage.setItem("salud.institucion", JSON.stringify(i)); }, inst);
  await page.route("**/api/**", (route) => {
    const req = route.request(); const url = new URL(req.url()); const path = url.pathname;
    if (!path.startsWith("/api/")) return route.continue();
    if (path === "/api/usuarios/me/") return route.fulfill({ json: { id: 9, email: "hospital@example.test", capacidades_por_institucion: { 2: ["casos_operar", "config_institucional"] }, roles_por_institucion: { 2: ["medico"] }, financiadores: [] } });
    if (req.method() === "POST") {
      const body = req.postDataJSON(); escritos.push({ path, body });
      if (path === "/api/coberturas/evaluar/") return route.fulfill({ json: { ...body, firma: "firma-ficticia", nombre_prestacion: "Radiografía", estado: "parcial", motivo: "Cobertura según plan y cupo disponible", porcentaje: "80.00", cubiertas: 1, importe_total: "1000.00", importe_financiador: "800.00", importe_paciente: "200.00" } });
      return route.fulfill({ json: { id: 75, ...body } });
    }
    if (path === "/api/coberturas/opciones/") return route.fulfill({ json: opciones });
    if (path === "/api/coberturas/") return route.fulfill({ json: lista(reservas) });
    if (path === "/api/coberturas/recuperables/") return route.fulfill({ json: recuperables });
    if (path === "/api/concesiones-financieras/mias/") return route.fulfill({ json: { superusuario: false, concesiones: [{ institucion: 2, accion: "ver_dinero", todas_las_areas: true, areas: [] }] } });
    if (path === "/api/notificaciones/resumen/") return route.fulfill({ json: { no_leidas: 0, items: [] } });
    return route.fulfill({ json: lista([]) });
  });
  return { escritos };
}

test("hospital sólo libera al confirmar no realización y motivo", async ({ page }) => {
  const { escritos } = await hospital(page);
  await page.goto("/finanzas/coberturas");
  await page.getByRole("button", { name: "Revisar reserva", exact: true }).click();
  const dialogo = page.getByRole("dialog");
  await expect(dialogo.getByRole("button", { name: "Confirmar liberación" })).toBeDisabled();
  await dialogo.getByRole("checkbox", { name: "Verifiqué que esta prestación no se realizó" }).check();
  await dialogo.getByLabel("Motivo", { exact: true }).fill("Se verificó con el área que el paciente no asistió.");
  await dialogo.getByRole("button", { name: "Confirmar liberación" }).click();
  await expect(page.getByRole("status")).toContainText("Reserva liberada");
  expect(escritos).toEqual([{ path: "/api/coberturas/71/liberar/", body: { no_realizada: true, motivo: "Se verificó con el área que el paciente no asistió." } }]);
});

test("hospital filtra prestaciones por flujo y muestra el error junto a la consulta", async ({ page }) => {
  await hospital(page);
  await page.route("**/api/coberturas/evaluar/", (route) => route.fulfill({
    status: 400, json: { detail: "Seleccioná una afiliación antes de evaluar." },
  }));
  await page.goto("/finanzas/coberturas");
  await page.getByRole("tab", { name: "Evaluar una prestación" }).click();

  const caso = page.getByRole("combobox", { name: "Caso", exact: true });
  await elegirOpcion(caso, "41");
  const prestacion = page.getByRole("combobox", { name: "Prestación", exact: true });
  expect((await opcionesDe(prestacion)).map(({ label }) => label)).toEqual(["Seleccioná una prestación", "Radiografía"]);
  await elegirOpcion(prestacion, "7");
  const consultar = page.getByRole("button", { name: "Consultar cobertura" });
  await consultar.click();
  await expect(consultar.locator("xpath=..").getByRole("alert")).toContainText("Seleccioná una afiliación antes de evaluar.");

  await elegirOpcion(caso, "42");
  await expect(prestacion).toBeDisabled();
  await expect(prestacion).toHaveAttribute("data-value", "");
  await expect(consultar).toBeDisabled();
  await expect(page.getByText("El flujo de este caso no tiene prestaciones con cobertura.")).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("hospital conserva importe aceptado por prestación y descarta evaluación al cambiar cantidad", async ({ page }) => {
  const { escritos } = await hospital(page);
  await page.goto("/finanzas/coberturas");
  await page.getByRole("tab", { name: "Evaluar una prestación" }).click();
  await elegirOpcion(page.getByRole("combobox", { name: "Caso", exact: true }), "41");
  await elegirOpcion(page.getByRole("combobox", { name: "Prestación", exact: true }), "7");
  await page.getByRole("button", { name: "Consultar cobertura" }).click();
  const resultado = page.getByRole("region", { name: "Evaluación de cobertura" });
  await expect(resultado).toContainText("ARS 200,00");
  await resultado.getByRole("checkbox").check();
  await page.getByLabel("Cantidad", { exact: true }).fill("2");
  await expect(resultado).toHaveCount(0);
  await page.getByRole("button", { name: "Consultar cobertura" }).click();
  await expect(resultado.getByRole("checkbox")).not.toBeChecked();
  await resultado.getByRole("checkbox").check();
  await resultado.getByRole("button", { name: "Confirmar reserva de cobertura" }).click();
  await expect(page.getByRole("status")).toContainText("Cobertura reservada");
  expect(escritos.find((item) => item.path.endsWith("/reservar/")).body).toMatchObject({ caso: 41, prestacion: 7, cantidad: 2, acepta: true, firma: "firma-ficticia" });
});

test("rechazar asunción guarda decisión sin afirmar que el saldo esté pagado", async ({ page }) => {
  const { escritos } = await hospital(page);
  await page.goto("/finanzas/coberturas");
  await page.getByRole("button", { name: "Resolver saldo" }).click();
  await elegirOpcion(page.getByRole("combobox", { name: "Decisión", exact: true }), "rechazar");
  await page.getByLabel("Motivo", { exact: true }).fill("El hospital solicita mantener el saldo pendiente.");
  await page.getByRole("button", { name: "Registrar decisión" }).click();
  await expect(page.getByRole("status")).toContainText("Decisión administrativa registrada");
  expect(escritos[0].body).toMatchObject({ decision: "rechazar", importe: "200.00" });
  await expect(page.getByRole("table").getByText("Pendiente de resolución administrativa", { exact: true })).toBeVisible();
});

test("sin permisos por reserva no se ofrecen liberación ni resolución", async ({ page }) => {
  await hospital(page, { liberar: false, resolver: false });
  await page.goto("/finanzas/coberturas");
  await expect(page.getByText("Antigua · revisar realización")).toBeVisible();
  await expect(page.getByRole("button", { name: "Revisar reserva" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Resolver saldo" })).toHaveCount(0);
});

test("completa un arancel pendiente con motivo sin cambiar afiliación", async ({ page }) => {
  const { escritos } = await hospital(page, { completar: true });
  await page.goto("/finanzas/coberturas");
  await page.getByRole("button", { name: "Completar datos" }).click();
  await page.getByLabel("Arancel por unidad (ARS)").fill("123.45");
  await page.getByLabel("Motivo de resolución").fill("Se confirmó el arancel acordado para esta atención.");
  await page.getByRole("button", { name: "Completar evaluación", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Evaluación completada");
  expect(escritos[0]).toEqual({ path: "/api/coberturas/73/completar/", body: { arancel: "123.45", motivo: "Se confirmó el arancel acordado para esta atención." } });
});

test("revisión de contexto admite afiliación pendiente sin inventar afiliado", async ({ page }) => {
  const { escritos } = await hospital(page, { recuperables: [{ id: 81, caso: 41, fecha: "2026-01-01", contexto_pendiente: true, afiliaciones: [], prestaciones: [{ id: 7, nombre: "Radiografía" }] }] });
  await page.goto("/finanzas/coberturas");
  await page.getByRole("button", { name: "Revisar contexto" }).click();
  await expect(page.getByRole("combobox", { name: "Afiliación de la atención", exact: true })).toHaveAttribute("data-value", "");
  await page.getByRole("checkbox", { name: "Radiografía", exact: true }).check();
  await page.getByLabel("Motivo de la revisión").fill("Prestación realizada; afiliación aún por verificar.");
  await page.getByRole("button", { name: "Registrar contexto verificado" }).click();
  await expect(page.getByRole("status")).toContainText("Contexto revisado");
  expect(escritos[0].body).toMatchObject({ hecho: 81, afiliacion: null, prestaciones: [7] });
});

test("multipart y descarga reintentan con token renovado sin cambiar el lote", async ({ page }) => {
  await escenario(page);
  let importaciones = 0;
  let refresh = 0;
  const claves = [];
  const lote = { id: 9, tipo: "consumos", estado: "preview", resumen: { total: 1, valida: 1, aplicada: 0, rechazada: 0 }, filas: [] };
  await page.route("**/api/auth/token/refresh/", (route) => { refresh += 1; return route.fulfill({ json: { access: "access-renovado-ficticio", refresh: "refresh-renovado-ficticio" } }); });
  await page.route("**/api/financiadores/21/importaciones/**", (route) => {
    if (route.request().method() === "GET") return route.fulfill({ json: lista([]) });
    importaciones += 1;
    claves.push(route.request().postData()?.match(/name="clave"\r\n\r\n([^\r]+)/)?.[1]);
    return route.fulfill(importaciones === 1 ? { status: 401, json: { detail: "Access expirado" } } : { json: lote });
  });
  let descargas = 0;
  await page.route("**/api/financiadores/21/plantilla/**", (route) => {
    descargas += 1;
    if (descargas === 1) return route.fulfill({ status: 401, json: { detail: "Access expirado" } });
    return route.fulfill({ contentType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers: { "Content-Disposition": 'attachment; filename="plantilla.xlsx"' }, body: "xlsx-ficticio" });
  });
  await page.goto("/financiadores/planes");
  await page.getByRole("link", { name: "Consumos externos" }).click();
  await page.getByRole("button", { name: "Importar Excel" }).click();
  await page.getByLabel("Archivo Excel (.xlsx)").setInputFiles({ name: "consumos.xlsx", mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", buffer: Buffer.from("ficticio") });
  await page.getByRole("button", { name: "Revisar archivo" }).click();
  await expect(page.getByRole("button", { name: "Importar 1 fila válida" })).toBeVisible();
  expect(importaciones).toBe(2);
  expect(claves[0]).toBeTruthy();
  expect(claves[0]).toBe(claves[1]);
  const descargado = page.waitForEvent("download");
  await page.getByRole("button", { name: "Descargar plantilla" }).click();
  expect((await descargado).suggestedFilename()).toBe("plantilla.xlsx");
  expect(descargas).toBe(2);
  expect(refresh).toBe(2);
});

test("financiador consulta actividad hospitalaria y discrepancias sin editarla", async ({ page }) => {
  await escenario(page);
  await page.route("**/api/financiadores/21/actividad/**", (route) => route.fulfill({ json: actividadRespuesta([{ ...actividadBase, discrepancia: true, importe_asignado: "80.00", importe_acuerdos: "0.00" }]) }));
  await page.goto("/financiadores/planes");
  await page.getByRole("link", { name: "Actividad en hospitales", exact: true }).click();
  const region = page.getByRole("region", { name: "Actividad en hospitales", exact: true });
  await expect(region.getByRole("cell", { name: "Hospital Ficticio", exact: true })).toBeVisible();
  await expect(region.getByText("Discrepancia", { exact: true })).toBeVisible();
  const detalle = await detalleActividad(page, "Ana Ficticia", region);
  await expect(detalle.getByText("ARS 80,00", { exact: true })).toBeVisible();
  await expect(region.getByRole("button", { name: /Guardar|Crear|Registrar|Corregir/ })).toHaveCount(0);
});

for (const rol of ["admin", "operador", "auditor"]) {
  test(`${rol} consulta arancel general y acordado sin acciones de escritura`, async ({ page }) => {
    const { escrituras } = await escenario(page, { rol });
    const base = { convenio: 11, hospital: "Hospital Ficticio", codigo: "RX", arancel_general: "100.00", vigente_desde: "2026-09-01", fecha_consulta: "2026-09-15", cobrar: true, estado: "vigente", retorno_arancel_general: false };
    await page.route("**/api/financiadores/21/aranceles/**", (route) => route.fulfill({ json: lista([
      { ...base, id: 1, prestacion: "Radiografía", arancel: "100.00", origen_arancel: "general_hospital" },
      { ...base, id: 2, prestacion: "Consulta", arancel: "80.00", origen_arancel: "acordado_financiador" },
    ]) }));
    await page.goto("/financiadores/planes");
    await page.getByRole("link", { name: "Aranceles", exact: true }).click();
    const region = page.getByRole("region", { name: "Aranceles", exact: true });
    const general = region.getByRole("row").filter({ has: page.getByRole("cell", { name: "Radiografía", exact: true }) });
    await expect(general.getByRole("cell", { name: "General", exact: true })).toBeVisible();
    await expect(general.getByRole("cell", { name: "—", exact: true })).toBeVisible();
    const acordado = region.getByRole("row").filter({ has: page.getByRole("cell", { name: "Consulta", exact: true }) });
    await expect(acordado.getByRole("cell", { name: "ARS 100,00", exact: true })).toBeVisible();
    await expect(acordado.getByRole("cell", { name: "ARS 80,00", exact: true })).toBeVisible();
    await expect(acordado.getByRole("cell", { name: "Acordado", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Ayuda sobre Aranceles", exact: true }).click();
    await expect(page.getByRole("tooltip")).toContainText("La cobertura y el copago dependen del plan, el cupo y la prestación");
    await page.keyboard.press("Escape");
    await expect(region.getByRole("button")).toHaveText(["?", "Buscar", "Anterior", "Siguiente"]);
    expect(escrituras).toEqual([]);
  });
}

test("aranceles distingue datos pendientes de gratuidad y busca desde la primera página", async ({ page }) => {
  await escenario(page);
  const consultas = [];
  const base = { convenio: 11, hospital: "Hospital Ficticio", codigo: "RX", arancel_general: null, arancel: null, vigente_desde: null, fecha_consulta: "2026-09-15", cobrar: true, origen_arancel: "general_hospital", retorno_arancel_general: false };
  await page.route("**/api/financiadores/21/aranceles/**", (route) => {
    const params = new URL(route.request().url()).searchParams;
    consultas.push({ page: params.get("page"), search: params.get("search") });
    if (params.get("search")) return route.fulfill({ json: lista([]) });
    if (params.get("page") === "2") return route.fulfill({ json: { count: 11, next: null, previous: "?page=1", results: [{ ...base, id: 4, prestacion: "Control", arancel_general: "90.00", arancel: "90.00", estado: "vigente", retorno_arancel_general: true }] } });
    return route.fulfill({ json: { count: 11, next: "?page=2", previous: null, results: [
      { ...base, id: 1, prestacion: "Laboratorio", estado: "arancel_pendiente" },
      { ...base, id: 2, prestacion: "Ecografía", estado: "politica_pendiente" },
      { ...base, id: 3, prestacion: "Vacunación", estado: "sin_cobro", cobrar: false, arancel: "0.00" },
    ] } });
  });
  await page.goto("/financiadores/planes");
  await page.getByRole("link", { name: "Aranceles", exact: true }).click();
  const region = page.getByRole("region", { name: "Aranceles", exact: true });
  const pendiente = region.getByRole("row").filter({ hasText: "Laboratorio" });
  await expect(pendiente).toContainText("Arancel pendiente");
  await expect(pendiente.getByRole("cell", { name: "Sin definir", exact: true })).toBeVisible();
  await expect(pendiente).not.toContainText("ARS 0,00");
  await expect(region.getByRole("row").filter({ hasText: "Ecografía" })).toContainText("Política pendiente");
  await expect(region.getByRole("row").filter({ hasText: "Vacunación" })).toContainText("Sin cobro");
  await region.getByRole("button", { name: "Siguiente", exact: true }).click();
  const control = region.getByRole("row").filter({ hasText: "Control" });
  await expect(control.getByRole("cell", { name: "ARS 90,00", exact: true })).toBeVisible();
  await expect(control.getByRole("cell", { name: "General", exact: true })).toBeVisible();
  await region.getByLabel("Buscar por hospital o prestación").fill("Hospital sin convenio");
  await region.getByRole("button", { name: "Buscar", exact: true }).click();
  await expect(region).toContainText("No hay resultados para esta búsqueda");
  expect(consultas.at(-1)).toEqual({ page: "1", search: "Hospital sin convenio" });
});

async function fichaMock(page, persona) {
  await page.route("**/api/financiadores/21/padron/45/**", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/familia/")) return route.fulfill({ json: { titular: persona, integrantes: [persona] } });
    return route.fulfill({ json: lista([]) });
  });
}

test("editar documento conserva identificador, vínculos y PATCH parcial", async ({ page }) => {
  const { escrituras, padron, peticiones } = await escenario(page);
  padron[0].revision = 1;
  await fichaMock(page, padron[0]);
  await page.route("**/api/financiadores/21/padron/45/", async (route) => {
    if (route.request().method() === "GET") { peticiones.push("/financiadores/21/padron/45/"); return route.fulfill({ json: { ...padron[0], permisos: {} } }); }
    const body = route.request().postDataJSON();
    escrituras.push({ path: "/financiadores/21/padron/45/", method: route.request().method(), body });
    Object.assign(padron[0], { documento: body.documento, revision: 2 });
    return route.fulfill({ json: padron[0] });
  });
  await page.goto("/financiadores/padron?financiador=21");
  await page.getByRole("row").filter({ hasText: "Persona Ficticia" }).getByRole("button", { name: "Editar", exact: true }).click();
  const dialogo = page.getByRole("dialog", { name: "Editar ficha administrativa" });
  for (const titulo of ["Identidad", "Contacto", "Domicilio", "Régimen y trabajo", "Trámite y credencial", "Baja administrativa", "Grupo familiar", "Legajo administrativo"]) await expect(dialogo.getByRole("heading", { name: titulo, exact: true })).toBeVisible();
  expect(peticiones).toContain("/financiadores/21/padron/45/");
  expect(peticiones.some((path) => /\/(salud|cobranza)\//.test(path))).toBe(false);
  await dialogo.getByRole("button", { name: "Editar identidad", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(1);
  await expect(dialogo.getByLabel("Número de afiliado", { exact: true })).toHaveValue("00025");
  await dialogo.getByLabel("Documento", { exact: true }).fill("00123457");
  await dialogo.getByLabel(/^Motivo del cambio/).fill("Corrección de un dígito contrastada con el documento.");
  await dialogo.getByRole("button", { name: "Guardar cambios", exact: true }).click();
  await expect(dialogo.getByRole("heading", { name: "Identidad", exact: true })).toBeVisible();
  expect(escrituras).toEqual([{ path: "/financiadores/21/padron/45/", method: "PATCH", body: { documento: "00123457", revision: 1, motivo: "Corrección de un dígito contrastada con el documento." } }]);
  expect(padron[0]).toMatchObject({ id: 45, numero: "00025", documento: "00123457", revision: 2 });
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByRole("row").filter({ hasText: "Persona Ficticia" }).getByRole("button", { name: "Editar", exact: true })).toBeFocused();
});

test("Editar conserva borrador ante 409 y no reenvía ni consulta protegidos", async ({ page }) => {
  await page.clock.install();
  const { padron } = await escenario(page);
  padron[0].revision = 1;
  await fichaMock(page, padron[0]);
  const escrituras = [];
  let lecturas = 0;
  await page.route("**/api/financiadores/21/padron/45/", (route) => {
    if (route.request().method() === "GET") { lecturas += 1; return route.fulfill({ json: { ...padron[0], revision: lecturas === 1 ? 1 : 2, permisos: {} } }); }
    escrituras.push(route.request().postDataJSON());
    return route.fulfill({ status: 409, json: { detail: "El registro cambió.", revision: 2 } });
  });
  await page.goto("/financiadores/padron?financiador=21");
  await page.getByRole("row").filter({ hasText: "Persona Ficticia" }).getByRole("button", { name: "Editar", exact: true }).click();
  const dialogo = page.getByRole("dialog");
  await dialogo.getByRole("button", { name: "Editar contacto", exact: true }).click();
  await dialogo.getByLabel("Celular", { exact: true }).fill("0012345678");
  await dialogo.getByLabel(/^Motivo del cambio/).fill("Contacto actualizado.");
  // El cliente considera frescos los datos durante 30 segundos.
  await page.clock.fastForward(31000);
  await page.evaluate(() => window.dispatchEvent(new Event("visibilitychange")));
  await expect.poll(() => lecturas).toBeGreaterThan(1);
  await dialogo.getByRole("button", { name: "Guardar cambios", exact: true }).click();
  await expect(dialogo.getByRole("alert")).toContainText("Otra persona modificó");
  await expect(dialogo.getByLabel("Celular", { exact: true })).toHaveValue("0012345678");
  await expect(dialogo.getByRole("button", { name: "Guardar cambios", exact: true })).toBeDisabled();
  expect(escrituras).toEqual([{ celular: "0012345678", revision: 1, motivo: "Contacto actualizado." }]);
  await expect(page.getByRole("dialog")).toHaveCount(1);
});

test("plantilla visible única pide versión vigente sin etiquetas técnicas", async ({ page }) => {
  await escenario(page);
  const consultas = [];
  await page.route("**/api/financiadores/21/plantilla/**", (route) => {
    consultas.push(Object.fromEntries(new URL(route.request().url()).searchParams));
    return route.fulfill({ contentType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers: { "Content-Disposition": 'attachment; filename="plantilla-padron.xlsx"' }, body: "xlsx-ficticio" });
  });
  await page.goto("/financiadores/padron?financiador=21");
  await page.getByRole("button", { name: "Importar Excel", exact: true }).click();
  await expect(page.getByLabel("Versión de plantilla")).toHaveCount(0);
  await expect(page.getByRole("dialog")).not.toContainText(/v1|v2|Padrón ampliado/);
  const descarga = page.waitForEvent("download");
  await page.getByRole("button", { name: "Descargar plantilla", exact: true }).click();
  expect((await descarga).suggestedFilename()).toBe("plantilla-padron.xlsx");
  expect(consultas).toEqual([{ tipo: "padron", version: "2" }]);
});

test("administrador modifica rol y desactiva acceso sin enviar contraseña", async ({ page }) => {
  const { escrituras } = await escenario(page);
  await page.route("**/api/financiadores/21/usuarios/**", (route) => route.request().method() === "GET" ? route.fulfill({ json: lista([{ id: 71, email: "segundo@example.test", nombre: "Usuario Ficticio", rol: "operador", activo: true }]) }) : route.fallback());
  await page.goto("/financiadores/planes");
  await page.getByRole("link", { name: "Usuarios", exact: true }).click();
  await page.getByRole("button", { name: "Cambiar acceso" }).click();
  await elegirOpcion(page.getByRole("combobox", { name: "Rol", exact: true }), "auditor");
  await page.getByRole("checkbox", { name: "Acceso activo a este financiador" }).uncheck();
  await page.getByRole("button", { name: "Guardar", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Acceso actualizado.");
  expect(escrituras[0].body).toEqual({ email: "segundo@example.test", nombre: "Usuario Ficticio", rol: "auditor", activo: false, resuelve_autorizaciones: false });
});

test("permite retomar un lote fuera de la primera página", async ({ page }) => {
  await escenario(page);
  const lote = { id: 2, tipo: "consumos", estado: "preview", resumen: { total: 1, valida: 1, aplicada: 0, rechazada: 0 }, filas: [] };
  await page.route("**/api/financiadores/21/importaciones/**", (route) => {
    const pagina = new URL(route.request().url()).searchParams.get("page");
    return route.fulfill({ json: pagina === "2" ? lista([lote]) : { count: 26, next: "?page=2", previous: null, results: [{ ...lote, id: 40, estado: "aplicada" }] } });
  });
  await page.goto("/financiadores/planes");
  await page.getByRole("link", { name: "Consumos externos" }).click();
  await page.getByRole("button", { name: "Importar Excel" }).click();
  const dialogo = page.getByRole("dialog");
  await dialogo.getByRole("button", { name: "Importaciones registradas" }).click();
  await dialogo.getByRole("button", { name: "Siguiente", exact: true }).click();
  await dialogo.getByRole("button", { name: "Importación 2" }).click();
  await expect(dialogo.getByRole("button", { name: "Importar 1 fila válida" })).toBeVisible();
});

test("desactivar un plan conserva su código y lo retira de nuevas afiliaciones", async ({ page }) => {
  const { escrituras } = await escenario(page);
  await page.goto("/financiadores/planes");
  await page.getByRole("button", { name: "Editar plan" }).click();
  const dialogo = page.getByRole("dialog");
  await dialogo.getByRole("button", { name: "Ver ayuda", exact: true }).click();
  await expect(dialogo).toContainText("las asignaciones existentes se mantienen");
  await page.keyboard.press("Escape");
  await expect(dialogo.getByLabel("Código del plan")).toHaveCount(0);
  await dialogo.getByLabel("Nombre del plan").fill("Plan Río anterior");
  await dialogo.getByRole("checkbox", { name: "Plan activo para nuevas asignaciones" }).uncheck();
  await dialogo.getByRole("button", { name: "Guardar plan" }).click();
  expect(escrituras).toEqual([]);
  await dialogo.getByLabel("Motivo", { exact: true }).fill("El plan deja de recibir nuevas afiliaciones.");
  await dialogo.getByRole("button", { name: "Guardar plan" }).click();
  await expect(page.getByRole("row").filter({ hasText: "Plan Río anterior" })).toContainText("Inactivo");
  expect(escrituras[0]).toEqual({ path: "/financiadores/21/editar-plan/", body: { plan: 31, nombre: "Plan Río anterior", activo: false, motivo: "El plan deja de recibir nuevas afiliaciones.", tipo: "" } });
  await page.getByRole("link", { name: "Padrón de afiliados", exact: true }).click();
  await page.getByRole("button", { name: "Registrar afiliación", exact: true }).click();
  await completarIdentificacion(page);
  await page.getByRole("button", { name: "Siguiente: Afiliación" }).click();
  expect((await opcionesDe(page.getByRole("combobox", { name: /^Plan/ }))).map((o) => o.label)).toEqual(["Seleccionar"]);
});

async function completarIdentificacion(page) {
  await page.getByLabel("Número de documento").fill("30123456");
  await page.getByRole("textbox", { name: /^CUIL/ }).fill("20301234563");
  await page.getByLabel("Apellidos").fill("González Pérez");
  await page.getByLabel("Nombres").fill("María José");
  await page.getByLabel("Número de afiliado").fill("00099");
}

test("registrar afiliación es una pantalla por pasos con borrador, descarte y alta con obligatorios", async ({ page }) => {
  const { escrituras } = await escenario(page, { rol: "operador" });
  await page.goto("/financiadores/padron");
  await page.getByRole("button", { name: "Registrar afiliación", exact: true }).click();
  await expect(page).toHaveURL(/\/financiadores\/padron\/nuevo\?/);
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Registrar afiliación" })).toBeVisible();

  await page.getByRole("button", { name: "Siguiente: Afiliación" }).click();
  await expect(page.getByRole("alert")).toContainText("Revisá 4 campos antes de continuar");
  await expect(page.getByRole("heading", { name: "1. Identificación" })).toBeVisible();

  await page.getByLabel("Número de documento").fill("00123456");
  await page.getByLabel("Apellidos").click();
  await expect(page.getByRole("link", { name: "Abrir su ficha" })).toHaveAttribute("href", /\/financiadores\/padron\/45\?/);
  await completarIdentificacion(page);
  await expect(page.getByRole("textbox", { name: /^CUIL/ })).toHaveValue("20-30123456-3");
  await page.getByRole("button", { name: "Siguiente: Afiliación" }).click();
  await expect(page.getByRole("heading", { name: "2. Afiliación" })).toBeVisible();

  await page.reload();
  await expect(page.getByRole("status").filter({ hasText: "Retomaste el borrador" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "2. Afiliación" })).toBeVisible();
  await elegirOpcion(page.getByRole("combobox", { name: /^Plan/ }), "31");
  await page.getByLabel("Delegación").fill("Sede Central");
  await page.getByLabel("Motivo del alta").fill("Adhesión voluntaria");
  await page.getByRole("radio", { name: "Familiar de un titular existente" }).check();
  await page.getByRole("button", { name: "Siguiente: Contacto" }).click();
  await expect(page.getByRole("alert")).toContainText("Revisá 2 campos antes de continuar");
  await page.getByRole("radio", { name: "Titular", exact: true }).check();
  await page.getByRole("button", { name: "Siguiente: Contacto" }).click();
  await expect(page.getByRole("heading", { name: "3. Contacto y domicilio" })).toBeVisible();

  await page.getByRole("button", { name: "Cancelar", exact: true }).click();
  const dialogo = page.getByRole("dialog", { name: "¿Descartar los datos cargados?" });
  await expect(dialogo.getByRole("button", { name: "Seguir editando" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(dialogo).toHaveCount(0);
  expect(escrituras).toEqual([]);

  await page.getByRole("button", { name: "Registrar ahora" }).click();
  await expect(page).toHaveURL(/\/financiadores\/padron\/99\?/);
  expect(escrituras).toHaveLength(1);
  expect(escrituras[0].path).toBe("/financiadores/21/padron/");
  expect(escrituras[0].body).toEqual({ solo_crear: true, cobertura_habilitada: true, nombre: "María José González Pérez", tipo_documento: "DNI", documento: "30123456", cuil: "20301234563", apellidos: "González Pérez", nombres: "María José", numero: "00099", plan: 31, desde: expect.any(String), delegacion: "Sede Central", motivo: "Adhesión voluntaria" });
  expect(await page.evaluate(() => Object.keys(localStorage).filter((k) => k.startsWith("salud.alta-afiliado.")))).toEqual([]);
});

test("descartar el alta borra el borrador y vuelve al padrón", async ({ page }) => {
  const { escrituras } = await escenario(page, { rol: "operador" });
  await page.goto("/financiadores/padron/nuevo?financiador=21");
  await page.getByLabel("Apellidos").fill("Borrador");
  await page.getByRole("button", { name: "Cancelar", exact: true }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Descartar" }).click();
  await expect(page).toHaveURL(/\/financiadores\/padron\?/);
  expect(await page.evaluate(() => Object.keys(localStorage).filter((k) => k.startsWith("salud.alta-afiliado.")))).toEqual([]);
  expect(escrituras).toEqual([]);
});

test("finalizar afiliación exige motivo y permite reactivarla sin reiniciar cupos", async ({ page }) => {
  const { escrituras, planes } = await escenario(page, { rol: "operador" });
  planes[21].push({ id: 33, codigo: "ANT", nombre: "Plan inactivo", activo: false });
  await page.goto("/financiadores/padron");
  await page.getByRole("button", { name: "Columnas visibles" }).click();
  await page.getByRole("checkbox", { name: "Finalización de afiliación", exact: true }).check();
  const afiliado = page.getByRole("row").filter({ hasText: "Persona Ficticia" });
  await afiliado.getByRole("button", { name: "Finalizar", exact: true }).click();
  let dialogo = page.getByRole("dialog", { name: "Finalizar afiliación" });
  await dialogo.getByRole("button", { name: "Ver ayuda", exact: true }).click();
  await expect(dialogo).toContainText("No genera deuda automática al paciente");
  await page.keyboard.press("Escape");
  await dialogo.getByRole("button", { name: "Cancelar" }).click();
  expect(escrituras).toEqual([]);
  await afiliado.getByRole("button", { name: "Finalizar", exact: true }).click();
  await dialogo.getByLabel("Motivo", { exact: true }).fill("Baja solicitada por cambio de financiador.");
  await dialogo.getByRole("button", { name: "Confirmar finalización" }).click();
  await expect(afiliado.getByRole("cell", { name: "Finalizada", exact: true })).toBeVisible();
  await expect(afiliado.locator('td[data-label="Finalización de afiliación"]')).toContainText("15/9/2026");
  await afiliado.getByRole("button", { name: "Reactivar", exact: true }).click();
  dialogo = page.getByRole("dialog", { name: "Reactivar afiliación" });
  await dialogo.getByRole("button", { name: "Ver ayuda", exact: true }).click();
  await expect(dialogo).toContainText("el cupo no se reinicia");
  await page.keyboard.press("Escape");
  expect((await opcionesDe(dialogo.getByRole("combobox", { name: "Plan", exact: true }))).map((o) => o.label)).toEqual(["Sin plan", "Plan Río"]);
  await elegirOpcion(dialogo.getByRole("combobox", { name: "Plan", exact: true }), "31");
  await dialogo.getByLabel("Motivo", { exact: true }).fill("Reingreso confirmado por el afiliado.");
  await dialogo.getByRole("button", { name: "Confirmar reactivación" }).click();
  await expect(afiliado.getByText("Vigente", { exact: true })).toBeVisible();
  expect(escrituras.map((item) => item.path)).toEqual(["/financiadores/21/finalizar-afiliacion/", "/financiadores/21/reactivar-afiliacion/"]);
  expect(escrituras[1].body).toEqual({ afiliado: 45, plan: 31, motivo: "Reingreso confirmado por el afiliado." });
});

test("el error de finalización conserva el motivo y no afirma un cambio de vigencia", async ({ page }) => {
  await escenario(page);
  await page.route("**/api/financiadores/21/finalizar-afiliacion/", (route) => route.fulfill({ status: 403, json: { detail: "El acceso fue revocado." } }));
  await page.goto("/financiadores/padron");
  await page.getByRole("row").filter({ hasText: "Persona Ficticia" }).getByRole("button", { name: "Finalizar", exact: true }).click();
  const dialogo = page.getByRole("dialog", { name: "Finalizar afiliación" });
  await dialogo.getByLabel("Motivo", { exact: true }).fill("Solicitud verificada.");
  await dialogo.getByRole("button", { name: "Confirmar finalización" }).click();
  await expect(dialogo.getByRole("alert")).toContainText("El acceso fue revocado");
  await expect(dialogo.getByLabel("Motivo", { exact: true })).toHaveValue("Solicitud verificada.");
  await expect(page.getByRole("status")).toHaveCount(0);
});

test("auditor consulta planes y padrón sin administrar su vigencia", async ({ page }) => {
  await escenario(page, { rol: "auditor" });
  await page.goto("/financiadores/planes");
  await expect(celdaPlan(page, "Plan Río", "BAS")).toBeVisible();
  await expect(page.getByRole("button", { name: "Editar plan" })).toHaveCount(0);
  await page.getByRole("link", { name: "Padrón de afiliados", exact: true }).click();
  await expect(page.getByRole("cell", { name: "Persona Ficticia", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Editar", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /^(Finalizar|Reactivar)$/ })).toHaveCount(0);
});

test("desde el padrón abre la ficha con prestaciones y autorizaciones sin justificación", async ({ page }) => {
  await escenario(page, { rol: "auditor" });
  await page.route("**/api/financiadores/21/ficha-afiliado*/**", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/ficha-afiliado-autorizaciones/")) return route.fulfill({ json: { ...lista([{ id: 80, prestacion_nombre: "Consulta autorizada", codigo: "CONS", institucion_nombre: "Hospital vecino", estado: "pendiente", urgente: false, cantidad_solicitada: 1, creado: "2026-09-01T12:00:00Z", justificacion: "Justificación secreta" }]), count: 1 } });
    return route.fulfill({ json: { ...lista([{ id: 70, fecha: "2026-09-01", prestacion: "Consulta", codigo: "CONS", hospital: "Hospital vecino", estado: "realizada", acceso: "vigente" }]), count: 1, afiliado: { id: 45, nombre: "Persona Ficticia", documento: "00123456", numero: "00025", plan: 31, plan_nombre: "Plan Río", desde: "2026-01-01", finalizado_en: null, estado: "vigente" }, limite_exportacion: 5000 } });
  });
  await page.goto("/financiadores/padron?financiador=21&estado=todos");
  await page.getByRole("link", { name: "Persona Ficticia" }).click();
  await expect(page.getByRole("heading", { name: "Persona Ficticia", exact: true, level: 1 })).toBeVisible();
  await page.getByRole("tab", { name: "Cobertura y actividad" }).click();
  await expect(page.getByRole("region", { name: "Prestaciones" })).toContainText("Hospital vecino");
  await expect(page.getByRole("region", { name: "Autorizaciones", exact: true })).toContainText("Consulta autorizada");
  await expect(page.getByText("Justificación secreta")).toHaveCount(0);
  await page.getByRole("link", { name: /Volver al padrón/ }).click();
  await expect(page).toHaveURL(/estado=todos/);
});

test("Historia clínica desde la ficha exige motivo y descarta evoluciones al cerrar", async ({ page }) => {
  await escenario(page, { designado: true });
  const consultas = [];
  await page.route("**/api/financiadores/21/ficha-afiliado*/**", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/ficha-afiliado-autorizaciones/")) return route.fulfill({ json: lista([]) });
    return route.fulfill({ json: { ...lista([]), afiliado: { id: 45, nombre: "Persona Ficticia", documento: "00123456", numero: "00025", plan_nombre: "Plan Río", desde: "2026-01-01", estado: "vigente" }, resumen: { realizadas: 1, cubiertas_realizadas: 1, importe_asignado: "80.00" }, cupos: [], historial: [] } });
  });
  await page.route("**/api/financiadores/21/ficha-historia-casos/**", (route) => route.fulfill({ json: lista([{ id: 91, institucion: { id: 2, nombre: "Hospital vecino" }, creado: "2026-09-01T12:00:00Z", estado: "atendido", acceso: "vigente", evoluciones_firmadas: 1 }]) }));
  await page.route("**/api/financiadores/21/ficha-historia-evoluciones/**", (route) => { consultas.push(route.request().postDataJSON()); return route.fulfill({ json: [{ id: 92, titulo: "Evolución firmada", contenido: "Primera línea\nSegunda línea", fecha: "2026-09-02T12:00:00Z", autor: "Dra. Ejemplo", matricula: "MN 123" }] }); });
  await page.goto("/financiadores/padron?financiador=21&estado=todos");
  // La historia clínica vive en la ficha: se entra por el nombre del afiliado.
  await page.getByRole("link", { name: "Persona Ficticia" }).click();
  await expect(page).toHaveURL(/\/financiadores\/padron\/45\?/);
  await expect(page.getByRole("heading", { name: "Persona Ficticia", exact: true, level: 1 })).toBeVisible();
  await page.getByRole("tab", { name: "Historia clínica" }).click();
  const historia = page.getByRole("region", { name: "Historia clínica", exact: true });
  await historia.getByRole("button", { name: "Ver evoluciones" }).click();
  await expect(historia.getByRole("button", { name: "Confirmar motivo" })).toBeDisabled();
  await historia.getByLabel("Motivo de consulta").fill("Auditoría médica del convenio");
  await historia.getByRole("button", { name: "Confirmar motivo" }).click();
  await expect(historia).toContainText("Evolución firmada");
  expect(consultas).toEqual([{ afiliado: 45, caso: 91, motivo: "Auditoría médica del convenio" }]);
  await historia.getByRole("button", { name: "Cerrar evoluciones" }).click();
  await expect(historia).not.toContainText("Evolución firmada");
});

test("Historia clínica no es una acción de la fila, ni para el admin", async ({ page }) => {
  await escenario(page, { rol: "admin" });
  await page.goto("/financiadores/padron?financiador=21");
  const fila = page.getByRole("row").filter({ hasText: "Persona Ficticia" });
  await expect(fila.getByRole("button", { name: "Editar", exact: true })).toBeVisible();
  await expect(fila.getByRole("button", { name: "Historia clínica", exact: true })).toHaveCount(0);
  await expect(fila.getByRole("link", { name: "Persona Ficticia" })).toBeVisible();
});

test("las búsquedas de consumos, aranceles y catálogo no muestran restos de JSX", async ({ page }) => {
  await escenario(page, { plataforma: true });
  for (const seccion of ["consumos", "aranceles"]) {
    await page.goto(`/financiadores/${seccion}?financiador=21`);
    const buscar = page.getByRole("button", { name: "Buscar", exact: true });
    await expect(buscar).toBeVisible();
    expect(await buscar.locator("xpath=ancestor::form").innerText()).not.toContain("}");
  }
});

test("plataforma navega la ficha con su propio menú, como en el portal", async ({ page }) => {
  await escenario(page, { plataforma: true });
  await page.route("**/api/financiadores/21/ficha-afiliado*/**", (route) => route.fulfill({ json: { ...lista([]), afiliado: { id: 45, nombre: "Persona Ficticia", documento: "00123456", numero: "00025", desde: "2026-01-01", estado: "vigente" }, cupos: [], historial: [] } }));
  await page.goto("/financiadores/padron/45?financiador=21");
  await expect(page.getByRole("heading", { name: "Persona Ficticia", exact: true, level: 1 })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Menú de plataforma" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Menú del financiador" })).toHaveCount(0);
});

test("la ficha conserva el menú completo del financiador", async ({ page }) => {
  await escenario(page, { rol: "admin" });
  await page.route("**/api/financiadores/21/ficha-afiliado*/**", (route) => route.fulfill({ json: { ...lista([]), afiliado: { id: 45, nombre: "Persona Ficticia", documento: "00123456", numero: "00025", desde: "2026-01-01", estado: "vigente" }, cupos: [], historial: [] } }));
  await page.goto("/financiadores/padron/45?financiador=21&regimen=pasivo");
  const menu = page.getByRole("navigation", { name: "Menú del financiador" });
  for (const nombre of ["Inicio", "Planes", "Padrón de afiliados", "Convenios", "Usuarios"]) await expect(menu.getByRole("link", { name: nombre, exact: true })).toBeVisible();
  await expect(menu.getByRole("link", { name: "Padrón de afiliados", exact: true })).toHaveAttribute("href", /regimen=pasivo/);
  await expect(menu.getByRole("link", { name: "Padrón de afiliados", exact: true })).toHaveAttribute("aria-current", "page");
  await expect(menu.getByRole("link", { name: "Planes", exact: true })).toHaveAttribute("href", "/financiadores/planes?financiador=21");
});

test("operador sin designación no ve Historia clínica", async ({ page }) => {
  await escenario(page, { rol: "operador" });
  await page.goto("/financiadores/padron?financiador=21");
  await expect(page.getByRole("row").filter({ hasText: "Persona Ficticia" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Historia clínica", exact: true })).toHaveCount(0);
});

test("auditor no ve Historia clínica en padrón ni ficha", async ({ page }) => {
  await escenario(page, { rol: "auditor" });
  await page.route("**/api/financiadores/21/ficha-afiliado*/**", (route) => route.fulfill({ json: { ...lista([]), afiliado: { id: 45, nombre: "Persona Ficticia", documento: "00123456", numero: "00025", desde: "2026-01-01", estado: "vigente" }, cupos: [], historial: [] } }));
  await page.goto("/financiadores/padron?financiador=21");
  await expect(page.getByRole("button", { name: "Historia clínica", exact: true })).toHaveCount(0);
  await page.getByRole("link", { name: "Persona Ficticia" }).click();
  await expect(page.getByRole("tab", { name: "Historia clínica" })).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Historia clínica", exact: true })).toHaveCount(0);
});

test("convenios conserva el histórico y sólo acepta o rechaza la propuesta de contraparte", async ({ page }) => {
  const { escrituras } = await escenario(page);
  const convenios = [
    { id: 11, institucion_nombre: "Hospital activo", estado: "activo", propuesto_por: "hospital", aceptado_en: "2026-01-01T12:00:00Z" },
    { id: 12, institucion_nombre: "Hospital proponente", estado: "propuesto", propuesto_por: "hospital" },
    { id: 13, institucion_nombre: "Hospital invitado", estado: "propuesto", propuesto_por: "financiador" },
    { id: 14, institucion_nombre: "Hospital anterior", estado: "finalizado", cerrado_en: "2026-08-31T12:00:00Z", motivo_cierre: "Convenio anterior vencido." },
  ];
  await page.route("**/api/financiadores/21/convenios/**", (route) => route.fulfill({ json: lista(convenios) }));
  await page.goto("/financiadores/convenios");
  await expect(page.getByRole("row").filter({ hasText: "Hospital invitado" }).getByRole("button")).toHaveCount(0);
  await expect(page.getByRole("row").filter({ hasText: "Hospital anterior" })).toContainText("Convenio anterior vencido.");
  await page.getByRole("row").filter({ hasText: "Hospital activo" }).getByRole("button", { name: "Cerrar convenio" }).click();
  let dialogo = page.getByRole("dialog");
  await dialogo.getByRole("button", { name: "Ver ayuda", exact: true }).click();
  await expect(dialogo).toContainText("Se conservan reservas y cargos anteriores");
  await page.keyboard.press("Escape");
  await dialogo.getByLabel("Motivo", { exact: true }).fill("Finalización acordada con el hospital.");
  await dialogo.getByRole("button", { name: "Confirmar cierre" }).click();
  await expect(page.getByRole("status")).toContainText("Se conservaron los registros anteriores");
  await page.getByRole("row").filter({ hasText: "Hospital proponente" }).getByRole("button", { name: "Rechazar propuesta" }).click();
  dialogo = page.getByRole("dialog");
  await dialogo.getByLabel("Motivo", { exact: true }).fill("Las condiciones requieren otra propuesta.");
  await dialogo.getByRole("button", { name: "Confirmar rechazo" }).click();
  await expect(dialogo).toHaveCount(0);
  expect(escrituras).toEqual([
    { path: "/financiadores/21/cerrar-convenio/", body: { convenio: 11, motivo: "Finalización acordada con el hospital." } },
    { path: "/financiadores/21/rechazar-convenio/", body: { convenio: 12, motivo: "Las condiciones requieren otra propuesta." } },
  ]);
});

test("actividad identifica el acceso mínimo a una operación histórica pendiente", async ({ page }) => {
  await escenario(page, { rol: "auditor" });
  await page.route("**/api/financiadores/21/actividad/**", (route) => route.fulfill({ json: actividadRespuesta([{ ...actividadBase, hospital: "Hospital anterior", estado_cobro: "pendiente", acceso: "pendiente_historico" }]) }));
  await page.goto("/financiadores/actividad");
  const region = page.getByRole("region", { name: "Actividad en hospitales", exact: true });
  await page.getByRole("button", { name: "Ayuda sobre Actividad en hospitales", exact: true }).click();
  await expect(page.getByRole("tooltip")).toContainText("sólo se muestran operaciones históricas pendientes de resolución");
  await page.keyboard.press("Escape");
  const detalle = await detalleActividad(page, "Ana Ficticia", region);
  await expect(detalle.getByText("Histórico pendiente", { exact: true })).toBeVisible();
  await expect(region.getByRole("link", { name: /historia/i })).toHaveCount(0);
});

test("hospital cierra o rechaza convenios con motivo y muestra los estados finales", async ({ page }) => {
  const { escritos } = await hospital(page);
  await page.route("**/api/coberturas/opciones/**", (route) => route.fulfill({ json: { configuracion: { activo: true }, permisos: { configurar: true }, convenios: [
    { id: 11, financiador_nombre: "Mutual activa", estado: "activo", propuesto_por: "hospital" },
    { id: 12, financiador_nombre: "Mutual proponente", estado: "propuesto", propuesto_por: "financiador" },
    { id: 13, financiador_nombre: "Mutual anterior", estado: "rechazado", cerrado_en: "2026-08-31T12:00:00Z", motivo_cierre: "Propuesta rechazada por condiciones." },
  ] } }));
  await page.goto("/finanzas/coberturas");
  await page.getByRole("tab", { name: "Configuración" }).click();
  await expect(page.getByText("Mutual anterior · Rechazado", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Cerrar convenio" }).click();
  await page.getByRole("dialog").getByLabel("Motivo", { exact: true }).fill("Cierre confirmado con la mutual.");
  await page.getByRole("button", { name: "Confirmar cierre" }).click();
  await expect(page.getByRole("status")).toContainText("Convenio actualizado");
  await page.getByRole("button", { name: "Rechazar propuesta" }).click();
  await page.getByRole("dialog").getByLabel("Motivo", { exact: true }).fill("El hospital no acepta las condiciones propuestas.");
  await page.getByRole("button", { name: "Confirmar rechazo" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(escritos.map((item) => item.path)).toEqual(["/api/coberturas/cerrar-convenio/", "/api/coberturas/rechazar-convenio/"]);
  expect(escritos[1].body).toEqual({ convenio: 12, motivo: "El hospital no acepta las condiciones propuestas." });
});

test("auditoría del hospital filtra las consultas de financiadores y explica su alcance", async ({ page }) => {
  await hospital(page);
  const filtros = [];
  await page.route("**/api/usuarios/me/", (route) => route.fulfill({ json: { id: 9, email: "hospital@example.test", capacidades_por_institucion: { 2: ["auditoria"] }, roles_por_institucion: { 2: ["director"] } } }));
  await page.route("**/api/accesos-clinicos/**", (route) => {
    filtros.push(new URL(route.request().url()).searchParams.get("tipo"));
    return route.fulfill({ json: lista([{ id: 1, momento: "2026-09-15T12:00:00Z", usuario: 19, usuario_nombre: "Operadora de mutual", usuario_email: "mutual@example.test", paciente: "Persona Ficticia", documento: "00123456", ciudadano: 4, institucion: 2, institucion_nombre: "Hospital de prueba", tipo: "financiador", tipo_display: "Consulta de un financiador", recurso: "financiadores-actividad", resultados: 1, detalle: "financiador=21 afiliado=45 acceso=pendiente_historico" }]) });
  });
  await page.goto("/accesos");
  await expect(page.getByRole("heading", { name: "Registro de accesos" })).toBeVisible();
  await page.getByText("Qué registra este listado", { exact: true }).click();
  await expect(page.getByText(/Consultar esa actividad no permite abrir la historia clínica/)).toBeVisible();
  await elegirOpcion(page.getByRole("combobox", { name: "Todo tipo de acceso", exact: true }), "financiador");
  await expect(page).toHaveURL(/tipo=financiador/);
  await expect(page.getByText("actividad hospitalaria del afiliado", { exact: true })).toBeVisible();
  await expect(page.getByText(/1 resultado.*financiador 21.*histórico pendiente/)).toBeVisible();
  expect(filtros).toContain("financiador");
});


test("exportar XLSX usa consulta aplicada y columnas sin página ni contexto UI", async ({ page }) => {
  await escenario(page);
  const consultas = [];
  await page.route("**/api/financiadores/21/padron/exportar/**", (route) => {
    consultas.push({ method: route.request().method(), params: Object.fromEntries(new URL(route.request().url()).searchParams) });
    return route.fulfill({ contentType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers: { "Content-Disposition": 'attachment; filename="padron-ficticio.xlsx"' }, body: Buffer.from([0x50, 0x4b, 0x03, 0x04]) });
  });
  await page.goto("/financiadores/padron?financiador=21&estado=todos&ordering=-nombre&search=Ficticia&columnas=nombre,numero,documento");
  const descarga = page.waitForEvent("download");
  await page.getByRole("button", { name: "Exportar XLSX", exact: true }).click();
  expect((await descarga).suggestedFilename()).toBe("padron-ficticio.xlsx");
  expect(consultas).toEqual([{ method: "GET", params: { estado: "todos", ordering: "-nombre", search: "Ficticia", columnas: "nombre,numero,documento", formato: "xlsx" } }]);
});


test("ficha móvil conserva un diálogo en familia, legajo y salud designada", async ({ page }) => {
  const { padron } = await escenario(page);
  padron[0].revision = 1;
  await page.setViewportSize({ width: 390, height: 844 });
  await fichaMock(page, padron[0]);
  const protegidos = [];
  await page.route("**/api/financiadores/21/padron/45/salud/", (route) => { protegidos.push(route.request().method()); return route.fulfill({ json: { revision: 1, cronicas: "Dato ficticio" } }); });
  await page.route("**/api/financiadores/21/padron/45/", (route) => route.fulfill({ json: { ...padron[0], permisos: { salud_consulta: true, salud_edicion: true, cobranza_consulta: false, cobranza_edicion: false } } }));
  await page.goto("/financiadores/padron?financiador=21");
  await page.getByRole("row").filter({ hasText: "Persona Ficticia" }).getByRole("button", { name: "Editar", exact: true }).click();
  const dialogo = page.getByRole("dialog");
  await expect(dialogo.getByRole("heading", { name: "Condiciones de salud informadas", exact: true })).toBeVisible();
  await expect(dialogo.getByRole("heading", { name: "Cobranza administrativa informada", exact: true })).toHaveCount(0);
  for (const accion of ["Editar vínculo familiar", "Registrar presentación", "Editar condiciones de salud"]) {
    await dialogo.getByRole("button", { name: accion, exact: true }).click();
    await expect(page.getByRole("dialog")).toHaveCount(1);
    await expect(dialogo.getByRole("button", { name: "Guardar cambios", exact: true })).toBeVisible();
    await page.keyboard.press("Tab");
    expect(await dialogo.evaluate((el) => el.contains(document.activeElement))).toBe(true);
    await dialogo.getByRole("button", { name: "Cancelar", exact: true }).click();
  }
  expect(protegidos).toEqual(["GET"]);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
});


test("exportación tardía no entrega archivo tras cambiar de organización", async ({ page }) => {
  await escenario(page);
  let liberar;
  const bloqueo = new Promise((resolve) => { liberar = resolve; });
  await page.route("**/api/financiadores/21/padron/exportar/**", async (route) => {
    await bloqueo;
    await route.fulfill({ contentType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers: { "Content-Disposition": 'attachment; filename="padron-anterior.xlsx"' }, body: Buffer.from([0x50, 0x4b, 0x03, 0x04]) });
  });
  await page.goto("/financiadores/padron?financiador=21");
  const solicitud = page.waitForRequest((r) => r.url().includes("/21/padron/exportar/"));
  await page.getByRole("button", { name: "Exportar XLSX", exact: true }).click();
  await solicitud;
  await expect(page.getByRole("button", { name: "Exportando…", exact: true })).toBeDisabled();
  await elegirOpcion(page.getByRole("combobox", { name: "Financiador", exact: true }), "22");
  await expect(page).toHaveURL(/financiador=22/);
  const descarga = page.waitForEvent("download", { timeout: 1000 }).catch(() => null);
  liberar();
  expect(await descarga).toBeNull();
  await expect(page.getByRole("button", { name: "Exportar XLSX", exact: true })).toBeEnabled();
});


async function consultaPadronMock(page) {
  const { padron, escrituras } = await escenario(page);
  const consultas = [];
  await page.route("**/api/financiadores/21/padron/?**", (route) => {
    const request = route.request();
    consultas.push({ method: request.method(), params: Object.fromEntries(new URL(request.url()).searchParams) });
    if (request.method() !== "GET") return route.fulfill({ status: 405, json: { detail: "La consulta requiere GET." } });
    const params = new URL(request.url()).searchParams;
    return route.fulfill({ json: { count: 30, next: params.get("page") === "3" ? null : "?page=2", previous: null, results: padron } });
  });
  return { consultas, escrituras };
}

const contextoBusquedaPadron = "financiador=21&estado=todos&page=2&ordering=-nombre&columnas=nombre,numero,documento&regimen=dependencia&flt_localidad=Córdoba";
const filtrosBusquedaPadron = { ordering: "-nombre", columnas: "nombre,numero,documento", regimen: "dependencia", flt_localidad: "Córdoba", page_size: "10" };

test("búsqueda global de padrón envía DNI CUIL apellido y número por GET preservando contexto", async ({ page }) => {
  const { consultas, escrituras } = await consultaPadronMock(page);
  for (const texto of ["00123456", "20123456786", "Pérez", "00025"]) {
    await page.goto(`/financiadores/padron?${contextoBusquedaPadron}`);
    const buscar = page.getByRole("searchbox", { name: "Buscar por afiliado, documento o nombre", exact: true });
    await expect(buscar).toBeVisible();
    await expect.poll(() => consultas.at(-1)?.params.page).toBe("2");
    const antes = consultas.length;
    await buscar.fill(`  ${texto}  `);
    expect(consultas.length).toBe(antes);
    await buscar.press("Enter");
    await expect.poll(() => consultas.at(-1)).toEqual({ method: "GET", params: { ...filtrosBusquedaPadron, estado: "todos", search: texto, page: "1" } });
    const url = new URL(page.url());
    expect(url.searchParams.has("page")).toBe(false);
    expect(url.searchParams.get("financiador")).toBe("21");
    expect(url.searchParams.get("search")).toBe(texto);
    await page.reload();
    await expect(buscar).toHaveValue(texto);
  }
  await page.getByRole("searchbox", { name: "Buscar por afiliado, documento o nombre", exact: true }).fill("");
  await page.getByRole("searchbox", { name: "Buscar por afiliado, documento o nombre", exact: true }).press("Enter");
  await expect.poll(() => consultas.at(-1)).toEqual({ method: "GET", params: { ...filtrosBusquedaPadron, estado: "todos", page: "1" } });
  expect(new URL(page.url()).searchParams.has("search")).toBe(false);
  expect(escrituras).toEqual([]);
});

test("Plan y Estado globales de padrón vuelven a página uno sin perder búsqueda filtros columnas ni orden", async ({ page }) => {
  const { consultas, escrituras } = await consultaPadronMock(page);
  await page.goto(`/financiadores/padron?${contextoBusquedaPadron}&search=previo&derecho=finalizadas`);
  await expect(page.getByRole("combobox", { name: "Estado", exact: true })).toHaveAttribute("data-value", "finalizadas");
  await elegirOpcion(page.getByRole("combobox", { name: "Plan", exact: true }), "31");
  await expect.poll(() => consultas.at(-1)).toEqual({ method: "GET", params: { ...filtrosBusquedaPadron, estado: "todos", derecho: "finalizadas", search: "previo", plan: "31", page: "1" } });
  expect(new URL(page.url()).searchParams.has("page")).toBe(false);
  const segundaPagina = new URL(page.url()); segundaPagina.searchParams.set("page", "2");
  await page.goto(segundaPagina.href);
  await expect.poll(() => consultas.at(-1)?.params.page).toBe("2");
  await elegirOpcion(page.getByRole("combobox", { name: "Estado", exact: true }), "vigentes");
  await expect.poll(() => consultas.at(-1)).toEqual({ method: "GET", params: { ...filtrosBusquedaPadron, estado: "vigentes", search: "previo", plan: "31", page: "1" } });
  expect(new URL(page.url()).searchParams.has("derecho")).toBe(false);
  await elegirOpcion(page.getByRole("combobox", { name: "Plan", exact: true }), "");
  await expect.poll(() => consultas.at(-1)).toEqual({ method: "GET", params: { ...filtrosBusquedaPadron, estado: "vigentes", search: "previo", page: "1" } });
  await page.reload();
  await expect(page.getByRole("searchbox", { name: "Buscar por afiliado, documento o nombre", exact: true })).toHaveValue("previo");
  await expect(page.getByRole("combobox", { name: "Estado", exact: true })).toHaveAttribute("data-value", "vigentes");
  expect(escrituras).toEqual([]);
});


test("historial muestra importación humana sin reescribir motivos libres", async ({ page }) => {
  const { padron } = await escenario(page);
  await fichaMock(page, padron[0]);
  await page.route("**/api/financiadores/21/padron/45/", (route) => route.fulfill({ json: { ...padron[0], revision: 1, permisos: {} } }));
  await page.route("**/api/financiadores/21/padron/45/historial/**", (route) => route.fulfill({ json: lista([
    { id: 1, registrado: "2026-10-13T12:00:00Z", origen: "importacion", lote: 9, motivo: "Importación v2 de padrón" },
    { id: 2, registrado: "2026-10-13T12:00:00Z", origen: "manual", motivo: "Importación v2 de padrón" },
    { id: 3, registrado: "2026-10-13T12:00:00Z", origen: "importacion", lote: 9, motivo: "Nota libre: Importación v2 de padrón revisada" },
  ]) }));
  await page.goto("/financiadores/padron?financiador=21");
  await page.getByRole("row").filter({ hasText: "Persona Ficticia" }).getByRole("button", { name: "Editar", exact: true }).click();
  const dialogo = page.getByRole("dialog");
  await expect(dialogo.getByText("Motivo: Importación de padrón", { exact: true })).toBeVisible();
  await expect(dialogo.getByText("Motivo: Importación v2 de padrón", { exact: true })).toBeVisible();
  await expect(dialogo.getByText("Motivo: Nota libre: Importación v2 de padrón revisada", { exact: true })).toBeVisible();
  await expect(dialogo.getByText("Origen: Importación de padrón · Lote 9", { exact: true })).toHaveCount(2);
  await expect(dialogo.getByText("Origen: Carga manual", { exact: true })).toBeVisible();
});

test("Estado global respeta Finalizadas y Futuras por alias sin imponer Vigentes", async ({ page }) => {
  const { padron, escrituras } = await escenario(page);
  const consultas = [];
  await page.route("**/api/financiadores/21/padron/?**", (route) => {
    const request = route.request(); const params = Object.fromEntries(new URL(request.url()).searchParams);
    consultas.push({ method: request.method(), params });
    if (request.method() !== "GET") return route.fulfill({ status: 405, json: { detail: "Sólo GET" } });
    if (params.flt_derecho && params.estado === "vigentes") return route.fulfill({ json: lista([]) });
    const estado = params.flt_derecho || params.estado;
    return route.fulfill({ json: lista([{ ...padron[0], vigente: estado === "vigentes", finalizado_en: estado === "finalizadas" ? "2026-09-15T12:00:00Z" : null }]) });
  });
  for (const estado of ["finalizadas", "futuras"]) {
    await page.goto(`/financiadores/padron?financiador=21&flt_derecho=${estado}`);
    await expect(page.getByRole("combobox", { name: "Estado", exact: true })).toHaveAttribute("data-value", estado);
    const fila = page.getByRole("row").filter({ hasText: "Persona Ficticia" });
    await expect(fila).toBeVisible();
    await expect(fila.getByRole("button", { name: estado === "finalizadas" ? "Reactivar" : "Finalizar", exact: true })).toBeVisible();
    expect(consultas.at(-1).method).toBe("GET");
    expect(consultas.at(-1).params).toMatchObject({ flt_derecho: estado });
    expect(consultas.at(-1).params).not.toHaveProperty("estado");
    await elegirOpcion(page.getByRole("combobox", { name: "Estado", exact: true }), "vigentes");
    await expect.poll(() => consultas.at(-1)?.params.estado).toBe("vigentes");
    expect(new URL(page.url()).searchParams.has("flt_derecho")).toBe(false);
    expect(new URL(page.url()).searchParams.has("derecho")).toBe(false);
  }
  expect(escrituras).toEqual([]);
});


test("filtro de columna agrupa teclas y bloquea XLSX hasta aplicar criterios", async ({ page }) => {
  await page.clock.install({ time: new Date("2026-10-13T12:00:00Z") });
  const { consultas, escrituras } = await consultaPadronMock(page);
  const exportaciones = [];
  await page.route("**/api/financiadores/21/padron/exportar/**", (route) => {
    exportaciones.push({ method: route.request().method(), params: Object.fromEntries(new URL(route.request().url()).searchParams) });
    return route.fulfill({ contentType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers: { "Content-Disposition": 'attachment; filename="padron-filtrado.xlsx"' }, body: Buffer.from([0x50, 0x4b, 0x03, 0x04]) });
  });
  await page.goto("/financiadores/padron?financiador=21&estado=todos&page=2&ordering=-nombre&columnas=nombre,numero,documento");
  const exportar = page.getByRole("button", { name: "Exportar XLSX", exact: true });
  await expect(exportar).toBeEnabled();
  // El panel abre con requestAnimationFrame: se abre antes de congelar el reloj.
  await page.getByRole("button", { name: /^Filtros/ }).click();
  await page.getByRole("button", { name: /^Afiliación/ }).click();
  await page.clock.pauseAt(new Date("2026-10-13T12:01:00Z"));
  const antes = consultas.length;
  const historial = await page.evaluate(() => history.length);
  await page.getByRole("textbox", { name: "Filtrar Documento", exact: true }).pressSequentially("00123456");
  await expect(exportar).toBeDisabled();
  await expect(page.getByRole("status").filter({ hasText: "Aplicando filtros…" })).toBeVisible();
  expect(consultas.length).toBe(antes);
  await page.clock.fastForward(299);
  expect(consultas.length).toBe(antes);
  await page.clock.fastForward(1);
  await expect.poll(() => consultas.length).toBe(antes + 1);
  await page.clock.resume();
  expect(consultas.at(-1)).toEqual({ method: "GET", params: { estado: "todos", ordering: "-nombre", columnas: "nombre,numero,documento", flt_documento: "00123456", page: "1", page_size: "10" } });
  expect(await page.evaluate(() => history.length)).toBe(historial);
  await expect(exportar).toBeEnabled();
  const descargar = page.waitForEvent("download");
  await exportar.click();
  expect((await descargar).suggestedFilename()).toBe("padron-filtrado.xlsx");
  expect(exportaciones).toEqual([{ method: "GET", params: { estado: "todos", ordering: "-nombre", columnas: "nombre,numero,documento", flt_documento: "00123456", formato: "xlsx" } }]);
  await page.getByRole("textbox", { name: "Filtrar Documento", exact: true }).fill("999");
  await expect(exportar).toBeDisabled();
  const antesCambio = consultas.length;
  await elegirOpcion(page.getByRole("combobox", { name: "Financiador", exact: true }), "22");
  await expect(page).toHaveURL(/financiador=22/);
  await page.clock.fastForward(300);
  await expect(exportar).toBeEnabled();
  expect(consultas.length).toBe(antesCambio);
  expect(new URL(page.url()).searchParams.has("flt_documento")).toBe(false);
  expect(escrituras).toEqual([]);
});

test("descarga XLSX iniciada se suprime si aparece una búsqueda en borrador", async ({ page }) => {
  await escenario(page);
  let liberar;
  const bloqueo = new Promise((resolve) => { liberar = resolve; });
  await page.route("**/api/financiadores/21/padron/exportar/**", async (route) => {
    await bloqueo;
    await route.fulfill({ contentType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", body: Buffer.from([0x50, 0x4b, 0x03, 0x04]) });
  });
  await page.goto("/financiadores/padron?financiador=21");
  const solicitud = page.waitForRequest((r) => r.url().includes("/21/padron/exportar/"));
  await page.getByRole("button", { name: "Exportar XLSX", exact: true }).click();
  await solicitud;
  await page.getByRole("searchbox", { name: "Buscar por afiliado, documento o nombre", exact: true }).fill("nuevo criterio");
  const descarga = page.waitForEvent("download", { timeout: 1000 }).catch(() => null);
  liberar();
  expect(await descarga).toBeNull();
  // La búsqueda se aplica sola tras la espera; recién con esa consulta vuelve a exportar.
  await expect.poll(() => new URL(page.url()).searchParams.get("search")).toBe("nuevo criterio");
  await expect(page.getByRole("button", { name: "Exportar XLSX", exact: true })).toBeEnabled();
});

test("exportación conserva la descarga durante un refresco de la misma consulta", async ({ page }) => {
  const { padron } = await escenario(page);
  await page.clock.install();
  let liberarExportacion, liberarConsulta;
  const exportacion = new Promise((resolve) => { liberarExportacion = resolve; });
  const consulta = new Promise((resolve) => { liberarConsulta = resolve; });
  let solicitudes = 0;
  await page.route("**/api/financiadores/21/padron/?**", async (route) => {
    if (++solicitudes > 1) await consulta;
    await route.fulfill({ json: lista(padron) });
  });
  await page.route("**/api/financiadores/21/padron/exportar/**", async (route) => {
    await exportacion;
    await route.fulfill({ contentType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers: { "Content-Disposition": 'attachment; filename="padron-vigente.xlsx"' }, body: Buffer.from([0x50, 0x4b, 0x03, 0x04]) });
  });
  try {
    await page.goto("/financiadores/padron?financiador=21&estado=todos");
    const exportar = page.getByRole("button", { name: "Exportar XLSX", exact: true });
    await expect(exportar).toBeEnabled();
    const solicitud = page.waitForRequest((r) => r.url().includes("/21/padron/exportar/"));
    await exportar.click();
    await solicitud;
    await page.clock.fastForward(31_000);
    const refresco = page.waitForRequest((r) => new URL(r.url()).pathname === "/api/financiadores/21/padron/");
    await page.evaluate(() => {
      Object.defineProperty(document, "visibilityState", { configurable: true, value: "hidden" });
      window.dispatchEvent(new Event("visibilitychange"));
      Object.defineProperty(document, "visibilityState", { configurable: true, value: "visible" });
      window.dispatchEvent(new Event("visibilitychange"));
    });
    await page.clock.runFor(50);
    await refresco;
    await expect(page.locator('div[aria-busy="true"]').filter({ has: page.getByRole("button", { name: "Exportando…", exact: true }) })).toBeVisible();
    const descarga = page.waitForEvent("download", { timeout: 2500 });
    liberarExportacion();
    expect((await descarga).suggestedFilename()).toBe("padron-vigente.xlsx");
  } finally {
    liberarExportacion(); liberarConsulta();
  }
});

test("búsqueda de afiliado en factura ignora espacios y recorta el criterio", async ({ page }) => {
  const { padron } = await escenario(page);
  const consultas = [];
  await page.route("**/api/financiadores/21/padron/?**", (route) => {
    consultas.push(new URL(route.request().url()).searchParams.get("search"));
    return route.fulfill({ json: lista(padron) });
  });
  await page.goto("/financiadores/facturas?financiador=21");
  await expect(page.getByText("Todavía no hay facturas registradas", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Nueva factura", exact: true }).click();
  const dialogo = page.getByRole("dialog");
  await expect(dialogo).toBeVisible();
  await elegirOpcion(dialogo.getByRole("combobox", { name: "Tipo de contraparte", exact: true }), "afiliado");
  await dialogo.getByRole("textbox", { name: "Buscar afiliado", exact: true }).fill("  ");
  await page.waitForTimeout(300);
  expect(consultas).toEqual([]);
  await dialogo.getByRole("textbox", { name: "Buscar afiliado", exact: true }).fill("  Ficticia  ");
  const afiliacion = dialogo.getByRole("combobox", { name: "Afiliación (opcional)" });
  await expect.poll(async () => (await opcionesDe(afiliacion)).map((o) => o.label).join(" | ")).toContain("Persona Ficticia");
  expect(consultas).toEqual(["Ficticia"]);
});


test("importación muestra instrucciones en ayuda sin repetir el financiador", async ({ page }) => {
  await escenario(page);
  await page.goto("/financiadores/padron?financiador=21");
  await page.getByRole("button", { name: "Importar Excel", exact: true }).click();
  const dialogo = page.getByRole("dialog");
  await expect(dialogo).not.toContainText("Mutual del Río");
  await expect(dialogo.getByText(/La plantilla incluye identidad/)).toHaveCount(0);
  await dialogo.getByRole("button", { name: "Ayuda sobre la plantilla", exact: true }).click();
  await expect(dialogo.getByRole("tooltip")).toContainText("Las celdas nuevas vacías no borran datos existentes");
  await page.keyboard.press("Escape");
  await expect(dialogo).toBeVisible();
  await expect(dialogo.getByRole("tooltip")).toHaveCount(0);
  await elegirOpcion(dialogo.getByLabel("Formato del archivo", { exact: true }), "ostel");
  await expect(dialogo.getByRole("checkbox", { name: "Habilitar cobertura", exact: true })).toBeChecked();
  await expect(dialogo.getByRole("combobox", { name: "Contenido del archivo", exact: true })).toHaveCount(0);
  await expect(dialogo).not.toContainText("La carga agrega o actualiza afiliados");
  await expect(dialogo.getByRole("button", { name: "Revisar archivo", exact: true })).toBeDisabled();
});

test("formato elegido conserva preferencia y descarta archivo al cambiar", async ({ page }) => {
  await escenario(page);
  const consultas = [];
  await page.route("**/api/financiadores/21/plantilla/**", (route) => {
    consultas.push(Object.fromEntries(new URL(route.request().url()).searchParams));
    return route.fulfill({ contentType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", body: "xlsx-ficticio" });
  });
  await page.goto("/financiadores/padron?financiador=21");
  const abrir = () => page.getByRole("button", { name: "Importar Excel", exact: true }).click();
  await abrir();
  const selector = page.getByLabel("Formato del archivo", { exact: true });
  await elegirOpcion(selector, "ostel");
  const descarga = page.waitForEvent("download");
  await page.getByRole("button", { name: "Descargar plantilla", exact: true }).click();
  await descarga;
  expect(consultas).toEqual([{ tipo: "padron", formato: "ostel" }]);
  await page.getByLabel("Archivo Excel (.xlsx)", { exact: true }).setInputFiles({ name: "ficticio.xlsx", mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", buffer: Buffer.from("ficticio") });
  await expect(page.getByRole("button", { name: "Revisar archivo", exact: true })).toBeEnabled();
  await elegirOpcion(selector, "sistema");
  await elegirOpcion(selector, "ostel");
  await expect(page.getByLabel("Archivo Excel (.xlsx)", { exact: true })).toHaveValue("");
  await page.keyboard.press("Escape");
  await abrir();
  await expect(selector).toHaveAttribute("data-value", "ostel");
  await page.reload();
  await abrir();
  await expect(selector).toHaveAttribute("data-value", "ostel");
});


test("historial vacío permanece entre formatos sin paginación", async ({ page }) => {
  await escenario(page);
  await page.route("**/api/financiadores/21/importaciones/**", (route) => route.fulfill({ json: lista([]) }));
  await page.goto("/financiadores/padron?financiador=21");
  await page.getByRole("button", { name: "Importar Excel", exact: true }).click();
  const historial = page.getByRole("region", { name: "Importaciones registradas" });
  for (const formato of ["sistema", "ostel"]) {
    await elegirOpcion(page.getByLabel("Formato del archivo", { exact: true }), formato);
    await expect(historial).toHaveCount(0);
    await page.getByRole("button", { name: "Importaciones registradas", exact: true }).click();
    await expect(page.getByRole("dialog", { name: "Importaciones registradas", exact: true })).toBeVisible();
    await expect(historial).toContainText("Todavía no hay importaciones de este tipo.");
    await expect(historial).not.toContainText("Página 1");
    await expect(historial.getByRole("button", { name: "Anterior", exact: true })).toHaveCount(0);
    await expect(historial.getByRole("button", { name: "Siguiente", exact: true })).toHaveCount(0);
    await page.getByRole("button", { name: "← Volver a importar", exact: true }).click();
  }
});

test("historial distingue la mañana de la tarde en formato de 24 horas (#231)", async ({ page }) => {
  await escenario(page);
  const lote = { tipo: "padron", estado: "aplicada", resumen: {}, filas: [] };
  await page.route("**/api/financiadores/21/importaciones/**", (route) => route.fulfill({ json: lista([
    { ...lote, id: 16, creado: "2026-11-25T18:02:32Z" },
    { ...lote, id: 15, creado: "2026-11-25T06:02:32Z" },
  ]) }));
  await page.goto("/financiadores/padron?financiador=21");
  await page.getByRole("button", { name: "Importar Excel", exact: true }).click();
  await page.getByRole("button", { name: "Importaciones registradas", exact: true }).press("Enter");
  const historial = page.getByRole("region", { name: "Importaciones registradas" });
  await expect(historial.getByRole("button", { name: /Importación 16/ })).toContainText("15:02:32");
  await expect(historial.getByRole("button", { name: /Importación 15/ })).toContainText("03:02:32");
});

test("historial permite retomar lote desde OSTEL sin cambiar preferencia guardada", async ({ page }) => {
  await escenario(page);
  const lote = { id: 99, tipo: "padron", estado: "preview", resumen: { total: 1, valida: 1, aplicada: 0, rechazada: 0 }, filas: [] };
  await page.route("**/api/financiadores/21/importaciones/**", (route) => route.fulfill({ json: lista([lote]) }));
  await page.goto("/financiadores/padron?financiador=21");
  const abrir = () => page.getByRole("button", { name: "Importar Excel", exact: true }).click();
  await abrir();
  const selector = page.getByLabel("Formato del archivo", { exact: true });
  await elegirOpcion(selector, "ostel");
  await page.getByLabel("Archivo Excel (.xlsx)", { exact: true }).setInputFiles({ name: "conservar.xlsx", mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", buffer: Buffer.from("seleccion local sin enviar") });
  await page.getByRole("button", { name: "Importaciones registradas", exact: true }).click();
  await page.getByRole("region", { name: "Importaciones registradas" }).getByRole("button", { name: /Importación 99/ }).click();
  await expect(selector).toBeHidden();
  await expect(page.getByRole("region", { name: "Resumen de importación" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Importar 1 fila válida", exact: true })).toBeEnabled();
  await page.keyboard.press("Escape");
  await expect(selector).toHaveAttribute("data-value", "ostel");
  await expect(page.getByLabel("Archivo Excel (.xlsx)", { exact: true })).toHaveValue(/conservar.xlsx$/);
  await page.keyboard.press("Escape");
  await abrir();
  await expect(selector).toHaveAttribute("data-value", "ostel");
});


// #219: el lote OSTEL (contrato 4) se aplica por grupos con aplicar-ostel y un
// motivo único; los conflictos se subsanan en la misma pantalla.
const resumenMensual = (filas) => {
  const vivas = filas.filter((f) => f.estado !== "omitida");
  const cuenta = (estado) => filas.filter((f) => f.estado === estado).length;
  return { total: filas.length, valida: cuenta("valida"), revision: cuenta("revision"), aplicada: cuenta("aplicada"), contrato: 4,
    grupos: Object.fromEntries(["alta", "modificacion", "baja", "reingreso", "conflicto"].map((g) => [g, vivas.filter((f) => f.grupo === g).length])),
    pendientes: Object.fromEntries(["alta", "modificacion", "baja", "reingreso"].map((g) => [g, vivas.filter((f) => f.grupo === g && f.estado === "valida").length])) };
};

test("OSTEL aplica válidas y subsana pendientes sin habilitar cobertura", async ({ page }) => {
  await escenario(page);
  const fila = (n, estado, cuil) => ({ fila: n, fila_excel: n + 1, hoja: "afimotook", revision: 1, estado, grupo: estado === "revision" ? "conflicto" : "alta", diferencias: [], errores: estado === "revision" ? ["Documento y CUIL no concuerdan"] : [], bloqueo_fuente: "", datos: { numero_interno: String(n), numero: "FAMILIA", documento: "99018501", cuil, nombre: `PERSONA FICTICIA ${n}` }, original: { CUIL: cuil }, correcciones: [] });
  const conResumen = (l) => ({ ...l, resumen: resumenMensual(l.filas) });
  let lote = conResumen({ id: 180, tipo: "padron", version: 3, estado: "preview", filas: [fila(1, "valida", "20990185011"), fila(2, "revision", "123")] });
  const aplicados = [];
  let confirmaciones = 0;
  await page.route("**/api/financiadores/21/importaciones/**", (route) => route.fulfill({ json: lista([lote]) }));
  await page.route("**/api/financiadores/21/previsualizar-ostel/**", async (route) => {
    expect(route.request().headers()["content-type"]).toContain("multipart/form-data");
    expect(route.request().postData()).not.toContain('name="fuente"');
    expect(route.request().postData()).toMatch(/name="cobertura_habilitada"\r?\n\r?\nfalse/);
    return route.fulfill({ json: lote });
  });
  await page.route("**/api/financiadores/21/confirmar-importacion/**", (route) => { confirmaciones += 1; return route.fulfill({ status: 400, json: { detail: "No corresponde" } }); });
  await page.route("**/api/financiadores/21/aplicar-ostel/**", (route) => {
    aplicados.push(route.request().postDataJSON());
    lote = conResumen({ ...lote, filas: lote.filas.map((f) => f.estado === "valida" ? { ...f, estado: "aplicada" } : f) });
    return route.fulfill({ json: lote });
  });
  await page.route("**/api/financiadores/21/subsanar-ostel/**", (route) => {
    const d = route.request().postDataJSON();
    expect(d.motivo).toBe("Verificado contra fuente ficticia");
    expect(d.revision).toBe(1);
    expect(d.accion).toBe("corregir");
    // La ficha viaja con la corrección; vacío significa «no actualizar».
    expect(d.ficha).toMatchObject({ email: "", provincia: "", sexo: "" });
    lote = conResumen({ ...lote, filas: [lote.filas[0], { ...lote.filas[1], estado: "valida", grupo: "alta", errores: [], revision: 2, datos: d.datos }] });
    return route.fulfill({ json: lote });
  });
  await page.goto("/financiadores/padron?financiador=21");
  await page.getByRole("button", { name: "Importar Excel", exact: true }).click();
  await elegirOpcion(page.getByLabel("Formato del archivo", { exact: true }), "ostel");
  await page.getByLabel("Archivo Excel (.xlsx)", { exact: true }).setInputFiles({ name: "base-ficticia.xlsx", mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", buffer: Buffer.from("ficticio") });
  await page.getByRole("checkbox", { name: "Habilitar cobertura", exact: true }).uncheck();
  await page.getByRole("button", { name: "Revisar archivo", exact: true }).click();
  await page.getByRole("tab", { name: "Conflictos 1", exact: true }).click();
  await expect(page.getByRole("tabpanel")).toContainText("Documento y CUIL no concuerdan");
  await page.getByRole("tab", { name: /^Altas/ }).click();
  await page.getByLabel("Motivo del lote", { exact: true }).fill("Padrón ficticio del mes");
  await page.getByRole("button", { name: "Aplicar altas (1)", exact: true }).click();
  await expect(page.getByRole("button", { name: "Aplicar altas (0)", exact: true })).toBeDisabled();
  expect(aplicados).toEqual([{ importacion: 180, grupos: ["alta"], motivo: "Padrón ficticio del mes", confirmar_bajas: false }]);
  await page.getByRole("button", { name: "Importaciones registradas", exact: true }).click();
  await page.getByRole("region", { name: "Importaciones registradas" }).getByRole("button", { name: /Importación 180/ }).click();
  await page.getByRole("tab", { name: /^Altas/ }).click();
  await expect(page.getByRole("button", { name: "Ver detalle", exact: true })).toHaveCount(1);
  await page.getByRole("tab", { name: /^Conflictos/ }).click();
  await page.getByRole("button", { name: "Revisar fila", exact: true }).click();
  // La revisión es un diálogo propio: Escape lo cierra sin cerrar la importación.
  await page.keyboard.press("Escape");
  await expect(page.getByRole("region", { name: "Subsanar fila", exact: true })).toHaveCount(0);
  await expect(page.getByRole("dialog")).toHaveCount(1);
  await page.getByRole("button", { name: "Revisar fila", exact: true }).click();
  await expect(page.getByRole("button", { name: "← Volver al historial", exact: true })).toBeDisabled();
  await page.getByRole("textbox", { name: "CUIL", exact: true }).fill("20990185011");
  await page.getByLabel("Motivo de la revisión", { exact: true }).fill("Verificado contra fuente ficticia");
  await page.getByRole("button", { name: "Guardar y revalidar", exact: true }).click();
  await expect(page.getByRole("status").filter({ hasText: "No hay filas en esta categoría." })).toBeVisible();
  await page.getByRole("tab", { name: /^Altas/ }).click();
  // El flujo de carga sigue montado (oculto) detrás del historial: se usa el visible.
  await page.getByLabel("Motivo del lote", { exact: true }).locator("visible=true").fill("Padrón ficticio del mes");
  await page.getByRole("button", { name: "Aplicar altas (1)", exact: true }).click();
  await expect(page.getByRole("button", { name: "Aplicar altas (0)", exact: true })).toBeDisabled();
  expect(aplicados).toHaveLength(2);
  expect(confirmaciones).toBe(0);
});


test("OSTEL: una fila desactualizada responde 409 y ofrece recargar el lote", async ({ page }) => {
  await escenario(page);
  const conflicto = { fila: 1, fila_excel: 2, hoja: "afimotook", revision: 1, estado: "revision", grupo: "conflicto", diferencias: [], errores: ["Documento y CUIL no concuerdan"], bloqueo_fuente: "", datos: { numero_interno: "1", numero: "FAMILIA", documento: "99018501", cuil: "123", nombre: "PERSONA FICTICIA 1" }, original: { CUIL: "123" }, correcciones: [] };
  let lote = { id: 190, tipo: "padron", version: 3, estado: "preview", filas: [conflicto], resumen: resumenMensual([conflicto]) };
  let envios = 0;
  await page.route("**/api/financiadores/21/importaciones/**", (route) => route.fulfill({ json: lista([lote]) }));
  await page.route("**/api/financiadores/21/previsualizar-ostel/**", (route) => route.fulfill({ json: lote }));
  await page.route("**/api/financiadores/21/subsanar-ostel/**", (route) => {
    envios += 1;
    // Otra persona ya aplicó la fila: el lote vigente la trae aplicada.
    const aplicada = { ...conflicto, estado: "aplicada", revision: 2, errores: [] };
    lote = { ...lote, filas: [aplicada], resumen: resumenMensual([aplicada]) };
    return route.fulfill({ status: 409, json: { detail: "La fila cambió o ya fue aplicada. Recargá el lote." } });
  });
  await page.goto("/financiadores/padron?financiador=21");
  await page.getByRole("button", { name: "Importar Excel", exact: true }).click();
  await elegirOpcion(page.getByLabel("Formato del archivo", { exact: true }), "ostel");
  await page.getByLabel("Archivo Excel (.xlsx)", { exact: true }).setInputFiles({ name: "base-ficticia.xlsx", mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", buffer: Buffer.from("ficticio") });
  await page.getByRole("button", { name: "Revisar archivo", exact: true }).click();
  await page.getByRole("tab", { name: /^Conflictos/ }).click();
  await page.getByRole("button", { name: "Revisar fila", exact: true }).click();
  await page.getByLabel("Motivo de la revisión", { exact: true }).fill("Verificado contra fuente ficticia");
  await page.getByRole("button", { name: "Guardar y revalidar", exact: true }).click();
  await expect(page.getByRole("alert").filter({ hasText: "La fila cambió o ya fue aplicada. Recargá el lote." })).toBeVisible();
  // El botón es accesible por teclado: se activa con Enter.
  const recargar = page.getByRole("button", { name: "Recargar lote", exact: true });
  await recargar.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("region", { name: "Subsanar fila", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Recargar lote", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Ver detalle", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Revisar fila", exact: true })).toHaveCount(0);
  expect(envios).toBe(1);
});


for (const formato of ["sistema", "ostel"]) {
  test(`cobertura elegida y conflicto conservado en formato ${formato}`, async ({ page }) => {
    await escenario(page);
    const claves = [];
    let lote;
    const recurso = formato === "ostel" ? "previsualizar-ostel" : "importaciones";
    await page.route(`**/api/financiadores/21/${recurso}/**`, async (route) => {
      if (route.request().method() === "GET") return route.fulfill({ json: lista([]) });
      const body = route.request().postData();
      const opcion = body.match(/name="cobertura_habilitada"\r?\n\r?\n(true|false)/)?.[1];
      expect(opcion).toBe(claves.length === 0 ? "true" : "false");
      expect(body).not.toContain('name="fuente"');
      claves.push(body.match(/name="clave"\r?\n\r?\n([^\r\n]+)/)?.[1]);
      lote = { id: 281, tipo: "padron", version: formato === "ostel" ? 3 : 2, estado: "preview",
        resumen: { total: 1, valida: 0, revision: 1, aplicada: 0, cobertura_habilitada: opcion === "true", ...(formato === "ostel" ? { contrato: 4, pendientes: { alta: 0, modificacion: 0, baja: 0, reingreso: 0 } } : {}) },
        filas: [{ fila: 2, fila_excel: 2, hoja: "Hoja1", revision: 1, estado: "revision", errores: ["Conflicto de cobertura"], ...(formato === "ostel" ? { grupo: "conflicto", diferencias: [] } : {}),
          conflicto_cobertura: { actual: opcion !== "true", solicitada: opcion === "true", revision: 1, afiliado: 1 },
          datos: { numero_interno: "1", numero: "1", documento: "99018501", cuil: "20990185019", nombre: "PERSONA FICTICIA" }, original: {}, correcciones: [] }] };
      return route.fulfill({ status: formato === "ostel" ? 200 : 201, json: lote });
    });
    await page.route("**/api/financiadores/21/subsanar-ostel/**", (route) => {
      expect(route.request().postDataJSON().motivo).toBe("Conservar habilitación verificada");
      lote = { ...lote, resumen: { ...lote.resumen, valida: 1, revision: 0, pendientes: { alta: 0, modificacion: 1, baja: 0, reingreso: 0 } }, filas: lote.filas.map(f => ({ ...f, estado: "valida", errores: [], grupo: "modificacion" })) };
      return route.fulfill({ json: lote });
    });
    await page.route("**/api/financiadores/21/aplicar-ostel/**", (route) => {
      expect(route.request().postDataJSON()).toEqual({ importacion: 281, grupos: ["modificacion"], motivo: "Padrón ficticio", confirmar_bajas: false });
      lote = { ...lote, estado: "aplicada", resumen: { ...lote.resumen, valida: 0, aplicada: 1, pendientes: { alta: 0, modificacion: 0, baja: 0, reingreso: 0 } }, filas: lote.filas.map(f => ({ ...f, estado: "aplicada" })) };
      return route.fulfill({ json: lote });
    });
    await page.route("**/api/financiadores/21/confirmar-importacion/**", (route) => {
      if (formato === "sistema") expect(route.request().postDataJSON().revisiones_cobertura).toEqual({ 2: "Conservar habilitación verificada" });
      lote = { ...lote, estado: "aplicada", resumen: { ...lote.resumen, valida: 0, revision: 0, aplicada: 1 }, filas: lote.filas.map(f => ({ ...f, estado: "aplicada", errores: [] })) };
      return route.fulfill({ json: lote });
    });
    await page.goto("/financiadores/padron?financiador=21");
    await page.getByRole("button", { name: "Importar Excel", exact: true }).click();
    await elegirOpcion(page.getByLabel("Formato del archivo", { exact: true }), formato);
    const opcion = page.getByRole("checkbox", { name: "Habilitar cobertura", exact: true });
    await expect(opcion).toBeChecked();
    await expect(page.getByRole("combobox", { name: "Contenido del archivo" })).toHaveCount(0);
    await page.getByLabel("Archivo Excel (.xlsx)", { exact: true }).setInputFiles({ name: "ficticio.xlsx", mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", buffer: Buffer.from("ficticio") });
    await page.getByRole("button", { name: "Revisar archivo", exact: true }).click();
    // OSTEL muestra los errores del conflicto en su grupo; el sistema, en la ayuda de la fila.
    const detalle = formato === "ostel" ? page.getByRole("tabpanel").getByText("Conflicto de cobertura", { exact: true }) : page.getByRole("button", { name: "Detalle de la fila 2", exact: true });
    if (formato === "ostel") await expect(detalle).toBeVisible();
    else {
      await detalle.click();
      await expect(page.getByRole("tooltip")).toContainText("Conflicto de cobertura");
      await page.getByRole("button", { name: "Cerrar ayuda" }).click();
    }
    await opcion.uncheck();
    await expect(detalle).toHaveCount(0);
    await page.getByRole("button", { name: "Revisar archivo", exact: true }).click();
    await expect(detalle).toBeVisible();
    expect(claves).toHaveLength(2);
    expect(claves[0]).not.toBe(claves[1]);
    if (formato === "ostel") {
      await page.getByRole("button", { name: "Revisar fila", exact: true }).click();
      await expect(page.getByRole("region", { name: "Subsanar fila", exact: true })).toContainText("se conserva la habilitación actual");
      await page.getByRole("textbox", { name: "Motivo de la revisión", exact: true }).fill("Conservar habilitación verificada");
      await page.getByRole("button", { name: "Guardar y revalidar", exact: true }).click();
      await page.getByRole("tab", { name: "Modificaciones 1", exact: true }).click();
      await page.getByLabel("Motivo del lote", { exact: true }).fill("Padrón ficticio");
      await page.getByRole("button", { name: "Aplicar modificaciones (1)", exact: true }).click();
      await expect(page.getByRole("button", { name: "Aplicar modificaciones (0)", exact: true })).toBeDisabled();
    } else {
      await expect(page.getByRole("button", { name: "Importar 0 filas válidas", exact: true })).toBeDisabled();
      await page.getByRole("textbox", { name: "Motivo para conservar cobertura actual de fila 2", exact: true }).fill("Conservar habilitación verificada");
      await page.getByRole("button", { name: "Importar filas válidas y revisadas", exact: true }).click();
    }
    await expect(page.getByRole("status").filter({ hasText: "Personas nuevas: sólo registro administrativo" })).toBeVisible();
  });
}

test("proveedores registra el punto de retiro y oculta los datos bancarios sin Tesorería", async ({ page }) => {
  await escenario(page);
  const proveedores = [];
  await page.route("**/api/financiadores/21/proveedores/?**", (route) => route.fulfill({ json: lista(proveedores) }));
  await page.route("**/api/financiadores/21/proveedores/", (route) => {
    const proveedor = { id: 55, ...route.request().postDataJSON() };
    proveedores.push(proveedor);
    return route.fulfill({ status: 201, json: proveedor });
  });
  await page.route("**/api/financiadores/21/proveedores/55/", (route) =>
    route.fulfill({ json: { ...proveedores[0], puede_tesoreria: false } }));
  await page.goto("/financiadores/proveedores?financiador=21");
  await page.getByRole("button", { name: "Nuevo proveedor" }).click();
  const modal = page.getByRole("dialog");
  await modal.getByLabel("Razón social").fill("Farmacia Ficticia");
  await modal.getByLabel("CUIT").fill("30000000023");
  await modal.getByLabel("Condición frente al IVA").fill("Monotributo");
  await modal.getByLabel("Correo para órdenes").fill("ordenes@example.test");
  await modal.getByRole("checkbox", { name: "Medicamentos" }).check();
  await modal.getByRole("button", { name: "Agregar punto de retiro" }).click();
  await modal.getByLabel("Nombre del punto 1").fill("Sucursal Centro");
  await modal.getByLabel("Dirección del punto 1").fill("Calle Ficticia 100");
  await modal.getByRole("button", { name: "Guardar proveedor" }).click();

  await page.getByRole("button", { name: "Ver ficha de Farmacia Ficticia" }).click();
  await expect(modal.getByLabel("Nombre del punto 1")).toHaveValue("Sucursal Centro");
  await expect(modal.getByRole("button", { name: "Datos bancarios" })).toHaveCount(0);
  expect(proveedores[0].puntos_retiro).toEqual([{ nombre: "Sucursal Centro", direccion: "Calle Ficticia 100", activo: true }]);
});

test("compras muestra el amparo, la marca de Auditoría y el historial de anulación", async ({ page }) => {
  await escenario(page);
  const compra = {
    id: 27, afiliado: "Afiliado Ficticio", numero_afiliado: "FIC-27", autorizacion: 82,
    producto: "Prótesis ficticia", estado: "por_cotizar", dias_amparo: 2, amparo_limite: "2026-12-16",
    con_recupero: true, resolucion_recupero: "Resolución de prueba", aviso_cobertura: true,
    periodo: 1, cantidad: 1, fecha_retiro: "2026-12-16", creado: "2026-12-14T12:00:00Z",
    matricula_numero: "1234", matricula_tipo: "provincial", matricula_provincia: "Chaco",
    puede_anular: true, historial: [],
  };
  await page.route("**/api/financiadores/21/compras/?**", (route) => route.fulfill({ json: lista([compra]) }));
  await page.route("**/api/financiadores/21/compras/27/", (route) => route.fulfill({ json: compra }));
  await page.route("**/api/financiadores/21/compras/27/surge/", (route) => route.fulfill({
    json: { estado: "incompleto", avisos: [], historial: [], checklist: [], vence: "2027-12-31" },
  }));
  await page.route("**/api/financiadores/21/compras/27/anular/", (route) => {
    expect(route.request().postDataJSON()).toEqual({ motivo: "desistimiento" });
    compra.historial.push({ id: 1, usuario: "Operador de prueba", creado: compra.creado,
      anterior: compra.estado, nuevo: "anulado", motivo: "desistimiento" });
    Object.assign(compra, { estado: "anulado", puede_anular: false });
    return route.fulfill({ json: compra });
  });
  await page.goto("/financiadores/compras?financiador=21");
  await expect(page.getByText("Amparo · Vence en 2 días")).toBeVisible();
  await page.getByRole("button", { name: "CC-0027" }).click();
  const modal = page.getByRole("dialog");
  await expect(modal.getByText("1234 · provincial · Chaco")).toBeVisible();
  await modal.getByRole("button", { name: "Recupero", exact: true }).click();
  await expect(modal.getByText(/Con recupero · Resolución de prueba/)).toBeVisible();
  await modal.getByRole("button", { name: "Anular caso" }).click();
  await elegirOpcion(modal.getByRole("combobox", { name: "Motivo de anulación" }), "desistimiento");
  await modal.getByRole("button", { name: "Confirmar anulación" }).click();
  await expect(modal.getByText(/Por cotizar → Anulado · Desistimiento/)).toBeVisible();
});

test("Jefatura elige un presupuesto habilitado y emite una orden desde Compras", async ({ page }) => {
  await escenario(page);
  const caso = {
    id: 60, afiliado: "Afiliado de prueba", numero_afiliado: "FIC-60", autorizacion: 90,
    producto: "Órtesis de prueba", estado: "por_cotizar", con_recupero: false, historial: [],
    periodo: 1, cantidad: 1, fecha_retiro: "2026-12-18", creado: "2026-12-14T12:00:00Z",
  };
  const presupuesto = { id: 5, proveedor_nombre: "Ortopedia ficticia", total: "800000.00",
    modalidad: "anticipado", plazo_entrega: 2, menor_precio: true, elegible: true };
  const cotizacion = {
    presupuestos: [presupuesto], proveedores: [], parametros: { minimo_presupuestos: 3, motivos_excepcion: ["Proveedor único"] },
    seleccion: null, ordenes: [], puntos: [], puede_elegir: true, puede_emitir: false,
  };
  await page.route("**/api/financiadores/21/compras/?**", (route) => route.fulfill({ json: lista([caso]) }));
  await page.route("**/api/financiadores/21/compras/60/", (route) => route.fulfill({ json: caso }));
  await page.route("**/api/financiadores/21/compras/60/cotizacion/", (route) => route.fulfill({ json: cotizacion }));
  await page.route("**/api/financiadores/21/compras/60/elegir-presupuesto/", (route) => {
    expect(route.request().postDataJSON()).toMatchObject({ presupuesto_id: 5, motivo_excepcion: "Proveedor único", motivo_eleccion: "precio" });
    cotizacion.seleccion = { id: 10, presupuesto, estado: "habilitada" };
    Object.assign(cotizacion, { puede_elegir: false, puede_emitir: true, puntos: [{ id: 7, nombre: "Centro", direccion: "Calle 123" }] });
    return route.fulfill({ json: cotizacion.seleccion });
  });
  await page.route("**/api/financiadores/21/compras/60/emitir-orden/", (route) => {
    expect(route.request().postDataJSON()).toMatchObject({ seleccion_id: 10, modalidad: "anticipado", punto_id: 7 });
    const orden = { id: 20, numero: "OC-2026-0001", fecha: "2026-12-14", total: presupuesto.total, modalidad: "anticipado",
      entrega: "Centro · Calle 123", datos_emitidos: { proveedor: presupuesto.proveedor_nombre } };
    cotizacion.ordenes.push(orden);
    cotizacion.puede_emitir = false;
    caso.estado = "orden_emitida";
    return route.fulfill({ json: orden });
  });
  await page.goto("/financiadores/compras?financiador=21");
  await page.getByRole("button", { name: "CC-0060" }).click();
  const ficha = page.getByRole("dialog");
  await ficha.getByRole("button", { name: "Presupuestos", exact: true }).click();
  await expect(ficha.getByText("Menor precio", { exact: true })).toBeVisible();
  await elegirOpcion(ficha.getByRole("combobox", { name: "Presupuesto elegido" }), "5");
  await elegirOpcion(ficha.getByRole("combobox", { name: "Motivo para seguir con menos presupuestos" }), "Proveedor único");
  await expect(ficha.getByRole("button", { name: "Confirmar proveedor" })).toBeDisabled();
  await elegirOpcion(ficha.getByRole("combobox", { name: "Motivo de elección" }), "precio");
  await ficha.getByRole("button", { name: "Confirmar proveedor" }).click();
  await expect(ficha.getByText(/Habilitada para emitir/)).toBeVisible();
  await ficha.getByRole("button", { name: "Orden", exact: true }).click();
  await elegirOpcion(ficha.getByRole("combobox", { name: "Punto de retiro del proveedor" }), "7");
  await ficha.getByRole("button", { name: "Emitir orden", exact: true }).click();
  await expect(ficha.getByRole("heading", { name: "OC-2026-0001 · Emitida" })).toBeVisible();
});

test("Factura y pago registra la constancia antes de habilitar el retiro y la tarea de aviso", async ({ page }) => {
  await escenario(page);
  const caso = {
    id: 66, afiliado: "Afiliado de prueba", numero_afiliado: "FIC-66", autorizacion: 96,
    producto: "Producto de prueba", estado: "enviado_a_pago", historial: [], con_recupero: false,
    periodo: 1, cantidad: 1, fecha_retiro: "2026-12-18", creado: "2026-12-14T12:00:00Z",
  };
  const entrega = { id: 9, numero: "AE-2026-0001", orden_numero: "OC-2026-0001", vence: "2027-01-13",
    producto: caso.producto, lugar: "Farmacia de prueba · Calle 123", retiro_desde: null };
  const factura = { id: 88, referencia: "Factura B 00001-00000012", importe: "100.00", cargada_por: "Operador de prueba",
    vencimiento: "2026-12-14", revisiones: [] };
  const pagos = { orden: { numero: "OC-2026-0001" }, factura, puede_pagar: true, puede_descargar: true, facturas_rechazadas: [] };
  const ficha = { orden_id: 8, pago_anticipado: true, fecha_pago: null, entrega, historial: [],
    puede_avisar: false, puede_descargar: true };
  await page.route("**/api/financiadores/21/compras/?**", (route) => route.fulfill({ json: lista([caso]) }));
  await page.route("**/api/financiadores/21/compras/66/", (route) => route.fulfill({ json: caso }));
  await page.route("**/api/financiadores/21/compras/66/entrega/", (route) => route.fulfill({ json: ficha }));
  await page.route("**/api/financiadores/21/compras/66/factura-pago/", (route) => route.fulfill({ json: pagos }));
  await page.route("**/api/financiadores/21/compras/66/registrar-pago/", (route) => {
    const body = route.request().postData();
    expect(body).toContain("comprobante.pdf");
    expect(body).toContain("PAGO-DE-PRUEBA");
    factura.pago = { id: 2, fecha: "2026-12-14", numero_orden_pago: "PAGO-DE-PRUEBA", registrado_por: "Tesorería de prueba" };
    pagos.puede_pagar = false;
    Object.assign(ficha, { fecha_pago: "2026-12-14", puede_avisar: true });
    Object.assign(entrega, { retiro_desde: "2026-12-18", estado_correo_proveedor: "pendiente", tarea_aviso: {} });
    caso.estado = "para_retirar";
    return route.fulfill({ json: factura.pago });
  });
  await page.route("**/api/financiadores/21/compras/66/aviso-entrega/", (route) => {
    expect(route.request().postDataJSON()).toEqual({ entrega_id: 9, medio: "whatsapp" });
    entrega.tarea_aviso = { avisado_por: "Operador de prueba", avisado_en: "2026-12-14T12:00:00Z", medio: "whatsapp" };
    ficha.puede_avisar = false;
    return route.fulfill({ json: entrega });
  });
  await page.goto("/financiadores/compras?financiador=21");
  await page.getByRole("button", { name: "CC-0066" }).click();
  const dialogo = page.getByRole("dialog");
  await dialogo.getByRole("button", { name: "Entrega", exact: true }).click();
  await expect(dialogo.getByText("Esperando pago anticipado")).toBeVisible();
  await expect(dialogo.getByRole("heading", { name: "Avisar al afiliado" })).toHaveCount(0);
  await dialogo.getByRole("button", { name: "Factura y pago", exact: true }).click();
  await dialogo.getByLabel("Fecha de pago").fill("2026-12-14");
  await dialogo.getByLabel("Número de orden de pago").fill("PAGO-DE-PRUEBA");
  await dialogo.getByLabel("Comprobante de pago en PDF").setInputFiles({
    name: "comprobante.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4 prueba"),
  });
  await dialogo.getByRole("button", { name: "Registrar constancia de pago" }).click();
  await expect(dialogo.getByRole("heading", { name: "Pago registrado" })).toBeVisible();
  await dialogo.getByRole("button", { name: "Entrega", exact: true }).click();
  await expect(dialogo.getByText("Retiro habilitado")).toBeVisible();
  await elegirOpcion(dialogo.getByRole("combobox", { name: "Medio de contacto" }), "whatsapp");
  await dialogo.getByRole("button", { name: "Registrar aviso" }).click();
  await expect(dialogo.getByText(/Aviso registrado por Operador de prueba.*WhatsApp/)).toBeVisible();
});

test("una diferencia de factura exige decisión de Jefatura antes del pase a Tesorería", async ({ page }) => {
  await escenario(page);
  const caso = {
    id: 70, afiliado: "Afiliado ficticio", numero_afiliado: "FIC-70", autorizacion: 98,
    producto: "Prótesis de prueba", estado: "factura_observada", historial: [], con_recupero: true,
    periodo: 1, cantidad: 1, tipo_producto: "protesis", fecha_retiro: "2026-12-18", creado: "2026-12-14T12:00:00Z",
  };
  const factura = { id: 90, referencia: "Factura B 00001-00000001", importe: "132000.00", cargada_por: "Operación",
    vencimiento: "2026-12-31", revisiones: [] };
  const ficha = { orden: { numero: "OC-2026-0002" }, factura, puede_revisar: true, facturas_rechazadas: [],
    control: { advertencias: [], filas: [{ campo: "total", orden: "100000.00", remito: null, factura: "132000.00",
      coincide: false, diferencia_importe: "32000.00" }] } };
  await page.route("**/api/financiadores/21/compras/?**", (route) => route.fulfill({ json: lista([caso]) }));
  await page.route("**/api/financiadores/21/compras/70/", (route) => route.fulfill({ json: caso }));
  await page.route("**/api/financiadores/21/compras/70/factura-pago/", (route) => route.fulfill({ json: ficha }));
  await page.route("**/api/financiadores/21/compras/70/revisar-factura/", (route) => {
    expect(route.request().postDataJSON()).toEqual({ factura_id: 90, decision: "aceptar", motivo: "Ajuste autorizado" });
    ficha.puede_enviar = true;
    ficha.puede_revisar = false;
    factura.revisiones = [{ id: 2, decision: "aceptar", motivo: "Ajuste autorizado", usuario: "Jefatura" }];
    return route.fulfill({ json: factura.revisiones[0] });
  });
  await page.goto("/financiadores/compras?financiador=21");
  await page.getByRole("button", { name: "CC-0070" }).click();
  const dialogo = page.getByRole("dialog");
  await dialogo.getByRole("button", { name: "Factura y pago", exact: true }).click();
  await expect(dialogo.getByText("Diferencia", { exact: true })).toBeVisible();
  await expect(dialogo.getByRole("button", { name: "Enviar a Tesorería" })).toHaveCount(0);
  await elegirOpcion(dialogo.getByRole("combobox", { name: "Acción de Jefatura" }), "aceptar");
  await dialogo.getByLabel("Motivo de la revisión").fill("Ajuste autorizado");
  await dialogo.getByRole("button", { name: "Registrar revisión" }).click();
  await expect(dialogo.getByRole("button", { name: "Enviar a Tesorería" })).toBeVisible();
});

test("Seguimiento SURGE abre el legajo y habilita registrar una presentación manual", async ({ page }) => {
  await escenario(page);
  const caso = { id: 73, afiliado: "Afiliado de prueba", producto: "Producto de prueba", estado: "pagado",
    con_recupero: true, resolucion_recupero: "Resolución ficticia", historial: [] };
  const fila = { caso: 73, afiliado: caso.afiliado, numero_afiliado: "FIC-73", estado: "listo",
    vence: "2027-09-30", pagado: "512000.00", esperado: "498300.00", otorgado: null, no_recuperado: "512000.00",
    avisos: [{ tipo: "vencimiento", dias: 30 }] };
  const ficha = { ...fila, historial: [], checklist: [{ clave: "constancia_pago", titulo: "Constancia de pago",
    completo: true, fuente: "Caso de compra", obligatorio: true, editable: false }], puede_presentar: true, puede_descargar: true };
  await page.route("**/api/financiadores/21/recuperos-surge/?**", (route) => route.fulfill({ json: {
    ...lista([fila]), resumen: { listo: { cantidad: 1, pagado: fila.pagado, esperado: fila.esperado, otorgado: "0.00", no_recuperado: fila.no_recuperado } },
    proximos_vencimientos: [fila],
  } }));
  await page.route("**/api/financiadores/21/compras/73/", (route) => route.fulfill({ json: caso }));
  await page.route("**/api/financiadores/21/compras/73/surge/", (route) => route.fulfill({ json: ficha }));
  await page.route("**/api/financiadores/21/compras/73/surge/estado/", (route) => {
    expect(route.request().postDataJSON()).toMatchObject({ accion: "presentar", numero: "SOL-FICTICIA", fecha: "2027-09-01" });
    Object.assign(ficha, { estado: "presentado", numero_surge: "SOL-FICTICIA", presentado_en: "2027-09-01", puede_presentar: false });
    return route.fulfill({ json: ficha });
  });
  await page.goto("/financiadores/recuperos-surge?financiador=21");
  await expect(page.getByRole("heading", { name: "Próximos vencimientos" })).toBeVisible();
  await expect(page.getByText("Vence en 30 días")).toBeVisible();
  await page.getByRole("table").getByRole("link", { name: "CC-0073" }).click();
  const dialogo = page.getByRole("dialog");
  await expect(dialogo.getByText("Constancia de pago")).toBeVisible();
  await dialogo.getByRole("button", { name: "Registrar presentación manual" }).click();
  await dialogo.getByLabel("Número de solicitud SURGE").fill("SOL-FICTICIA");
  await dialogo.getByLabel("Fecha de presentación").fill("2027-09-01");
  await dialogo.getByRole("button", { name: "Registrar presentación", exact: true }).click();
  await expect(dialogo.getByText("SOL-FICTICIA", { exact: false })).toBeVisible();
});
