import { expect, test } from "@playwright/test";

/**
 * Portal del paciente (#185): «Mi cobertura» muestra las autorizaciones y los
 * copagos propios. La API `/api/mi/*` se intercepta (`playwright.portal.config.js`).
 */
const VALIDADA = {
  email: "ana@example.com", email_verificado: true, identidad: "validada", nombre: "Ana María", apellido: "Pérez",
  documento: "34521521", sexo: "F", identidad_validada_at: "2026-10-06T10:00:00-03:00",
  validacion_bloqueada_hasta: null, intentos_restantes: 3,
};
const SESION = { access: "hp_access_1", refresh: "hp_refresh_1", access_vence: "2099-10-06T11:00:00-03:00" };
const PERFIL = { nombre: "Ana María", apellido: "Pérez", documento: "34521521", fecha_nacimiento: "1990-03-14" };

const BASE = { id: 1, financiador: "Mutual Norte", financiador_tipo: "Mutual", plan: "Plan 210", numero: "A-77", desde: "2025-01-01", confirmada: true };
const CON_DATOS = {
  ...BASE,
  autorizaciones: [
    { id: 11, estado: "aprobada", estado_display: "Aprobada", prestacion: "Consulta clínica", cantidad_solicitada: 3, cantidad_aprobada: 2, vigencia_desde: "2026-09-01", vigencia_hasta: "2026-12-01", creado: "2026-08-30", resuelto_en: "2026-09-01T10:00:00-03:00" },
    { id: 12, estado: "rechazada", estado_display: "Rechazada", prestacion: "Resonancia magnética", cantidad_solicitada: 1, cantidad_aprobada: 0, vigencia_desde: null, vigencia_hasta: null, creado: "2026-08-20", resuelto_en: null, motivo: "Falta orden médica" },
    { id: 13, estado: "pendiente", estado_display: "Pendiente", prestacion: "Kinesiología", cantidad_solicitada: 10, cantidad_aprobada: 0, vigencia_desde: null, vigencia_hasta: null, creado: "2026-08-25", resuelto_en: null },
  ],
  copagos: [
    { id: 21, prestacion: "Consulta clínica", fecha: "2026-09-10", estado: "realizada", estado_display: "Realizada", importe_reservado: "2000.00", importe_aceptado: "2000.00", institucion: "Hospital Central" },
    { id: 22, prestacion: "Ecografía", fecha: "2026-09-12", estado: "reservada", estado_display: "Reservada", importe_reservado: "1500.50", importe_aceptado: null, institucion: "Hospital Norte" },
  ],
};
const SIN_DATOS = { ...BASE, id: 2, financiador: "Mutual Sur", autorizaciones: [], copagos: [] };

async function ir(page, coberturas) {
  await page.route(/^https?:\/\/[^/]+\/api\//, (ruta) => {
    const path = new URL(ruta.request().url()).pathname;
    const cuerpos = {
      "/api/mi/cuenta/ingresar/": { ...SESION, cuenta: VALIDADA },
      "/api/mi/cuenta/": VALIDADA,
      "/api/mi/perfil/": PERFIL,
      "/api/mi/surge/observaciones/": [],
      "/api/mi/reintegros/": [],
      "/api/mi/reintegros/opciones/": { afiliaciones: [] },
      "/api/mi/turnos/": { turnos: [] },
      "/api/mi/resultados/": { resultados: [] },
      "/api/mi/llamado/": { estado: "sin_fila" },
      "/api/mi/cobertura/": { coberturas },
    };
    if (path in cuerpos) return ruta.fulfill({ json: cuerpos[path] });
    return ruta.fulfill({ status: 401, json: { detail: "Sin sesión del sistema." } });
  });
  await page.goto("/mi/ingresar");
  await page.getByLabel("Email").fill("ana@example.com");
  await page.getByLabel("Contraseña").fill("una-clave-larga");
  await page.getByRole("button", { name: "Ingresar" }).click();
  await expect(page).toHaveURL("/mi/inicio");
  await page.goto("/mi/cobertura");
}

test("autorizaciones y copagos propios, con el motivo del rechazo", async ({ page }) => {
  await ir(page, [CON_DATOS]);
  const tarjeta = page.locator("section", { has: page.getByRole("heading", { name: "Autorizaciones" }) }).first();
  await expect(page.getByRole("heading", { name: "Autorizaciones" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Copagos" })).toBeVisible();
  await expect(tarjeta.getByText("Consulta clínica")).toBeVisible();
  await expect(tarjeta.getByText("Aprobada", { exact: true })).toBeVisible();
  await expect(tarjeta.getByText("Vigente del 01/09/2026 al 01/12/2026", { exact: false })).toBeVisible();
  await expect(tarjeta.getByText("Rechazada", { exact: true })).toBeVisible();
  await expect(tarjeta.getByText("Motivo: Falta orden médica", { exact: false })).toBeVisible();
  await expect(tarjeta.getByText("Pendiente", { exact: true })).toBeVisible();
  // Sólo la rechazada lleva motivo.
  await expect(page.getByText("Motivo:")).toHaveCount(1);

  const copagos = page.locator("section", { has: page.getByRole("heading", { name: "Copagos" }) });
  await expect(copagos.getByText(/Reservado\s+\$\s*2\.000,00/)).toBeVisible();
  await expect(copagos.getByText(/Aceptado\s+\$\s*2\.000,00/)).toBeVisible();
  await expect(copagos.getByText(/Reservado\s+\$\s*1\.500,50/)).toBeVisible();
  await expect(copagos.getByText("Reservada", { exact: true })).toBeVisible();
  await expect(copagos.getByText(/Aceptado/)).toHaveCount(1);
  await expect(page.getByText("Sin autorizaciones registradas")).toHaveCount(0);
  // Listas semánticas.
  await expect(page.getByRole("list").first().getByRole("listitem")).not.toHaveCount(0);
});

test("estados vacíos y respuesta sin las listas nuevas", async ({ page }) => {
  const { autorizaciones, copagos, ...viejo } = SIN_DATOS;
  await ir(page, [SIN_DATOS, { ...viejo, id: 3, financiador: "Mutual Este" }]);
  await expect(page.getByText("Sin autorizaciones registradas")).toHaveCount(2);
  await expect(page.getByText("Sin copagos registrados")).toHaveCount(2);
  await expect(page.getByText("Mutual Este")).toBeVisible();
});

test("sin desborde horizontal en 390 px", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  await ir(page, [CON_DATOS]);
  await expect(page.getByText("Motivo: Falta orden médica", { exact: false })).toBeVisible();
  const ancho = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
  expect(ancho[0]).toBeLessThanOrEqual(ancho[1]);
});

test("el trámite muestra el producto, el lugar y las fechas del retiro autorizado", async ({ page }) => {
  await ir(page, [{ ...CON_DATOS, autorizaciones: [{ ...CON_DATOS.autorizaciones[0], retiros: [{
    producto: "Producto de prueba", lugar: "Farmacia de prueba · Calle 123", desde: "2026-12-18", hasta: "2027-01-13",
  }] }] }]);
  const fila = page.getByRole("listitem").filter({ hasText: "Retiro de Producto de prueba" });
  await expect(fila).toContainText("Farmacia de prueba · Calle 123");
  await expect(fila).toContainText("Del 18/12/2026 al 13/01/2027");
});
