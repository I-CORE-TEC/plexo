// Reintegros del financiador (#508) con la API totalmente interceptada.
import { expect, test } from "@playwright/test";

const lista = (results) => ({ count: results.length, next: null, previous: null, results });
const CONTADORES = { mesa: 1, documentacion: 0, administrativa: 0, medica: 1, gerencia: 0, autorizar: 0, liquidacion: 0, tesoreria: 0, rechazado: 0 };

const resumen = (id, estado, etiqueta) => ({
  id, numero: `REI-${String(id).padStart(6, "0")}`, estado, estado_etiqueta: etiqueta, creado: "2026-12-23T13:30:00Z",
  afiliado: "Marina Ejemplo", numero_afiliado: "DEMO-0001", documento: "00000001", prestador: "Consultorio Demo",
  fecha_factura: "2026-12-10", numero_factura: "00000001", importe: "48000.00",
});
const ficha = (base, extra = {}) => ({
  ...base, revision: 1, areas: ["mesa"], acciones: [], puede_controlar: false, motivo: "Consulta particular de ejemplo.", plan: "Plan Demo",
  terminos_version: "provisorio-1", terminos_aceptados_en: "2026-12-23T13:30:00Z", padron: { vigente_hoy: true, vigente_en_factura: true },
  fiscal: { cuit_emisor: "", punto_venta: "", numero_comprobante: "", cae: "", cbu: "", importe_fiscal: null }, posibles_duplicados: [],
  adjuntos: [{ id: 5, clave: "factura", documento: "Factura", nombre: "factura-ejemplo.pdf", content_type: "application/pdf", legible: null, reemplazado: false, controlado_por: null, controlado_en: null, puede_ver: true }],
  evaluacion: null, pedido: null, rechazo: null, autorizacion: null, importe_reconocido: null, observacion_liquidacion: "", historial: [], avisos: [],
  ...extra,
});

async function escenario(page, fichas) {
  const escrituras = [];
  const consultas = [];
  await page.addInitScript(() => { sessionStorage.setItem("salud.access", "token-ficticio-mock"); sessionStorage.setItem("salud.refresh", "refresh-ficticio-mock"); });
  const organizacion = { id: 21, nombre: "Mutual del Río", tipo: "mutual", rol: "operador", areas_reintegros: ["mesa"] };
  await page.route("**/api/**", async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (!url.pathname.startsWith("/api/")) return route.continue();
    const path = url.pathname.replace(/^\/api/, "");
    if (path === "/usuarios/me/") return route.fulfill({ json: { id: 9, email: "persona@example.test", nombre_completo: "Operador de prueba", is_superuser: false, capacidades_por_institucion: {}, roles_por_institucion: {}, financiadores: [organizacion] } });
    if (path === "/notificaciones/resumen/") return route.fulfill({ json: { no_leidas: 0, items: [] } });
    if (path === "/financiadores/") return route.fulfill({ json: lista([organizacion]) });
    const match = path.match(/^\/reintegros\/financiadores\/21\/solicitudes\/(?:(\d+)\/(.*))?$/);
    if (!match) return route.fulfill({ json: lista([]) });
    const [, id, resto] = match;
    if (!id) {
      consultas.push(Object.fromEntries(url.searchParams));
      const estado = url.searchParams.get("estado");
      const filas = Object.values(fichas).filter((f) => !estado || f.estado === estado);
      return route.fulfill({ json: { ...lista(filas), contadores: CONTADORES, total: 2, areas: ["mesa"] } });
    }
    if (req.method() === "POST") {
      const body = req.postDataJSON();
      escrituras.push({ id, resto, body });
      return fichas[id].alEscribir(route, resto, body);
    }
    return route.fulfill({ json: fichas[id] });
  });
  return { escrituras, consultas };
}

test("la bandeja filtra por estado, conserva la URL y vuelve con Atrás", async ({ page }) => {
  const { consultas } = await escenario(page, { 1: ficha(resumen(1, "mesa", "Mesa de Entradas")), 2: ficha(resumen(2, "medica", "Auditoría médica")) });
  await page.goto("/financiadores/reintegros?financiador=21");
  await expect(page.getByRole("link", { name: "REI-000002" })).toBeVisible();
  const filtro = page.getByRole("button", { name: "Auditoría médica (1)" });
  await filtro.click();
  await expect(filtro).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("link", { name: "REI-000001" })).toHaveCount(0);
  await expect(page).toHaveURL(/financiador=21&estado=medica/);
  expect(consultas.at(-1)).toEqual({ estado: "medica", page: "1" });
  await page.getByRole("link", { name: "REI-000002" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "REI-000002" })).toBeFocused();
  await expect(page).toHaveURL(/reintegro=2/);
  await page.goBack();
  await expect(page.getByRole("button", { name: "Auditoría médica (1)" })).toHaveAttribute("aria-pressed", "true");
});

test("Mesa controla el adjunto y pasa a auditoría", async ({ page }) => {
  const mesa = ficha(resumen(1, "mesa", "Mesa de Entradas"), { acciones: ["pasar_auditoria", "pedir_documentacion", "rechazar"], puede_controlar: true });
  let controlado = false;
  mesa.alEscribir = (route, resto) => {
    if (resto.startsWith("adjuntos/")) {
      controlado = true;
      return route.fulfill({ json: { ...mesa, adjuntos: [{ ...mesa.adjuntos[0], legible: true }] } });
    }
    return controlado
      ? route.fulfill({ json: ficha(resumen(1, "administrativa", "Auditoría administrativa")) })
      : route.fulfill({ status: 400, json: { adjuntos: ["Confirmá que se lean bien: Factura."] } });
  };
  const { escrituras } = await escenario(page, { 1: mesa });
  await page.goto("/financiadores/reintegros?financiador=21&reintegro=1");
  await page.getByRole("button", { name: "Pasar a auditoría" }).click();
  await expect(page.getByRole("alert")).toContainText("Confirmá que se lean bien: Factura.");
  await page.getByRole("button", { name: "Se lee bien" }).click();
  await expect(page.getByRole("button", { name: "Se lee bien" })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Pasar a auditoría" }).click();
  await expect(page.getByText("El trámite pasó a Auditoría administrativa.")).toBeVisible();
  const acciones = escrituras.filter((e) => e.resto === "acciones/").map((e) => e.body);
  expect(acciones.map((b) => [b.accion, b.revision])).toEqual([["pasar_auditoria", 1], ["pasar_auditoria", 1]]);
  expect(acciones[0].clave).toMatch(/^[0-9a-f-]{36}$/);
  expect(acciones[1].clave).toBe(acciones[0].clave);
});

test("un perfil no médico ve que la evaluación espera a un médico", async ({ page }) => {
  await escenario(page, { 2: ficha(resumen(2, "medica", "Auditoría médica"), { areas: ["administrativa"] }) });
  await page.goto("/financiadores/reintegros?financiador=21&reintegro=2");
  await expect(page.getByText("Sólo personal médico puede completar esta evaluación.", { exact: false })).toBeVisible();
  await expect(page.getByText("Esperando dictamen")).toBeVisible();
  await expect(page.getByLabel("Patología")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Registrar dictamen" })).toHaveCount(0);
});

test("un 409 recarga la ficha y conserva lo escrito", async ({ page }) => {
  const mesa = ficha(resumen(1, "mesa", "Mesa de Entradas"), { acciones: ["pasar_auditoria", "pedir_documentacion", "rechazar"] });
  mesa.alEscribir = (route, _resto, body) => {
    if (body.revision === 1) {
      mesa.revision = 2;
      return route.fulfill({ status: 409, json: { detail: "Otra persona actualizó el trámite." } });
    }
    return route.fulfill({ json: ficha(resumen(1, "rechazado", "Rechazado")) });
  };
  const { escrituras } = await escenario(page, { 1: mesa });
  await page.goto("/financiadores/reintegros?financiador=21&reintegro=1");
  await page.getByRole("button", { name: "Rechazar", exact: true }).click();
  const dialogo = page.getByRole("dialog", { name: "Rechazar solicitud" });
  await dialogo.getByRole("button", { name: "Confirmar rechazo" }).click();
  await expect(dialogo.getByText("Escribí el motivo para poder rechazar.")).toBeVisible();
  await dialogo.getByLabel("Motivo del rechazo").fill("La factura no se lee.");
  await dialogo.getByRole("button", { name: "Confirmar rechazo" }).click();
  await expect(dialogo.getByRole("alert")).toContainText("Otra persona actualizó el trámite.");
  await expect(dialogo.getByLabel("Motivo del rechazo")).toHaveValue("La factura no se lee.");
  await dialogo.getByRole("button", { name: "Confirmar rechazo" }).click();
  await expect(dialogo).toHaveCount(0);
  expect(escrituras.map((e) => e.body.revision)).toEqual([1, 2]);
  expect(escrituras[1].body.clave).not.toBe(escrituras[0].body.clave);
});

test("corregir un dato marcado no saca el foco del campo", async ({ page }) => {
  await escenario(page, { 1: ficha(resumen(1, "administrativa", "Auditoría administrativa"), { areas: ["administrativa"], acciones: ["guardar_fiscal", "aprobar", "rechazar"] }) });
  await page.goto("/financiadores/reintegros?financiador=21&reintegro=1");
  await page.getByRole("button", { name: "Guardar datos" }).click();
  const cuit = page.getByLabel("CUIT del emisor");
  await expect(cuit).toHaveAttribute("aria-invalid", "true");
  await cuit.pressSequentially("30712345671");
  await expect(cuit).toHaveValue("30712345671");
  await expect(cuit).toBeFocused();
  await page.getByRole("button", { name: "Rechazar", exact: true }).click();
  const dialogo = page.getByRole("dialog", { name: "Rechazar trámite" });
  await dialogo.getByRole("button", { name: "Confirmar rechazo" }).click();
  const motivo = dialogo.getByLabel("Motivo del rechazo");
  await expect(motivo).toHaveAttribute("aria-invalid", "true");
  await motivo.pressSequentially("No corresponde.");
  await expect(motivo).toHaveValue("No corresponde.");
});
