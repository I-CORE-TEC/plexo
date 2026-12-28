import { expect, test } from "@playwright/test";

const lista = (results) => ({ count: results.length, next: null, previous: null, results });
const base = {
  id: 5, nombre: "Ana", apellido: "Prueba", documento: "12345678", institucion: 1,
  fecha_nacimiento: "1980-01-02", domicilio: "Calle Falsa 123", consentimiento: null, consentimiento_comunicaciones: null,
  cobertura_administrativa: { habilitada: false, estado: "no_habilitada", afiliaciones: [] }, edad: 46,
};
const contacto = (o) => ({ id: 1, ciudadano: 5, tipo: "celular", valor: "+541155551234", verificado: false, verificado_at: null,
  verificado_via: "", verificado_por_nombre: "", preferido: false, activo: true, creado: "2026-01-01T10:00:00Z", ...o });

async function preparar(page, { paciente = base, contactos = [], verificarError = null } = {}) {
  const e = { posts: [], contactos: [...contactos], paciente: { ...paciente }, consentimientos: [], comFalla: false };
  await page.addInitScript(() => {
    sessionStorage.setItem("salud.access", "token-ficticio-interceptado");
    localStorage.setItem("salud.institucion", JSON.stringify({ id: 1, nombre: "Hospital Central", tipo: "Hospital" }));
  });
  await page.route("**/api/**", (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (!url.pathname.startsWith("/api/")) return route.continue();
    const path = url.pathname.replace(/^\/api/, "");
    const m = req.method();
    const body = m === "GET" ? null : req.postData();
    if (m !== "GET") e.posts.push({ m, path, body: body && body.startsWith("{") ? JSON.parse(body) : body });
    if (path === "/usuarios/me/") return route.fulfill({ json: {
      id: 30, nombre_completo: "Usuario de prueba", email: "u@example.test",
      capacidades_por_institucion: { 1: ["padron_admision"] }, roles_por_institucion: { 1: ["administrativo"] }, financiadores: [] } });
    if (path === "/instituciones/") return route.fulfill({ json: lista([{ id: 1, nombre: "Hospital Central", tipo: "Hospital" }]) });
    if (path === "/notificaciones/resumen/") return route.fulfill({ json: { no_leidas: 0, items: [] } });
    if (path === "/concesiones-financieras/mias/") return route.fulfill({ json: { superusuario: false, concesiones: [] } });
    if (path === "/ciudadanos/5/") return route.fulfill({ json: e.paciente });
    if (path === "/contactos-ciudadano/" && m === "GET") return route.fulfill({ json: lista(e.contactos) });
    if (path === "/contactos-ciudadano/" && m === "POST") {
      const b = JSON.parse(body);
      if (b.valor === "abc") return route.fulfill({ status: 400, json: { valor: ["Número de celular inválido."] } });
      e.contactos.push(contacto({ id: 9, ...b }));
      return route.fulfill({ status: 201, json: e.contactos.at(-1) });
    }
    let r = path.match(/^\/contactos-ciudadano\/(\d+)\/verificar\/$/);
    if (r && m === "POST") {
      if (verificarError) return route.fulfill({ status: 400, json: { detail: verificarError } });
      e.contactos = e.contactos.map((c) => c.id === +r[1] ? { ...c, verificado: true, verificado_via: "mostrador" } : c);
      return route.fulfill({ json: e.contactos[0] });
    }
    r = path.match(/^\/contactos-ciudadano\/(\d+)\/$/);
    if (r && m === "PATCH") {
      const b = JSON.parse(body);
      e.contactos = e.contactos.map((c) => c.id === +r[1] ? { ...c, ...b } : c);
      return route.fulfill({ json: {} });
    }
    if (path === "/consentimientos-comunicaciones/" && m === "GET") return route.fulfill({ json: lista(e.consentimientos) });
    if (path === "/consentimientos-comunicaciones/" && m === "POST") {
      if (e.comFalla) return route.fulfill({ status: 400, json: { alcance: ["Falló la validación."] } });
      const b = JSON.parse(body);
      const row = { id: e.consentimientos.length + 1, ...b, momento: "2026-12-14T12:00:00Z", tomado_por_nombre: "Usuario de prueba" };
      e.consentimientos.unshift(row);
      e.paciente = { ...e.paciente, consentimiento_comunicaciones: { id: row.id, otorgado: b.otorgado, modo: b.modo, alcance: b.alcance, momento: row.momento } };
      return route.fulfill({ status: 201, json: row });
    }
    if (path === "/consentimientos/" && m === "POST") return route.fulfill({ status: 201, json: { id: 3 } });
    return route.fulfill({ json: m === "GET" ? lista([]) : {} });
  });
  return e;
}

test("contactos: lista, alta con error 400 inline y alta correcta", async ({ page }) => {
  const e = await preparar(page, { contactos: [contacto({ preferido: true }), contacto({ id: 2, valor: "+541100000000", activo: false })] });
  await page.goto("/pacientes/5");
  await expect(page.getByRole("heading", { name: "Contactos" })).toBeVisible();
  await expect(page.getByText("+541155551234")).toBeVisible();
  await expect(page.getByText("Sin verificar")).toBeVisible();
  await expect(page.getByText("Preferido", { exact: true })).toBeVisible();
  await expect(page.getByText("+541100000000")).toHaveCount(0);
  await page.getByRole("button", { name: /Ver contactos inactivos/ }).click();
  await expect(page.getByText(/\+541100000000 - inactivo/)).toBeVisible();
  await expect(page.getByText(/verificación por código llegará con WhatsApp/)).toBeVisible();

  await page.getByRole("button", { name: "Agregar contacto" }).click();
  await page.getByLabel("Valor *").fill("abc");
  await page.getByRole("button", { name: "Agregar", exact: true }).click();
  await expect(page.getByText("Número de celular inválido.")).toBeVisible();
  await page.getByLabel("Valor *").fill("11 5555-9999");
  await page.getByRole("button", { name: "Agregar", exact: true }).click();
  await expect(page.getByRole("dialog")).toBeHidden();
  const post = e.posts.filter((p) => p.path === "/contactos-ciudadano/").at(-1);
  expect(post.body).toMatchObject({ ciudadano: 5, tipo: "celular", valor: "11 5555-9999", preferido: false });
});

test("contactos: verificar en mostrador con confirmación, preferido y desactivar", async ({ page }) => {
  const e = await preparar(page, { contactos: [contacto({})] });
  await page.goto("/pacientes/5");
  await page.getByRole("button", { name: "Verificar en mostrador +541155551234" }).click();
  await expect(page.getByText(/el paciente está presente/)).toBeVisible();
  await page.getByRole("button", { name: "Confirmar verificación" }).click();
  await expect(page.getByText("Verificado (mostrador)")).toBeVisible();
  expect(e.posts.find((p) => p.path === "/contactos-ciudadano/1/verificar/").body).toEqual({ via: "mostrador" });

  await page.getByRole("button", { name: "Marcar preferido +541155551234" }).click();
  await expect(page.getByText("Preferido", { exact: true })).toBeVisible();
  expect(e.posts.find((p) => p.m === "PATCH").body).toEqual({ preferido: true });

  await page.getByRole("button", { name: "Desactivar +541155551234" }).click();
  await expect(page.getByText(/No se borra nada/)).toBeVisible();
  await page.getByRole("button", { name: "Desactivar", exact: true }).click();
  await expect(page.getByText("Sin contactos activos.")).toBeVisible();
});

test("contactos: muestra el detail cuando la verificación es rechazada", async ({ page }) => {
  await preparar(page, { contactos: [contacto({})], verificarError: "Un paciente sin documento no puede tener contacto verificado." });
  await page.goto("/pacientes/5");
  await page.getByRole("button", { name: "Verificar en mostrador +541155551234" }).click();
  await page.getByRole("button", { name: "Confirmar verificación" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "sin documento no puede tener contacto verificado" })).toBeVisible();
});

test("comunicaciones: otorga con los tres alcances, desmarca uno y revoca", async ({ page }) => {
  const e = await preparar(page);
  await page.goto("/pacientes/5");
  await expect(page.getByText(/Sin registro\. No consta/)).toBeVisible();
  await page.getByRole("button", { name: "Registrar consentimiento de comunicaciones" }).click();
  const dlg = page.getByRole("dialog");
  for (const a of ["Turnos", "Llamados", "Resultados"]) await expect(dlg.getByLabel(a)).toBeChecked();
  await dlg.getByLabel("Modo *").selectOption("verbal");
  await dlg.getByRole("button", { name: "Registrar", exact: true }).click();
  await expect(dlg).toBeHidden();
  const p1 = e.posts.filter((p) => p.path === "/consentimientos-comunicaciones/")[0];
  expect(p1.body).toEqual({ ciudadano: 5, otorgado: true, modo: "verbal", alcance: ["turnos", "llamados", "resultados"], observaciones: "" });
  await expect(page.getByText("Otorgado").last()).toBeVisible();

  // sin alcance no se puede enviar
  await page.getByRole("button", { name: "Registrar nuevo consentimiento de comunicaciones" }).click();
  await dlg.getByLabel("Modo *").selectOption("escrito");
  for (const a of ["Turnos", "Llamados", "Resultados"]) await dlg.getByLabel(a).uncheck();
  await expect(dlg.getByText(/Elegí al menos un alcance/)).toBeVisible();
  await expect(dlg.getByRole("button", { name: "Registrar", exact: true })).toBeDisabled();
  await dlg.getByLabel("Turnos").check();
  await dlg.getByRole("button", { name: "Registrar", exact: true }).click();
  await expect(dlg).toBeHidden();
  expect(e.posts.filter((p) => p.path === "/consentimientos-comunicaciones/")[1].body.alcance).toEqual(["turnos"]);

  await page.getByRole("button", { name: "Revocar comunicaciones" }).click();
  await dlg.getByLabel("Modo *").selectOption("verbal");
  await dlg.getByLabel("Observaciones").fill("Lo pidió");
  await dlg.getByRole("button", { name: "Revocar", exact: true }).click();
  await expect(page.getByText("Revocado")).toBeVisible();
  expect(e.posts.filter((p) => p.path === "/consentimientos-comunicaciones/")[2].body).toEqual({ ciudadano: 5, otorgado: false, modo: "verbal", alcance: [], observaciones: "Lo pidió" });
  await page.getByRole("button", { name: "Ver historial de comunicaciones" }).click();
  await expect(page.getByText("Lo pidió")).toBeVisible();
});

test("paciente NN: acciones deshabilitadas con el motivo", async ({ page }) => {
  await preparar(page, { paciente: { ...base, documento: "" }, contactos: [contacto({})] });
  await page.goto("/pacientes/5");
  await expect(page.getByText(/Paciente sin documento \(NN\)/).first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Registrar consentimiento de comunicaciones" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Verificar en mostrador +541155551234" })).toBeDisabled();
});

test("consentimiento de datos: mismo paso registra también comunicaciones", async ({ page }) => {
  const e = await preparar(page);
  await page.goto("/pacientes/5");
  await page.getByRole("button", { name: "Registrar consentimiento", exact: true }).click();
  const dlg = page.getByRole("dialog");
  await dlg.getByLabel("Tipo y alcance *").fill("Tratamiento de datos");
  await dlg.getByRole("radio", { name: /Verbal/ }).check();
  await dlg.getByLabel("Versión del texto comunicado *").fill("v1");
  await dlg.getByLabel("Texto comunicado verbalmente *").fill("Se leyó el texto");
  const check = dlg.getByLabel(/También registrar el consentimiento de comunicaciones/);
  await check.check();
  for (const a of ["Turnos", "Llamados", "Resultados"]) await expect(dlg.getByLabel(a, { exact: true })).toBeChecked();
  await dlg.getByLabel("Llamados", { exact: true }).uncheck();
  await dlg.getByRole("button", { name: "Registrar", exact: true }).click();
  await expect(dlg).toBeHidden();
  const paths = e.posts.map((p) => p.path);
  expect(paths.indexOf("/consentimientos/")).toBeLessThan(paths.indexOf("/consentimientos-comunicaciones/"));
  expect(e.posts.find((p) => p.path === "/consentimientos-comunicaciones/").body).toMatchObject({ otorgado: true, modo: "verbal", alcance: ["turnos", "resultados"] });
});

test("consentimiento de datos: si falla solo comunicaciones, lo avisa y conserva el primero", async ({ page }) => {
  const e = await preparar(page);
  e.comFalla = true;
  await page.goto("/pacientes/5");
  await page.getByRole("button", { name: "Registrar consentimiento", exact: true }).click();
  const dlg = page.getByRole("dialog");
  await dlg.getByLabel("Tipo y alcance *").fill("Datos");
  await dlg.getByRole("radio", { name: /Verbal/ }).check();
  await dlg.getByLabel("Versión del texto comunicado *").fill("v1");
  await dlg.getByLabel("Texto comunicado verbalmente *").fill("Texto");
  await dlg.getByLabel(/También registrar/).check();
  await dlg.getByRole("button", { name: "Registrar", exact: true }).click();
  await expect(dlg.getByRole("alert").filter({ hasText: "quedó registrado, pero falló solo el de comunicaciones" })).toBeVisible();
  await expect(dlg.getByRole("button", { name: "Registrar", exact: true })).toBeDisabled();
  expect(e.posts.filter((p) => p.path === "/consentimientos/")).toHaveLength(1);
});
