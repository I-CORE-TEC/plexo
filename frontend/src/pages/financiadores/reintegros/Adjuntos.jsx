import { useEffect, useRef, useState } from "react";

import { api } from "@/api/client";
import { errorFinanciador } from "@/api/financiadores";
import { Badge, Button, Modal, Spinner } from "@/components/ui";
import { fechaHora } from "@/lib/format";
import { Alerta, Seccion } from "./comunes";

const SE_VEN = ["application/pdf", "image/jpeg", "image/png", "image/webp"];

function Control({ legible }) {
  if (legible === null) return <Badge tone="amber">Sin controlar</Badge>;
  return legible ? <Badge tone="green">Se lee bien</Badge> : <Badge tone="error">No se lee</Badge>;
}

export default function Adjuntos({ ficha, ruta, onFicha }) {
  const [vista, setVista] = useState(null);
  const [ocupado, setOcupado] = useState("");
  const [error, setError] = useState(null);
  const enVuelo = useRef(false);
  const montado = useRef(true);
  useEffect(() => { montado.current = true; return () => { montado.current = false; }; }, []);
  useEffect(() => () => { if (vista) URL.revokeObjectURL(vista.url); }, [vista]);

  async function hacer(clave, operacion) {
    if (enVuelo.current) return;
    enVuelo.current = true; setOcupado(clave); setError(null);
    try { await operacion(); }
    catch (e) { if (montado.current) setError(e); }
    finally { enVuelo.current = false; if (montado.current) setOcupado(""); }
  }
  const rutaDe = (a) => `${ruta}adjuntos/${a.id}/`;
  const ver = (a) => hacer(`ver-${a.id}`, async () => {
    const blob = await api.blob(rutaDe(a));
    if (!montado.current) return;
    setVista({ url: URL.createObjectURL(new Blob([blob], { type: a.content_type })), adjunto: a });
  });
  const descargar = (a) => hacer(`bajar-${a.id}`, () => api.download(rutaDe(a), a.nombre, () => montado.current));
  const controlar = (a, legible) => hacer(`control-${a.id}`, async () => onFicha(await api.post(`${rutaDe(a)}control/`, { legible })));

  const fila = (a) => <li key={a.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-division py-3 first:border-0">
    <div className="min-w-0 flex-1 basis-48">
      <p className="font-semibold">{a.documento}</p>
      <p className="break-all text-texto-debil">{a.nombre}</p>
      {a.controlado_por && <p className="text-xs text-texto-debil">Controlado por {a.controlado_por} · {fechaHora(a.controlado_en)}</p>}
    </div>
    <Control legible={a.legible} />
    {a.puede_ver ? <div className="flex flex-wrap gap-2">
      {SE_VEN.includes(a.content_type) && <Button type="button" size="sm" variant="secondary" disabled={Boolean(ocupado)} aria-label={`Ver ${a.documento}: ${a.nombre}`} onClick={() => ver(a)}>Ver</Button>}
      <Button type="button" size="sm" variant="ghost" disabled={Boolean(ocupado)} aria-label={`Descargar ${a.documento}: ${a.nombre}`} onClick={() => descargar(a)}>Descargar</Button>
    </div> : <p className="text-xs text-texto-debil">Tu área no necesita este documento: puede tener información de salud.</p>}
    {ficha.puede_controlar && a.puede_ver && !a.reemplazado && <div role="group" aria-label={`Control de ${a.documento}: ${a.nombre}`} className="flex gap-2">
      {[[true, "Se lee bien"], [false, "No se lee"]].map(([legible, texto]) => <Button key={texto} type="button" size="sm"
        variant={a.legible === legible ? "seleccionado" : "secondary"} aria-pressed={a.legible === legible}
        disabled={Boolean(ocupado)} onClick={() => controlar(a, legible)}>{texto}</Button>)}
    </div>}
  </li>;
  const vigentes = ficha.adjuntos.filter((a) => !a.reemplazado);
  const anteriores = ficha.adjuntos.filter((a) => a.reemplazado);

  return <Seccion id="reintegro-adjuntos" titulo="Adjuntos de la solicitud">
    {error && <Alerta>{errorFinanciador(error)}</Alerta>}
    <ul className="text-sm">{vigentes.map(fila)}</ul>
    {anteriores.length > 0 && <details className="text-sm">
      <summary className="cursor-pointer font-semibold">Versiones anteriores ({anteriores.length})</summary>
      <ul>{anteriores.map(fila)}</ul>
    </details>}
    {ocupado.startsWith("ver-") && <Spinner label="Abriendo documento…" />}
    {vista && <Modal title={vista.adjunto.documento} onClose={() => setVista(null)} width={860}>
      {vista.adjunto.content_type === "application/pdf"
        ? <iframe title={`${vista.adjunto.documento}: ${vista.adjunto.nombre}`} src={vista.url} className="h-[70vh] w-full rounded-md border border-borde" />
        : <img alt={`${vista.adjunto.documento}: ${vista.adjunto.nombre}`} src={vista.url} className="mx-auto max-w-full" />}
    </Modal>}
  </Seccion>;
}
