import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { accionTicket, claveTicketera, obtenerTicket } from "@/api/ticketera";
import { Badge, Button, Card, Checkbox, Field, Modal, Select, Spinner, Textarea } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { fechaHora } from "@/lib/format";
import AutorizacionesTicket from "./AutorizacionesTicket.jsx";
import { ErrorTicketera, ListaAdjuntos, SelectorArchivos } from "./componentes";
import { areasDerivables, consultaOrganizacion, descripcionEvento, etiqueta, textoTomado, tonoEstado, validarAdjuntos } from "./logicaTicketera";

const Dato = ({ rotulo, children }) => children ? <div><dt className="text-xs font-medium uppercase tracking-wide text-texto-debil">{rotulo}</dt><dd className="mt-1 break-words text-md">{children}</dd></div> : null;
const Mensaje = ({ error }) => error ? <p role="alert" className="rounded-md border border-borde bg-badge-error-bg p-3 text-sm text-badge-error-fg">{error.message}</p> : null;

export default function DetalleTicket({ ticketId, organizacion, usuarioId, contexto, base }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const toast = useToast();
  const clave = claveTicketera(usuarioId, organizacion, "ticket", ticketId);
  const volver = `${base}?${consultaOrganizacion(organizacion)}`;
  const consulta = useQuery({ queryKey: clave, queryFn: () => obtenerTicket(ticketId) });
  const [modal, setModal] = useState(null);
  const [texto, setTexto] = useState("");
  const [archivos, setArchivos] = useState([]);
  const [areaDestino, setAreaDestino] = useState("");
  const [comentario, setComentario] = useState({ texto: "", interno: false, archivos: [] });

  const accion = useMutation({
    mutationFn: ({ accion: nombre, body, archivos: files }) => accionTicket(ticketId, nombre, body, files || []),
    onSuccess: (detalle) => {
      qc.setQueryData(clave, detalle);
      qc.invalidateQueries({ queryKey: claveTicketera(usuarioId, organizacion, "tickets") });
    },
  });
  const pendiente = accion.isPending;
  const enCurso = pendiente ? accion.variables?.accion : null;

  const ticket = consulta.data;
  if (consulta.isLoading) return <Spinner label="Cargando el ticket…" />;
  if (consulta.error && !ticket) return <div className="space-y-3">
    <ErrorTicketera error={consulta.error} reintentar={consulta.error.status >= 400 && consulta.error.status < 500 ? undefined : consulta.refetch} />
    <Link to={volver} className="text-sm font-semibold text-accent hover:underline">← Volver a Mesa de entradas</Link>
  </div>;

  const { acciones } = ticket;
  const derivables = areasDerivables(contexto, ticket.area?.id);
  const erroresModal = validarAdjuntos(archivos, contexto.adjuntos);
  const erroresComentario = validarAdjuntos(comentario.archivos, contexto.adjuntos);

  function abrir(tipo) { accion.reset(); setTexto(""); setArchivos([]); setAreaDestino(""); setModal(tipo); }
  const cerrar = () => { if (!pendiente) setModal(null); };
  const ejecutar = (nombre, body, files, alExito) => accion.mutate({ accion: nombre, body, archivos: files }, { onSuccess: alExito });
  const enviarModal = (nombre, body, files) => ejecutar(nombre, body, files, () => setModal(null));
  // Derivado, el ticket sale de la bandeja de quien lo derivó (sin acciones, y el
  // servidor puede responder 404 al volver a pedirlo): se vuelve a la bandeja.
  const derivarTicket = (body) => ejecutar("derivar", body, [], (detalle) => {
    setModal(null);
    toast.ok(`Ticket ${detalle?.codigo || ticket.codigo} derivado a ${detalle?.area?.nombre || "la nueva área"}.`);
    navigate(`${base}?${consultaOrganizacion(organizacion, { vista: "bandeja" })}`);
    qc.removeQueries({ queryKey: clave, exact: true });
  });
  function comentar(e) {
    e.preventDefault();
    if (!comentario.texto.trim() || erroresComentario.length || pendiente) return;
    const body = { texto: comentario.texto.trim(), ...(acciones.comentar_interno ? { interno: comentario.interno } : {}) };
    ejecutar("comentarios", body, comentario.archivos, () => setComentario({ texto: "", interno: false, archivos: [] }));
  }

  // El error de un comentario se muestra en su formulario; el de una acción, en la cabecera.
  const errorDeComentario = accion.variables?.accion === "comentarios";
  const progreso = (nombre, normal, activo) => enCurso === nombre ? activo : normal;
  const hayAcciones = acciones.tomar || acciones.pedir_dato || acciones.solucionar || acciones.derivar || acciones.marcar_prioridad;

  return <div className="space-y-5">
    <Link to={volver} className="text-sm font-semibold text-accent hover:underline">← Volver a Mesa de entradas</Link>

    <Card className="space-y-4 p-5">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="font-mono text-xxl font-bold">{ticket.codigo}</h2>
          <Badge tone={tonoEstado(ticket.estado)}>{ticket.estado_etiqueta}</Badge>
          {ticket.prioridad === "alta" && <Badge tone="error">Prioridad alta</Badge>}
        </div>
        {hayAcciones && <div role="toolbar" aria-label="Acciones del ticket" className="flex flex-wrap items-center gap-2">
          {/* Primero lo que avanza el ticket; «Solucionar» (no se deshace) al final del grupo. */}
          {acciones.tomar && <Button disabled={pendiente} onClick={() => ejecutar("tomar", {})}>{progreso("tomar", "Tomar ticket", "Tomando…")}</Button>}
          {acciones.pedir_dato && <Button variant="secondary" disabled={pendiente} onClick={() => abrir("pedir-dato")}>Pedir un dato</Button>}
          {acciones.derivar && <Button variant="secondary" disabled={pendiente} onClick={() => abrir("derivar")}>Derivar</Button>}
          {acciones.solucionar && <Button variant="secondary" disabled={pendiente} onClick={() => abrir("solucionar")}>Solucionar</Button>}
          {acciones.marcar_prioridad && <div className="flex items-center gap-2 sm:border-l sm:border-division sm:pl-3">
            <span aria-hidden="true" className="text-sm text-texto-debil">Prioridad</span>
            <Select className="w-32" aria-label="Prioridad" value={ticket.prioridad} disabled={pendiente} onChange={(e) => e.target.value !== ticket.prioridad && ejecutar("prioridad", { prioridad: e.target.value })}>
              {contexto.prioridades.map((p) => <option key={p.valor} value={p.valor}>{p.etiqueta}</option>)}
            </Select>
          </div>}
          {enCurso === "prioridad" && <span role="status" className="text-sm text-texto-debil">Guardando…</span>}
        </div>}
      </div>
      {!modal && !errorDeComentario && <Mensaje error={accion.error} />}
      <dl className="grid gap-x-6 gap-y-4 sm:grid-cols-2 lg:grid-cols-3">
        <Dato rotulo="Área">{ticket.area?.nombre}</Dato>
        {ticket.en_area_desde !== undefined && <Dato rotulo="Responsable">{textoTomado(ticket, fechaHora)}</Dato>}
        <Dato rotulo="Motivo">{ticket.motivo?.nombre}</Dato>
        <Dato rotulo="Solicitante">{ticket.solicitante_nombre}</Dato>
        <Dato rotulo="Identificación">{ticket.solicitante_identificacion}</Dato>
        <Dato rotulo="Contacto">{ticket.solicitante_contacto}</Dato>
        <Dato rotulo="Tipo de solicitante">{ticket.tipo_solicitante?.nombre}</Dato>
        <Dato rotulo="Canal de ingreso">{etiqueta(contexto.canales, ticket.canal)}</Dato>
        <Dato rotulo="Cargado por">{ticket.creado_por ? ticket.creado_por.nombre : "El afiliado, desde el portal del paciente"}</Dato>
        <Dato rotulo="Creado">{fechaHora(ticket.creado)}</Dato>
        <Dato rotulo="Actualizado">{fechaHora(ticket.actualizado)}</Dato>
        <Dato rotulo="Cerrado">{ticket.cerrado && fechaHora(ticket.cerrado)}</Dato>
      </dl>
      <div>
        <h3 className="text-xs font-medium uppercase tracking-wide text-texto-debil">Descripción</h3>
        <p className="mt-1 whitespace-pre-wrap break-words text-md">{ticket.descripcion}</p>
        <ListaAdjuntos adjuntos={ticket.adjuntos} />
      </div>
    </Card>

    <section className="space-y-3" aria-labelledby="titulo-comentarios">
      <h3 id="titulo-comentarios" className="text-lg font-bold">Comentarios</h3>
      {ticket.comentarios.length === 0 ? <p className="text-sm text-texto-debil">Todavía no hay comentarios.</p> : <ol className="space-y-3">
        {ticket.comentarios.map((c) => <li key={c.id} className={`rounded-lg border p-4 ${c.interno ? "border-dashed border-borde bg-badge-gray-bg" : "border-borde bg-superficie"}`}>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <strong>{c.autor?.nombre}</strong>
            <span className="text-texto-debil">{c.lado === "area" ? "Área" : "Solicitante"} · {fechaHora(c.creado)}</span>
            {c.interno && <Badge tone="gray">Interno</Badge>}
            {c.es_pedido_dato && <Badge tone="amber">Pedido de dato</Badge>}
          </div>
          <p className="mt-2 whitespace-pre-wrap break-words text-md">{c.texto}</p>
          <ListaAdjuntos adjuntos={c.adjuntos} />
        </li>)}
      </ol>}

      {acciones.comentar ? <Card className="p-4"><form onSubmit={comentar} className="space-y-3">
        <Field label="Nuevo comentario"><Textarea value={comentario.texto} onChange={(e) => setComentario((a) => ({ ...a, texto: e.target.value }))} rows={3} maxLength={5000} required /></Field>
        <SelectorArchivos label="Adjuntar archivos" archivos={comentario.archivos} onChange={(f) => setComentario((a) => ({ ...a, archivos: f }))} config={contexto.adjuntos} errores={erroresComentario} />
        {acciones.comentar_interno && <Checkbox label="Comentario interno (no lo ve el solicitante)" checked={comentario.interno} onChange={(e) => setComentario((a) => ({ ...a, interno: e.target.checked }))} />}
        {!modal && errorDeComentario && <Mensaje error={accion.error} />}
        <Button type="submit" disabled={pendiente || !comentario.texto.trim() || erroresComentario.length > 0}>{progreso("comentarios", "Enviar comentario", "Enviando…")}</Button>
      </form></Card> : ticket.estado === "solucionado" && <p className="text-sm text-texto-suave">Ticket solucionado: no admite más comentarios.</p>}
    </section>

    {organizacion.tipo === "financiador" && <AutorizacionesTicket ticketId={ticket.id} financiadorId={organizacion.id} usuarioId={usuarioId} />}

    <section className="space-y-3" aria-labelledby="titulo-historial">
      <h3 id="titulo-historial" className="text-lg font-bold">Historial</h3>
      <ol className="space-y-2 border-l-2 border-division pl-4">
        {ticket.historial.map((ev) => <li key={ev.id} className="text-sm">
          <p className="text-md">{descripcionEvento(ev, contexto)}</p>
          <p className="text-texto-debil">{ev.actor?.nombre} · {fechaHora(ev.creado)}</p>
        </li>)}
      </ol>
    </section>

    {modal === "pedir-dato" && <Modal title="Pedir un dato" onClose={cerrar} footer={<>
      <Button variant="secondary" disabled={pendiente} onClick={cerrar}>Cancelar</Button>
      <Button disabled={pendiente || !texto.trim() || erroresModal.length > 0} onClick={() => enviarModal("pedir-dato", { texto: texto.trim() }, archivos)}>{progreso("pedir-dato", "Enviar pedido", "Enviando…")}</Button></>}>
      <div className="space-y-3">
        <Field label="Qué dato necesitás"><Textarea value={texto} onChange={(e) => setTexto(e.target.value)} rows={4} maxLength={5000} required /></Field>
        <SelectorArchivos label="Archivos adjuntos (opcional)" archivos={archivos} onChange={setArchivos} config={contexto.adjuntos} errores={erroresModal} />
        <Mensaje error={accion.error} />
      </div></Modal>}

    {modal === "solucionar" && <Modal title="Solucionar ticket" onClose={cerrar} footer={<>
      <Button variant="secondary" disabled={pendiente} onClick={cerrar}>Cancelar</Button>
      <Button disabled={pendiente || !texto.trim()} onClick={() => enviarModal("solucionar", { texto: texto.trim() })}>{progreso("solucionar", "Solucionar ticket", "Solucionando…")}</Button></>}>
      <div className="space-y-3">
        <Field label="Comentario de cierre"><Textarea value={texto} onChange={(e) => setTexto(e.target.value)} rows={4} maxLength={5000} required /></Field>
        <p className="text-sm text-texto-suave">Un ticket solucionado no se reabre ni admite más comentarios.</p>
        <Mensaje error={accion.error} />
      </div></Modal>}

    {modal === "derivar" && <Modal title="Derivar ticket" onClose={cerrar} footer={<>
      <Button variant="secondary" disabled={pendiente} onClick={cerrar}>Cancelar</Button>
      <Button disabled={pendiente || !areaDestino || !texto.trim()} onClick={() => derivarTicket({ area: Number(areaDestino), motivo: texto.trim() })}>{progreso("derivar", "Derivar ticket", "Derivando…")}</Button></>}>
      <div className="space-y-3">
        <Field label="Área destino"><Select value={areaDestino} onChange={(e) => setAreaDestino(e.target.value)} required>
          <option value="">Elegí un área</option>{derivables.map((a) => <option key={a.id} value={a.id}>{a.nombre}</option>)}
        </Select></Field>
        <Field label="Motivo de la derivación"><Textarea value={texto} onChange={(e) => setTexto(e.target.value)} rows={4} maxLength={1000} required /></Field>
        <Mensaje error={accion.error} />
      </div></Modal>}
  </div>;
}
