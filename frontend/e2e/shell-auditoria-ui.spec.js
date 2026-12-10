import { expect, test } from "@playwright/test";

// Armazón (Shell) tras la auditoría #325: miga como <nav>, un único h1, título de
// pestaña por ruta, «Mi cuenta» dentro del armazón y «Nuevo email» sin autocompletar.
// API totalmente simulada; sin datos reales.
const lista = (results = []) => ({ count: results.length, next: null, previous: null, results });
const organizacion = { id: 21, nombre: "Mutual del Río", rol: "admin" };

async function escenario(page) {
  await page.addInitScript(() => {
    sessionStorage.setItem("salud.access", "token-ficticio-mock");
    sessionStorage.setItem("salud.refresh", "refresh-ficticio-mock");
    localStorage.removeItem("salud.institucion");
    localStorage.removeItem("salud.menu");
  });
  await page.route("**/api/**", (route) => {
    const url = new URL(route.request().url());
    if (!url.pathname.startsWith("/api/")) return route.continue();
    const path = url.pathname.replace(/^\/api/, "");
    if (path === "/usuarios/me/") return route.fulfill({ json: { id: 9, email: "persona@example.test", nombre_completo: "Persona de prueba", is_superuser: false, capacidades_por_institucion: {}, roles_por_institucion: {}, financiadores: [organizacion] } });
    if (path === "/financiadores/") return route.fulfill({ json: lista([organizacion]) });
    if (path === "/notificaciones/resumen/") return route.fulfill({ json: { no_leidas: 0, items: [] } });
    return route.fulfill({ json: route.request().method() === "GET" ? lista([]) : {} });
  });
}

test("la miga es una navegación y la página conserva un único h1", async ({ page }) => {
  await escenario(page);
  await page.goto("/financiadores/planes");
  const miga = page.getByRole("navigation", { name: "Migas de pan" });
  await expect(miga).toContainText("Mutual del Río");
  await expect(miga).toContainText("Planes");
  await expect(page.locator("h1")).toHaveCount(1);
});

test("el título de la pestaña es «Sección · Sistema»", async ({ page }) => {
  await escenario(page);
  await page.goto("/financiadores/planes");
  await expect(page).toHaveTitle(/^Planes · .+/);
});

test("/mi-cuenta se muestra dentro del armazón, con un único nombre y sin autocompletar el email", async ({ page }) => {
  await escenario(page);
  await page.goto("/mi-cuenta");
  await expect(page.getByRole("navigation", { name: "Menú del financiador" })).toBeVisible();
  await expect(page.locator("h1")).toHaveCount(1);
  await expect(page.getByRole("heading", { level: 1, name: "Mi cuenta", exact: true })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Migas de pan" })).toContainText("Mi cuenta");
  await expect(page).toHaveTitle(/^Mi cuenta · .+/);
  const nuevo = page.getByLabel("Nuevo email");
  await expect(nuevo).toHaveValue("");
  await expect(nuevo).toHaveAttribute("autocomplete", "off");
  const ocultos = page.locator('input[name="username"][autocomplete="username"]');
  await expect(ocultos).toHaveCount(2);
  await expect(ocultos.first()).toHaveValue("persona@example.test");
});

test("el botón Ayuda tiene un área de toque de al menos 24 × 24 px", async ({ page }) => {
  await escenario(page);
  await page.goto("/financiadores/planes");
  const ayuda = page.getByRole("button", { name: /ayuda/i }).first();
  if (await ayuda.count() === 0) test.skip(true, "La pantalla simulada no muestra ninguna ayuda.");
  const caja = await ayuda.boundingBox();
  expect(caja.width).toBeGreaterThanOrEqual(24);
  expect(caja.height).toBeGreaterThanOrEqual(24);
});
