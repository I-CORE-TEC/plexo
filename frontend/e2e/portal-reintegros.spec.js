import { expect, test } from "@playwright/test";

/**
 * Reintegros del afiliado (#508): alta en tres pasos y respuesta a un pedido de
 * documentación. La API `/api/mi/*` se intercepta (`playwright.portal.config.js`).
 */
const VALIDADA = {
  email: "ana@example.com", email_verificado: true, identidad: "validada", nombre: "Ana María", apellido: "Pérez",
  documento: "34521521", sexo: "F", identidad_validada_at: "2026-10-06T10:00:00-03:00",
  validacion_bloqueada_hasta: null, intentos_restantes: 3,
};
const SESION = { access: "hp_access_1", refresh: "hp_refresh_1", access_vence: "2099-10-06T11:00:00-03:00" };
const PERFIL = { nombre: "Ana María", apellido: "Pérez", documento: "34521521", fecha_nacimiento: "1990-03-14" };
const OPCIONES = {
  afiliaciones: [{ id: 5, financiador: "Mutual Norte", nombre: "Ana María Pérez", numero: "DEMO-0001" }],
  documentos: [
    { clave: "factura", nombre: "Factura", ayuda: "La que te dio el prestador.", obligatorio: true },
    { clave: "indicacion", nombre: "Indicación médica", ayuda: "El pedido o la receta.", obligatorio: true },
    { clave: "cbu", nombre: "Certificado de CBU", ayuda: "De tu cuenta.", obligatorio: false },
  ],
  max_otros: 5, limite_mb: 10, formatos: ["application/pdf", "image/jpeg", "image/png", "image/webp"],
  terminos: { version: "provisorio-1", texto: "Declaro que los datos son verdaderos.", provisorio: true },
};
const FICHA = {
  id: 9, numero: "REI-000009", estado: "mesa", estado_etiqueta: "En Mesa de Entradas", creado: "2026-12-23T10:30:00-03:00",
  prestador: "Consultorio Demo", importe: "48000.00", financiador: "Mutual Norte", afiliado: "Ana María Pérez",
  numero_afiliado: "DEMO-0001", motivo: "Pagué particular", fecha_factura: "2026-12-10", numero_factura: "00000001",
  importe_reconocido: null, cbu_terminacion: null, pedido: null, rechazo: null, adjuntos: [],
};
const PEDIDA = {
  ...FICHA, id: 8, numero: "REI-000008", estado: "documentacion", estado_etiqueta: "Documentación pedida",
  pedido: {
    motivo: "La indicación médica no tiene fecha.", area: "Mesa de Entradas", creado: "2026-12-22T09:00:00-03:00",
    documentos: [{ clave: "indicacion", nombre: "Indicación médica", ayuda: "Con fecha." }],
  },
};
const PDF = (name) => ({ name, mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4 sintético") });

/** `envios` junta el cuerpo de cada POST; `fallas` es cuántos se cortan primero. */
async function ir(page, destino, { fallas = 0 } = {}) {
  const envios = [];
  let pedida = PEDIDA;
  await page.route(/^https?:\/\/[^/]+\/api\//, (ruta) => {
    const pedido = ruta.request();
    const path = new URL(pedido.url()).pathname;
    if (pedido.method() === "POST" && path.startsWith("/api/mi/reintegros/")) {
      envios.push(pedido.postData());
      if (envios.length <= fallas) return ruta.abort("failed");
      if (path === "/api/mi/reintegros/") return ruta.fulfill({ status: 201, json: FICHA });
      pedida = { ...FICHA, id: 8, numero: "REI-000008" };
      return ruta.fulfill({ json: pedida });
    }
    const cuerpos = {
      "/api/mi/cuenta/ingresar/": { ...SESION, cuenta: VALIDADA },
      "/api/mi/cuenta/": VALIDADA,
      "/api/mi/perfil/": PERFIL,
      "/api/mi/turnos/": { turnos: [] },
      "/api/mi/resultados/": { resultados: [] },
      "/api/mi/llamado/": { estado: "sin_fila" },
      "/api/mi/cobertura/": { coberturas: [] },
      "/api/mi/reintegros/": [pedida],
      "/api/mi/reintegros/opciones/": OPCIONES,
      "/api/mi/reintegros/8/": pedida,
    };
    if (path in cuerpos) return ruta.fulfill({ json: cuerpos[path] });
    return ruta.fulfill({ status: 404, json: { detail: "No encontrado." } });
  });
  await page.goto("/mi/ingresar");
  await page.getByLabel("Email").fill("ana@example.com");
  await page.getByLabel("Contraseña").fill("una-clave-larga");
  await page.getByRole("button", { name: "Ingresar" }).click();
  await expect(page).toHaveURL("/mi/inicio");
  await page.getByRole("link", { name: /^Reintegros/ }).click();
  await expect(page).toHaveURL("/mi/reintegros");
  await page.getByRole("link", { name: destino }).click();
  return envios;
}

async function completar(page) {
  await page.getByRole("button", { name: "Continuar" }).click();
  await expect(page.getByRole("alert")).toContainText("Faltan datos para continuar.");
  await expect(page.getByLabel("Motivo del reintegro")).toHaveAttribute("aria-invalid", "true");
  await page.getByLabel("Motivo del reintegro").fill("Pagué particular");
  await page.getByLabel("Prestador o profesional").fill("Consultorio Demo");
  await page.getByLabel("Fecha de la factura").fill("2026-01-10");
  await page.getByLabel("Número de factura").fill("00000001");
  await page.getByLabel("Importe total").fill("48.000,00");
  await expect(page.getByRole("alert")).toHaveCount(0);
  await page.getByRole("button", { name: "Continuar" }).click();
  await expect(page.getByRole("heading", { name: "Sumá los documentos" })).toBeFocused();
  await page.getByLabel("Archivo de Factura").setInputFiles({ name: "factura.docx", mimeType: "application/msword", buffer: Buffer.from("x") });
  await expect(page.getByRole("group", { name: "Factura" })).toContainText("No pudimos usar «factura.docx».");
  await page.getByLabel("Archivo de Factura").setInputFiles(PDF("factura.pdf"));
  await page.getByLabel("Archivo de Indicación médica").setInputFiles(PDF("indicacion.pdf"));
  await page.getByRole("button", { name: "Continuar" }).click();
  await expect(page.getByText("Texto provisorio, pendiente de aprobación")).toBeVisible();
}

const sinDesborde = async (page) => {
  await page.setViewportSize({ width: 320, height: 700 });
  const [ancho, visible] = await page.evaluate(() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]);
  expect(ancho).toBeLessThanOrEqual(visible);
};
const claveDe = (cuerpo, campo) => new RegExp(`name="${campo}"\\r\\n\\r\\n([^\\r]+)`).exec(cuerpo)[1];

test("no envía sin aceptar los términos y con ellos muestra el número de trámite", async ({ page }) => {
  const envios = await ir(page, "Pedir un reintegro");
  await completar(page);
  const enviar = page.getByRole("button", { name: "Enviar solicitud" });
  const aceptar = page.getByRole("button", { name: "Acepto los términos" });
  await expect(enviar).toBeDisabled();
  await expect(aceptar).toHaveAttribute("aria-pressed", "false");
  await aceptar.click();
  await expect(aceptar).toHaveAttribute("aria-pressed", "true");
  await sinDesborde(page);
  await enviar.click();
  await expect(page.getByRole("heading", { name: "Recibimos tu solicitud" })).toBeVisible();
  await expect(page.getByText("REI-000009")).toBeVisible();
  expect(envios).toHaveLength(1);
});

test("un envío cortado se reintenta con la misma clave; al editar cambia", async ({ page }) => {
  const envios = await ir(page, "Pedir un reintegro", { fallas: 2 });
  await completar(page);
  await page.getByRole("button", { name: "Acepto los términos" }).click();
  await page.getByRole("button", { name: "Enviar solicitud" }).click();
  await expect(page.getByRole("heading", { name: "No pudimos enviar tu solicitud" })).toBeVisible();
  await page.getByRole("button", { name: "Reintentar" }).click();
  await expect.poll(() => envios.length).toBe(2);
  await page.getByRole("button", { name: "Volver a revisar" }).click();
  await expect(page.getByText("factura.pdf")).toBeVisible();
  await page.getByRole("button", { name: "Volver al paso anterior" }).click();
  await page.getByRole("button", { name: "Volver al paso anterior" }).click();
  await expect(page.getByLabel("Motivo del reintegro")).toHaveValue("Pagué particular");
  await page.getByLabel("Motivo del reintegro").fill("No había turno");
  await page.getByRole("button", { name: "Continuar" }).click();
  await page.getByRole("button", { name: "Continuar" }).click();
  await page.getByRole("button", { name: "Enviar solicitud" }).click();
  await expect(page.getByRole("heading", { name: "Recibimos tu solicitud" })).toBeVisible();
  const claves = envios.map((cuerpo) => claveDe(cuerpo, "clave_envio"));
  expect(claves[1]).toBe(claves[0]);
  expect(claves[2]).not.toBe(claves[0]);
});

test("responde un pedido de documentación y la ficha se actualiza", async ({ page }) => {
  const envios = await ir(page, /REI-000008/, { fallas: 1 });
  await expect(page.getByText("Motivo: La indicación médica no tiene fecha.")).toBeVisible();
  const enviar = page.getByRole("button", { name: "Enviar documentación" });
  await enviar.click();
  await expect(page.getByRole("alert")).toContainText("Faltan documentos.");
  await page.getByLabel("Archivo de Indicación médica").setInputFiles(PDF("indicacion-nueva.pdf"));
  await sinDesborde(page);
  await enviar.click();
  await expect(page.getByRole("alert")).toContainText("Tus documentos siguen cargados");
  await enviar.click();
  await expect(page.getByText("Recibimos tu documentación.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Estamos revisando tu pedido" })).toBeVisible();
  expect(claveDe(envios[1], "clave")).toBe(claveDe(envios[0], "clave"));
});
