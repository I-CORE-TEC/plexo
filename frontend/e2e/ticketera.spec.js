import { expect, test } from "@playwright/test";
import { elegirOpcion, opcionesDe } from "./helpers/combobox";

const MB = 1024 * 1024;
const ahora = "2026-12-10T12:00:00Z";
const ESTADOS = [{ valor: "recibido", etiqueta: "Recibido" }, { valor: "en_analisis", etiqueta: "En análisis" }, { valor: "esperando_dato", etiqueta: "Esperando un dato tuyo" }, { valor: "solucionado", etiqueta: "Solucionado" }];
const AREAS = [{ id: 1, nombre: "Mesa de entradas", es_mesa_entradas: true }, { id: 2, nombre: "Tesorería", es_mesa_entradas: false }, { id: 3, nombre: "Liquidaciones", es_mesa_entradas: false }];
const TIPOS = [{ id: 1, codigo: "afiliado", nombre: "Afiliado" }, { id: 2, codigo: "prestador", nombre: "Prestador" }, { id: 3, codigo: "otro", nombre: "Otro" }, { id: 4, codigo: "personal_interno", nombre: "Personal interno" }];
const MOTIVOS = [
  { id: 11, nombre: "Reclamo de pago", tipos: [2], area: { id: 2, nombre: "Tesorería" }, es_otros: false },
  { id: 12, nombre: "Consulta de cobertura", tipos: [1], area: { id: 3, nombre: "Liquidaciones" }, es_otros: false },
  { id: 13, nombre: "No puedo entrar a PLEXO", tipos: [4], area: { id: 3, nombre: "Liquidaciones" }, es_otros: false },
  { id: 14, nombre: "Otros", tipos: [1, 2, 3, 4], area: { id: 1, nombre: "Mesa de entradas" }, es_otros: true },
];
const CONTEXTO = {
  organizacion: { tipo: "obra_social", id: 21, nombre: "Mutual del Río" },
  tipos_solicitante: TIPOS, motivos: MOTIVOS, areas: AREAS,
  canales: [{ valor: "web", etiqueta: "Web" }, { valor: "papel", etiqueta: "Papel" }, { valor: "mail", etiqueta: "Correo" }, { valor: "telefono", etiqueta: "Teléfono" }],
  estados: ESTADOS, prioridades: [{ valor: "normal", etiqueta: "Normal" }, { valor: "alta", etiqueta: "Alta" }],
  adjuntos: { max_bytes: 10 * MB, extensiones: ["pdf", "jpg", "png", "webp"], max_por_envio: 5 },
};
const PERMISOS = {
  miembro: { configurar: false, cargar_por_terceros: false, ve_todas_las_areas: false, areas: [] },
  mesa: { configurar: false, cargar_por_terceros: true, ve_todas_las_areas: false, areas: [{ id: 1, nombre: "Mesa de entradas", referente: false, puede_operar: true }] },
  agente: { configurar: false, cargar_por_terceros: false, ve_todas_las_areas: false, areas: [{ id: 2, nombre: "Tesorería", referente: false, puede_operar: true }] },
  auditor: { configurar: false, cargar_por_terceros: false, ve_todas_las_areas: false, areas: [{ id: 2, nombre: "Tesorería", referente: false, puede_operar: false }] },
  admin: { configurar: true, cargar_por_terceros: true, ve_todas_las_areas: true, areas: [] },
};
const ROL_ORG = { miembro: "operador", mesa: "operador", agente: "operador", auditor: "auditor", admin: "admin" };
const ninguna = { tomar: false, comentar: false, comentar_interno: false, pedir_dato: false, solucionar: false, derivar: false, marcar_prioridad: false };

// Réplica mínima de lo que calcula el servidor (S29): sólo para alimentar la pantalla.
function accionesDe(perfil, t) {
  const abierto = t.estado !== "solucionado";
  if (perfil === "auditor") return ninguna;
  if (perfil === "miembro") return { ...ninguna, comentar: abierto };
  return {
    tomar: abierto && t.estado === "recibido", comentar: abierto, comentar_interno: abierto,
    pedir_dato: t.estado === "en_analisis", solucionar: abierto, derivar: ["recibido", "en_analisis"].includes(t.estado),
    marcar_prioridad: perfil === "admin" && abierto,
  };
}

function ticketInicial(perfil) {
  const comentarios = [{ id: 1, autor: { id: 9, nombre: "Persona Solicitante" }, lado: "solicitante", texto: "Necesito ayuda\ncon mi reclamo.", interno: false, es_pedido_dato: false, creado: ahora, adjuntos: [{ id: 70, nombre: "constancia.pdf", tamano: 2048, content_type: "application/pdf", creado: ahora }] }];
  if (perfil !== "miembro") comentarios.push({ id: 2, autor: { id: 31, nombre: "Ana Operadora" }, lado: "area", texto: "Nota solo para el área.", interno: true, es_pedido_dato: false, creado: ahora, adjuntos: [] });
  return {
    id: 5, codigo: "T-00005", estado: "recibido", estado_etiqueta: "Recibido", prioridad: "normal",
    motivo: { id: 11, nombre: "Reclamo de pago" }, area: { id: 2, nombre: "Tesorería" }, tipo_solicitante: TIPOS[1],
    solicitante_nombre: "Clínica Ficticia", solicitante_identificacion: "30-11111111-1", solicitante_contacto: "clinica@example.test", canal: "papel",
    creado: ahora, actualizado: ahora, cerrado: null, descripcion: "No cobramos la factura de octubre.", creado_por: { id: 9, nombre: "Operador de prueba" },
    comentarios, adjuntos: [{ id: 71, nombre: "factura.pdf", tamano: 1536 * 1024, content_type: "application/pdf", creado: ahora }],
    historial: [{ id: 1, tipo: "alta", actor: { id: 9, nombre: "Operador de prueba" }, creado: ahora, estado_anterior: "", estado_nuevo: "recibido", area_anterior: null, area_nueva: { id: 2, nombre: "Tesorería" }, detalle: "" }],
  };
}

// Campos de un cuerpo multipart (texto) para los asserts.
function camposMultipart(texto) {
  const campos = [];
  const re = /name="([^"]+)"(?:; filename="([^"]*)")?\r\n(?:Content-Type:[^\r\n]*\r\n)?\r\n([\s\S]*?)\r\n--/g;
  for (const m of texto.matchAll(re)) campos.push(m[2] !== undefined ? { campo: m[1], archivo: m[2] } : { campo: m[1], valor: m[3] });
  return campos;
}
const valores = (campos) => campos.filter((c) => c.valor !== undefined).map((c) => [c.campo, c.valor]);
const archivosDe = (campos) => campos.filter((c) => c.archivo !== undefined);

async function escenario(page, { perfil = "miembro", contextoError = null } = {}) {
  const store = {
    perfil, tickets: [ticketInicial(perfil)], escrituras: [], listas: [], falloAlta: null, falloMotivo: null,
    areas: [
      { id: 1, nombre: "Mesa de entradas", activa: true, es_mesa_entradas: true, integrantes: [] },
      { id: 2, nombre: "Tesorería", activa: true, es_mesa_entradas: false, integrantes: [{ usuario: 32, nombre: "Beto Auditor", email: "beto@example.test", rol: "auditor", referente: false }] },
      { id: 3, nombre: "Liquidaciones", activa: true, es_mesa_entradas: false, integrantes: [] },
    ],
    motivos: MOTIVOS.map((m) => ({ id: m.id, nombre: m.nombre, area_destino: m.area.id, tipos: m.tipos, activo: true, es_otros: m.es_otros })),
    usuarios: [
      { usuario: 31, nombre: "Ana Operadora", email: "ana@example.test", rol: "operador" },
      { usuario: 32, nombre: "Beto Auditor", email: "beto@example.test", rol: "auditor" },
    ],
  };
  const detalle = (t) => ({ ...t, acciones: accionesDe(perfil, t) });
  const item = (t) => { const { id, codigo, estado, estado_etiqueta, prioridad, motivo, area, tipo_solicitante, solicitante_nombre, canal, creado, actualizado, cerrado } = t; return { id, codigo, estado, estado_etiqueta, prioridad, motivo, area, tipo_solicitante, solicitante_nombre, canal, creado, actualizado, cerrado }; };
  const evento = (t, e) => t.historial.push({ id: t.historial.length + 1, actor: { id: 31, nombre: "Ana Operadora" }, creado: ahora, estado_anterior: "", estado_nuevo: "", area_anterior: null, area_nueva: null, detalle: "", ...e });
  const cambiar = (t, estado) => { evento(t, { tipo: "cambio_estado", estado_anterior: t.estado, estado_nuevo: estado }); t.estado = estado; t.estado_etiqueta = ESTADOS.find((s) => s.valor === estado).etiqueta; };
  const comentario = (t, c) => t.comentarios.push({ id: t.comentarios.length + 10, autor: { id: 31, nombre: "Ana Operadora" }, lado: perfil === "miembro" ? "solicitante" : "area", interno: false, es_pedido_dato: false, creado: ahora, adjuntos: [], ...c });

  await page.addInitScript(() => { sessionStorage.setItem("salud.access", "token-ficticio-mock"); sessionStorage.setItem("salud.refresh", "refresh-ficticio-mock"); });
  await page.route("**/api/**", async (route) => {
    const req = route.request(); const url = new URL(req.url());
    if (!url.pathname.startsWith("/api/")) return route.continue();
    const path = url.pathname.replace(/^\/api/, ""); const metodo = req.method();
    const json = (body, status = 200) => route.fulfill({ status, json: body });
    const org = { id: 21, nombre: "Mutual del Río", tipo: "mutual", rol: ROL_ORG[perfil] };
    if (path === "/usuarios/me/") return json({ id: 9, email: "persona@example.test", nombre_completo: "Operador de prueba", is_superuser: false, capacidades_por_institucion: {}, roles_por_institucion: {}, financiadores: [org] });
    if (path === "/financiadores/") return json({ count: 1, next: null, previous: null, results: [org] });
    if (path === "/instituciones/" || path === "/autorizaciones-cobertura/") return json({ count: 0, next: null, previous: null, results: [] });
    if (!path.startsWith("/ticketera/")) return json({ detail: `Ruta inesperada: ${path}` }, 404);

    if (path === "/ticketera/contexto/") return contextoError ? json(contextoError.cuerpo, contextoError.status) : json({ ...CONTEXTO, permisos: PERMISOS[perfil] });
    if (path === "/ticketera/usuarios/") return json(store.usuarios);
    if (path === "/ticketera/areas/" && metodo === "GET") return json(store.areas);
    if (path === "/ticketera/areas/" && metodo === "POST") {
      const body = req.postDataJSON(); store.escrituras.push({ metodo, path, body });
      const a = { id: 90, activa: true, es_mesa_entradas: false, integrantes: [], ...body }; store.areas.push(a); return json(a, 201);
    }
    let m = path.match(/^\/ticketera\/areas\/(\d+)\/$/);
    if (m && metodo === "PATCH") {
      const body = req.postDataJSON(); store.escrituras.push({ metodo, path, body });
      const a = store.areas.find((x) => x.id === Number(m[1]));
      Object.assign(a, { nombre: body.nombre ?? a.nombre, activa: body.activa ?? a.activa });
      if (body.integrantes) a.integrantes = body.integrantes.map((i) => ({ ...store.usuarios.find((u) => u.usuario === i.usuario), referente: i.referente }));
      return json(a);
    }
    if (path === "/ticketera/motivos/" && metodo === "GET") return json(store.motivos);
    if (path === "/ticketera/motivos/" && metodo === "POST") {
      const body = req.postDataJSON(); store.escrituras.push({ metodo, path, body });
      if (store.falloMotivo) return json(store.falloMotivo, 400);
      const mo = { id: 91 + store.motivos.length, es_otros: false, ...body }; store.motivos.push(mo); return json(mo, 201);
    }
    m = path.match(/^\/ticketera\/motivos\/(\d+)\/$/);
    if (m && metodo === "PATCH") {
      const body = req.postDataJSON(); store.escrituras.push({ metodo, path, body });
      const mo = store.motivos.find((x) => x.id === Number(m[1])); Object.assign(mo, body); return json(mo);
    }

    if (path === "/ticketera/tickets/" && metodo === "GET") {
      store.listas.push(Object.fromEntries(url.searchParams));
      return json({ count: store.tickets.length, next: null, previous: null, results: store.tickets.map(item) });
    }
    if (path === "/ticketera/tickets/" && metodo === "POST") {
      const campos = camposMultipart(req.postDataBuffer()?.toString("utf8") || "");
      store.escrituras.push({ metodo, path, campos, tipoContenido: req.headers()["content-type"] });
      if (store.falloAlta) return json(store.falloAlta, 400);
      const t = { ...ticketInicial("miembro"), id: 7, codigo: "T-00007", descripcion: campos.find((c) => c.campo === "descripcion")?.valor, comentarios: [], adjuntos: [] };
      store.tickets.unshift(t); return json(detalle(t), 201);
    }
    m = path.match(/^\/ticketera\/tickets\/(\d+)\/(?:([a-z-]+)\/)?$/);
    if (m) {
      const t = store.tickets.find((x) => x.id === Number(m[1]));
      if (!t) return json({ detail: "No encontramos ese ticket." }, 404);
      // Como el servidor: quien derivó (sin ser admin) deja de ver el ticket.
      if (!m[2]) return store.derivadoSinAcceso ? json({ detail: "No encontramos ese ticket." }, 404) : json(detalle(t));
      const body = req.postDataJSON() || {}; store.escrituras.push({ metodo, path, body });
      const regla = (detail) => json({ detail }, 400);
      switch (m[2]) {
        case "tomar": cambiar(t, "en_analisis"); break;
        case "comentarios": if (!body.texto) return regla("El comentario es obligatorio."); comentario(t, { texto: body.texto, interno: Boolean(body.interno) }); evento(t, { tipo: "comentario" }); break;
        case "pedir-dato": if (!body.texto) return regla("Indicá qué dato necesitás."); comentario(t, { texto: body.texto, es_pedido_dato: true }); cambiar(t, "esperando_dato"); break;
        case "solucionar": if (!body.texto) return regla("El comentario de cierre es obligatorio."); comentario(t, { texto: body.texto }); cambiar(t, "solucionado"); t.cerrado = ahora; break;
        case "derivar": {
          const destino = AREAS.find((a) => a.id === body.area);
          evento(t, { tipo: "derivacion", area_anterior: t.area, area_nueva: { id: destino.id, nombre: destino.nombre }, detalle: body.motivo });
          t.area = { id: destino.id, nombre: destino.nombre };
          if (t.estado !== "recibido") cambiar(t, "recibido");
          if (perfil !== "admin") store.derivadoSinAcceso = true;
          return json({ ...detalle(t), acciones: ninguna });
        }
        case "prioridad": t.prioridad = body.prioridad; evento(t, { tipo: "prioridad", detalle: body.prioridad }); break;
        default: return json({ detail: "Acción desconocida." }, 404);
      }
      return json(detalle(t));
    }
    return json({ detail: `Ruta inesperada: ${path}` }, 404);
  });
  return store;
}

const pestana = (page, nombre) => page.getByRole("tab", { name: nombre, exact: true });
const ultimoPost = (store, fin) => store.escrituras.filter((e) => e.metodo === "POST" && e.path.endsWith(fin)).at(-1);
const abrirNuevo = async (page) => {
  await page.getByRole("button", { name: "Nuevo ticket", exact: true }).click();
  const dialogo = page.getByRole("dialog", { name: "Nuevo ticket" });
  await expect(dialogo).toBeVisible();
  return dialogo;
};
const PDF = { name: "constancia.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4 prueba") };

test("miembro crea un ticket propio: motivos de personal interno y número de seguimiento", async ({ page }) => {
  const store = await escenario(page, { perfil: "miembro" });
  await page.goto("/financiadores/tickets?financiador=21");
  await expect(page.getByRole("heading", { name: "Mesa de entradas", level: 1 })).toBeVisible();
  const dialogo = await abrirNuevo(page);
  await expect(dialogo.getByText("Personal interno · Vos", { exact: true })).toBeVisible();
  await expect(dialogo.getByLabel("A nombre de otra persona")).toHaveCount(0);
  const motivo = dialogo.getByRole("combobox", { name: "Motivo", exact: true });
  expect((await opcionesDe(motivo)).filter((o) => o.value).map((o) => o.label)).toEqual(["No puedo entrar a PLEXO", "Otros"]);
  await expect(dialogo.getByRole("button", { name: "Crear ticket", exact: true })).toBeDisabled();
  await elegirOpcion(motivo, "13");
  await expect(dialogo.getByText("Llega a: Liquidaciones")).toBeVisible();
  await dialogo.getByLabel("Descripción", { exact: true }).fill("No me deja ingresar.");
  await dialogo.getByLabel("Adjuntos", { exact: true }).setInputFiles(PDF);
  await expect(dialogo.getByText("constancia.pdf (15 B)")).toBeVisible();
  await dialogo.getByRole("button", { name: "Crear ticket", exact: true }).click();
  await expect(dialogo.getByRole("status").filter({ hasText: "T-00007" })).toBeVisible();
  await expect(dialogo.getByText("Guardá este número para seguir tu ticket.")).toBeVisible();
  const alta = ultimoPost(store, "/ticketera/tickets/");
  expect(alta.tipoContenido).toContain("multipart/form-data");
  expect(valores(alta.campos)).toEqual([["financiador", "21"], ["tipo_solicitante", "4"], ["motivo", "13"], ["descripcion", "No me deja ingresar."]]);
  expect(archivosDe(alta.campos)).toEqual([{ campo: "archivos", archivo: "constancia.pdf" }]);
  await dialogo.getByRole("link", { name: "Ver ticket", exact: true }).click();
  await expect(page).toHaveURL(/\/financiadores\/tickets\/7\?financiador=21$/);
  await expect(page.getByRole("heading", { name: "T-00007" })).toBeVisible();
  await page.getByRole("link", { name: /Volver a Mesa de entradas/ }).click();
  await expect(page.getByRole("tab", { name: "Mis tickets", selected: true })).toBeVisible();
});

test("Nuevo ticket abre un modal: Cancelar descarta el borrador y crear refresca la lista de atrás", async ({ page }) => {
  const store = await escenario(page, { perfil: "miembro" });
  await page.goto("/financiadores/tickets?financiador=21");
  await expect(pestana(page, "Nuevo ticket")).toHaveCount(0);
  let dialogo = await abrirNuevo(page);
  await dialogo.getByLabel("Descripción", { exact: true }).fill("Borrador que se descarta.");
  await dialogo.getByRole("button", { name: "Cancelar", exact: true }).click();
  await expect(dialogo).toHaveCount(0);
  dialogo = await abrirNuevo(page);
  await expect(dialogo.getByLabel("Descripción", { exact: true })).toHaveValue("");
  await elegirOpcion(dialogo.getByRole("combobox", { name: "Motivo", exact: true }), "13");
  await dialogo.getByLabel("Descripción", { exact: true }).fill("No me deja ingresar.");
  const listasAntes = store.listas.length;
  await dialogo.getByRole("button", { name: "Crear ticket", exact: true }).click();
  await expect(dialogo.getByRole("status").filter({ hasText: "T-00007" })).toBeVisible();
  await expect.poll(() => store.listas.length).toBeGreaterThan(listasAntes);
  await dialogo.getByRole("button", { name: "Cerrar", exact: true }).click();
  await expect(dialogo).toHaveCount(0);
});

test("mesa de entradas carga a nombre de un tercero, valida adjuntos y muestra el error del servidor", async ({ page }) => {
  const store = await escenario(page, { perfil: "mesa" });
  await page.goto("/financiadores/tickets?financiador=21");
  const dialogo = await abrirNuevo(page);
  await dialogo.getByLabel("A nombre de otra persona").check();
  await elegirOpcion(dialogo.getByRole("combobox", { name: "Tipo de solicitante", exact: true }), "2");
  const motivo = dialogo.getByRole("combobox", { name: "Motivo", exact: true });
  expect((await opcionesDe(motivo)).filter((o) => o.value).map((o) => o.label)).toEqual(["Reclamo de pago", "Otros"]);
  const canal = dialogo.getByRole("combobox", { name: "Canal de ingreso", exact: true });
  expect((await opcionesDe(canal)).filter((o) => o.value).map((o) => o.value)).toEqual(["papel", "mail", "telefono"]);
  await elegirOpcion(motivo, "11");
  await elegirOpcion(canal, "papel");
  await dialogo.getByLabel("Nombre y apellido del solicitante").fill("Clínica Ficticia");
  await dialogo.getByLabel("Identificación", { exact: true }).fill("30-11111111-1");
  await dialogo.getByLabel("Descripción", { exact: true }).fill("Reclamo por la factura de octubre.");
  const enviar = dialogo.getByRole("button", { name: "Crear ticket", exact: true });
  await expect(enviar).toBeEnabled();
  await dialogo.getByLabel("Adjuntos", { exact: true }).setInputFiles({ name: "enorme.pdf", mimeType: "application/pdf", buffer: Buffer.alloc(11 * MB) });
  await expect(dialogo.getByRole("alert").filter({ hasText: "«enorme.pdf» supera el límite de 10 MB por archivo." })).toBeVisible();
  await expect(enviar).toBeDisabled();
  await dialogo.getByRole("button", { name: "Quitar enorme.pdf" }).click();
  await expect(enviar).toBeEnabled();
  await dialogo.getByLabel("Adjuntos", { exact: true }).setInputFiles({ name: "virus.exe", mimeType: "application/octet-stream", buffer: Buffer.from("x") });
  await expect(dialogo.getByText("«virus.exe» no es un tipo permitido.")).toBeVisible();
  await dialogo.getByRole("button", { name: "Quitar virus.exe" }).click();
  await dialogo.getByLabel("Adjuntos", { exact: true }).setInputFiles(PDF);
  store.falloAlta = { detail: "El motivo no admite ese tipo de solicitante." };
  await enviar.click();
  await expect(dialogo.getByRole("alert").filter({ hasText: "El motivo no admite ese tipo de solicitante." })).toBeVisible();
  await expect(dialogo.getByRole("status").filter({ hasText: "T-00007" })).toHaveCount(0);
  store.falloAlta = null;
  await enviar.click();
  await expect(dialogo.getByRole("status").filter({ hasText: "T-00007" })).toBeVisible();
  const campos = ultimoPost(store, "/ticketera/tickets/").campos;
  expect(Object.fromEntries(valores(campos))).toEqual({
    financiador: "21", tipo_solicitante: "2", motivo: "11", descripcion: "Reclamo por la factura de octubre.",
    solicitante_nombre: "Clínica Ficticia", solicitante_identificacion: "30-11111111-1", canal: "papel",
  });
  expect(archivosDe(campos)).toEqual([{ campo: "archivos", archivo: "constancia.pdf" }]);
  await dialogo.getByRole("button", { name: "Crear otro ticket" }).click();
  await expect(dialogo.getByLabel("Descripción", { exact: true })).toHaveValue("");
});

test("bandeja: los filtros viajan al servidor, sobreviven al F5 y se limpian", async ({ page }) => {
  const store = await escenario(page, { perfil: "agente" });
  await page.goto("/financiadores/tickets?financiador=21&vista=bandeja");
  await expect(page.getByRole("link", { name: "T-00005" })).toBeVisible();
  await elegirOpcion(page.getByRole("combobox", { name: "Estado", exact: true }), "en_analisis");
  const botonFiltros = page.getByRole("button", { name: /^Filtros/ });
  await expect(botonFiltros).toHaveAttribute("aria-expanded", "false");
  await expect(page.getByRole("combobox", { name: "Área", exact: true })).toHaveCount(0);
  await botonFiltros.click();
  await elegirOpcion(page.getByRole("combobox", { name: "Área", exact: true }), "2");
  await elegirOpcion(page.getByRole("combobox", { name: "Prioridad", exact: true }), "alta");
  await page.getByLabel("Desde", { exact: true }).fill("2026-03-01");
  await page.getByLabel("Hasta", { exact: true }).fill("2026-03-31");
  const esperado = { financiador: "21", vista: "bandeja", estado: "en_analisis", area: "2", prioridad: "alta", desde: "2026-03-01", hasta: "2026-03-31", page: "1", page_size: "10" };
  await expect.poll(() => store.listas.at(-1)).toEqual(esperado);
  await expect(botonFiltros).toContainText("4");
  await page.reload();
  await expect(page.getByRole("button", { name: /^Filtros/ })).toHaveAttribute("aria-expanded", "true");
  await expect(page.getByRole("combobox", { name: "Estado", exact: true })).toHaveAttribute("data-value", "en_analisis");
  await expect(page.getByLabel("Hasta", { exact: true })).toHaveValue("2026-03-31");
  await expect.poll(() => store.listas.at(-1)).toEqual(esperado);
  await page.getByRole("button", { name: /Limpiar/ }).click();
  await expect.poll(() => store.listas.at(-1)).toEqual({ financiador: "21", vista: "bandeja", page: "1", page_size: "10" });
  await pestana(page, "Mis tickets").click();
  await page.getByLabel("Buscar por número").fill("12");
  await expect.poll(() => store.listas.at(-1)).toEqual({ financiador: "21", vista: "mios", search: "12", page: "1", page_size: "10" });
});

test("un miembro sin áreas no ve la Bandeja y una vista no permitida cae en Mis tickets", async ({ page }) => {
  await escenario(page, { perfil: "miembro" });
  await page.goto("/financiadores/tickets?financiador=21&vista=bandeja");
  await expect(page.getByLabel("Buscar por número")).toBeVisible();
  await expect(pestana(page, "Bandeja")).toHaveCount(0);
  await expect(pestana(page, "Configuración")).toHaveCount(0);
  await expect(pestana(page, "Mis tickets")).toHaveAttribute("aria-selected", "true");
  await expect(pestana(page, "Nuevo ticket")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Nuevo ticket", exact: true })).toBeVisible();
});

test("agente de área recorre tomar, pedir dato, derivar y solucionar", async ({ page }) => {
  const store = await escenario(page, { perfil: "agente" });
  await page.goto("/financiadores/tickets/5?financiador=21");
  await expect(page.getByRole("heading", { name: "T-00005" })).toBeVisible();
  await expect(page.getByText("No cobramos la factura de octubre.")).toBeVisible();
  await expect(page.getByRole("button", { name: /constancia\.pdf/ })).toBeVisible();
  await expect(page.getByText("Interno", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Pedir un dato", exact: true })).toHaveCount(0);

  await page.getByRole("button", { name: "Tomar ticket", exact: true }).click();
  await expect(page.getByText("En análisis", { exact: true })).toBeVisible();
  expect(ultimoPost(store, "/tomar/").body).toEqual({});

  await page.getByRole("button", { name: "Pedir un dato", exact: true }).click();
  const enviarPedido = page.getByRole("button", { name: "Enviar pedido", exact: true });
  await expect(enviarPedido).toBeDisabled();
  await page.getByLabel("Qué dato necesitás").fill("Enviá el número de factura.");
  await enviarPedido.click();
  await expect(page.getByText("Esperando un dato tuyo", { exact: true })).toBeVisible();
  await expect(page.getByText("Pedido de dato", { exact: true })).toBeVisible();
  await expect(page.getByText("Enviá el número de factura.")).toBeVisible();
  expect(ultimoPost(store, "/pedir-dato/").body).toEqual({ texto: "Enviá el número de factura." });

  store.tickets[0].estado = "en_analisis"; store.tickets[0].estado_etiqueta = "En análisis";
  await page.reload();
  await page.getByRole("button", { name: "Derivar", exact: true }).click();
  const derivar = page.getByRole("button", { name: "Derivar ticket", exact: true });
  await expect(derivar).toBeDisabled();
  const destino = page.getByRole("combobox", { name: "Área destino", exact: true });
  expect((await opcionesDe(destino)).filter((o) => o.value).map((o) => o.label)).toEqual(["Mesa de entradas", "Liquidaciones"]);
  await elegirOpcion(destino, "3");
  await expect(derivar).toBeDisabled();
  await page.getByLabel("Motivo de la derivación").fill("Corresponde a liquidaciones.");
  await derivar.click();
  // Derivado, deja de ser suyo: vuelve a la bandeja con la confirmación.
  await expect(page).toHaveURL(/\/financiadores\/tickets\?financiador=21&vista=bandeja$/);
  await expect(page.getByRole("status").filter({ hasText: "Ticket T-00005 derivado a Liquidaciones." })).toBeVisible();
  expect(ultimoPost(store, "/derivar/").body).toEqual({ area: 3, motivo: "Corresponde a liquidaciones." });
  await page.goto("/financiadores/tickets/5?financiador=21");
  await expect(page.getByText("No encontramos ese ticket.")).toBeVisible();

  // Otro agente del área nueva lo retoma: el historial conserva la derivación.
  store.derivadoSinAcceso = false;
  await page.reload();
  await expect(page.getByText("Derivado de Tesorería a Liquidaciones. Corresponde a liquidaciones.")).toBeVisible();
  await expect(page.getByText("Liquidaciones", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Solucionar", exact: true }).click();
  const solucionar = page.getByRole("button", { name: "Solucionar ticket", exact: true });
  await expect(solucionar).toBeDisabled();
  await page.getByLabel("Comentario de cierre").fill("Pago acreditado.");
  await solucionar.click();
  await expect(page.getByText("Solucionado", { exact: true })).toBeVisible();
  await expect(page.getByText("Ticket solucionado: no admite más comentarios.")).toBeVisible();
  await expect(page.getByLabel("Nuevo comentario")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Solucionar", exact: true })).toHaveCount(0);
  expect(ultimoPost(store, "/solucionar/").body).toEqual({ texto: "Pago acreditado." });
});

test("agente comenta con marca interna y no puede cerrar con un comentario vacío", async ({ page }) => {
  const store = await escenario(page, { perfil: "agente" });
  await page.goto("/financiadores/tickets/5?financiador=21");
  await page.getByLabel("Nuevo comentario").fill("Revisando.");
  await page.getByLabel("Comentario interno (no lo ve el solicitante)").check();
  await page.getByRole("button", { name: "Enviar comentario" }).click();
  await expect(page.getByRole("paragraph").filter({ hasText: /^Revisando\.$/ })).toBeVisible();
  expect(ultimoPost(store, "/comentarios/").body).toEqual({ texto: "Revisando.", interno: true });
  await page.getByRole("button", { name: "Solucionar", exact: true }).click();
  await page.getByLabel("Comentario de cierre").fill("   ");
  await expect(page.getByRole("button", { name: "Solucionar ticket", exact: true })).toBeDisabled();
});

test("solicitante: sólo comenta, no ve acciones ni comentarios internos", async ({ page }) => {
  const store = await escenario(page, { perfil: "miembro" });
  await page.goto("/financiadores/tickets/5?financiador=21");
  await expect(page.getByRole("heading", { name: "T-00005" })).toBeVisible();
  for (const nombre of ["Tomar ticket", "Pedir un dato", "Derivar", "Solucionar"]) await expect(page.getByRole("button", { name: nombre, exact: true })).toHaveCount(0);
  await expect(page.getByLabel("Prioridad", { exact: true })).toHaveCount(0);
  await expect(page.getByLabel("Comentario interno (no lo ve el solicitante)")).toHaveCount(0);
  await expect(page.getByText("Interno", { exact: true })).toHaveCount(0);
  await expect(page.getByText("Necesito ayuda")).toBeVisible();
  await page.getByLabel("Nuevo comentario").fill("Adjunto la constancia.");
  await page.getByRole("button", { name: "Enviar comentario" }).click();
  await expect(page.getByRole("paragraph").filter({ hasText: /^Adjunto la constancia\.$/ })).toBeVisible();
  expect(ultimoPost(store, "/comentarios/").body).toEqual({ texto: "Adjunto la constancia." });
});

test("auditor ve la bandeja y el detalle de sólo lectura", async ({ page }) => {
  await escenario(page, { perfil: "auditor" });
  await page.goto("/financiadores/tickets?financiador=21&vista=bandeja");
  await expect(pestana(page, "Bandeja")).toBeVisible();
  await page.getByRole("link", { name: "T-00005" }).click();
  await expect(page.getByRole("heading", { name: "T-00005" })).toBeVisible();
  await expect(page.getByText("Nota solo para el área.")).toBeVisible();
  await expect(page.getByText("Interno", { exact: true })).toBeVisible();
  await expect(page.getByLabel("Nuevo comentario")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Acciones" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Enviar comentario" })).toHaveCount(0);
});

test("admin marca la prioridad desde el detalle", async ({ page }) => {
  const store = await escenario(page, { perfil: "admin" });
  await page.goto("/financiadores/tickets/5?financiador=21");
  await elegirOpcion(page.getByRole("combobox", { name: "Prioridad", exact: true }), "alta");
  await expect(page.getByText("Prioridad alta", { exact: true })).toBeVisible();
  expect(ultimoPost(store, "/prioridad/").body).toEqual({ prioridad: "alta" });
});

test("error: el contexto sin acceso muestra el mensaje del servidor", async ({ page }) => {
  await escenario(page, { contextoError: { status: 403, cuerpo: { detail: "No tenés acceso a este financiador." } } });
  await page.goto("/financiadores/tickets?financiador=21");
  await expect(page.getByRole("alert").filter({ hasText: "No tenés acceso a este financiador." })).toBeVisible();
  await expect(page.getByRole("button", { name: "Reintentar" })).toBeVisible();
});

test("error: un ticket que no existe ofrece volver", async ({ page }) => {
  await escenario(page, { perfil: "miembro" });
  await page.goto("/financiadores/tickets/99?financiador=21");
  await expect(page.getByRole("alert").filter({ hasText: "No encontramos ese ticket." })).toBeVisible();
  await page.getByRole("link", { name: /Volver a Mesa de entradas/ }).click();
  await expect(page).toHaveURL(/\/financiadores\/tickets\?financiador=21$/);
});

test("configuración: integrantes y referente de un área, y alta de motivo", async ({ page }) => {
  const store = await escenario(page, { perfil: "admin" });
  await page.goto("/financiadores/tickets?financiador=21&vista=configuracion");
  const editarMesa = page.getByRole("button", { name: "Editar área Mesa de entradas" });
  await expect(editarMesa.locator("xpath=ancestor::li[1]").getByText("Mesa de entradas", { exact: true })).toHaveCount(2);
  await editarMesa.click();
  await expect(page.getByRole("dialog").getByLabel("Área activa")).toBeDisabled();
  await page.getByRole("button", { name: "Cerrar" }).click();

  await page.getByRole("button", { name: "Editar área Tesorería" }).click();
  const dialogo = page.getByRole("dialog");
  // El selector de integrantes vuelve a quedar vacío tras agregar: no se puede usar `elegirOpcion`, que espera el valor elegido.
  await dialogo.getByRole("combobox", { name: "Agregar integrante" }).click();
  await page.locator('[role="option"][data-value="31"]').click();
  await dialogo.getByLabel("Referente: Ana Operadora").check();
  await dialogo.getByRole("button", { name: "Guardar área" }).click();
  await expect(page.getByText("Área guardada.")).toBeVisible();
  const patch = store.escrituras.find((e) => e.metodo === "PATCH" && e.path === "/ticketera/areas/2/").body;
  expect(patch).toMatchObject({ nombre: "Tesorería", activa: true });
  const comoConjunto = (lista) => new Set(lista.map((i) => JSON.stringify({ usuario: i.usuario, referente: i.referente })));
  expect(comoConjunto(patch.integrantes)).toEqual(comoConjunto([{ usuario: 32, referente: false }, { usuario: 31, referente: true }]));

  await page.getByRole("button", { name: "Nuevo motivo" }).click();
  const motivo = page.getByRole("dialog");
  await motivo.getByLabel("Nombre", { exact: true }).fill("Duplicado de recibo");
  await motivo.getByLabel("Afiliado").check();
  await elegirOpcion(motivo.getByRole("combobox", { name: "Área destino" }), "2");
  await motivo.getByRole("button", { name: "Guardar motivo" }).click();
  await expect(page.getByText("Motivo guardado.")).toBeVisible();
  const creado = ultimoPost(store, "/ticketera/motivos/").body;
  expect(creado).toMatchObject({ nombre: "Duplicado de recibo", tipos: [1], activo: true });
  expect(Number(creado.area_destino)).toBe(2);

  store.falloMotivo = { detail: "Ya existe un motivo con ese nombre." };
  await page.getByRole("button", { name: "Nuevo motivo" }).click();
  const segundo = page.getByRole("dialog");
  await segundo.getByLabel("Nombre", { exact: true }).fill("Duplicado de recibo");
  await segundo.getByLabel("Afiliado").check();
  await elegirOpcion(segundo.getByRole("combobox", { name: "Área destino" }), "2");
  await segundo.getByRole("button", { name: "Guardar motivo" }).click();
  await expect(segundo.getByText("Ya existe un motivo con ese nombre.")).toBeVisible();
});

test("@movil la bandeja, el alta y el detalle caben en pantalla móvil sin scroll horizontal", async ({ page }, testInfo) => {
  await escenario(page, { perfil: "agente" });
  await page.goto("/financiadores/tickets?financiador=21&vista=bandeja");
  await expect(page.getByRole("link", { name: "T-00005" })).toBeVisible();
  await expect(page.getByText("Clínica Ficticia")).toBeVisible();
  const sinScroll = () => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
  expect(await sinScroll()).toBe(true);
  await page.screenshot({ path: testInfo.outputPath("bandeja-movil.png"), fullPage: true });
  const dialogo = await abrirNuevo(page);
  await expect(dialogo.getByLabel("Descripción", { exact: true })).toBeVisible();
  await expect(dialogo.getByRole("button", { name: "Crear ticket", exact: true })).toBeVisible();
  expect(await sinScroll()).toBe(true);
  await page.keyboard.press("Escape");
  await expect(dialogo).toHaveCount(0);
  await page.goto("/financiadores/tickets/5?financiador=21");
  await expect(page.getByRole("button", { name: "Tomar ticket", exact: true })).toBeVisible();
  expect(await sinScroll()).toBe(true);
});
