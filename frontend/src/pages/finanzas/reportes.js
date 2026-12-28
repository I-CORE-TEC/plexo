import { importeARS } from "@/api/finanzas";

// Orden visual compartido por las barras y sus referencias impresas.
// Los importes exactos siguen siendo las cadenas recibidas del servidor.
export const gruposComparados = (grupos) => [...grupos]
  .sort((a, b) => Number(b.actual?.aprobados || 0) - Number(a.actual?.aprobados || 0))
  .slice(0, 8);

// Desgloses de dinero que comparten la pantalla y el PDF.
export const DESGLOSES_DINERO = { cobrar: "Cobros por financiador", pagar: "Pagos por concepto", contraparte: "Pagos por contraparte" };

// Un importe nulo sólo ocurre mientras se recalcula el reparto: no es cero.
export const importeInforme = (valor) => valor == null ? "Actualización pendiente" : importeARS(valor);
