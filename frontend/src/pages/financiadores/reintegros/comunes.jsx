import { useEffect, useRef } from "react";

import { errorFinanciador } from "@/api/financiadores";
import { Card } from "@/components/ui";
import { erroresDeCampo } from "./reintegros";

export const CONFLICTO = "Otra persona actualizó el trámite. Recargamos la ficha; lo que escribiste sigue acá. Revisalo y volvé a enviarlo.";
export const YA_NO = "Ya no podés hacer esta acción en el paso actual del trámite. Copiá lo que escribiste si lo necesitás.";

export function Alerta({ children, tono = "error", className = "" }) {
  const clases = { error: "bg-badge-error-bg text-badge-error-fg", amber: "bg-badge-amber-bg text-badge-amber-fg", green: "bg-badge-green-bg text-badge-green-fg", info: "bg-badge-info-bg text-badge-info-fg" };
  return <div role={tono === "error" ? "alert" : "status"} className={`rounded-md p-3 text-sm ${clases[tono]} ${className}`}>{children}</div>;
}

/** Error de una acción. Lo que ya se muestra junto a un campo (`campos`) no se repite. */
export function Fallo({ fallo, accion, campos = [] }) {
  if (!fallo || ![accion].flat().includes(fallo.accion)) return null;
  if (fallo.error.status === 409) return <Alerta>{CONFLICTO}</Alerta>;
  const porCampo = erroresDeCampo(fallo.error);
  const claves = Object.keys(porCampo);
  if (claves.length && claves.every((c) => campos.includes(c))) return <Alerta>Revisá los campos marcados.</Alerta>;
  return <Alerta>{claves.length ? Object.values(porCampo).join(" ") : errorFinanciador(fallo.error)}</Alerta>;
}

/** Lleva el foco al primer campo con error cuando aparecen errores nuevos. */
export function useFocoEnError(errores) {
  const ref = useRef(null);
  const previos = useRef({});
  const firma = JSON.stringify(errores);
  // Sólo cuando aparece un error nuevo: corregir uno no debe llevar el foco a otro campo.
  useEffect(() => {
    const actuales = JSON.parse(firma);
    const hayNuevo = Object.keys(actuales).some((campo) => previos.current[campo] !== actuales[campo]);
    previos.current = actuales;
    if (hayNuevo) ref.current?.querySelector('[aria-invalid="true"]')?.focus();
  }, [firma]);
  return ref;
}

export function Seccion({ id, titulo, children }) {
  return <Card><section aria-labelledby={id} className="space-y-3 p-4">
    <h2 id={id} className="text-lg font-bold">{titulo}</h2>
    {children}
  </section></Card>;
}

export function Datos({ filas }) {
  return <dl className="grid gap-3 text-sm sm:grid-cols-2">
    {filas.map(([etiqueta, valor]) => <div key={etiqueta}><dt className="text-texto-debil">{etiqueta}</dt>
      <dd className="mt-0.5 break-words font-semibold">{valor || "—"}</dd></div>)}
  </dl>;
}
