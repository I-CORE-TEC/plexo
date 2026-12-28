import { expect, test } from "@playwright/test";
import { elegirOpcion } from "./helpers/combobox";

// Auditoría #325 (H14/H16/H19): alta por pasos y ficha. API simulada, sin datos reales.
const lista = (results) => ({ count: results.length, next: null, previous: null, results });
const organizacion = { id: 21, nombre: "Mutual del Río", tipo: "mutual", rol: "admin" };
const afiliado = { id: 45, nombre: "Persona Ficticia", documento: "00123456", numero: "00025", plan: 31, plan_nombre: "Plan Río", desde: "2026-01-01", finalizado_en: null, estado: "vigente" };

async function escenario(page) {
  await page.addInitScript(() => { sessionStorage.setItem("salud.access", "token-ficticio-mock"); sessionStorage.setItem("salud.refresh", "refresh-ficticio-mock"); });
  await page.route("**/api/**", async (route) => {
    const url = new URL(route.request().url());
    if (!url.pathname.startsWith("/api/")) return route.continue();
    const path = url.pathname.replace(/^\/api/, "");
    if (path === "/usuarios/me/") return route.fulfill({ json: { id: 9, email: "persona@example.test", nombre_completo: "Operador de prueba", is_superuser: false, capacidades_por_institucion: {}, roles_por_institucion: {}, financiadores: [{ ...organizacion, resuelve_autorizaciones: false, consulta_historia_clinica: true }] } });
    if (path === "/financiadores/") return route.fulfill({ json: lista([organizacion]) });
    if (path === "/financiadores/21/planes/") return route.fulfill({ json: lista([{ id: 31, codigo: "BAS", nombre: "Plan Río", activo: true }]) });
    if (/\/ficha-afiliado/.test(path)) return route.fulfill({ json: { ...lista([]), afiliado, limite_exportacion: 5000 } });
    if (path === "/financiadores/21/padron/45/") return route.fulfill({ json: afiliado });
    if (path === "/financiadores/21/padron/") return route.fulfill({ json: lista([]) });
    return route.fulfill({ json: lista([]) });
  });
}

test("el alta ofrece «Guardar borrador» en cada paso y marca «Omitido» los opcionales saltados", async ({ page }) => {
  await escenario(page);
  await page.goto("/financiadores/padron/nuevo?financiador=21");
  const guardar = page.getByRole("button", { name: "Guardar borrador" });
  await expect(page.getByText("El foco va al primer error")).toHaveCount(0);
  await expect(page.getByLabel("CUIL")).toHaveAttribute("placeholder", "20301234567");

  await page.getByLabel("Número de documento").fill("30123456");
  await page.getByLabel("Número de afiliado").fill("00025");
  await page.getByLabel("Nombres").fill("María José");
  await page.getByLabel("Apellidos").fill("González Pérez");
  await expect(guardar).toBeEnabled();
  await page.getByRole("button", { name: /^Siguiente/ }).click();

  await expect(page.getByRole("heading", { name: "2. Afiliación" })).toBeVisible();
  await expect(guardar).toBeVisible();
  await elegirOpcion(page.locator("#alta-plan"), { label: "Plan Río" });
  await page.getByLabel("Delegación").fill("Sede Central");
  await page.getByLabel("Motivo del alta").fill("Adhesión voluntaria");
  await page.getByRole("button", { name: /^Siguiente/ }).click();

  await expect(page.getByRole("heading", { name: "3. Contacto y domicilio" })).toBeVisible();
  await expect(guardar).toBeVisible();
  await page.getByRole("button", { name: /^Siguiente/ }).click();
  await expect(page.getByRole("heading", { name: "4. Situación laboral" })).toBeVisible();
  await expect(guardar).toBeVisible();
  await page.getByRole("button", { name: /^Siguiente/ }).click();

  const pasos = page.getByRole("list", { name: "Pasos del alta" });
  await expect(pasos.getByRole("listitem").filter({ hasText: "Contacto" }).getByText("Omitido", { exact: true })).toBeVisible();
  await expect(pasos.getByRole("listitem").filter({ hasText: "Situación laboral" }).getByText("Omitido", { exact: true })).toBeVisible();
  await expect(page.getByText("queda «En trámite»")).toBeVisible();
  await expect(guardar).toHaveCount(0);
});

test("«Guardar borrador» en un paso avanzado conserva todos los campos al retomar", async ({ page }) => {
  await escenario(page);
  await page.goto("/financiadores/padron/nuevo?financiador=21");
  await page.getByLabel("Número de documento").fill("30123456");
  await page.getByLabel("Nombres").fill("María José");
  await page.getByLabel("Apellidos").fill("González Pérez");
  await page.getByLabel("Número de afiliado").fill("00025");
  await page.getByRole("button", { name: /^Siguiente/ }).click();
  await page.getByLabel("Delegación").fill("Sede Central");
  await page.getByRole("button", { name: "Guardar borrador" }).click();
  await expect(page).toHaveURL(/\/financiadores\/padron\?/);
  await page.goto("/financiadores/padron/nuevo?financiador=21");
  await expect(page.getByText(/Retomaste el borrador/)).toBeVisible();
  await expect(page.getByLabel("Delegación")).toHaveValue("Sede Central");
  await page.getByRole("button", { name: /^← Anterior/ }).click();
  await expect(page.getByLabel("Nombres")).toHaveValue("María José");
});

test("la ficha tiene un único h1 con el nombre del afiliado", async ({ page }) => {
  await escenario(page);
  await page.goto("/financiadores/padron/45?financiador=21");
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Persona Ficticia");
  await expect(page.locator("p", { hasText: /^Ficha del afiliado$/ })).toBeVisible();
});

test("el padrón arranca con 10 columnas sin N.º individual (#184), encabezados en tipo oración y barra en una línea", async ({ page }) => {
  await escenario(page);
  await page.route("**/api/financiadores/21/padron/**", (route) => route.fulfill({ json: lista([{ id: 45, numero: "00025", numero_interno: "000001", documento: "00123456", nombre: "Persona Ficticia", plan: 31, desde: "2026-01-01", vigente: true, derecho: "vigentes" }]) }));
  await page.goto("/financiadores/padron?financiador=21");
  const encabezados = page.getByRole("columnheader");
  await expect(encabezados.filter({ hasNotText: "Acciones" })).toHaveCount(10);
  await expect(page.getByRole("columnheader", { name: /N\.º individual/ })).toHaveCount(0);
  await expect(page.getByRole("columnheader", { name: /Ordenar por Afiliado/ })).toBeVisible();
  const mayusculas = await encabezados.first().evaluate((el) => getComputedStyle(el.querySelector("button") || el).textTransform);
  expect(mayusculas).toBe("none");
  const afiliadoTh = page.getByRole("columnheader", { name: /Ordenar por Afiliado/ });
  expect(await afiliadoTh.evaluate((el) => getComputedStyle(el).position)).toBe("sticky");
  const buscador = page.getByLabel("Buscar por afiliado, documento o nombre");
  const columnas = page.getByRole("button", { name: /^Columnas/ });
  const [a, b] = [await buscador.boundingBox(), await columnas.boundingBox()];
  expect(Math.abs((a.y + a.height / 2) - (b.y + b.height / 2))).toBeLessThan(6);
});
