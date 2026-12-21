// Lógica pura de «Autorizaciones emitidas» (#387, consulta para Liquidaciones).
export function consultaEmitidas({ financiador, search = "", desde = "", hasta = "", page = 1, pageSize = 10 }) {
  const q = new URLSearchParams({ financiador: String(financiador), page: String(page), page_size: String(pageSize) });
  if (String(search).trim()) q.set("search", String(search).trim());
  if (desde) q.set("desde", desde);
  if (hasta) q.set("hasta", hasta);
  return q;
}

export const textoPrestaciones = (prestaciones) => (prestaciones || []).map((p) => `${p.codigo} · ${p.nombre} × ${p.cantidad}`);

const dia = (valor) => String(valor).slice(0, 10).split("-").reverse().join("/");
export const textoVigencia = (desde, hasta) => desde && hasta ? `${dia(desde)} al ${dia(hasta)}` : "—";
