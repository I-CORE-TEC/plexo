import { test, expect } from "@playwright/test";
import { elegirOpcion } from "./helpers/combobox";

async function abrirApelacion(page, { rechazo = false, item = false } = {}) {
  const entidad = { id: 21, rol: "operador", nombre: "Mutual de prueba", perfil_surge: "medico", audita_surge: true };
  const pedido = { clave: "sesiones", nombre: "Sesiones", pedido: "12" };
  const cantidades = rechazo ? {} : {
    campos_auditoria: { campo_valido: "Sí" },
    ...(item ? { items: [{ clave: "otro", pedido: "6", autorizado: "6" },
      { ...pedido, autorizado: "5.0000", motivo: "Indicación parcial" }] } : { pedido: "12", autorizado: "5.0000" }),
  };
  const datos = {
    id: 7, numero: "SUR-7", prestacion: "Terapia de prueba", estado: "apelacion", estado_etiqueta: "En apelación",
    afiliado: "Afiliado de prueba", numero_afiliado: "A-7", version: 1, plazo_auditoria: "2026-12-30T12:00:00Z",
    cantidad_pedida: item ? null : "12", items_pedidos: item ? [pedido] : [],
    respuestas: [], adjuntos: [], avisos: [], alertas: [],
    tope: { autorizado: "0", pedido: item ? "18" : "12", limite: 30, periodo: "2026", superado: false },
    campos_auditoria: [{ nombre: "campo_valido", etiqueta: "¿Documentación completa?", tipo: "seleccion", opciones: ["Sí", "No"] }],
    historial: [
      { id: 1, accion: rechazo ? "rechazar" : "autorizar_parcial", motivo: "Decisión inicial", cantidades },
      { id: 2, accion: "apelar", motivo: "Nuevo informe", cantidades: { item_apelado: item ? pedido.clave : "__prestacion__" },
        adjuntos: [{ id: 10, nombre: "informe.pdf" }] },
    ],
  };
  const lista = results => ({ count: results.length, results });
  await page.addInitScript(() => sessionStorage.setItem("salud.access", "prueba-local"));
  await page.route("**/api/**", route => {
    const path = new URL(route.request().url()).pathname;
    if (!path.startsWith("/api/")) return route.continue();
    const respuestas = {
      "/api/usuarios/me/": { id: 9, email: "demo@example.test", financiadores: [entidad], roles_por_institucion: {}, capacidades_por_institucion: {} },
      "/api/financiadores/": lista([entidad]),
      "/api/surge/auditoria/21/solicitudes/": lista([datos]),
      "/api/surge/auditoria/21/solicitudes/7/": datos,
      "/api/surge/auditoria/21/solicitudes/7/decision/": { volver_a_bandeja: true, numero: "SUR-7" },
    };
    return route.fulfill({ json: respuestas[path] ?? lista([]) });
  });
  await page.goto("/financiadores/auditoria-surge?financiador=21");
  await page.getByRole("button", { name: "Abrir SUR-7" }).click();
  const resumen = page.getByRole("region", { name: "Revisión de la apelación" });
  await expect(resumen).toContainText("Nuevo informe");
  await expect(resumen).toContainText("informe.pdf");
  return resumen;
}

test("SURGE · la apelación precarga la decisión y conserva las respuestas anteriores", async ({ page }) => {
  const resumen = await abrirApelacion(page);
  const cantidad = page.getByLabel("Cantidad autorizada", { exact: true });
  await expect(cantidad).toHaveValue("5");
  const pregunta = page.getByLabel("¿Documentación completa?");
  await expect(pregunta).toHaveAttribute("data-value", "Sí");
  await expect(page.getByLabel("Motivo de la decisión")).toHaveValue("");
  await cantidad.fill("8");
  await elegirOpcion(pregunta, "No");
  await expect(resumen.locator("dl").first().locator("dd")).toHaveText(["12", "5", "7"]);
  await expect(resumen).toContainText("Sí");
  await page.getByLabel("Motivo de la decisión").fill("Actualización de prueba");
  const envio = page.waitForRequest(r => r.url().endsWith("/decision/"));
  await page.getByRole("button", { name: "Registrar decisión" }).click();
  expect((await envio).postDataJSON()).toMatchObject({ cantidad: "8", respuestas: { campo_valido: "No" } });
});

test("SURGE · recupera solo la cantidad del ítem apelado", async ({ page }) => {
  const resumen = await abrirApelacion(page, { item: true });
  await expect(resumen).toContainText("Indicación parcial");
  await expect(page.getByLabel("Cantidad autorizada de Sesiones")).toHaveValue("5");
});

test("SURGE · el rechazo previo no propone autorizar el total", async ({ page }) => {
  const resumen = await abrirApelacion(page, { rechazo: true });
  await expect(resumen).toContainText("Rechazo anterior");
  await expect(page.getByLabel("Cantidad autorizada", { exact: true })).toHaveValue("");
});
