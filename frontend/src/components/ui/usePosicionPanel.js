import { useLayoutEffect, useState } from "react";

/**
 * Posición `fixed` de un panel flotante bajo su campo (o encima si abajo no hay
 * lugar). Lo comparten `SelectorBuscable` y `Select`: el panel vive en un portal
 * a `document.body`, así que se recalcula al hacer scroll o cambiar el tamaño.
 *
 * `expandir`: el panel puede ser más ancho que el campo (nunca más angosto).
 * Devuelve `null` mientras no se pudo medir o el campo quedó fuera de pantalla.
 */
export function usePosicionPanel({ abierto, deshabilitado = false, campo, panel, expandir = false }) {
  const [posicion, setPosicion] = useState(null);
  useLayoutEffect(() => {
    if (!abierto || deshabilitado) { setPosicion(null); return undefined; }
    const ubicar = () => {
      const caja = campo.current?.getBoundingClientRect();
      if (!caja || caja.bottom < 0 || caja.top > window.innerHeight) { setPosicion(null); return; }
      const abajo = window.innerHeight - caja.bottom - 12;
      const arriba = caja.top - 12;
      const altura = Math.min(panel.current?.scrollHeight || 240, 300);
      const invertir = abajo < altura && arriba > abajo;
      const maxHeight = Math.max(0, Math.min(300, invertir ? arriba : abajo));
      const maxAncho = window.innerWidth - 16;
      const base = Math.min(caja.width, maxAncho);
      const ancho = expandir ? Math.min(Math.max(base, panel.current?.offsetWidth || 0), maxAncho) : base;
      const nueva = {
        left: Math.max(8, Math.min(caja.left, window.innerWidth - ancho - 8)),
        maxHeight,
        top: invertir ? caja.top - Math.min(altura, maxHeight) - 4 : caja.bottom + 4,
        ...(expandir ? { minWidth: base, width: "max-content", maxWidth: Math.min(maxAncho, 448) } : { width: ancho }),
      };
      setPosicion((anterior) => anterior && Object.keys(nueva).every((k) => anterior[k] === nueva[k]) && Object.keys(anterior).length === Object.keys(nueva).length ? anterior : nueva);
    };
    ubicar();
    const observador = new ResizeObserver(ubicar);
    if (campo.current) observador.observe(campo.current);
    if (panel.current) observador.observe(panel.current);
    window.addEventListener("resize", ubicar);
    window.addEventListener("scroll", ubicar, true);
    return () => { observador.disconnect(); window.removeEventListener("resize", ubicar); window.removeEventListener("scroll", ubicar, true); };
  }, [abierto, deshabilitado, expandir, campo, panel]);
  return posicion;
}
