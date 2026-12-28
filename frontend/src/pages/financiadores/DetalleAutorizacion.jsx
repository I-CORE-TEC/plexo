import { useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/api/client";
import { POR_PAGINA } from "@/api/queries";
import DatosPedidoCompra, { datosCompraIniciales } from "./DatosPedidoCompra";
import { errorFinanciador } from "@/api/financiadores";
import { Ayuda, Badge, Button, Checkbox, Field, Input, Modal, Select, Spinner, Textarea } from "@/components/ui";
import EtiquetaPlazo from "@/components/financiadores/EtiquetaPlazo";
import { Paginacion } from "@/components/ui/paginacion";
import { fechaHora, plural } from "@/lib/format";
import { textoSinAcciones } from "@/lib/plazoAutorizacion";
import { cuerpoEleccion, etiquetasPrestador, formatoArancel, motivoEleccionValido, MOTIVO_OTRO, textoComprobante } from "./prestadorSugerido";
import { ACCIONES, DECISIONES, cuerpoDecision, decisionValida, decisionesCircuito, destinosDerivar, destinosSegunProducto, valoresGerencia } from "./circuito/circuito";
import { compraCompleta, envioConCompra } from "./pedidoCompra.js";
import ValidacionesSolicitud from "./ValidacionesSolicitud.jsx";
import { MENSAJE_SOLO_GERENCIA, bloqueadoSoloGerencia, cuerpoMotivoAdvertencia, destinosPermitidos, motivoAdvertenciaCompleto, requiereMotivoAdvertencia } from "./validacionesSolicitud.js";

function MotivoAdvertencia({ valor, onChange }) {
  return <Field label="Motivo para seguir con advertencias" ayuda="Queda registrado en el historial de la solicitud."><Textarea required maxLength={255} value={valor} onChange={(e) => onChange(e.target.value)} /></Field>;
}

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
      <div className="flex flex-wrap items-center gap-2"><EstadoAutorizacion estado={d.estado} />{d.situacion && <Badge tone={d.autorizada_parcial ? "amber" : "gray"}>{d.situacion}</Badge>}{d.alerta && <Badge tone="error">{d.alerta}</Badge>}<Badge tone="gray">{etiquetaOrigen(d)}</Badge>{d.urgente && !d.alerta && <Badge tone="error">Urgente</Badge>}</div>
      <dl className="grid gap-3 text-sm sm:grid-cols-2">
        {[["Institución", d.institucion_nombre || "Sin prestador — se elige en la auditoría"], ["Financiador", d.financiador_nombre], ["Afiliado", d.afiliado_nombre], ["Número de afiliado", d.afiliado_numero], ["Documento", d.documento], ["Prestación", d.prestacion_nombre], ["Cantidad solicitada", d.cantidad_solicitada], ["Plazo de respuesta", d.plazo_respuesta ? <span className="inline-flex flex-wrap items-center gap-2">{fechaHora(d.plazo_respuesta)}<EtiquetaPlazo plazo={d.plazo_respuesta} estado={d.estado} /></span> : "Sin plazo de respuesta"], ["Cargada por", d.creado_por_nombre], ["Fecha de carga", fechaHora(d.creado)]].map(([label, valor]) => <div key={label}><dt className="text-texto-debil">{label}</dt><dd className="mt-1 break-words font-semibold">{valor ?? "—"}</dd></div>)}
      </dl>
      {d.pedido && <PedidoMesaEntradas pedido={d.pedido} solicitudId={d.id} parametros={parametros} />}
      <ValidacionesSolicitud validaciones={d.validaciones} solicitudId={d.id} />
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
      {["pendiente", "observada"].includes(d.estado) && (d.etapa_texto || d.plazo_texto) && <p className="text-sm text-texto-suave">{d.etapa_texto && <>Etapa actual: <span className="font-semibold">{d.etapa_texto}</span></>}{d.etapa_texto && d.plazo_texto && " · "}{d.plazo_texto}</p>}
      {d.dictamenes?.length > 0 && <section className="space-y-2"><h3 className="font-semibold">Dictámenes</h3>
        <ul className="space-y-2">{d.dictamenes.map((x) => <li key={x.id} className="rounded-md bg-superficie-2 p-3 text-sm"><p className="font-semibold">{x.area_texto}: {x.decision_texto}</p>
          {x.decision === "autorizar" && <p className="mt-1">{plural(Number(x.cantidad), "unidad", "unidades")} · Del {fecha(x.vigencia_desde)} al {fecha(x.vigencia_hasta)}</p>}
          {x.motivo_rechazo_texto && <p className="mt-1">Motivo de rechazo: {x.motivo_rechazo_texto}</p>}
          {x.motivo && <p className="mt-1 whitespace-pre-wrap break-words">{x.motivo}</p>}
          <p className="mt-1 text-texto-debil">{fechaHora(x.creado)} · {x.usuario_nombre || "Usuario registrado"}</p></li>)}</ul></section>}
      {d.comprobante && <section className="flex flex-wrap items-center gap-2 rounded-md bg-superficie-2 p-3 text-sm" aria-label="Comprobante">
        <span className="font-semibold">{textoComprobante(d.comprobante)}</span><span className="text-texto-debil">· {fechaHora(d.comprobante.emitido_en)}</span>
        <DescargaComprobante solicitud={d.id} comprobante={d.comprobante} parametros={parametros} />
      </section>}
      {d.puede_elegir_prestador && <ElegirPrestador key={`prestador:${d.id}:${d.revision}`} solicitud={d} ambito={ambito} scope={scope} refrescar={consulta.refetch} bloqueado={ocupadoClinica || consulta.isFetching} />}
      <AccionesCircuito key={`circuito:${d.id}:${d.revision}`} solicitud={d} ambito={ambito} refrescar={consulta.refetch} onGuardado={onGuardado} bloqueado={ocupadoClinica || consulta.isFetching} />
      <AccionesAutorizacion key={`${d.id}:${d.revision}`} solicitud={d} ambito={ambito} refrescar={consulta.refetch} onGuardado={onGuardado} bloqueado={ocupadoClinica || consulta.isFetching} />
      <section className="border-t border-division pt-4"><h3 className="font-semibold">Historial de la solicitud</h3>
        <ol className="mt-3 space-y-3">{(d.historial || []).map((h) => <li key={h.id} className="border-l-2 border-division pl-3 text-sm"><p className="font-semibold">{ESTADOS_AUTORIZACION[h.estado] || h.accion}</p>{h.etapa_texto && <p className="mt-1">{h.etapa_anterior_texto && h.etapa_anterior !== h.etapa ? `${h.etapa_anterior_texto} → ${h.etapa_texto}` : h.etapa_texto}{h.decision && ` · Decisión: ${DECISIONES[h.decision] || h.decision}`}</p>}<p className="mt-1 whitespace-pre-wrap break-words">{h.motivo}</p>{h.motivo_advertencia && <p className="mt-1 whitespace-pre-wrap break-words">Advertencias aceptadas: {h.motivo_advertencia}</p>}<p className="mt-1 text-texto-debil">{fechaHora(h.creado)} · {h.usuario_nombre || "Usuario registrado"}</p></li>)}</ol>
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

function DescargaComprobante({ solicitud, comprobante, parametros }) {
  const contenedor = useRef(null);
  const enVuelo = useRef(false);
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState(null);
  const vigente = () => Boolean(contenedor.current?.isConnected);
  async function descargar() {
    if (enVuelo.current) return;
    enVuelo.current = true; setOcupado(true); setError(null);
    try { await api.download(`/autorizaciones-cobertura/${solicitud}/comprobante/?${parametros}`, `${comprobante.numero || "nota-de-negativa"}.pdf`, vigente); }
    catch (e) { if (vigente()) setError(e); }
    finally { enVuelo.current = false; if (vigente()) setOcupado(false); }
  }
  return <span ref={contenedor} className="inline-flex flex-col items-start gap-1">
    <Button type="button" size="sm" variant="secondary" disabled={ocupado} onClick={descargar}>{ocupado ? "Descargando…" : "Descargar PDF"}</Button>
    {error && <ErrorAutorizacion error={error} />}
  </span>;
}

// Elección del prestador en la auditoría (#387): lista sugerida por zona y arancel; elegir otro que el primero exige motivo.
function ElegirPrestador({ solicitud: d, ambito, scope, refrescar, bloqueado }) {
  const qc = useQueryClient();
  const parametros = new URLSearchParams(ambito).toString();
  const sugeridos = useQuery({
    queryKey: [...scope, "prestadores-sugeridos", d.id, d.revision, parametros],
    queryFn: () => api.get(`/autorizaciones-cobertura/${d.id}/prestadores-sugeridos/?${parametros}`),
    gcTime: 0, retry: false,
  });
  const [elegido, setElegido] = useState(null); // { posicion, prestador } cuando requiere motivo
  const [motivo, setMotivo] = useState("");
  const [texto, setTexto] = useState("");
  const [error, setError] = useState(null);
  const [ocupado, setOcupado] = useState(false);
  const enVuelo = useRef(false);
  const clave = useRef(crypto.randomUUID());
  const lista = sugeridos.data?.prestadores || [];
  const motivos = sugeridos.data?.eleccion_prestador || [];
  const conflicto = error?.status === 409 || (error?.status === 400 && /cambi[oó]|actualiz/i.test(errorFinanciador(error)));
  const abrir = (posicion, prestador) => { setElegido({ posicion, prestador }); setMotivo(""); setTexto(""); setError(null); clave.current = crypto.randomUUID(); };
  async function enviar(posicion, prestador) {
    if (bloqueado || enVuelo.current || conflicto || !motivoEleccionValido(posicion, motivo, texto)) return;
    enVuelo.current = true; setOcupado(true); setError(null);
    try {
      await api.post(`/autorizaciones-cobertura/${d.id}/elegir-prestador/?${parametros}`, cuerpoEleccion({ revision: d.revision, institucion: prestador.institucion, posicion, motivo, texto, clave: clave.current }));
      setElegido(null);
      await qc.invalidateQueries({ queryKey: scope });
    } catch (e) { setError(e); }
    finally { enVuelo.current = false; setOcupado(false); }
  }
  return <section className="space-y-3 border-t border-division pt-4" aria-labelledby={`prestador-${d.id}`}>
    <h3 id={`prestador-${d.id}`} className="font-semibold">Prestador</h3>
    {sugeridos.isLoading ? <Spinner label="Buscando prestadores…" /> : sugeridos.error ? <ErrorAutorizacion error={sugeridos.error} reintentar={sugeridos.refetch} /> : <>
      <p className="text-sm text-texto-suave">{sugeridos.data.sin_zona ? "El afiliado no tiene zona determinada." : `Zona del afiliado: ${sugeridos.data.zona_afiliado}.`} Elegí el prestador que atenderá la prestación.</p>
      {sugeridos.data.aviso && <p role="status" className="rounded-md bg-badge-amber-bg p-3 text-sm text-badge-amber-fg">{sugeridos.data.aviso}</p>}
      {error && !elegido && <ErrorAutorizacion error={error} reintentar={conflicto ? refrescar : undefined} />}
      {lista.length > 0 && <ul className="space-y-2">{lista.map((p, i) => <li key={p.institucion} className="rounded-md border border-borde bg-superficie p-3 text-sm">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div><p className="flex flex-wrap items-center gap-2 font-semibold">{p.nombre}{etiquetasPrestador(p, i).map((e) => <Badge key={e} tone={e === "Sugerido" ? "green" : "gray"}>{e}</Badge>)}</p>
            <p className="mt-1 text-texto-debil">{[p.direccion, p.zona].filter(Boolean).join(" · ") || "Sin dirección"} · Arancel {formatoArancel(p.arancel)}</p></div>
          <Button type="button" size="sm" variant={i === 0 ? "primary" : "secondary"} disabled={bloqueado || ocupado || conflicto} aria-label={`Elegir ${p.nombre}`} onClick={() => i === 0 ? enviar(0, p) : abrir(i, p)}>{ocupado && i === 0 ? "Guardando…" : "Elegir"}</Button>
        </div>
        {elegido?.posicion === i && i > 0 && <form className="mt-3 space-y-3 border-t border-division pt-3" onSubmit={(e) => { e.preventDefault(); enviar(i, p); }}>
          {error && <ErrorAutorizacion error={error} reintentar={conflicto ? refrescar : undefined} />}
          <p className="text-texto-suave">No es el prestador sugerido: indicá el motivo de la elección.</p>
          <Field label="Motivo de la elección"><Select required value={motivo} onChange={(e) => { setMotivo(e.target.value); clave.current = crypto.randomUUID(); }}><option value="">Elegí un motivo</option>{motivos.map((m) => <option key={m} value={m}>{m}</option>)}</Select></Field>
          {motivo === MOTIVO_OTRO && <Field label="Detalle del motivo"><Textarea required maxLength={255} value={texto} onChange={(e) => { setTexto(e.target.value); clave.current = crypto.randomUUID(); }} /></Field>}
          <div className="flex flex-wrap gap-2"><Button type="submit" size="sm" disabled={ocupado || bloqueado || conflicto || !motivoEleccionValido(i, motivo, texto)}>{ocupado ? "Guardando…" : "Confirmar prestador"}</Button><Button type="button" size="sm" variant="ghost" disabled={ocupado} onClick={() => { setElegido(null); setError(null); }}>Cancelar</Button></div>
        </form>}
      </li>)}</ul>}
    </>}
  </section>;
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
  const [formulario, setFormulario] = useState({ decision: "", motivo: "", evidencia: "", numero_externo: "", cantidad_aprobada: String(d.cantidad_solicitada), vigencia_desde: d.vigencia_sugerida?.desde ?? "", vigencia_hasta: d.vigencia_sugerida?.hasta ?? "", justificacion: "", motivo_advertencia: "" });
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
  const destinoAprobar = aprobado ? "aprobar" : "";
  const soloGerencia = accion === "resolver" && bloqueadoSoloGerencia(d.validaciones, destinoAprobar);
  const pideMotivo = accion === "resolver" && requiereMotivoAdvertencia(d.validaciones, destinoAprobar);
  const motivoOk = accion !== "resolver" || (!soloGerencia && motivoAdvertenciaCompleto(d.validaciones, destinoAprobar, formulario.motivo_advertencia));
  const valido = motivoOk && (accion === "resolver" ? formulario.decision && formulario.motivo.trim() && (!aprobado || (formulario.evidencia.trim() && Number(formulario.cantidad_aprobada) > 0 && fechasValidas && puedeAprobarCompra)) : accion === "reenviar" ? formulario.justificacion.trim() : formulario.motivo.trim());

  async function guardar(event) {
    event.preventDefault();
    if (!valido || bloqueado || enVuelo.current || conflicto) return;
    enVuelo.current = true; setOcupado(true); setError(null);
    const body = accion === "resolver" ? {
      decision: formulario.decision, motivo: formulario.motivo.trim(), evidencia: formulario.evidencia.trim(), numero_externo: formulario.numero_externo.trim(),
      ...(aprobado ? cuerpoMotivoAdvertencia(d.validaciones, "aprobar", formulario.motivo_advertencia) : {}),
      ...(aprobado ? { cantidad_aprobada: Number(formulario.cantidad_aprobada), vigencia_desde: formulario.vigencia_desde, vigencia_hasta: formulario.vigencia_hasta } : {}),
    } : accion === "reenviar" ? { justificacion: formulario.justificacion.trim() } : { motivo: formulario.motivo.trim() };
    try {
      const url = `/autorizaciones-cobertura/${d.id}/${accion}/?${new URLSearchParams(ambito)}`;
      const entrada = { ...body, revision: d.revision, clave: clave.current };
      if (accion === "resolver" && aprobado && compraActiva) {
        const envio = envioConCompra(entrada, compra, adjuntos);
        await (envio.multipart ? api.multipart(url, envio.cuerpo) : api.post(url, envio.cuerpo));
      } else await api.post(url, entrada);
      await onGuardado("Solicitud actualizada. La decisión no registra una prestación realizada.", { accion, id: d.id });
    } catch (e) { setError(e); }
    finally { enVuelo.current = false; setOcupado(false); }
  }

  if (!d.puede_resolver && !d.puede_reenviar && !d.puede_anular) return d.acciones_circuito?.length ? null : <p className="text-sm text-texto-debil">{d.motivo_sin_acciones === "en_circuito" ? "La solicitud está en el circuito entre áreas: la mueve el área que la tiene." : textoSinAcciones(d.motivo_sin_acciones, d.plazo_respuesta, fechaHora)}</p>;
  return <section className="space-y-3 border-t border-division pt-4">
    {!accion ? <div className="flex flex-wrap gap-2">
      {d.puede_resolver && <><Button disabled={bloqueado} onClick={() => setAccion("resolver")}>Resolver solicitud</Button><Ayuda>Aprobar habilita la prestación dentro de su vigencia y cantidad. No registra una atención realizada, no aumenta el cupo del plan ni acepta un copago.</Ayuda></>}
      {d.puede_reenviar && <Button variant="secondary" disabled={bloqueado} onClick={() => setAccion("reenviar")}>Responder observación</Button>}
      {d.puede_anular && <Button variant="ghost" disabled={bloqueado} onClick={() => setAccion("anular")}>Anular solicitud</Button>}
    </div> : <form className="space-y-3" onSubmit={guardar}>
      {error && <ErrorAutorizacion error={error} reintentar={conflicto ? refrescar : undefined} />}
      {conflicto && <p className="text-sm text-texto-debil">La solicitud cambió mientras la revisabas. Actualizala y revisá la nueva decisión antes de continuar.</p>}
      <fieldset disabled={ocupado || bloqueado || conflicto} className="space-y-3">
        {accion === "resolver" && <Field label="Decisión"><Select required value={formulario.decision} onChange={(e) => editar("decision", e.target.value)}><option value="">Seleccioná una decisión</option><option value="observar">Observar</option>{!d.compra_por_circuito && <option value="aprobar">Aprobar</option>}<option value="rechazar">Rechazar</option></Select></Field>}
        {accion === "resolver" && d.compra_por_circuito && <p className="text-sm text-texto-debil">Los medicamentos, prótesis y órtesis se autorizan con el dictamen de Auditoría Médica. Para autorizar, derivá la solicitud.</p>}
        {accion === "reenviar" ? <Field label="Justificación actualizada" ayuda="Incluí sólo lo necesario para responder al financiador."><Textarea required maxLength={1000} value={formulario.justificacion} onChange={(e) => editar("justificacion", e.target.value)} /></Field> : <Field label={accion === "anular" ? "Motivo de anulación" : "Motivo de la decisión"}><Textarea required maxLength={255} value={formulario.motivo} onChange={(e) => editar("motivo", e.target.value)} /></Field>}
        {accion === "resolver" && <>
          <Field label="Evidencia de la decisión" ayuda={aprobado ? "Obligatoria para aprobar. Referencia o constancia de la revisión administrativa." : "Referencia o constancia de la revisión administrativa, si corresponde."}><Textarea required={aprobado} maxLength={1000} value={formulario.evidencia} onChange={(e) => editar("evidencia", e.target.value)} /></Field>
          <Field label="Número externo (opcional)"><Input maxLength={120} value={formulario.numero_externo} onChange={(e) => editar("numero_externo", e.target.value)} /></Field>
          {aprobado && <div className="grid gap-3 sm:grid-cols-3"><Field label="Cantidad autorizada"><Input type="number" min="1" max={d.cantidad_solicitada} step="1" required value={formulario.cantidad_aprobada} onChange={(e) => editar("cantidad_aprobada", e.target.value)} /></Field><Field label="Válida desde"><Input type="date" required value={formulario.vigencia_desde} onChange={(e) => editar("vigencia_desde", e.target.value)} /></Field><Field label="Válida hasta"><Input type="date" min={formulario.vigencia_desde || undefined} required value={formulario.vigencia_hasta} onChange={(e) => editar("vigencia_hasta", e.target.value)} /></Field></div>}
          {soloGerencia && <p role="status" className="rounded-md bg-badge-error-bg p-3 text-sm text-badge-error-fg">{MENSAJE_SOLO_GERENCIA}</p>}
          {pideMotivo && !soloGerencia && <MotivoAdvertencia valor={formulario.motivo_advertencia} onChange={(v) => editar("motivo_advertencia", v)} />}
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

// Acciones del circuito entre áreas (#383): derivar, dictaminar, resolver como Gerencia y cerrar.
function AccionesCircuito({ solicitud: d, ambito, refrescar, onGuardado, bloqueado }) {
  const acciones = d.acciones_circuito || [];
  const circuito = useQuery({
    queryKey: ["circuito-autorizaciones", String(ambito.financiador)],
    queryFn: () => api.get(`/autorizaciones-cobertura/circuito/?${new URLSearchParams(ambito)}`),
    enabled: acciones.length > 0, retry: false,
  });
  const [accion, setAccion] = useState("");
  const [f, setF] = useState({ area: "", decision: "", motivo: "", motivo_rechazo: "", numero_externo: "", cantidad_aprobada: String(d.cantidad_solicitada), vigencia_desde: "", vigencia_hasta: "", motivo_advertencia: "" });
  const [error, setError] = useState(null);
  const [ocupado, setOcupado] = useState(false);
  const enVuelo = useRef(false);
  const clave = useRef(crypto.randomUUID());
  const editar = (campo, valor) => { setF((previo) => ({ ...previo, [campo]: valor })); clave.current = crypto.randomUUID(); };
  const esCompra = Boolean(d.tipo_producto_compra);
  const [compra, setCompra] = useState(() => datosCompraIniciales(d.tipo_producto_compra));
  const [adjuntos, setAdjuntos] = useState({});
  const cambiarCompra = (campo, valor) => { setCompra((previo) => ({ ...previo, [campo]: valor })); clave.current = crypto.randomUUID(); };
  const cambiarAdjunto = (campo, archivo) => { setAdjuntos((previo) => ({ ...previo, [campo]: archivo })); clave.current = crypto.randomUUID(); };
  const elegir = (nueva) => {
    setAccion(nueva); setError(null);
    setF((previo) => ({ ...previo, decision: "", ...(nueva === "resolver_gerencia" ? valoresGerencia(d.compra_dictaminada) : {}) }));
    clave.current = crypto.randomUUID();
  };
  if (!acciones.length) return null;
  const conflicto = error?.status === 409 || (error?.status === 400 && /cambi[oó]|actualiz/i.test(errorFinanciador(error)));
  const todosDestinos = destinosSegunProducto(destinosDerivar(circuito.data, d.etapa), esCompra);
  const destinos = destinosPermitidos(todosDestinos, d.validaciones);
  const ocultos = todosDestinos.length - destinos.length;
  const pideMotivo = accion === "derivar" && requiereMotivoAdvertencia(d.validaciones, f.area);
  const motivos = circuito.data?.motivos_rechazo || [];
  const decisiones = decisionesCircuito(accion, d.etapa, esCompra);
  const autoriza = f.decision === "autorizar";
  // #389 (R18): al autorizar un medicamento, prótesis u órtesis, Auditoría Médica carga el pedido de compra.
  const conCompra = accion === "dictaminar" && autoriza && esCompra;
  const gerenciaCompra = accion === "resolver_gerencia" && autoriza && Boolean(d.compra_dictaminada);
  const valido = accion === "derivar" ? Boolean(f.area && f.motivo.trim() && !bloqueadoSoloGerencia(d.validaciones, f.area) && motivoAdvertenciaCompleto(d.validaciones, f.area, f.motivo_advertencia)) : accion === "cerrar" ? Boolean(f.motivo.trim()) : decisionValida(f, d.cantidad_solicitada) && (!conCompra || (d.puede_preparar_compra && compraCompleta(compra)));
  async function guardar(event) {
    event.preventDefault();
    if (!valido || bloqueado || enVuelo.current || conflicto) return;
    enVuelo.current = true; setOcupado(true); setError(null);
    const cuerpo = accion === "derivar" ? { area: f.area, motivo: f.motivo.trim(), ...cuerpoMotivoAdvertencia(d.validaciones, f.area, f.motivo_advertencia) }
      : accion === "cerrar" ? { motivo: f.motivo.trim(), ...(f.numero_externo.trim() ? { numero_externo: f.numero_externo.trim() } : {}) }
      : cuerpoDecision(f);
    try {
      const url = `/autorizaciones-cobertura/${d.id}/${accion.replaceAll("_", "-")}/?${new URLSearchParams(ambito)}`;
      const entrada = { ...cuerpo, revision: d.revision, clave: clave.current };
      const envio = conCompra ? envioConCompra(entrada, compra, adjuntos) : { multipart: false, cuerpo: entrada };
      await (envio.multipart ? api.multipart(url, envio.cuerpo) : api.post(url, envio.cuerpo));
      await onGuardado("Solicitud actualizada.", { accion, id: d.id });
    } catch (e) { setError(e); }
    finally { enVuelo.current = false; setOcupado(false); }
  }
  return <section className="space-y-3 border-t border-division pt-4" aria-label="Acciones del circuito entre áreas">
    {!accion ? <div className="flex flex-wrap gap-2">{acciones.map((a) => <Button key={a} variant="secondary" disabled={bloqueado} onClick={() => elegir(a)}>{ACCIONES[a] || a}</Button>)}</div>
      : <form className="space-y-3" onSubmit={guardar}>
        <h3 className="font-semibold">{ACCIONES[accion]}</h3>
        {error && <ErrorAutorizacion error={error} reintentar={conflicto ? refrescar : undefined} />}
        {conflicto && <p className="text-sm text-texto-debil">La solicitud cambió mientras la revisabas. Actualizala y revisá la nueva decisión antes de continuar.</p>}
        {circuito.error && <ErrorAutorizacion error={circuito.error} reintentar={circuito.refetch} />}
        <fieldset disabled={ocupado || bloqueado || conflicto} className="space-y-3">
          {accion === "derivar" && <Field label="Área de destino"><Select required value={f.area} onChange={(e) => editar("area", e.target.value)}><option value="">Elegí un área</option>{destinos.map((x) => <option key={x.id} value={x.id}>{x.nombre}</option>)}</Select></Field>}
          {accion === "derivar" && ocultos > 0 && <p role="status" className="text-sm text-texto-suave">{MENSAJE_SOLO_GERENCIA}</p>}
          {accion === "derivar" && esCompra && <p className="text-sm text-texto-debil">Los medicamentos, prótesis y órtesis se derivan siempre a Auditoría Médica.</p>}
          {pideMotivo && <MotivoAdvertencia valor={f.motivo_advertencia} onChange={(v) => editar("motivo_advertencia", v)} />}
          {(accion === "dictaminar" || accion === "resolver_gerencia") && <Field label="Decisión"><Select required value={f.decision} onChange={(e) => editar("decision", e.target.value)}><option value="">Elegí una decisión</option>{decisiones.map((x) => <option key={x} value={x}>{DECISIONES[x]}</option>)}</Select></Field>}
          {f.decision === "rechazar" && <Field label="Motivo de rechazo"><Select required value={f.motivo_rechazo} onChange={(e) => editar("motivo_rechazo", e.target.value)}><option value="">Elegí un motivo</option>{motivos.map((m) => <option key={m.id} value={m.id}>{m.nombre}</option>)}</Select></Field>}
          {gerenciaCompra && <p role="status" className="rounded-md bg-superficie-2 p-3 text-sm">Pedido de compra de Auditoría Médica · {d.compra_dictaminada.tiene_recupero ? "con recupero" : "sin recupero"} · {plural(d.compra_dictaminada.periodos, "período", "períodos")} de entrega. Gerencia aprueba la cantidad y vigencia dictaminadas; al cerrar se crea el caso de compra.</p>}
          {autoriza && <div className="grid gap-3 sm:grid-cols-3"><Field label="Cantidad autorizada" ayuda={`Hasta ${d.cantidad_solicitada}. Una cantidad menor es una autorización parcial.`}><Input type="number" min="1" max={d.cantidad_solicitada} step="1" required readOnly={gerenciaCompra} value={f.cantidad_aprobada} onChange={(e) => editar("cantidad_aprobada", e.target.value)} /></Field><Field label="Válida desde"><Input type="date" required readOnly={gerenciaCompra} value={f.vigencia_desde} onChange={(e) => editar("vigencia_desde", e.target.value)} /></Field><Field label="Válida hasta"><Input type="date" min={f.vigencia_desde || undefined} required readOnly={gerenciaCompra} value={f.vigencia_hasta} onChange={(e) => editar("vigencia_hasta", e.target.value)} /></Field></div>}
          {conCompra && (d.puede_preparar_compra
            ? <DatosPedidoCompra datos={compra} cambiar={cambiarCompra} solicitud={d} desde={f.vigencia_desde}
              hasta={f.vigencia_hasta} adjuntos={adjuntos} cambiarAdjunto={cambiarAdjunto} />
            : <p role="status">El pedido de compra lo carga una persona designada para Auditoría Médica.</p>)}
          {conCompra && <p className="text-sm text-texto-debil">El caso de compra se crea al cerrar la solicitud. Con «Requiere aprobación de Gerencia», antes pasa por Gerencia.</p>}
          <Field label="Motivo"><Textarea required maxLength={255} value={f.motivo} onChange={(e) => editar("motivo", e.target.value)} /></Field>
          {accion === "cerrar" && <Field label="Número externo (opcional)"><Input maxLength={120} value={f.numero_externo} onChange={(e) => editar("numero_externo", e.target.value)} /></Field>}
        </fieldset>
        {accion === "cerrar" && <p className="text-sm text-texto-suave">Cerrar aplica el último dictamen: si autorizaron, la solicitud queda aprobada.</p>}
        {!valido && <p role="status" className="text-sm text-texto-suave">Completá los campos obligatorios para registrar la acción.</p>}
        <div className="flex flex-wrap gap-2"><Button type="submit" disabled={!valido || ocupado || bloqueado || conflicto}>{ocupado ? "Guardando…" : "Confirmar"}</Button><Button type="button" variant="ghost" disabled={ocupado} onClick={() => { setAccion(""); setError(null); }}>Cancelar</Button></div>
      </form>}
  </section>;
}
