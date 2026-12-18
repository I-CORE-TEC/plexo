import { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { api } from "@/api/client";
import { POR_PAGINA } from "@/api/queries";
import DatosPedidoCompra, { datosCompraIniciales } from "./DatosPedidoCompra";
import { errorFinanciador } from "@/api/financiadores";
import { Ayuda, Badge, Button, Checkbox, Field, Input, Modal, Select, Spinner, Textarea } from "@/components/ui";
import EtiquetaPlazo from "@/components/financiadores/EtiquetaPlazo";
import { Paginacion } from "@/components/ui/paginacion";
import { fechaHora, plural } from "@/lib/format";
import { textoSinAcciones } from "@/lib/plazoAutorizacion";

export const etiquetaOrigen = (d) => d.origen === "manual" ? "Manual" : d.origen === "ticket" ? `Ticket ${d.pedido?.ticket_codigo || d.ticket_codigo || ""}`.trim() : "Institución";
export const ESTADOS_AUTORIZACION = {
  pendiente: "Pendiente", observada: "Observada", aprobada: "Aprobada",
  rechazada: "Rechazada", vencida: "Vencida", anulada: "Anulada",
};
const fecha = (valor) => valor ? String(valor).slice(0, 10).split("-").reverse().join("/") : "—";

export function EstadoAutorizacion({ estado }) {
  return <Badge tone={estado === "aprobada" ? "green" : ["pendiente", "observada"].includes(estado) ? "amber" : "gray"}>{ESTADOS_AUTORIZACION[estado] || estado}</Badge>;
}

export function ErrorAutorizacion({ error, reintentar }) {
  return <div role="alert" className="rounded-md bg-badge-error-bg p-3 text-sm text-badge-error-fg">
    <p>{errorFinanciador(error)}</p>
    {reintentar && <Button type="button" size="sm" variant="secondary" className="mt-2" onClick={reintentar}>Actualizar solicitud</Button>}
  </div>;
}

// Envoltorio de la paginación compartida: lo usan la bandeja, el caso y la ficha del afiliado.
export function PaginasAutorizacion({ consulta, pagina, cambiar }) {
  return <Paginacion pagina={pagina} total={consulta.data?.count ?? 0} tamanio={POR_PAGINA} onCambiar={cambiar}
    etiqueta={["solicitud", "solicitudes"]} cargando={consulta.isFetching} />;
}

export default function DetalleAutorizacion({ id, ambito, scope, onClose, onGuardado, onVerSolicitud, ocupadoClinica = false, consultaPrescripciones = false }) {
  const parametros = new URLSearchParams(ambito).toString();
  const consulta = useQuery({
    queryKey: [...scope, "detalle-autorizacion", id, parametros],
    queryFn: () => api.get(`/autorizaciones-cobertura/${id}/?${parametros}`),
    gcTime: 0, retry: false,
  });
  const d = consulta.data;
  return <Modal title={`Solicitud de autorización ${id}`} onClose={onClose} width={760}>
    {consulta.isLoading ? <Spinner label="Consultando solicitud…" /> : consulta.error ? <ErrorAutorizacion error={consulta.error} reintentar={consulta.refetch} /> : d && <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2"><EstadoAutorizacion estado={d.estado} /><Badge tone="gray">{etiquetaOrigen(d)}</Badge>{d.urgente && <Badge tone="error">Urgente</Badge>}</div>
      <dl className="grid gap-3 text-sm sm:grid-cols-2">
        {[["Institución", d.institucion_nombre || "Sin prestador — se elige en la auditoría"], ["Financiador", d.financiador_nombre], ["Afiliado", d.afiliado_nombre], ["Número de afiliado", d.afiliado_numero], ["Documento", d.documento], ["Prestación", d.prestacion_nombre], ["Cantidad solicitada", d.cantidad_solicitada], ["Plazo de respuesta", d.plazo_respuesta ? <span className="inline-flex flex-wrap items-center gap-2">{fechaHora(d.plazo_respuesta)}<EtiquetaPlazo plazo={d.plazo_respuesta} estado={d.estado} /></span> : "Sin plazo de respuesta"], ["Cargada por", d.creado_por_nombre], ["Fecha de carga", fechaHora(d.creado)]].map(([label, valor]) => <div key={label}><dt className="text-texto-debil">{label}</dt><dd className="mt-1 break-words font-semibold">{valor ?? "—"}</dd></div>)}
      </dl>
      {d.pedido && <PedidoMesaEntradas pedido={d.pedido} solicitudId={d.id} parametros={parametros} />}
      {d.anterior && <div className="flex flex-wrap items-center gap-2 rounded-md bg-superficie-2 p-3 text-sm"><span>Solicitud anterior: #{d.anterior}</span>{onVerSolicitud && <Button type="button" size="sm" variant="secondary" onClick={() => onVerSolicitud(d.anterior)}>Ver antecedente {d.anterior}</Button>}</div>}
      <section><h3 className="font-semibold">Justificación para el financiador</h3><p className="mt-1 whitespace-pre-wrap break-words text-sm">{d.justificacion}</p></section>
      {String(d.id) === String(id) && d.prescripcion_estado === "presentada" && <section className="space-y-2 rounded-md bg-superficie-2 p-3 text-sm">
        <h3 className="font-semibold">Prescripción presentada</h3>
        <p>Contenido reservado a Auditoría Médica expresamente designada del financiador.</p>
        {consultaPrescripciones && ambito.financiador && <DescargaPrescripcion key={`${d.id}:${parametros}`} id={d.id} parametros={parametros} />}
      </section>}
      {d.amparo_limite && <p className="rounded-md bg-badge-error-bg p-3 text-badge-error-fg">Amparo judicial · Fecha límite {fecha(d.amparo_limite)}</p>}
      {Number(d.cantidad_aprobada) > 0 && <section className="rounded-md bg-superficie-2 p-3 text-sm">
        <h3 className="font-semibold">Alcance de la aprobación</h3>
        <p className="mt-1">{plural(Number(d.cantidad_aprobada), "unidad", "unidades")} · Del {fecha(d.vigencia_desde)} al {fecha(d.vigencia_hasta)}</p>
        <p className="mt-1">Disponibles: {d.cantidades?.disponible ?? "—"} · Comprometidas: {d.cantidades?.comprometida ?? "—"} · Realizadas: {d.cantidades?.consumida ?? "—"}</p>
        {d.numero_externo && <p className="mt-1">Número externo: {d.numero_externo}</p>}
      </section>}
      {d.motivo_resolucion && <section><h3 className="font-semibold">Motivo de la resolución</h3><p className="mt-1 whitespace-pre-wrap break-words text-sm">{d.motivo_resolucion}</p>{d.evidencia && <p className="mt-2 whitespace-pre-wrap break-words text-sm text-texto-debil">Evidencia: {d.evidencia}</p>}</section>}
      <AccionesAutorizacion key={`${d.id}:${d.revision}`} solicitud={d} ambito={ambito} refrescar={consulta.refetch} onGuardado={onGuardado} bloqueado={ocupadoClinica || consulta.isFetching} />
      <section className="border-t border-division pt-4"><h3 className="font-semibold">Historial de la solicitud</h3>
        <ol className="mt-3 space-y-3">{(d.historial || []).map((h) => <li key={h.id} className="border-l-2 border-division pl-3 text-sm"><p className="font-semibold">{ESTADOS_AUTORIZACION[h.estado] || h.accion}</p><p className="mt-1 whitespace-pre-wrap break-words">{h.motivo}</p><p className="mt-1 text-texto-debil">{fechaHora(h.creado)} · {h.usuario_nombre || "Usuario registrado"}</p></li>)}</ol>
      </section>
    </div>}
  </Modal>;
}

function PedidoMesaEntradas({ pedido: p, solicitudId, parametros }) {
  const prestador = p.prestador_propuesto_nombre || p.prestador_propuesto_texto;
  return <section aria-labelledby={`pedido-${p.id}`} className="space-y-3 rounded-md bg-superficie-2 p-3 text-sm">
    <h3 id={`pedido-${p.id}`} className="font-semibold">Pedido de Mesa de Entradas</h3>
    <dl className="grid gap-3 sm:grid-cols-2">
      {[["Ticket", p.ticket_codigo], ["Tipo de pedido", p.tipo_nombre], ["Fecha de solicitud", fecha(p.fecha_solicitud)], ["Médico solicitante", p.medico_solicitante], ["Matrícula", p.matricula],
        ...(p.diagnostico_cie10 ? [["Diagnóstico (CIE-10)", p.diagnostico_cie10]] : []), ["Prestador propuesto por el afiliado", prestador || "—"],
        ["Alerta", p.alerta === "amparo" ? `Amparo hasta ${fecha(p.amparo_limite)}` : p.alerta === "urgente" ? "Urgente" : "Sin alerta"]]
        .map(([label, valor]) => <div key={label}><dt className="text-texto-debil">{label}</dt><dd className="mt-1 break-words font-semibold">{valor ?? "—"}</dd></div>)}
    </dl>
    {p.adjuntos?.length > 0 && <div><h4 className="font-semibold">Adjuntos del pedido</h4>
      <ul className="mt-2 space-y-2">{p.adjuntos.map((a) => <li key={a.id} className="flex flex-wrap items-center gap-2">
        <span>{a.tipo_nombre} · {a.nombre}</span>
        {a.puede_descargar ? <DescargaAdjuntoPedido solicitudId={solicitudId} adjunto={a} parametros={parametros} /> : <span className="text-texto-debil">Reservado a Auditoría Médica designada</span>}
      </li>)}</ul></div>}
  </section>;
}

function DescargaAdjuntoPedido({ solicitudId, adjunto, parametros }) {
  const contenedor = useRef(null);
  const enVuelo = useRef(false);
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState(null);
  const vigente = () => Boolean(contenedor.current?.isConnected);
  async function descargar() {
    if (enVuelo.current) return;
    enVuelo.current = true; setOcupado(true); setError(null);
    try { await api.download(`/autorizaciones-cobertura/${solicitudId}/adjunto/?${parametros}&id=${adjunto.id}`, adjunto.nombre, vigente); }
    catch (e) { if (vigente()) setError(e); }
    finally { enVuelo.current = false; if (vigente()) setOcupado(false); }
  }
  return <span ref={contenedor} className="inline-flex flex-col items-start gap-1">
    <Button type="button" size="sm" variant="secondary" disabled={ocupado} aria-label={`Descargar ${adjunto.nombre}`} onClick={descargar}>{ocupado ? "Descargando…" : "Descargar"}</Button>
    {error && <ErrorAutorizacion error={error} />}
  </span>;
}

function DescargaPrescripcion({ id, parametros }) {
  const contenedor = useRef(null);
  const enVuelo = useRef(false);
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState(null);
  const vigente = () => Boolean(contenedor.current?.isConnected);
  async function descargar() {
    if (enVuelo.current) return;
    enVuelo.current = true; setOcupado(true); setError(null);
    try { await api.download(`/autorizaciones-cobertura/${id}/prescripcion/?${parametros}`, "prescripcion", vigente); }
    catch (e) { if (vigente()) setError(e); }
    finally { enVuelo.current = false; if (vigente()) setOcupado(false); }
  }
  return <div ref={contenedor} className="space-y-2">
    {error && <ErrorAutorizacion error={error} />}
    <Button type="button" size="sm" variant="secondary" disabled={ocupado} onClick={descargar}>{ocupado ? "Descargando…" : "Descargar prescripción"}</Button>
  </div>;
}

function AccionesAutorizacion({ solicitud: d, ambito, refrescar, onGuardado, bloqueado }) {
  const [accion, setAccion] = useState("");
  const [formulario, setFormulario] = useState({ decision: "", motivo: "", evidencia: "", numero_externo: "", cantidad_aprobada: String(d.cantidad_solicitada), vigencia_desde: d.vigencia_sugerida?.desde ?? "", vigencia_hasta: d.vigencia_sugerida?.hasta ?? "", justificacion: "" });
  const [error, setError] = useState(null);
  const [ocupado, setOcupado] = useState(false);
  const enVuelo = useRef(false);
  const clave = useRef(crypto.randomUUID());
  const editar = (campo, valor) => { setFormulario((f) => ({ ...f, [campo]: valor })); clave.current = crypto.randomUUID(); };
  const conflicto = error?.status === 409 || (error?.status === 400 && /cambi[oó]|actualiz/i.test(errorFinanciador(error)));
  const [compraManual, setCompraManual] = useState(false);
  const [compra, setCompra] = useState(() => datosCompraIniciales(d.tipo_producto_compra));
  const [adjuntos, setAdjuntos] = useState({});
  const compraActiva = Boolean(d.tipo_producto_compra || compraManual);
  const cambiarCompra = (campo, valor) => {
    setCompra((previo) => ({ ...previo, [campo]: valor }));
    clave.current = crypto.randomUUID();
  };
  const cambiarAdjunto = (campo, archivo) => {
    setAdjuntos((previo) => ({ ...previo, [campo]: archivo }));
    clave.current = crypto.randomUUID();
  };
  const aprobado = formulario.decision === "aprobar";
  const fechasValidas = formulario.vigencia_desde && formulario.vigencia_hasta && formulario.vigencia_desde <= formulario.vigencia_hasta;
  const puedeAprobarCompra = !compraActiva || (d.puede_preparar_compra && compra.tipo_producto && compra.tiene_recupero);
  const valido = accion === "resolver" ? formulario.decision && formulario.motivo.trim() && (!aprobado || (formulario.evidencia.trim() && Number(formulario.cantidad_aprobada) > 0 && fechasValidas && puedeAprobarCompra)) : accion === "reenviar" ? formulario.justificacion.trim() : formulario.motivo.trim();

  async function guardar(event) {
    event.preventDefault();
    if (!valido || bloqueado || enVuelo.current || conflicto) return;
    enVuelo.current = true; setOcupado(true); setError(null);
    const body = accion === "resolver" ? {
      decision: formulario.decision, motivo: formulario.motivo.trim(), evidencia: formulario.evidencia.trim(), numero_externo: formulario.numero_externo.trim(),
      ...(aprobado ? { cantidad_aprobada: Number(formulario.cantidad_aprobada), vigencia_desde: formulario.vigencia_desde, vigencia_hasta: formulario.vigencia_hasta } : {}),
    } : accion === "reenviar" ? { justificacion: formulario.justificacion.trim() } : { motivo: formulario.motivo.trim() };
    try {
      const url = `/autorizaciones-cobertura/${d.id}/${accion}/?${new URLSearchParams(ambito)}`;
      const entrada = { ...body, revision: d.revision, clave: clave.current };
      if (accion === "resolver" && aprobado && compraActiva) {
        const { periodos, ...producto } = compra;
        entrada.compra = {
          ...producto,
          tiene_recupero: compra.tiene_recupero === "si",
          amparo_limite: compra.amparo_limite || null,
          ...(compra.diagnostico_sistema ? {} : { diagnostico_codigo: "" }),
          ...(periodos.length ? { periodos: periodos.map((p) => ({ ...p, cantidad: Number(p.cantidad) })) } : {}),
        };
        const oficio = compra.amparo_limite && adjuntos.oficio;
        const receta = !compra.cuir && adjuntos.receta_papel;
        if (oficio || receta) {
          const datos = new FormData();
          for (const [campo, valor] of Object.entries(entrada)) datos.append(campo, campo === "compra" ? JSON.stringify(valor) : valor);
          if (oficio) datos.append("oficio", oficio);
          if (receta) datos.append("receta_papel", receta);
          await api.multipart(url, datos);
        } else await api.post(url, entrada);
      } else await api.post(url, entrada);
      await onGuardado("Solicitud actualizada. La decisión no registra una prestación realizada.", { accion, id: d.id });
    } catch (e) { setError(e); }
    finally { enVuelo.current = false; setOcupado(false); }
  }

  if (!d.puede_resolver && !d.puede_reenviar && !d.puede_anular) return <p className="text-sm text-texto-debil">{textoSinAcciones(d.motivo_sin_acciones, d.plazo_respuesta, fechaHora)}</p>;
  return <section className="space-y-3 border-t border-division pt-4">
    {!accion ? <div className="flex flex-wrap gap-2">
      {d.puede_resolver && <><Button disabled={bloqueado} onClick={() => setAccion("resolver")}>Resolver solicitud</Button><Ayuda>Aprobar habilita la prestación dentro de su vigencia y cantidad. No registra una atención realizada, no aumenta el cupo del plan ni acepta un copago.</Ayuda></>}
      {d.puede_reenviar && <Button variant="secondary" disabled={bloqueado} onClick={() => setAccion("reenviar")}>Responder observación</Button>}
      {d.puede_anular && <Button variant="ghost" disabled={bloqueado} onClick={() => setAccion("anular")}>Anular solicitud</Button>}
    </div> : <form className="space-y-3" onSubmit={guardar}>
      {error && <ErrorAutorizacion error={error} reintentar={conflicto ? refrescar : undefined} />}
      {conflicto && <p className="text-sm text-texto-debil">La solicitud cambió mientras la revisabas. Actualizala y revisá la nueva decisión antes de continuar.</p>}
      <fieldset disabled={ocupado || bloqueado || conflicto} className="space-y-3">
        {accion === "resolver" && <Field label="Decisión"><Select required value={formulario.decision} onChange={(e) => editar("decision", e.target.value)}><option value="">Seleccioná una decisión</option><option value="observar">Observar</option><option value="aprobar">Aprobar</option><option value="rechazar">Rechazar</option></Select></Field>}
        {accion === "reenviar" ? <Field label="Justificación actualizada" ayuda="Incluí sólo lo necesario para responder al financiador."><Textarea required maxLength={1000} value={formulario.justificacion} onChange={(e) => editar("justificacion", e.target.value)} /></Field> : <Field label={accion === "anular" ? "Motivo de anulación" : "Motivo de la decisión"}><Textarea required maxLength={255} value={formulario.motivo} onChange={(e) => editar("motivo", e.target.value)} /></Field>}
        {accion === "resolver" && <>
          <Field label="Evidencia de la decisión" ayuda={aprobado ? "Obligatoria para aprobar. Referencia o constancia de la revisión administrativa." : "Referencia o constancia de la revisión administrativa, si corresponde."}><Textarea required={aprobado} maxLength={1000} value={formulario.evidencia} onChange={(e) => editar("evidencia", e.target.value)} /></Field>
          <Field label="Número externo (opcional)"><Input maxLength={120} value={formulario.numero_externo} onChange={(e) => editar("numero_externo", e.target.value)} /></Field>
          {aprobado && <div className="grid gap-3 sm:grid-cols-3"><Field label="Cantidad autorizada"><Input type="number" min="1" max={d.cantidad_solicitada} step="1" required value={formulario.cantidad_aprobada} onChange={(e) => editar("cantidad_aprobada", e.target.value)} /></Field><Field label="Válida desde"><Input type="date" required value={formulario.vigencia_desde} onChange={(e) => editar("vigencia_desde", e.target.value)} /></Field><Field label="Válida hasta"><Input type="date" min={formulario.vigencia_desde || undefined} required value={formulario.vigencia_hasta} onChange={(e) => editar("vigencia_hasta", e.target.value)} /></Field></div>}
          {aprobado && d.vigencia_sugerida && <p className="text-xs text-texto-debil">Sugerida según los parámetros: {d.vigencia_sugerida.dias} días desde la solicitud.</p>}
          {aprobado && d.puede_preparar_compra && !d.tipo_producto_compra && <Checkbox label="La autorización genera un pedido de compra"
            checked={compraManual} onChange={(e) => { setCompraManual(e.target.checked); clave.current = crypto.randomUUID(); }} />}
          {aprobado && compraActiva && (d.puede_preparar_compra
            ? <DatosPedidoCompra datos={compra} cambiar={cambiarCompra} solicitud={d} desde={formulario.vigencia_desde}
              hasta={formulario.vigencia_hasta} adjuntos={adjuntos} cambiarAdjunto={cambiarAdjunto} />
            : <p role="status">La aprobación de este producto requiere una persona designada para Auditoría Médica.</p>)}
        </>}
      </fieldset>
      {!valido && <p role="status" className="text-sm text-texto-suave">{aprobado ? "Para aprobar, completá motivo, evidencia, cantidad y ambas fechas de vigencia. La fecha final debe ser igual o posterior a la inicial." : "Completá los campos obligatorios para registrar la decisión."}</p>}
      <div className="flex flex-wrap gap-2"><Button type="submit" disabled={!valido || ocupado || bloqueado || conflicto}>{ocupado ? "Guardando…" : accion === "resolver" ? "Registrar decisión" : accion === "reenviar" ? "Reenviar solicitud" : "Confirmar anulación"}</Button><Button type="button" variant="ghost" disabled={ocupado} onClick={() => { setAccion(""); setError(null); }}>Cancelar</Button></div>
    </form>}
  </section>;
}
