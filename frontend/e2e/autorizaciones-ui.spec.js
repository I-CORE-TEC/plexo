import { expect, test } from "@playwright/test";
import { elegirOpcion } from "./helpers/combobox";

const lista = (results, extra = {}) => ({ count: results.length, next: null, previous: null, results, ...extra });
const organizaciones = [{ id: 21, nombre: "Mutual del Río", rol: "admin" }, { id: 22, nombre: "Mutual Norte", rol: "admin" }];
const intento = "11111111-1111-4111-8111-111111111111";
const base = {
  id: 91, financiador: 21, financiador_nombre: "Mutual del Río", institucion: 2, institucion_nombre: "Hospital Ficticio",
  caso: 41, prestacion: 7, prestacion_nombre: "Consulta", afiliado_nombre: "Persona Ficticia", afiliado_numero: "00025", documento: "00123456",
  estado: "pendiente", revision: 1, cantidad_solicitada: 2, cantidad_aprobada: 0, cantidades: { disponible: 0, comprometida: 0, consumida: 0 },
  intento, justificacion: "Solicitud para continuidad del tratamiento", urgente: false, creado: "2026-09-16T12:00:00Z", plazo_respuesta: "2099-09-18T12:00:00Z",
  puede_resolver: true, puede_reenviar: false, puede_anular: false, historial: [{ id: 1, estado: "pendiente", motivo: "Solicitud inicial", usuario_nombre: "Admisión", creado: "2026-09-16T12:00:00Z" }],
};

// La bandeja del financiador ya no rotula la acción con el número: la fila se
// ubica por afiliado y el botón dice «Resolver» (si puede_resolver) o «Ver».
const filaSolicitud = (page, afiliado = "Persona Ficticia") => page.getByRole("row", { name: new RegExp(afiliado) });
const revisar = (page) => filaSolicitud(page).getByRole("button", { name: /^(Resolver|Ver)$/ });

async function escenario(page, opciones = {}) {
  const estado = {
    solicitud: { ...base, ...opciones.solicitud },
    fallo: opciones.fallo || "", listaVacia: false,
    contexto: { caso: 41, intento, prestaciones: [{ id: 7, nombre: "Consulta", codigo: "CONS" }], puede_solicitar: true, motivo: "", ...opciones.contexto },
    usuario: { id: 50, email: "operador@example.test", nombre: "Operador", rol: "auditor", activo: true, resuelve_autorizaciones: false },
    convenio: { id: 17, institucion_nombre: "Hospital Ficticio", estado: "activo", propuesto_por: "hospital", plazo_autorizacion_horas: null },
    version: { id: 3, flujo: 4, etiqueta: "v1", estado: opciones.publicada ? "publicada" : "borrador", tipo_circuito: opciones.publicada ? "programado" : "no_definido", nodos: [{ id: 10, tipo: "atencion", titulo: "Atención", x: 200, y: 200, config: {}, grupos: [] }], conexiones: [] },
  };
  const siguiente = { ...base, id: 93, afiliado_nombre: "Segunda Persona", afiliado_numero: "00026" };
  const escrituras = [];
  const lecturas = [];
  await page.addInitScript((hospital) => {
    sessionStorage.setItem("salud.access", "token-ficticio-interceptado");
    if (hospital) localStorage.setItem("salud.institucion", JSON.stringify({ id: 2, nombre: "Hospital Ficticio" }));
  }, !!opciones.hospital);
  await page.route("**/api/**", async (route) => {
    const r = route.request(); const url = new URL(r.url());
    if (!url.pathname.startsWith("/api/")) return route.continue();
    const path = url.pathname.replace(/^\/api/, "");
    if (["POST", "PATCH"].includes(r.method())) {
      const body = r.postDataJSON(); escrituras.push({ path, body, params: Object.fromEntries(url.searchParams) });
      if (path.includes("autorizaciones-cobertura")) {
        if (estado.fallo === "transitorio") { estado.fallo = ""; return route.fulfill({ status: 503, json: { detail: "No se pudo confirmar. Reintentá la misma operación." } }); }
        if (estado.fallo === "revision") {
          estado.fallo = ""; Object.assign(estado.solicitud, { revision: 2, estado: "rechazada", puede_resolver: false, motivo_sin_acciones: "estado_terminal" });
          return route.fulfill({ status: 409, json: { detail: "La solicitud cambió. Actualizá antes de resolver." } });
        }
        if (path.endsWith("/resolver/")) Object.assign(estado.solicitud, { estado: body.decision === "observar" ? "observada" : body.decision === "aprobar" ? "aprobada" : "rechazada", revision: 2, puede_resolver: false, motivo_sin_acciones: "estado_terminal", motivo_resolucion: body.motivo, ...body });
        if (path.endsWith("/reenviar/")) Object.assign(estado.solicitud, { estado: "pendiente", revision: 2, puede_reenviar: false, justificacion: body.justificacion });
        estado.listaVacia = false;
        return route.fulfill({ status: 201, json: estado.solicitud });
      }
      if (path === "/financiadores/21/usuarios/") Object.assign(estado.usuario, body);
      if (path === "/financiadores/21/plazo-autorizacion/") Object.assign(estado.convenio, body);
      if (path === "/casos/41/continuar-autorizacion/") estado.contexto.espera_autorizacion = { ...estado.contexto.espera_autorizacion, estado: "supervisada" };
      if (path === "/versiones-flujo/3/") { Object.assign(estado.version, body); return route.fulfill({ json: estado.version }); }
      if (path === "/nodos/10/") { Object.assign(estado.version.nodos[0], body); return route.fulfill({ json: estado.version.nodos[0] }); }
      return route.fulfill({ json: { id: 100, ...body } });
    }
    lecturas.push({ path, params: Object.fromEntries(url.searchParams) });
    if (path === "/usuarios/me/") return route.fulfill({ json: { id: 9, is_superuser: !!opciones.editor, email: "personal@example.test", nombre_completo: "Personal de prueba", capacidades_por_institucion: opciones.hospital ? { 2: ["casos_operar", "historia_clinica", "padron_admision"] } : {}, roles_por_institucion: opciones.hospital ? { 2: ["medico"] } : {}, financiadores: organizaciones.map((o) => ({ ...o, rol: opciones.rol || "admin", carga_solicitudes_manuales: !!opciones.manual, ...(opciones.prescripciones ? { consulta_prescripciones: true } : {}) })) } });
    if (path === "/instituciones/") return route.fulfill({ json: lista(opciones.hospital ? [{ id: 2, nombre: "Hospital Ficticio" }] : []) });
    if (path === "/financiadores/") return route.fulfill({ json: lista(organizaciones.map((o) => ({ ...o, rol: opciones.rol || "admin", carga_solicitudes_manuales: !!opciones.manual, ...(opciones.prescripciones ? { consulta_prescripciones: true } : {}) }))) });
    if (path === "/financiadores/21/usuarios/") return route.fulfill({ json: lista([estado.usuario]) });
    if (path === "/financiadores/21/convenios/") return route.fulfill({ json: lista([estado.convenio]) });
    if (/\/financiadores\/\d+\/planes\//.test(path)) return route.fulfill({ json: lista([{ id: 31, nombre: "Plan Río", codigo: "BAS", activo: true }]) });
    if (/\/financiadores\/\d+\/catalogo\//.test(path)) return route.fulfill({ json: lista([{ id: 3, nombre: "Consulta", codigo: "CONS", categoria: "Consultas" }]) });
    if (/\/financiadores\/\d+\/resumen\//.test(path)) return route.fulfill({ json: { discrepancias: 0 } });
    if (path === "/autorizaciones-cobertura/contexto/") return route.fulfill({ json: estado.contexto });
    if (path === "/autorizaciones-cobertura/opciones-manual/") {
      const buscar = url.searchParams.get("search") || "";
      const afiliados = [{ id: 61, nombre: "Ana Ficticia", numero: "00031", documento: "00999888" }, { id: 62, nombre: "Bruno Ficticio", numero: "00032", documento: "00777666" }];
      return route.fulfill({ json: { afiliados: afiliados.filter((a) => !buscar || a.nombre.toLowerCase().includes(buscar.toLowerCase())),
        instituciones: [{ id: 2, nombre: "Hospital Ficticio" }],
        prestaciones: url.searchParams.get("afiliado") && url.searchParams.get("hospital") ? [{ id: 3, nombre: "Resonancia", codigo: "RMN" }] : [] } });
    }
    if (path === "/autorizaciones-cobertura/conteos/") return route.fulfill({ json: { pendiente: 3, observada: 1, resueltas: 5, todas: 9, vencidas_abiertas: 1, pendiente_en_plazo: 2, observada_en_plazo: 1 } });
    if (path === "/autorizaciones-cobertura/") {
      const segunda = url.searchParams.get("page") === "2";
      return route.fulfill({ json: lista(url.searchParams.get("financiador") === "22" || estado.listaVacia ? [] : [{ ...estado.solicitud, id: segunda ? 92 : 91 }, ...(opciones.siguiente ? [siguiente] : [])], { ...(opciones.paginada ? { count: 30, next: segunda ? null : "?page=2" } : {}), opciones: { instituciones: [{ id: 2, nombre: "Hospital Ficticio" }] } }) });
    }
    if (/^\/autorizaciones-cobertura\/\d+\/$/.test(path)) {
      if (opciones.siguiente && path === "/autorizaciones-cobertura/93/") return route.fulfill({ json: siguiente });
      if (path === "/autorizaciones-cobertura/90/" && opciones.antecedenteOculto) return route.fulfill({ status: 404, json: { detail: "La solicitud anterior no está disponible con tu acceso actual." } });
      if (path === "/autorizaciones-cobertura/90/") return route.fulfill({ json: { ...estado.solicitud, id: 90, anterior: null, estado: "rechazada", puede_resolver: false } });
      return route.fulfill({ json: estado.solicitud });
    }
    if (path === "/casos/41/") return route.fulfill({ json: { id: 41, ciudadano: 5, ciudadano_nombre: "Persona Ficticia", institucion: 2, version: 3, flujo_titulo: "Consulta programada", estado: "en_evaluacion", estado_display: "En evaluación", nodo_actual: 10, nodo_tipo: "atencion", paso_actual: "Atención", responsables: [], puede_tomar: true, puede_supervisar: true, prioridad: "normal", prioridad_display: "Normal", creado: "2026-09-16T12:00:00Z", actualizado: "2026-09-16T12:01:00Z" } });
    if (path === "/casos/41/cobertura/") return route.fulfill({ json: { activo: true, puede_operar: false, contexto: { nodo: 10 }, afiliacion: { estado: "verificada", financiador_nombre: "Mutual del Río", numero: "00025" }, prestaciones: [], reservas: [] } });
    if (path === "/nodos/10/") return route.fulfill({ json: { formulario: null } });
    if (path === "/ciudadanos/5/") return route.fulfill({ json: { id: 5, nombre: "Persona", apellido: "Ficticia", consentimiento: true } });
    if (path === "/flujos/4/") return route.fulfill({ json: { id: 4, titulo: "Circuito de prueba", institucion: 2, versiones: [{ id: 3, etiqueta: "v1" }] } });
    if (path === "/versiones-flujo/3/") return route.fulfill({ json: estado.version });
    if (path === "/coberturas/opciones/") return route.fulfill({ json: { configuracion: { activo: true }, permisos: { seguimiento: true, configurar: false, operar: false } } });
    if (path === "/coberturas/") return route.fulfill({ json: lista([{ id: 81, caso: 41, prestacion_nombre: "Consulta", cantidad: 1, fecha: "2026-09-16", estado: "realizada", puede_resolver: true, distribucion: { estado: "autorizacion_pendiente", importe_financiador: "8000.00", importe_paciente: "2000.00", obligacion_paciente: 18, obligacion_financiador: null } }]) });
    if (path === "/notificaciones/resumen/") return route.fulfill({ json: { no_leidas: 0, items: [] } });
    if (path === "/concesiones-financieras/mias/") return route.fulfill({ json: { superusuario: false, concesiones: opciones.finanzas ? ["ver_dinero", "resolver_cobertura"].map((accion) => ({ institucion: 2, accion, todas_las_areas: true, permite_sensibles: true, areas: [] })) : [] } });
    return route.fulfill({ json: lista([]) });
  });
  return { estado, escrituras, lecturas };
}

test("bandeja en sidebar conserva filtros y paginación y descarta otro financiador", async ({ page }) => {
  const { lecturas } = await escenario(page, { paginada: true });
  await page.goto("/financiadores/autorizaciones?financiador=21&page=2");
  await expect(page.getByRole("navigation", { name: "Menú del financiador" }).getByRole("link", { name: "Autorizaciones", exact: true })).toHaveAttribute("aria-current", "page");
  await expect(page.getByText("30 solicitudes · Página 2")).toBeVisible();
  await page.getByRole("button", { name: "Más filtros", exact: true }).click();
  await elegirOpcion(page.getByRole("combobox", { name: "Estado de autorización", exact: true }), "pendiente");
  await elegirOpcion(page.getByRole("combobox", { name: "Institución", exact: true }), "2");
  await elegirOpcion(page.getByRole("combobox", { name: "Urgencia", exact: true }), "true");
  await page.getByLabel("Solicitada desde", { exact: true }).fill("2026-09-01");
  await expect(page.getByRole("button", { name: "Aplicar filtros" })).toHaveCount(0);
  await expect(page.getByText("30 solicitudes · Página 1")).toBeVisible();
  expect(lecturas.filter((r) => r.path === "/autorizaciones-cobertura/").at(-1).params).toMatchObject({ financiador: "21", estado: "pendiente", hospital: "2", urgente: "true", desde: "2026-09-01", page: "1" });
  await page.reload();
  await expect(page.getByRole("combobox", { name: "Urgencia", exact: true })).toHaveAttribute("data-value", "true");
  await elegirOpcion(page.getByRole("combobox", { name: "Financiador", exact: true }), "22");
  await expect(page.getByText("No hay solicitudes para estos filtros", { exact: true })).toBeVisible();
  await expect(filaSolicitud(page)).toHaveCount(0);
  await expect(page.getByRole("combobox", { name: "Urgencia", exact: true })).toHaveAttribute("data-value", "");
});

test("auditor sin concesión consulta historial sin resolver ni abrir historia clínica", async ({ page }) => {
  const { lecturas, escrituras } = await escenario(page, { rol: "auditor", solicitud: { puede_resolver: false, motivo_sin_acciones: "sin_permiso" } });
  await page.goto("/financiadores/autorizaciones");
  await expect(filaSolicitud(page).getByRole("button", { name: "Ver", exact: true })).toBeVisible();
  await revisar(page).click();
  await expect(page.getByText("Solicitud inicial", { exact: true })).toBeVisible();
  await expect(page.getByRole("dialog")).toContainText("No tenés el permiso «Resuelve autorizaciones». Un administrador del financiador puede otorgarlo desde Usuarios.");
  await expect(page.getByRole("button", { name: "Resolver solicitud", exact: true })).toHaveCount(0);
  expect(lecturas.some((r) => /historias|\/casos\//.test(r.path))).toBe(false);
  expect(escrituras).toHaveLength(0);
});

test("el antecedente conserva el ámbito y muestra la solicitud anterior sin modificarla", async ({ page }) => {
  const { lecturas, escrituras } = await escenario(page, { solicitud: { anterior: 90 } });
  await page.goto("/financiadores/autorizaciones?financiador=21");
  await revisar(page).click();
  await expect(page.getByRole("dialog")).toContainText("Solicitud anterior: #90");
  await page.getByRole("button", { name: "Ver antecedente 90" }).click();
  await expect(page.getByRole("dialog", { name: "Solicitud de autorización 90" })).toContainText("Rechazada");
  expect(lecturas.find((r) => r.path === "/autorizaciones-cobertura/90/").params).toEqual({ financiador: "21" });
  await expect(page.getByRole("button", { name: "Resolver solicitud", exact: true })).toHaveCount(0);
  expect(escrituras).toHaveLength(0);
});

test("antecedente no disponible conserva su referencia y expone el error de acceso", async ({ page }) => {
  await escenario(page, { antecedenteOculto: true, solicitud: { anterior: 90 } });
  await page.goto("/financiadores/autorizaciones");
  await revisar(page).click();
  await page.getByRole("button", { name: "Ver antecedente 90" }).click();
  await expect(page.getByRole("dialog", { name: "Solicitud de autorización 90" })).toBeVisible();
  await expect(page.getByRole("alert")).toContainText("La solicitud anterior no está disponible");
});

test("bandeja y detalle conservan el espacio móvil de I-Core Salud", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await escenario(page, { rol: "auditor", solicitud: { puede_resolver: false } });
  await page.goto("/financiadores/autorizaciones");
  await expect(revisar(page)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: testInfo.outputPath("autorizaciones-movil.png"), fullPage: true, animations: "disabled" });
  await revisar(page).click();
  await expect(page.getByRole("dialog")).toContainText("Justificación para el financiador");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({ path: testInfo.outputPath("autorizacion-detalle-movil.png"), fullPage: true, animations: "disabled" });
});

async function abrirResolucion(page) {
  await page.goto("/financiadores/autorizaciones");
  await revisar(page).click();
  await page.getByRole("button", { name: "Resolver solicitud", exact: true }).click();
}

test("aprobar exige evidencia, conserva clave al reintentar y no realiza la prestación", async ({ page }, testInfo) => {
  const { escrituras } = await escenario(page, { fallo: "transitorio" });
  await abrirResolucion(page);
  await elegirOpcion(page.getByRole("combobox", { name: "Decisión", exact: true }), "aprobar");
  await page.getByLabel("Motivo de la decisión", { exact: true }).fill("Revisión administrativa conforme");
  await page.getByLabel("Válida desde", { exact: true }).fill("2026-09-16");
  await page.getByLabel("Válida hasta", { exact: true }).fill("2026-09-30");
  await expect(page.getByRole("button", { name: "Registrar decisión" })).toBeDisabled();
  await page.getByLabel("Evidencia de la decisión", { exact: false }).fill("Acta interna ficticia 123");
  await page.getByRole("button", { name: "Registrar decisión" }).click();
  // 5xx: genérico siempre, sin el detalle interno (#112 G1).
  await expect(page.getByRole("alert")).toContainText("El servicio no está disponible en este momento");
  await expect(page.getByRole("alert")).not.toContainText("No se pudo confirmar");
  await page.screenshot({ path: testInfo.outputPath("autorizacion-resolucion.png"), fullPage: true, animations: "disabled" });
  await page.getByRole("button", { name: "Registrar decisión" }).click();
  await expect(page.getByRole("status")).toContainText("Solicitud actualizada");
  expect(escrituras).toHaveLength(2);
  expect(escrituras[1].body).toEqual(escrituras[0].body);
  expect(escrituras[0]).toMatchObject({ path: "/autorizaciones-cobertura/91/resolver/", params: { financiador: "21" }, body: { decision: "aprobar", revision: 1, cantidad_aprobada: 2, evidencia: "Acta interna ficticia 123" } });
  expect(escrituras.some((r) => r.path.includes("avanzar"))).toBe(false);
});

test("conflicto de revisión bloquea reenvío ciego y actualiza la decisión vigente", async ({ page }) => {
  const { escrituras } = await escenario(page, { fallo: "revision" });
  await abrirResolucion(page);
  await elegirOpcion(page.getByRole("combobox", { name: "Decisión", exact: true }), "observar");
  await page.getByLabel("Motivo de la decisión", { exact: true }).fill("Falta referencia de la prestación");
  await page.getByRole("button", { name: "Registrar decisión" }).click();
  await expect(page.getByRole("alert")).toContainText("La solicitud cambió");
  await expect(page.getByRole("button", { name: "Registrar decisión" })).toBeDisabled();
  await page.getByRole("button", { name: "Actualizar solicitud", exact: true }).click();
  await expect(page.getByText("La solicitud ya fue resuelta; no admite nuevas decisiones.")).toBeVisible();
  expect(escrituras).toHaveLength(1);
});

test("el caso solicita con intento estable y justificación mínima sin enviar historia ni urgencia", async ({ page }) => {
  const { estado, escrituras } = await escenario(page, { hospital: true, fallo: "transitorio" });
  estado.listaVacia = true;
  await page.goto("/casos/41");
  await page.getByRole("button", { name: "Solicitar autorización", exact: true }).click();
  await elegirOpcion(page.getByRole("combobox", { name: "Prestación a autorizar", exact: true }), "7");
  await page.getByLabel("Cantidad solicitada", { exact: true }).fill("2");
  await page.getByLabel("Justificación para el financiador", { exact: false }).fill("Consulta por continuidad del tratamiento");
  await page.getByRole("button", { name: "Enviar solicitud", exact: true }).click();
  // 5xx: genérico siempre, sin el detalle interno (#112 G1).
  await expect(page.getByRole("alert")).toContainText("El servicio no está disponible en este momento");
  await expect(page.getByRole("alert")).not.toContainText("No se pudo confirmar");
  await page.getByRole("button", { name: "Enviar solicitud", exact: true }).click();
  await expect(page.getByText(/Solicitud enviada al financiador/)).toBeVisible();
  expect(escrituras).toHaveLength(2);
  expect(escrituras[0].body).toEqual(escrituras[1].body);
  expect(Object.keys(escrituras[0].body).sort()).toEqual(["cantidad", "caso", "clave", "intento", "justificacion", "prestacion"]);
  expect(escrituras[0].body.intento).toBe(intento);
});

test("un nuevo intento de atención descarta la solicitud que todavía no se envió", async ({ page }) => {
  const { estado, escrituras } = await escenario(page, { hospital: true });
  await page.goto("/casos/41");
  await page.getByRole("button", { name: "Solicitar autorización", exact: true }).click();
  await elegirOpcion(page.getByRole("combobox", { name: "Prestación a autorizar", exact: true }), "7");
  await page.getByLabel("Justificación para el financiador", { exact: false }).fill("Borrador del intento anterior");
  estado.contexto.intento = "22222222-2222-4222-8222-222222222222";
  await page.getByRole("button", { name: "Actualizar solicitudes", exact: true }).click();
  await expect(page.getByRole("button", { name: "Solicitar autorización", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Solicitar autorización", exact: true }).click();
  await expect(page.getByLabel("Justificación para el financiador", { exact: false })).toHaveValue("");
  expect(escrituras).toHaveLength(0);
});

test("observación se responde en el ámbito del hospital sin conceder aprobación", async ({ page }) => {
  const { escrituras } = await escenario(page, { hospital: true, solicitud: { estado: "observada", puede_resolver: false, puede_reenviar: true } });
  await page.goto("/casos/41");
  await page.getByRole("button", { name: "Ver solicitud 91" }).click();
  await page.getByRole("button", { name: "Responder observación" }).click();
  await page.getByLabel("Justificación actualizada", { exact: false }).fill("Referencia de la prestación agregada");
  await page.getByRole("button", { name: "Reenviar solicitud", exact: true }).click();
  await expect(page.getByText(/Solicitud actualizada/)).toBeVisible();
  expect(escrituras[0]).toMatchObject({ path: "/autorizaciones-cobertura/91/reenviar/", params: { institucion: "2" }, body: { revision: 1, justificacion: "Referencia de la prestación agregada" } });
});

test("levantar espera exige permiso explícito y motivo sin avanzar clínicamente", async ({ page }) => {
  const { escrituras } = await escenario(page, { hospital: true, contexto: { puede_continuar_autorizacion: true, espera_autorizacion: { estado: "esperando", intento, motivo: "Autorización requerida" } } });
  await page.goto("/casos/41");
  const espera = page.getByRole("region", { name: "Espera de autorización" });
  await expect(espera.getByRole("button", { name: "Levantar espera con motivo" })).toBeDisabled();
  await espera.getByLabel("Motivo para continuar la atención", { exact: true }).fill("Supervisión autoriza continuidad clínica");
  await espera.getByRole("button", { name: "Levantar espera con motivo" }).click();
  await expect(page.getByText(/Espera levantada/)).toBeVisible();
  expect(escrituras).toEqual([{ path: "/casos/41/continuar-autorizacion/", params: {}, body: { intento, motivo: "Supervisión autoriza continuidad clínica" } }]);
});

test("sin permiso para levantar espera muestra el estado sin ofrecer la acción", async ({ page }) => {
  await escenario(page, { hospital: true, contexto: { puede_continuar_autorizacion: false, espera_autorizacion: { estado: "esperando", intento } } });
  await page.goto("/casos/41");
  await expect(page.getByRole("region", { name: "Espera de autorización" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Levantar espera con motivo" })).toHaveCount(0);
});

test("administración concede resolver de forma explícita sin cambiar el rol de lectura", async ({ page }) => {
  const { escrituras } = await escenario(page);
  await page.goto("/financiadores/usuarios");
  await page.getByRole("button", { name: "Cambiar acceso" }).click();
  const permiso = page.getByRole("checkbox", { name: "Permitir resolver autorizaciones de este financiador" });
  await expect(permiso).not.toBeChecked();
  await permiso.check();
  await page.getByRole("button", { name: "Guardar", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Acceso actualizado");
  expect(escrituras[0].body).toMatchObject({ rol: "auditor", resuelve_autorizaciones: true });
});

test("regla exige autorización sólo al marcarla y convenio admite plazo vacío", async ({ page }) => {
  const { escrituras } = await escenario(page);
  await page.goto("/financiadores/reglas");
  await page.getByRole("button", { name: "Nueva regla de cobertura" }).click();
  const requiere = page.getByRole("checkbox", { name: "Requiere autorización previa", exact: true });
  await expect(requiere).not.toBeChecked();
  await requiere.check();
  await elegirOpcion(page.getByRole("combobox", { name: "Prestación o categoría", exact: true }), "prestacion:3");
  await page.getByLabel("Porcentaje de cobertura", { exact: true }).fill("80");
  await page.getByRole("button", { name: "Guardar regla", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Registro guardado");
  expect(escrituras[0].body.requiere_autorizacion).toBe(true);
  await page.getByRole("link", { name: "Convenios", exact: true }).click();
  await page.getByRole("button", { name: "Plazo de autorización", exact: true }).click();
  await page.getByLabel("Motivo", { exact: true }).fill("Convenio sin vencimiento automático");
  await page.getByRole("button", { name: "Guardar plazo", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Vigencia actualizada");
  expect(escrituras.at(-1)).toMatchObject({ path: "/financiadores/21/plazo-autorizacion/", body: { convenio: 17, plazo_autorizacion_horas: null, motivo: "Convenio sin vencimiento automático" } });
});

test("editor permite esperar sólo en atención programada configurada explícitamente", async ({ page }) => {
  const { escrituras } = await escenario(page, { hospital: true, editor: true });
  await page.goto("/flujos/4");
  const tipo = page.getByRole("combobox", { name: "Tipo de circuito de esta versión", exact: true });
  await expect(tipo).toHaveAttribute("data-value", "no_definido");
  await page.locator('[data-nodo="10"]').dblclick();
  const espera = page.getByRole("checkbox", { name: "Esperar autorización antes de registrar la atención", exact: true });
  await expect(espera).toBeDisabled();
  await page.getByRole("button", { name: "Cerrar", exact: true }).click();
  await elegirOpcion(tipo, "programado");
  await expect(tipo).toHaveAttribute("data-value", "programado");
  await page.locator('[data-nodo="10"]').dblclick();
  await expect(espera).not.toBeChecked();
  await espera.check();
  await expect.poll(() => escrituras.some((r) => r.path === "/nodos/10/" && r.body.config?.esperar_autorizacion === true)).toBe(true);
  expect(escrituras[0]).toMatchObject({ path: "/versiones-flujo/3/", body: { tipo_circuito: "programado" } });
});

test("editor publicado no cambia clasificación ni espera de atención", async ({ page }) => {
  const { escrituras } = await escenario(page, { hospital: true, editor: true, publicada: true });
  await page.goto("/flujos/4");
  await expect(page.getByRole("combobox", { name: "Tipo de circuito de esta versión", exact: true })).toBeDisabled();
  await page.locator('[data-nodo="10"]').dblclick();
  await expect(page.getByRole("checkbox", { name: "Esperar autorización antes de registrar la atención", exact: true })).toBeDisabled();
  expect(escrituras).toHaveLength(0);
});

test("resolver autorización financiera pendiente identifica importe financiador y conserva copago separado", async ({ page }) => {
  const { escrituras } = await escenario(page, { hospital: true, finanzas: true });
  await page.goto("/finanzas/coberturas");
  await page.getByRole("button", { name: "Resolver saldo", exact: true }).click();
  const modal = page.getByRole("dialog");
  await expect(modal).toContainText("Importe del financiador pendiente de autorización: ARS 8.000,00");
  await expect(modal).toContainText("La decisión no modifica el copago ni aprueba la autorización");
  await elegirOpcion(modal.getByRole("combobox", { name: "Decisión", exact: true }), "paciente");
  await modal.getByLabel("Motivo", { exact: true }).fill("Acuerdo posterior expreso por esta consulta");
  await modal.getByLabel("Evidencia del acuerdo expreso", { exact: false }).fill("Paciente acepta ARS 8.000,00 por Consulta según constancia 1");
  await modal.getByRole("button", { name: "Registrar decisión", exact: true }).click();
  await expect(page.getByText("Decisión administrativa registrada.", { exact: true })).toBeVisible();
  expect(escrituras[0]).toMatchObject({ path: "/coberturas/81/resolver/", body: { parte: "financiador", decision: "paciente", importe: "8000.00", evidencia: "Paciente acepta ARS 8.000,00 por Consulta según constancia 1" } });
});

test("solicitud manual abre sin error y elige al afiliado desde un único buscador", async ({ page }) => {
  const { escrituras, lecturas } = await escenario(page, { manual: true });
  await page.goto("/financiadores/autorizaciones?financiador=21");
  await page.getByRole("button", { name: "Nueva solicitud manual", exact: true }).click();
  const modal = page.getByRole("dialog");
  await expect(modal.getByRole("alert")).toHaveCount(0);
  await modal.getByRole("searchbox", { name: "Buscar afiliado por nombre, número o documento" }).fill("ana");
  await modal.getByRole("button", { name: /Ana Ficticia/ }).click();
  await expect(modal.getByText("00031 · Doc. 00999888")).toBeVisible();
  await expect(modal.getByRole("searchbox")).toHaveCount(0);
  await elegirOpcion(modal.getByRole("combobox", { name: "Institución" }), "2");
  await elegirOpcion(modal.getByRole("combobox", { name: "Prestación común que requiere autorización" }), "3");
  await modal.getByRole("textbox", { name: "Motivo o justificación" }).fill("Orden médica para resonancia");
  await modal.getByRole("button", { name: "Crear solicitud", exact: true }).click();
  const alta = escrituras.find((e) => e.path === "/autorizaciones-cobertura/manual/");
  expect(alta.body).toMatchObject({ afiliado: 61, institucion: 2, comun: 3, cantidad: 1, justificacion: "Orden médica para resonancia", urgente: false });
  expect(lecturas.filter((r) => r.path === "/autorizaciones-cobertura/opciones-manual/").every((r) => r.params.search !== "")).toBe(true);
});


test("negativo inyectado: doble clic y cambio de solicitud no entregan archivo anterior", async ({ page }) => {
  await escenario(page, { prescripciones: true, solicitud: { prescripcion_estado: "presentada", anterior: 90, puede_resolver: false } });
  await page.goto("/financiadores/autorizaciones?financiador=21");
  await revisar(page).click();
  let liberar, llegada;
  const espera = new Promise((resolve) => { liberar = resolve; });
  const recibida = new Promise((resolve) => { llegada = resolve; });
  let peticiones = 0, descargas = 0;
  page.on("download", () => { descargas += 1; });
  await page.route("**/autorizaciones-cobertura/91/prescripcion/**", async (route) => {
    peticiones += 1; llegada(); await espera;
    await route.fulfill({ status: 200, contentType: "application/pdf", body: "%PDF-1.4 ficticio",
      headers: { "Content-Disposition": 'attachment; filename="prescripcion.pdf"' } });
  });
  try {
    const boton = page.getByRole("button", { name: "Descargar prescripción", exact: true });
    await boton.evaluate((elemento) => { elemento.click(); elemento.click(); });
    await recibida;
    expect(peticiones).toBe(1);
    await page.getByRole("button", { name: "Ver antecedente 90", exact: true }).click();
    await expect(page.getByRole("dialog", { name: "Solicitud de autorización 90", exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "Descargar prescripción", exact: true })).toBeEnabled();
    const respuesta = page.waitForResponse((r) => r.url().includes("/91/prescripcion/"));
    liberar();
    await (await respuesta).finished();
    await page.evaluate(() => new Promise(requestAnimationFrame));
    expect(descargas).toBe(0);
    expect(peticiones).toBe(1);
  } finally { liberar(); await page.unrouteAll({ behavior: "wait" }); }
});

test("anulación conserva el contrato institucional anterior sin datos de prescripción", async ({ page }) => {
  const { escrituras } = await escenario(page, { hospital: true, solicitud: { puede_resolver: false, puede_anular: true } });
  await page.goto("/casos/41");
  await page.getByRole("button", { name: "Ver solicitud 91", exact: true }).click();
  await page.getByRole("button", { name: "Anular solicitud", exact: true }).click();
  await page.getByLabel("Motivo de anulación", { exact: true }).fill("Anulación ficticia anterior");
  await page.getByRole("button", { name: "Confirmar anulación", exact: true }).click();
  await expect(page.getByText(/Solicitud actualizada/)).toBeVisible();
  expect(escrituras).toEqual([{ path: "/autorizaciones-cobertura/91/anular/", params: { institucion: "2" },
    body: { revision: 1, motivo: "Anulación ficticia anterior", clave: expect.any(String) } }]);
});

test("plazo vencido: la fila dice «Ver» y el modal explica por qué no se resuelve", async ({ page }) => {
  await escenario(page, { solicitud: { puede_resolver: false, motivo_sin_acciones: "plazo_vencido", plazo_respuesta: "2020-01-02T15:30:00Z" } });
  await page.goto("/financiadores/autorizaciones");
  await expect(filaSolicitud(page).getByText("Vencida", { exact: true })).toBeVisible();
  await expect(filaSolicitud(page).getByRole("button", { name: "Resolver", exact: true })).toHaveCount(0);
  await filaSolicitud(page).getByRole("button", { name: "Ver", exact: true }).click();
  const dialogo = page.getByRole("dialog");
  await expect(dialogo).toContainText("El plazo de respuesta venció el");
  await expect(dialogo).toContainText("la solicitud no puede resolverse.");
  await expect(dialogo.getByText("Vencida", { exact: true })).toBeVisible();
  await expect(dialogo.getByRole("button", { name: "Resolver solicitud", exact: true })).toHaveCount(0);
});

test("las pestañas muestran contadores y la fila resoluble dice «Resolver»", async ({ page }) => {
  await escenario(page);
  await page.goto("/financiadores/autorizaciones");
  const pestañas = page.getByRole("tablist");
  await expect(pestañas.getByRole("tab", { name: "Pendientes 3" })).toHaveAttribute("aria-selected", "true");
  await expect(pestañas.getByRole("tab", { name: "Observadas 1" })).toBeVisible();
  await expect(pestañas.getByRole("tab", { name: "Resueltas 5" })).toBeVisible();
  await expect(pestañas.getByRole("tab", { name: "Todas 9" })).toBeVisible();
  await expect(filaSolicitud(page).getByRole("button", { name: "Resolver", exact: true })).toBeVisible();
  await expect(filaSolicitud(page).getByText(/A tiempo|Vence hoy|Vencida/)).toBeVisible();
  await pestañas.getByRole("tab", { name: "Observadas 1" }).click();
  await expect(page).toHaveURL(/estado=observada/);
});

test("los filtros se aplican al cambiar, sin botón, con chips y «Limpiar todo»", async ({ page }) => {
  const { lecturas } = await escenario(page);
  await page.goto("/financiadores/autorizaciones?financiador=21");
  await expect(page.getByRole("button", { name: "Aplicar filtros" })).toHaveCount(0);
  await elegirOpcion(page.getByRole("combobox", { name: "Urgencia", exact: true }), "true");
  await expect(page).toHaveURL(/urgente=true/);
  await expect(page.getByRole("button", { name: "Quitar filtro Urgentes" })).toBeVisible();
  await page.getByRole("searchbox", { name: "Buscar afiliado o referencia" }).fill("Persona");
  await expect(page).toHaveURL(/search=Persona/);
  const lista = lecturas.filter((r) => r.path === "/autorizaciones-cobertura/").at(-1).params;
  expect(lista).toMatchObject({ urgente: "true", search: "Persona" });
  const conteos = lecturas.filter((r) => r.path === "/autorizaciones-cobertura/conteos/").at(-1).params;
  expect(conteos).toMatchObject({ urgente: "true", search: "Persona" });
  expect(conteos.estado).toBeUndefined();
  await page.getByRole("button", { name: "Limpiar todo" }).click();
  await expect(page).not.toHaveURL(/urgente=|search=/);
});

test("tras resolver avanza a la siguiente solicitud resoluble de la bandeja", async ({ page }) => {
  await escenario(page, { siguiente: true });
  await abrirResolucion(page);
  await elegirOpcion(page.getByRole("combobox", { name: "Decisión", exact: true }), "rechazar");
  await page.getByLabel("Motivo de la decisión", { exact: true }).fill("No corresponde");
  await page.getByRole("button", { name: "Registrar decisión" }).click();
  await expect(page.getByRole("dialog", { name: "Solicitud de autorización 93" })).toBeVisible();
  await expect(page.getByRole("status").filter({ hasText: "Solicitud actualizada" })).toBeVisible();
});

test("Auditoría indica recupero y matrícula al aprobar una compra de medicamento", async ({ page }) => {
  const { escrituras } = await escenario(page, { solicitud: {
    tipo_producto_compra: "medicamento", puede_preparar_compra: true,
  } });
  await page.goto("/financiadores/autorizaciones?financiador=21");
  await revisar(page).click();
  await page.getByRole("button", { name: "Resolver solicitud", exact: true }).click();
  await elegirOpcion(page.getByRole("combobox", { name: "Decisión", exact: true }), "aprobar");
  await page.getByLabel("Motivo de la decisión").fill("Validado por Auditoría");
  await page.getByLabel("Evidencia de la decisión").fill("Orden ficticia verificada");
  await page.getByLabel("Válida desde").fill("2027-01-01");
  await page.getByLabel("Válida hasta").fill("2027-03-31");
  await page.getByLabel("Droga", { exact: true }).fill("Droga ficticia");
  await page.getByLabel("Nombre comercial").fill("Medicamento ficticio");
  await page.getByLabel("CUIR de la receta electrónica").fill("CUIR-FICTICIO");
  await page.getByLabel("Matrícula del prescriptor").fill("1234");
  const registrar = page.getByRole("button", { name: "Registrar decisión" });
  await expect(registrar).toBeDisabled();
  await elegirOpcion(page.getByRole("combobox", { name: "¿Tiene recupero SURGE?" }), "si");
  await page.getByLabel("Resolución aplicada").fill("Resolución ficticia");
  await registrar.click();
  await expect.poll(() => escrituras.find((e) => e.path.endsWith("/resolver/"))?.body.compra).toMatchObject({
    tipo_producto: "medicamento", droga: "Droga ficticia", nombre_comercial: "Medicamento ficticio",
    tiene_recupero: true, cuir: "CUIR-FICTICIO", matricula_numero: "1234",
  });
});
