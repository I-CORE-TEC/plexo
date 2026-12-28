import { expect, test } from "@playwright/test";
import { elegirOpcion } from "./helpers/combobox";

// #384: panel de autorizaciones del ticket, con la API totalmente interceptada.
const ahora = "2026-12-10T12:00:00Z";
const TIPOS = [{ id: 2, codigo: "prestador", nombre: "Prestador" }];
const CONTEXTO = {
  organizacion: { tipo: "obra_social", id: 21, nombre: "Mutual del Río" },
  tipos_solicitante: TIPOS, motivos: [], areas: [{ id: 2, nombre: "Tesorería", es_mesa_entradas: false }],
  canales: [{ valor: "papel", etiqueta: "Papel" }], estados: [{ valor: "recibido", etiqueta: "Recibido" }],
  prioridades: [{ valor: "normal", etiqueta: "Normal" }], adjuntos: { max_bytes: 10485760, extensiones: ["pdf"], max_por_envio: 5 },
  permisos: { configurar: false, cargar_por_terceros: true, ve_todas_las_areas: false, areas: [{ id: 2, nombre: "Tesorería", referente: false, puede_operar: true }] },
};
const TICKET = {
  id: 5, codigo: "T-00005", estado: "recibido", estado_etiqueta: "Recibido", prioridad: "normal", motivo: { id: 11, nombre: "Consulta" },
  area: { id: 2, nombre: "Tesorería" }, tipo_solicitante: TIPOS[0], solicitante_nombre: "Persona Ficticia", solicitante_identificacion: "20-11111111-1",
  solicitante_contacto: "", canal: "papel", creado: ahora, actualizado: ahora, cerrado: null, descripcion: "Consulta de autorización.", creado_por: { id: 9, nombre: "Operador" },
  comentarios: [], adjuntos: [], historial: [], acciones: { tomar: false, comentar: false, comentar_interno: false, pedir_dato: false, solucionar: false, derivar: false, marcar_prioridad: false },
};
const solicitud = { id: 40, codigo: "PR-1", prestacion_nombre: "Resonancia magnética", cantidad_solicitada: 1, cantidad_aprobada: 0, estado: "observada", estado_nombre: "Observada", revision: 2, observacion: "Falta la indicación médica firmada.", puede_reenviar: true, puede_anular: true, actualizado: ahora };
const OPCIONES = {
  afiliados: [{ id: 9, nombre: "Afiliada Ficticia", numero: "000123", documento: "11111111" }], prestaciones: [{ id: 7, nombre: "Resonancia magnética", codigo: "PR-1" }, { id: 8, nombre: "Consulta clínica", codigo: "PR-2" }],
  instituciones: [], tipos: [{ id: "ambulatoria", nombre: "Práctica ambulatoria" }], alertas: [{ id: "ninguna", nombre: "Sin alerta" }, { id: "urgente", nombre: "Urgente" }, { id: "amparo", nombre: "Amparo" }], tipos_adjunto: [],
};
const PDF = { name: "oficio.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4 prueba") };

async function escenario(page, { puedeCrear = true } = {}) {
  const store = { posts: [], pedidos: [{ id: 1, tipo: "ambulatoria", tipo_nombre: "Práctica ambulatoria", fecha_solicitud: "2026-12-09", alerta: "urgente", amparo_limite: null, creado: ahora, adjuntos: [], solicitudes: [solicitud] }] };
  await page.addInitScript(() => { sessionStorage.setItem("salud.access", "token-ficticio-mock"); sessionStorage.setItem("salud.refresh", "refresh-ficticio-mock"); });
  await page.route("**/api/**", async (route) => {
    const req = route.request(); const url = new URL(req.url());
    if (!url.pathname.startsWith("/api/")) return route.continue();
    const path = url.pathname.replace(/^\/api/, ""); const json = (body, status = 200) => route.fulfill({ status, json: body });
    const org = { id: 21, nombre: "Mutual del Río", tipo: "mutual", rol: "operador" };
    if (path === "/usuarios/me/") return json({ id: 9, email: "persona@example.test", nombre_completo: "Operador", is_superuser: false, capacidades_por_institucion: {}, roles_por_institucion: {}, financiadores: [org] });
    if (path === "/financiadores/") return json({ count: 1, next: null, previous: null, results: [org] });
    if (path === "/ticketera/contexto/") return json(CONTEXTO);
    if (path === "/ticketera/tickets/5/") return json(TICKET);
    if (path === "/autorizaciones-cobertura/ticket/") return json({ ticket: 5, codigo: "T-00005", puede_crear: puedeCrear, pedidos: store.pedidos });
    if (path === "/autorizaciones-cobertura/opciones-ticket/") return json(url.searchParams.get("afiliado") ? OPCIONES : { ...OPCIONES, prestaciones: undefined });
    if (path === "/autorizaciones-cobertura/desde-ticket/" && req.method() === "POST") {
      store.posts.push({ path, cuerpo: req.postDataBuffer()?.toString("utf8") || "", tipo: req.headers()["content-type"] });
      return json({ pedido: { id: 2 }, solicitudes: [] }, 201);
    }
    return json({ detail: `Ruta inesperada: ${path}` }, 404);
  });
  return store;
}
const campo = (cuerpo, nombre) => cuerpo.match(new RegExp(`name="${nombre}"\\r\\n\\r\\n([\\s\\S]*?)\\r\\n--`))?.[1];

test("el panel muestra qué falta de una solicitud observada y las acciones del ticket", async ({ page }) => {
  await escenario(page);
  await page.goto("/financiadores/tickets/5?financiador=21");
  const panel = page.getByRole("region", { name: "Autorizaciones" });
  await expect(panel.getByText("Qué falta: Falta la indicación médica firmada.")).toBeVisible();
  await expect(panel.getByText("Urgente", { exact: true })).toBeVisible();
  await expect(panel.getByRole("button", { name: "Completar y reenviar" })).toBeVisible();
  await expect(panel.getByRole("button", { name: "Anular", exact: true })).toBeVisible();
  await expect(panel.getByRole("button", { name: "Nueva solicitud de autorización" })).toBeVisible();
});

test("sin permiso para crear no hay botón de alta", async ({ page }) => {
  await escenario(page, { puedeCrear: false });
  await page.goto("/financiadores/tickets/5?financiador=21");
  await expect(page.getByRole("heading", { name: "Autorizaciones" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Nueva solicitud de autorización" })).toHaveCount(0);
});

async function completarBase(dialogo) {
  await dialogo.getByRole("button", { name: /Afiliada Ficticia/ }).click();
  await elegirOpcion(dialogo.getByRole("combobox", { name: "Tipo de pedido", exact: true }), "ambulatoria");
  await dialogo.getByLabel("Médico solicitante").fill("Dra. Ficticia");
  await dialogo.getByLabel("Matrícula").fill("MP 1234");
  await elegirOpcion(dialogo.getByRole("combobox", { name: "Prestación 1", exact: true }), "7");
}

test("crear un pedido envía multipart con los campos esperados", async ({ page }) => {
  const store = await escenario(page);
  await page.goto("/financiadores/tickets/5?financiador=21");
  await page.getByRole("button", { name: "Nueva solicitud de autorización" }).click();
  const dialogo = page.getByRole("dialog", { name: "Nueva solicitud de autorización" });
  await completarBase(dialogo);
  await dialogo.getByLabel("Diagnóstico CIE-10 (opcional)").fill("m54.5");
  await dialogo.getByRole("button", { name: "Crear solicitud" }).click();
  await expect(dialogo).toBeHidden();
  expect(store.posts).toHaveLength(1);
  const { cuerpo, tipo } = store.posts[0];
  expect(tipo).toContain("multipart/form-data");
  expect(campo(cuerpo, "ticket")).toBe("5");
  expect(campo(cuerpo, "afiliado")).toBe("9");
  expect(campo(cuerpo, "tipo_pedido")).toBe("ambulatoria");
  expect(campo(cuerpo, "diagnostico_cie10")).toBe("M54.5");
  expect(JSON.parse(campo(cuerpo, "prestaciones"))).toEqual([{ comun: 7, cantidad: 1 }]);
  expect(campo(cuerpo, "clave")).toMatch(/^[0-9a-f-]{36}$/);
});

test("un amparo sin oficio se bloquea en el cliente y con oficio se envía", async ({ page }) => {
  const store = await escenario(page);
  await page.goto("/financiadores/tickets/5?financiador=21");
  await page.getByRole("button", { name: "Nueva solicitud de autorización" }).click();
  const dialogo = page.getByRole("dialog", { name: "Nueva solicitud de autorización" });
  await completarBase(dialogo);
  await elegirOpcion(dialogo.getByRole("combobox", { name: "Alerta", exact: true }), "amparo");
  await dialogo.getByLabel("Fecha límite").fill("2026-12-30");
  await dialogo.getByRole("button", { name: "Crear solicitud" }).click();
  await expect(dialogo.getByRole("alert").filter({ hasText: "El amparo requiere adjuntar el oficio judicial" })).toBeVisible();
  expect(store.posts).toHaveLength(0);
  await dialogo.getByLabel("Oficio (PDF)").setInputFiles(PDF);
  await dialogo.getByRole("button", { name: "Crear solicitud" }).click();
  await expect(dialogo).toBeHidden();
  expect(store.posts).toHaveLength(1);
  expect(store.posts[0].cuerpo).toContain('name="oficio_amparo"; filename="oficio.pdf"');
  expect(campo(store.posts[0].cuerpo, "amparo_limite")).toBe("2026-12-30");
});
