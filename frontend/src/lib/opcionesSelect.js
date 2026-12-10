// Lógica pura del `Select` buscable: convierte los hijos <option>/<optgroup> en
// una lista de grupos y filtra sin distinguir mayúsculas ni acentos.
import { Children, Fragment, isValidElement } from "react";

/** Minúsculas, sin acentos y sin espacios en los bordes. */
export function normalizar(texto) {
  return String(texto ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
}

/** Texto plano de un nodo React (lo que el <option> nativo mostraría). */
function textoDe(nodo) {
  if (nodo == null || typeof nodo === "boolean") return "";
  if (typeof nodo === "string" || typeof nodo === "number") return String(nodo);
  if (Array.isArray(nodo)) return nodo.map(textoDe).join("");
  if (isValidElement(nodo)) return textoDe(nodo.props.children);
  return "";
}

function opcionDe(elemento) {
  const label = textoDe(elemento.props.children);
  const value = elemento.props.value == null ? label : String(elemento.props.value);
  return { value, label, disabled: Boolean(elemento.props.disabled) };
}

/**
 * Devuelve `[{ etiqueta: string|null, disabled, opciones: [{ value, label, disabled }] }]`.
 * Las opciones sueltas consecutivas comparten un grupo con `etiqueta: null`.
 */
export function aplanarOpciones(hijos) {
  const grupos = [];
  const sueltas = () => {
    const ultimo = grupos[grupos.length - 1];
    if (ultimo && ultimo.etiqueta === null) return ultimo;
    const nuevo = { etiqueta: null, disabled: false, opciones: [] };
    grupos.push(nuevo);
    return nuevo;
  };
  const recorrer = (nodos) => {
    Children.forEach(nodos, (nodo) => {
      if (!isValidElement(nodo)) return;
      if (nodo.type === Fragment) { recorrer(nodo.props.children); return; }
      if (nodo.type === "option") { sueltas().opciones.push(opcionDe(nodo)); return; }
      if (nodo.type === "optgroup") {
        const grupoDeshabilitado = Boolean(nodo.props.disabled);
        const opciones = [];
        Children.forEach(nodo.props.children, (hijo) => {
          if (isValidElement(hijo) && hijo.type === "option") {
            const op = opcionDe(hijo);
            opciones.push(grupoDeshabilitado ? { ...op, disabled: true } : op);
          }
        });
        grupos.push({ etiqueta: String(nodo.props.label ?? ""), disabled: grupoDeshabilitado, opciones });
      }
    });
  };
  recorrer(hijos);
  return grupos;
}

export function opcionesPlanas(grupos) {
  return grupos.flatMap((g) => g.opciones);
}

/** Conserva solo las opciones cuya etiqueta contiene la consulta; sin consulta devuelve todo. */
export function filtrarGrupos(grupos, consulta) {
  const q = normalizar(consulta);
  if (!q) return grupos;
  return grupos
    .map((g) => ({ ...g, opciones: g.opciones.filter((o) => normalizar(o.label).includes(q)) }))
    .filter((g) => g.opciones.length > 0);
}

/** Etiqueta de la opción con ese valor, o "" si no existe. */
export function etiquetaDe(grupos, valor) {
  if (valor == null) return "";
  const v = String(valor);
  return opcionesPlanas(grupos).find((o) => o.value === v)?.label ?? "";
}
