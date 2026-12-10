import { expect } from "@playwright/test";

/**
 * Helpers para los desplegables buscables (`Select` de ui.jsx).
 *
 * Contrato DOM: un `<input role="combobox">` con `data-value`, `aria-expanded` y
 * `aria-controls` apuntando a un `role="listbox"` (en un portal) cuyas opciones son
 * `role="option"` con `data-value`. Los helpers también aceptan un `<select>` nativo,
 * así un spec no se rompe si alguna pantalla todavía lo usa.
 */

const esNativo = async (locator) => (await locator.evaluate((el) => el.tagName)) === "SELECT";

/** Abre la lista y devuelve el locator del listbox. */
async function abrirLista(locator) {
  const entrada = locator.first();
  if ((await entrada.getAttribute("aria-expanded")) !== "true") await entrada.click();
  await expect(entrada).toHaveAttribute("aria-expanded", "true");
  const id = await entrada.getAttribute("aria-controls");
  if (!id) throw new Error("El combobox no expone aria-controls: no se puede ubicar su lista.");
  const lista = locator.page().locator(`[id="${id}"]`);
  await expect(lista).toBeVisible();
  return lista;
}

/** Lee las opciones visibles de la lista abierta. */
const leerOpciones = (lista) =>
  lista.getByRole("option").evaluateAll((nodos) =>
    nodos.map((o) => ({
      value: o.getAttribute("data-value") ?? "",
      label: (o.textContent ?? "").trim(),
      disabled: o.getAttribute("aria-disabled") === "true",
    })),
  );

/**
 * Elige una opción, con la misma firma que `locator.selectOption`.
 * `opcion`: string (valor, o nombre exacto si no hay valor igual), `{ label }`, `{ value }` o `{ index }`.
 */
export async function elegirOpcion(locator, opcion) {
  if (await esNativo(locator)) return locator.selectOption(opcion);

  const entrada = locator.first();
  const lista = await abrirLista(locator);
  const opciones = await leerOpciones(lista);

  let indice = -1;
  if (typeof opcion === "string") {
    indice = opciones.findIndex((o) => o.value === opcion);
    if (indice < 0) indice = opciones.findIndex((o) => o.label === opcion);
  } else if (opcion && typeof opcion === "object") {
    if (opcion.value !== undefined) indice = opciones.findIndex((o) => o.value === opcion.value);
    else if (opcion.label !== undefined) indice = opciones.findIndex((o) => o.label === opcion.label);
    else if (opcion.index !== undefined) indice = opcion.index < opciones.length ? opcion.index : -1;
  }
  if (indice < 0) {
    await entrada.press("Escape");
    const disponibles = opciones.map((o) => `${JSON.stringify(o.value)} (${o.label})`).join(", ");
    throw new Error(`elegirOpcion: no hay una opción para ${JSON.stringify(opcion)}. Disponibles: ${disponibles || "ninguna"}.`);
  }

  const elegida = opciones[indice];
  await lista.getByRole("option").nth(indice).click();
  await expect(entrada).toHaveAttribute("data-value", elegida.value);
  await expect(entrada).toHaveAttribute("aria-expanded", "false");
  return [elegida.value];
}

/** Valor actual: `data-value` del combobox o `inputValue()` del select nativo. */
export async function valorDe(locator) {
  if (await esNativo(locator)) return locator.inputValue();
  return (await locator.first().getAttribute("data-value")) ?? "";
}

/** Abre la lista, devuelve `[{ value, label, disabled }]` y la cierra con Escape. */
export async function opcionesDe(locator) {
  if (await esNativo(locator)) {
    return locator.locator("option").evaluateAll((nodos) =>
      nodos.map((o) => ({ value: o.value, label: (o.textContent ?? "").trim(), disabled: o.disabled })),
    );
  }
  const lista = await abrirLista(locator);
  const opciones = await leerOpciones(lista);
  await locator.first().press("Escape");
  await expect(locator.first()).toHaveAttribute("aria-expanded", "false");
  return opciones;
}

/** Aserción con reintentos sobre el valor del combobox. */
export const expectValor = (locator, valor) => expect(locator).toHaveAttribute("data-value", valor);
