// <ostel-dial>: indicador de dial (carga y avance) del design system OSTEL.
// Origen: kit OSTEL 2026-12-05. Cambios respecto del kit:
//  - Es un módulo ES: no se registra al importarlo; hay que llamar a `registrarOstelDial()`
//    (idempotente), así el build base de Plexo no define el elemento.
//  - La geometría salió a `puntosDial()`, función pura que se prueba sin DOM.
//  - El `label` ya no se interpola como HTML (el kit lo hacía y permitía inyección):
//    el SVG se arma con números y el texto va por `textContent` / `setAttribute`.
// Atributos: size (24|40|56, por defecto 40), mode ("loading"|"progress"), value, max (5), label.
// Accesibilidad: role="status" en carga; role="progressbar" con aria-values en avance.

/**
 * Puntos del dial: 10 equidistantes con apertura a la derecha, del 1 al 0.
 * Radio de centros R = S / 2,312; diámetro del punto = 0,312·R.
 */
export function puntosDial(size, mode, value, max) {
  const S = size;
  const R = S / 2.312;
  const d = 0.312 * R;
  const c = S / 2;
  const tope = Math.max(0, max);
  const valor = Math.max(0, Math.min(tope, value));
  const on = mode === "progress" && tope > 0 ? Math.round((valor / tope) * 10) : 0;
  return Array.from({ length: 10 }, (_, i) => {
    const a = ((58 + i * (244 / 9)) * Math.PI) / 180; // 1 arriba a la derecha … 0 abajo a la derecha
    return { cx: c + R * Math.cos(a), cy: c - R * Math.sin(a), r: d / 2, on: i < on };
  });
}

function entero(valor, porDefecto) {
  const n = parseInt(valor ?? "", 10);
  return Number.isFinite(n) ? n : porDefecto;
}

export function registrarOstelDial() {
  if (typeof customElements === "undefined" || customElements.get("ostel-dial")) return;

  class OstelDial extends HTMLElement {
    static get observedAttributes() {
      return ["size", "mode", "value", "max", "label"];
    }
    connectedCallback() {
      this.render();
    }
    attributeChangedCallback() {
      if (this.isConnected) this.render();
    }
    render() {
      const S = entero(this.getAttribute("size"), 40);
      const mode = this.getAttribute("mode") === "progress" ? "progress" : "loading";
      const max = entero(this.getAttribute("max"), 5);
      const value = Math.max(0, Math.min(max, entero(this.getAttribute("value"), 0)));
      const label = this.getAttribute("label") || "";
      const circulos = puntosDial(S, mode, value, max)
        .map((p, i) => `<circle class="${p.on ? "on" : ""}" style="--i:${i}" cx="${p.cx.toFixed(2)}" cy="${p.cy.toFixed(2)}" r="${p.r.toFixed(2)}"/>`)
        .join("");
      // Solo números en el HTML; el texto del usuario se asigna aparte.
      this.innerHTML = `<span class="ostel-dial ostel-dial--${mode}"><svg width="${S}" height="${S}" viewBox="0 0 ${S} ${S}" aria-hidden="true" focusable="false">${circulos}</svg><span class="ostel-dial__texto"></span></span>`;
      const raiz = this.firstElementChild;
      raiz.querySelector(".ostel-dial__texto").textContent = label;
      if (mode === "progress") {
        raiz.setAttribute("role", "progressbar");
        raiz.setAttribute("aria-valuemin", "0");
        raiz.setAttribute("aria-valuemax", String(max));
        raiz.setAttribute("aria-valuenow", String(value));
        raiz.setAttribute("aria-label", label);
      } else {
        raiz.setAttribute("role", "status");
        raiz.setAttribute("aria-live", "polite");
      }
    }
  }
  customElements.define("ostel-dial", OstelDial);
}
