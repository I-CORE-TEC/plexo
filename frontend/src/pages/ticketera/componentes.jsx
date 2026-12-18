import { useRef, useState } from "react";
import { descargarAdjunto } from "@/api/ticketera";
import { mensajeError } from "@/api/client";
import { Button, Field, Input } from "@/components/ui";
import { Icon } from "@/components/icons";
import { tamanoLegible } from "./logicaTicketera";

// Mensaje de error neutro: la mesa de entradas sirve a financiadores e instituciones.
export const errorTicketera = (error) => mensajeError(error, "No se pudo completar la operación. Podés volver a intentarlo.");

export function ErrorTicketera({ error, reintentar, className = "" }) {
  return <div role="alert" className={`rounded-md border border-borde bg-badge-error-bg p-4 text-badge-error-fg ${className}`}>
    <p>{errorTicketera(error)}</p>
    {reintentar && <Button className="mt-3" size="sm" variant="secondary" onClick={reintentar}>Reintentar</Button>}
  </div>;
}

/** Adjunto descargable: pasa siempre por la API con la sesión, nunca por un href directo. */
export function BotonAdjunto({ adjunto }) {
  const [descargando, setDescargando] = useState(false);
  const [error, setError] = useState(null);
  async function descargar() {
    setDescargando(true);
    setError(null);
    try { await descargarAdjunto(adjunto); } catch (e) { setError(e); } finally { setDescargando(false); }
  }
  return <span className="inline-flex flex-col items-start">
    <Button type="button" size="sm" variant="secondary" disabled={descargando} onClick={descargar} className="max-w-full">
      <Icon name="fileText" size={14} />
      <span className="truncate">{adjunto.nombre}</span>
      <span className="text-texto-debil">({tamanoLegible(adjunto.tamano)})</span>
    </Button>
    {error && <span role="alert" className="mt-1 text-sm text-badge-error-fg">{errorTicketera(error)}</span>}
  </span>;
}

export function ListaAdjuntos({ adjuntos }) {
  if (!adjuntos?.length) return null;
  return <ul className="mt-2 flex flex-wrap gap-2" aria-label="Adjuntos">{adjuntos.map((a) => <li key={a.id} className="min-w-0 max-w-full"><BotonAdjunto adjunto={a} /></li>)}</ul>;
}

/** Elige archivos, los lista con «Quitar» y muestra los errores de validación. */
export function SelectorArchivos({ label = "Adjuntos", archivos, onChange, config, errores = [] }) {
  const ref = useRef(null);
  const accept = (config?.extensiones || []).map((e) => `.${String(e).replace(/^\./, "")}`).join(",") || undefined;
  function elegir(e) {
    const nuevos = [...e.target.files];
    e.target.value = "";
    if (nuevos.length) onChange([...archivos, ...nuevos]);
  }
  const limites = [config?.max_por_envio && `hasta ${config.max_por_envio} archivos`, config?.max_bytes && `${tamanoLegible(config.max_bytes)} cada uno`, config?.extensiones?.length && config.extensiones.map((x) => String(x).toUpperCase()).join(", ")].filter(Boolean);
  return <div className="space-y-2">
    <Field label={label}><Input ref={ref} type="file" multiple accept={accept} onChange={elegir} /></Field>
    {limites.length > 0 && <p className="text-sm text-texto-tenue">Podés adjuntar {limites.join(" · ")}.</p>}
    {archivos.length > 0 && <ul className="space-y-1">{archivos.map((archivo, i) => <li key={`${archivo.name}-${i}`} className="flex items-center justify-between gap-2 rounded-md border border-borde bg-superficie-2 px-3 py-1.5 text-sm">
      <span className="min-w-0 truncate">{archivo.name} <span className="text-texto-debil">({tamanoLegible(archivo.size)})</span></span>
      <Button type="button" size="sm" variant="ghost" aria-label={`Quitar ${archivo.name}`} onClick={() => onChange(archivos.filter((_, j) => j !== i))}>Quitar</Button>
    </li>)}</ul>}
    {errores.length > 0 && <ul role="alert" className="space-y-1 text-sm text-badge-error-fg">{errores.map((m) => <li key={m}>{m}</li>)}</ul>}
  </div>;
}
