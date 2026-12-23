import { Badge } from "@/components/ui";
import { NOTA_ADVERTENCIAS, etiquetaNivel } from "./validacionesSolicitud.js";

const ICONOS = { ok: "✓", advertencia: "!", error: "✕", info: "i" };
const TONOS = { ok: "green", advertencia: "amber", error: "error", info: "gray" };
const fecha = (valor) => valor ? String(valor).slice(0, 10).split("-").reverse().join("/") : "—";

function Lista({ titulo, filas }) {
  if (!filas?.length) return null;
  return <div>
    <h4 className="font-semibold">{titulo}</h4>
    <ul className="mt-2 space-y-1.5">{filas.map((x) => <li key={x.clave} className="flex items-start gap-2">
      <span aria-hidden="true" className="mt-0.5 inline-flex size-5 shrink-0 items-center justify-center rounded-full bg-superficie text-xs font-bold">{ICONOS[x.nivel] || ICONOS.info}</span>
      <span className="min-w-0 break-words"><Badge tone={TONOS[x.nivel] || "gray"}>{etiquetaNivel(x.nivel)}</Badge> <span>{x.texto}</span></span>
    </li>)}</ul>
  </div>;
}

/** Validaciones evaluadas a la fecha de solicitud (#386). No renderiza nada si el servidor no las envía. */
export default function ValidacionesSolicitud({ validaciones: v, solicitudId }) {
  if (!v) return null;
  const titulo = `validaciones-${solicitudId}`;
  return <section aria-labelledby={titulo} className="space-y-3 rounded-md bg-superficie-2 p-3 text-sm">
    <div className="flex flex-wrap items-center gap-2">
      <h3 id={titulo} className="font-semibold">Validaciones a la fecha de solicitud · {fecha(v.fecha_solicitud)}</h3>
      {v.en_tramite && <Badge tone="amber">En trámite</Badge>}
    </div>
    <Lista titulo="Validaciones" filas={v.items} />
    <Lista titulo="Documentación" filas={v.documentacion} />
    <p className="text-texto-debil">{NOTA_ADVERTENCIAS}</p>
  </section>;
}
