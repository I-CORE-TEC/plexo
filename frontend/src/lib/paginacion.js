import { plural } from "./format.js";

// Cálculos puros de la paginación compartida (components/ui/paginacion.jsx).
export function totalPaginas({ total, tamanio }) {
  return Math.max(1, Math.ceil((total || 0) / Math.max(1, tamanio || 1)));
}

export function rangoPagina({ pagina, tamanio, total }) {
  if (!total) return { desde: 0, hasta: 0 };
  const desde = (pagina - 1) * tamanio + 1;
  return { desde, hasta: Math.min(total, pagina * tamanio) };
}

/**
 * «Mostrando 26–50 de 60 afiliados». El conteo se muestra siempre, también sin
 * resultados o con una sola página. `etiqueta` es [singular, plural].
 */
export function textoConteo({ pagina, tamanio, total, etiqueta = ["resultado", "resultados"] }) {
  const { desde, hasta } = rangoPagina({ pagina, tamanio, total });
  const rango = desde === hasta ? `${desde}` : `${desde}–${hasta}`;
  const [singular, plur] = etiqueta;
  return `Mostrando ${rango} de ${plural(total || 0, singular, plur)}`;
}
