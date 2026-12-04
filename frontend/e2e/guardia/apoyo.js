/** Utilidades de la aceptación de Guardia (#5). */
import { expect, test } from "@playwright/test";

import { ACTORES, CLAVE } from "./setup.js";

/**
 * Abre una sesión NUEVA (contexto propio) con uno de los actores del escenario.
 * Cada persona real tiene su navegador: compartir uno escondería los defectos de
 * permisos —lo que ve el médico no es lo que ve enfermería—.
 */
export async function abrirSesion(browser, actor) {
  const email = ACTORES[actor];
  if (!email) throw new Error(`Actor desconocido «${actor}». Los válidos: ${Object.keys(ACTORES).join(", ")}.`);
  const context = await browser.newContext({
    baseURL: test.info().project.use.baseURL,
    locale: "es-AR",
    timezoneId: "America/Argentina/Buenos_Aires",
    viewport: { width: 1440, height: 900 },
  });
  const page = await context.newPage();
  await page.goto("/login");
  await page.fill('input[type="email"]', email);
  await page.fill('input[type="password"]', CLAVE);
  await page.click('button[type="submit"]');
  await page.waitForURL((url) => !url.pathname.startsWith("/login"));
  const ingresar = page.getByRole("button", { name: /Ingresar/ }).first();
  await Promise.race([
    page.waitForURL(/\/inicio/).catch(() => {}),
    ingresar.waitFor({ state: "visible" }).catch(() => {}),
  ]);
  if (await ingresar.isVisible().catch(() => false)) await ingresar.click();
  await page.waitForURL(/\/inicio/);
  return { context, page };
}

/**
 * Un paso del recorrido. Si algo falla adentro, el mensaje empieza con el nombre
 * del paso: un rojo dice «[3 · Fila y box] …» y no sólo «toBeVisible failed».
 */
export async function paso(numero, nombre, fn) {
  const rotulo = `${numero} · ${nombre}`;
  return test.step(rotulo, async () => {
    try {
      return await fn();
    } catch (e) {
      e.message = `\n[Guardia E2E · paso ${rotulo}]\n${e.message}`;
      throw e;
    }
  });
}

/** Abre un caso por su URL y espera a que el encabezado diga de qué caso es. */
export async function abrirCaso(page, id, paciente) {
  await page.goto(`/casos/${id}`);
  await expect(page.getByRole("heading", { level: 2, name: new RegExp(paciente) }), `el caso ${id} no abre con el paciente ${paciente}`).toBeVisible();
}

/** Lo que el panel central dice del paso actual del caso. */
export const pasoActual = (page, titulo) => page.getByRole("main").getByText(titulo, { exact: true }).first();

/**
 * Busca el caso del paciente en «Sin asignar», lo toma y queda parado en él.
 * Es lo que hace una persona del equipo responsable cuando el caso le llega.
 */
export async function tomarDeLaBandeja(page, apellido) {
  await page.goto("/bandeja?bandeja=sin");
  const fila = page.getByRole("row", { name: new RegExp(apellido) });
  await expect(fila, `el caso de ${apellido} no está en «Sin asignar» para este equipo`).toBeVisible();
  await fila.getByRole("button", { name: "Tomar" }).click();
  await page.waitForURL(/\/casos\/\d+/);
}
