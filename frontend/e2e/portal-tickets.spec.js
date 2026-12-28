import { expect, test } from "@playwright/test";

/**
 * Portal del paciente (#358): consultas y reclamos del afiliado a su obra social.
 * La API `/api/mi/*` se intercepta (`playwright.portal.config.js`); datos sintéticos.
 */
const VALIDADA = {
  email: "ana@example.com", email_verificado: true, identidad: "validada", nombre: "Ana María", apellido: "Pérez",
  documento: "34521521", sexo: "F", identidad_validada_at: "2026-10-06T10:00:00-03:00",
  validacion_bloqueada_hasta: null, intentos_restantes: 3,
};
const SESION = { access: "hp_access_1", refresh: "hp_refresh_1", access_vence: "2099-10-06T11:00:00-03:00" };
const PERFIL = { nombre: "Ana María", apellido: "Pérez", documento: "34521521", fecha_nacimiento: "1990-03-14" };

const CONTEXTO = {
  financiadores: [{ id: 7, nombre: "Mutual Norte", motivos: [{ id: 70, nombre: "Reclamo de cobertura" }, { id: 71, nombre: "Consulta de trámite" }] }],
  adjuntos: { max_bytes: 5242880, extensiones: ["pdf", "jpg", "png"], max_por_envio: 3 },
};
const ITEM = (extra) => ({
  id: 1, codigo: "T-00001", estado: "recibido", estado_etiqueta: "Recibido", financiador: { id: 7, nombre: "Mutual Norte" },
  motivo: { id: 70, nombre: "Reclamo de cobertura" }, area: { id: 3, nombre: "Atención al afiliado" },
  creado: "2026-12-10T10:00:00-03:00", actualizado: "2026-12-11T09:30:00-03:00", cerrado: null, esperando_respuesta: false, ...extra,
});
const DETALLE_DATO = {
  ...ITEM({ id: 2, codigo: "T-00002", estado: "esperando_dato", estado_etiqueta: "Esperando un dato", esperando_respuesta: true }),
  descripcion: "No me autorizaron la resonancia.",
  adjuntos: [{ id: 91, nombre: "orden.pdf", tamano: 2048, content_type: "application/pdf", creado: "2026-12-10T10:00:00-03:00" }],
  comentarios: [
    { id: 1, lado: "afiliado", autor: "Vos", texto: "No me autorizaron la resonancia.", es_pedido_dato: false, creado: "2026-12-10T10:00:00-03:00", adjuntos: [] },
    { id: 2, lado: "obra_social", autor: "Mutual Norte", texto: "Necesitamos la orden médica firmada.", es_pedido_dato: true, creado: "2026-12-11T09:30:00-03:00", adjuntos: [] },
  ],
  acciones: { comentar: true },
};

async function ir(page, { contexto = CONTEXTO, lista = [ITEM(), DETALLE_DATO], detalle = DETALLE_DATO, escrituras = [] } = {}) {
  await page.route(/^https?:\/\/[^/]+\/api\//, (ruta) => {
    const req = ruta.request();
    const path = new URL(req.url()).pathname;
    if (req.method() === "POST" && path.startsWith("/api/mi/tickets/")) {
      escrituras.push({ path, tipo: req.headers()["content-type"] || "", cuerpo: req.postData() || "" });
      if (path === "/api/mi/tickets/") return ruta.fulfill({ status: 201, json: { ...detalle, ...ITEM({ id: 3, codigo: "T-00003" }), comentarios: [], adjuntos: [], descripcion: "x", acciones: { comentar: true } } });
      return ruta.fulfill({ json: { ...detalle, estado: "en_analisis", estado_etiqueta: "En análisis", esperando_respuesta: false } });
    }
    const cuerpos = {
      "/api/mi/cuenta/ingresar/": { ...SESION, cuenta: VALIDADA },
      "/api/mi/cuenta/": VALIDADA,
      "/api/mi/perfil/": PERFIL,
      "/api/mi/surge/observaciones/": [],
      "/api/mi/reintegros/": [],
      "/api/mi/reintegros/opciones/": { afiliaciones: [] },
      "/api/mi/turnos/": { turnos: [] },
      "/api/mi/resultados/": { resultados: [] },
      "/api/mi/cobertura/": { coberturas: [] },
      "/api/mi/llamado/": { estado: "sin_fila" },
      "/api/mi/tickets/contexto/": contexto,
      "/api/mi/tickets/": { tickets: lista },
      [`/api/mi/tickets/${detalle.id}/`]: detalle,
    };
    if (path in cuerpos) return ruta.fulfill({ json: cuerpos[path] });
    return ruta.fulfill({ status: 401, json: { detail: "Sin sesión del sistema." } });
  });
  await page.goto("/mi/ingresar");
  await page.getByLabel("Email").fill("ana@example.com");
  await page.getByLabel("Contraseña").fill("una-clave-larga");
  await page.getByRole("button", { name: "Ingresar" }).click();
  await expect(page).toHaveURL("/mi/inicio");
}

test("el inicio lleva a la lista, que resalta lo que espera respuesta y abre el detalle", async ({ page }) => {
  await ir(page);
  await page.getByRole("link", { name: /Mis consultas y reclamos/ }).click();
  await expect(page).toHaveURL("/mi/tickets");
  await expect(page.getByRole("heading", { name: "Mis consultas y reclamos" })).toBeVisible();
  await expect(page.getByText("T-00001")).toBeVisible();
  await expect(page.getByText("Tu obra social espera tu respuesta")).toHaveCount(1);
  await expect(page.getByRole("link", { name: "Nueva consulta" })).toBeVisible();
  await page.getByRole("link", { name: /T-00002/ }).click();
  await expect(page).toHaveURL("/mi/tickets/2");
});

test("sin consultas se ve el estado vacío", async ({ page }) => {
  await ir(page, { lista: [] });
  await page.goto("/mi/tickets");
  await expect(page.getByText("Todavía no hiciste consultas")).toBeVisible();
});

test("crear una consulta: elige el motivo, la describe y ve su número", async ({ page }) => {
  const escrituras = [];
  await ir(page, { escrituras });
  await page.goto("/mi/tickets/nuevo");
  // Una sola obra social: no se pregunta.
  await expect(page.getByLabel("Obra social")).toHaveCount(0);
  const enviar = page.getByRole("button", { name: "Enviar consulta" });
  await expect(enviar).toBeDisabled();
  await page.getByLabel("Motivo").selectOption({ label: "Reclamo de cobertura" });
  await page.getByLabel("Descripción").fill("No me autorizaron la resonancia.");
  await page.getByLabel("Adjuntos").setInputFiles({ name: "malo.exe", mimeType: "application/octet-stream", buffer: Buffer.from("x") });
  await expect(page.getByRole("alert").filter({ hasText: "malo.exe" })).toBeVisible();
  await page.getByLabel("Adjuntos").setInputFiles({ name: "orden.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4") });
  await enviar.click();
  await expect(page.getByText("Tu número es")).toContainText("T-00003");
  expect(escrituras).toHaveLength(1);
  expect(escrituras[0].path).toBe("/api/mi/tickets/");
  expect(escrituras[0].tipo).toContain("multipart/form-data");
  for (const campo of ['name="financiador"', 'name="motivo"', 'name="descripcion"', 'name="archivos"']) expect(escrituras[0].cuerpo).toContain(campo);
  expect(escrituras[0].cuerpo).toContain("No me autorizaron la resonancia.");
  await expect(page.getByRole("link", { name: "Ver T-00003" })).toBeVisible();
});

test("con varias obras sociales los motivos se filtran por la elegida", async ({ page }) => {
  const contexto = { ...CONTEXTO, financiadores: [...CONTEXTO.financiadores, { id: 8, nombre: "Mutual Sur", motivos: [{ id: 80, nombre: "Baja de plan" }] }] };
  await ir(page, { contexto });
  await page.goto("/mi/tickets/nuevo");
  await expect(page.getByLabel("Motivo")).toBeDisabled();
  await page.getByLabel("Obra social", { exact: false }).first().selectOption({ label: "Mutual Sur" });
  await expect(page.getByLabel("Motivo").locator("option")).toHaveText(["Elegí un motivo", "Baja de plan"]);
});

test("detalle con un dato pedido: aviso destacado y respuesta por comentarios", async ({ page }) => {
  const escrituras = [];
  await ir(page, { escrituras });
  await page.goto("/mi/tickets/2");
  const aviso = page.getByRole("region", { name: "Tu obra social necesita un dato" });
  await expect(aviso).toContainText("Necesitamos la orden médica firmada.");
  await expect(page.getByRole("button", { name: "Descargar orden.pdf" })).toBeVisible();
  await expect(page.getByText("Vos", { exact: true })).toBeVisible();
  await page.getByLabel("Tu respuesta").fill("Adjunto la orden.");
  await page.getByRole("button", { name: "Enviar respuesta" }).click();
  await expect.poll(() => escrituras.length).toBe(1);
  expect(escrituras[0].path).toBe("/api/mi/tickets/2/comentarios/");
  expect(escrituras[0].tipo).toContain("multipart/form-data");
  expect(escrituras[0].cuerpo).toContain("Adjunto la orden.");
  await expect(page.getByRole("region", { name: "Tu obra social necesita un dato" })).toHaveCount(0);
});

test("un ticket solucionado no deja responder", async ({ page }) => {
  const cerrada = { ...DETALLE_DATO, estado: "solucionado", estado_etiqueta: "Solucionado", esperando_respuesta: false, cerrado: "2026-12-12T10:00:00-03:00", acciones: { comentar: false } };
  await ir(page, { detalle: cerrada });
  await page.goto("/mi/tickets/2");
  await expect(page.getByText("solucionada y cerrada")).toBeVisible();
  await expect(page.getByRole("button", { name: "Enviar respuesta" })).toHaveCount(0);
});

test("sin cobertura vigente se explica y no hay formulario", async ({ page }) => {
  await ir(page, { contexto: { ...CONTEXTO, financiadores: [] } });
  await page.goto("/mi/tickets/nuevo");
  await expect(page.getByRole("alert").filter({ hasText: "No encontramos una cobertura vigente" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Enviar consulta" })).toHaveCount(0);
});
