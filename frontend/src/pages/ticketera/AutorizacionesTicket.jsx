import { useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import { Badge, Button, Card, Field, Modal, Textarea } from "@/components/ui";
import { fechaCalendario } from "@/lib/format";
import { EstadoAutorizacion } from "@/pages/financiadores/DetalleAutorizacion";
import { ErrorTicketera, SelectorArchivos } from "./componentes";
import { textoComprobante } from "../financiadores/prestadorSugerido.js";
import { CONFIG_ARCHIVOS_PEDIDO, validarArchivosPedido } from "./autorizacionesTicket.js";
import NuevaSolicitudTicket from "./NuevaSolicitudTicket";

const base = (financiadorId) => `financiador=${financiadorId}`;

/** Autorizaciones del ticket: estado, qué falta cuando se observa, alta, reenvío y anulación. */
export default function AutorizacionesTicket({ ticketId, financiadorId, usuarioId }) {
  const qc = useQueryClient();
  const scope = ["ticketera", usuarioId, financiadorId, "autorizaciones-ticket", ticketId];
  const [nueva, setNueva] = useState(false);
  const [accion, setAccion] = useState(null); // { tipo: "reenviar" | "anular", solicitud }
  const [mensaje, setMensaje] = useState("");
  const consulta = useQuery({
    queryKey: scope,
    queryFn: () => api.get(`/autorizaciones-cobertura/ticket/?${base(financiadorId)}&ticket=${ticketId}`),
    retry: false,
  });
  // Sin acceso (403/404) la persona no ve autorizaciones de este ticket: el panel no existe para ella.
  if (consulta.error && [403, 404].includes(consulta.error.status)) return null;
  if (consulta.isLoading) return null;
  const refrescar = () => qc.invalidateQueries({ queryKey: scope });
  const datos = consulta.data;

  return <section className="space-y-3" aria-labelledby="titulo-autorizaciones">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 id="titulo-autorizaciones" className="text-lg font-bold">Autorizaciones</h3>
      {datos?.puede_crear && <Button variant="secondary" onClick={() => setNueva(true)}>Nueva solicitud de autorización</Button>}
    </div>
    {mensaje && <p role="status" className="rounded-md bg-badge-green-bg p-3 text-sm text-badge-green-fg">{mensaje}</p>}
    {consulta.error && <ErrorTicketera error={consulta.error} reintentar={consulta.refetch} />}
    {datos && !datos.pedidos.length && <p className="text-sm text-texto-debil">Este ticket todavía no tiene solicitudes de autorización.</p>}
    {datos?.pedidos.map((p) => <Card key={p.id} className="space-y-3 p-4">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <strong>{p.tipo_nombre}</strong>
        <span className="text-texto-debil">Solicitado el {fechaCalendario(p.fecha_solicitud)}</span>
        {p.alerta === "urgente" && <Badge tone="error">Urgente</Badge>}
        {p.alerta === "amparo" && <Badge tone="error">Amparo{p.amparo_limite ? ` hasta ${fechaCalendario(p.amparo_limite)}` : ""}</Badge>}
      </div>
      {p.adjuntos?.length > 0 && <p className="text-sm text-texto-debil">Adjuntos: {p.adjuntos.map((a) => `${a.tipo_nombre} (${a.nombre})`).join(", ")}</p>}
      <ul className="space-y-2">{p.solicitudes.map((s) => <li key={s.id} className="rounded-md border border-borde bg-superficie p-3">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="font-medium">{s.codigo} · {s.prestacion_nombre}</span>
          <span className="text-texto-debil">Cantidad: {s.cantidad_solicitada}{Number(s.cantidad_aprobada) > 0 ? ` · aprobada: ${s.cantidad_aprobada}` : ""}</span>
          <EstadoAutorizacion estado={s.estado} />
        </div>
        {s.estado === "observada" && s.observacion && <p role="note" className="mt-2 rounded-md bg-badge-amber-bg p-2 text-sm font-semibold text-badge-amber-fg">Qué falta: {s.observacion}</p>}
        {s.estado !== "observada" && s.observacion && <p className="mt-2 text-sm text-texto-suave">{s.observacion}</p>}
        {s.comprobante && <p className="mt-2 text-sm font-semibold">{textoComprobante(s.comprobante)} <span className="font-normal text-texto-debil">· El PDF está en los comentarios del ticket.</span></p>}
        {(s.puede_reenviar || s.puede_anular) && <div className="mt-2 flex flex-wrap gap-2">
          {s.puede_reenviar && <Button size="sm" onClick={() => setAccion({ tipo: "reenviar", solicitud: s })}>Completar y reenviar</Button>}
          {s.puede_anular && <Button size="sm" variant="ghost" onClick={() => setAccion({ tipo: "anular", solicitud: s })}>Anular</Button>}
        </div>}
      </li>)}</ul>
    </Card>)}

    {nueva && <NuevaSolicitudTicket financiadorId={financiadorId} ticketId={ticketId} scope={scope} onClose={() => setNueva(false)}
      onCreada={async () => { setNueva(false); setMensaje("Solicitud de autorización creada."); await refrescar(); }} />}
    {accion && <AccionSolicitud key={`${accion.tipo}:${accion.solicitud.id}`} {...accion} financiadorId={financiadorId} onClose={() => setAccion(null)}
      onHecha={async (texto) => { setAccion(null); setMensaje(texto); await refrescar(); }} onConflicto={refrescar} />}
  </section>;
}

function AccionSolicitud({ tipo, solicitud: s, financiadorId, onClose, onHecha, onConflicto }) {
  const reenviar = tipo === "reenviar";
  const [texto, setTexto] = useState("");
  const [archivos, setArchivos] = useState({ indicacion_medica: [], documentacion: [], rechazo_conformado: [] });
  const [error, setError] = useState(null);
  const [ocupado, setOcupado] = useState(false);
  const clave = useRef(crypto.randomUUID());
  const enVuelo = useRef(false);
  const subidos = useRef(new Set()); // tipos ya subidos: un reintento no duplica adjuntos
  const errores = validarArchivosPedido([...archivos.indicacion_medica, ...archivos.documentacion, ...archivos.rechazo_conformado]);
  const etiquetas = { indicacion_medica: "Indicación médica", documentacion: "Documentación", rechazo_conformado: "Rechazo conformado del prestador capitado" };
  const url = (ruta) => `/autorizaciones-cobertura/${s.id}/${ruta}/?${base(financiadorId)}`;

  async function enviar(event) {
    event.preventDefault();
    if (enVuelo.current || !texto.trim() || errores.length) return;
    enVuelo.current = true; setOcupado(true); setError(null);
    try {
      if (reenviar) {
        for (const [grupo, lista] of Object.entries(archivos)) {
          if (!lista.length || subidos.current.has(grupo)) continue;
          const datos = new FormData();
          datos.append("tipo", grupo);
          lista.forEach((a) => datos.append("archivo", a));
          await api.multipart(url("adjuntos"), datos);
          subidos.current.add(grupo);
        }
        await api.post(url("reenviar"), { revision: s.revision, justificacion: texto.trim(), clave: clave.current });
        await onHecha("Solicitud completada y reenviada al área de auditoría.");
      } else {
        await api.post(url("anular"), { revision: s.revision, motivo: texto.trim(), clave: clave.current });
        await onHecha("Solicitud anulada.");
      }
    } catch (e) { setError(e); if (e.status === 409) onConflicto(); }
    finally { enVuelo.current = false; setOcupado(false); }
  }

  return <Modal title={reenviar ? "Completar y reenviar" : "Anular solicitud"} onClose={() => { if (!ocupado) onClose(); }} width={640}>
    <form className="space-y-4" onSubmit={enviar}>
      <p className="text-sm text-texto-debil">{s.codigo} · {s.prestacion_nombre}</p>
      {reenviar && s.observacion && <p className="rounded-md bg-badge-amber-bg p-2 text-sm font-semibold text-badge-amber-fg">Qué falta: {s.observacion}</p>}
      {error && <ErrorTicketera error={error} />}
      {reenviar && Object.keys(etiquetas).map((grupo) => <SelectorArchivos key={grupo} label={`${etiquetas[grupo]} (opcional)`} archivos={archivos[grupo]}
        onChange={(f) => setArchivos((a) => ({ ...a, [grupo]: f }))} config={CONFIG_ARCHIVOS_PEDIDO} errores={validarArchivosPedido(archivos[grupo])} />)}
      <Field label={reenviar ? "Qué completaste" : "Motivo de la anulación"}><Textarea required maxLength={reenviar ? 1000 : 255} rows={3} value={texto} onChange={(e) => setTexto(e.target.value)} /></Field>
      <div className="flex gap-2">
        <Button type="submit" disabled={ocupado || !texto.trim() || errores.length > 0}>{ocupado ? "Enviando…" : reenviar ? "Reenviar solicitud" : "Confirmar anulación"}</Button>
        <Button type="button" variant="secondary" disabled={ocupado} onClick={onClose}>Cancelar</Button>
      </div>
    </form>
  </Modal>;
}
