import { useEffect, useRef, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { Button, Field, Input, Modal, Select, Textarea } from "@/components/ui";
import { Buscador } from "@/components/ui/filtros";
import { ErrorTicketera, SelectorArchivos } from "./componentes";
import {
  CONFIG_ARCHIVOS_PEDIDO, construirMultipart, filaPrestacion, fechaIndicacionMax, formularioInicial, hoyISO, mensajeSinAutorizacion, opcionesPrestacion, validarArchivosPedido, validarSolicitud,
} from "./autorizacionesTicket.js";

const ALERTAS = [{ id: "ninguna", nombre: "Sin alerta" }, { id: "urgente", nombre: "Urgente" }, { id: "amparo", nombre: "Amparo judicial" }];

/** Alta de un pedido de autorización (una o más prestaciones) desde el ticket. */
export default function NuevaSolicitudTicket({ financiadorId, ticketId, scope, onClose, onCreada }) {
  const hoy = hoyISO();
  const [formulario, setFormulario] = useState(() => formularioInicial(hoy));
  const [afiliado, setAfiliado] = useState(null);
  const [texto, setTexto] = useState("");
  const [busqueda, setBusqueda] = useState("");
  const [error, setError] = useState(null);
  const [intentado, setIntentado] = useState(false);
  const [ocupado, setOcupado] = useState(false);
  const clave = useRef(crypto.randomUUID());
  const enVuelo = useRef(false);

  useEffect(() => {
    const espera = setTimeout(() => setBusqueda(texto.trim()), 300);
    return () => clearTimeout(espera);
  }, [texto]);

  const parametros = new URLSearchParams({ financiador: financiadorId, ticket: ticketId });
  if (afiliado) parametros.set("afiliado", afiliado.id); else if (busqueda) parametros.set("search", busqueda);
  const opciones = useQuery({
    queryKey: [...scope, "opciones-solicitud-ticket", parametros.toString()],
    queryFn: () => api.get(`/autorizaciones-cobertura/opciones-ticket/?${parametros}`),
    placeholderData: keepPreviousData, retry: false,
  });
  const catalogo = opciones.data || {};
  const prestaciones = opcionesPrestacion(catalogo.prestaciones, catalogo.sin_autorizacion);
  const sinAutorizacion = new Set(prestaciones.filter((p) => p.sinAutorizacion).map((p) => String(p.id)));

  const editar = (cambios) => { setFormulario((f) => ({ ...f, ...cambios })); clave.current = crypto.randomUUID(); };
  const elegirAfiliado = (elegido) => {
    setAfiliado(elegido);
    editar({ prestaciones: [filaPrestacion()] });
  };
  const editarFila = (i, cambios) => editar({ prestaciones: formulario.prestaciones.map((p, j) => (j === i ? { ...p, ...cambios } : p)) });
  const quitarFila = (i) => editar({ prestaciones: formulario.prestaciones.filter((_, j) => j !== i) });

  const errores = [...(afiliado ? [] : ["Elegí el afiliado."]), ...validarSolicitud(formulario, hoy, sinAutorizacion)];
  const amparo = formulario.alerta === "amparo";

  async function guardar(event) {
    event.preventDefault();
    if (enVuelo.current) return;
    setIntentado(true);
    if (errores.length) return;
    enVuelo.current = true; setOcupado(true); setError(null);
    try {
      const datos = construirMultipart({ ticket: ticketId, afiliado: afiliado.id, formulario, clave: clave.current });
      await api.multipart(`/autorizaciones-cobertura/desde-ticket/?financiador=${financiadorId}`, datos);
      await onCreada();
    } catch (e) { setError(e); }
    finally { enVuelo.current = false; setOcupado(false); }
  }

  const erroresIndicacion = validarArchivosPedido(formulario.indicacion_medica);
  const erroresDocumentacion = validarArchivosPedido(formulario.documentacion);
  const instituciones = catalogo.instituciones || [];

  return <Modal title="Nueva solicitud de autorización" onClose={() => { if (!ocupado) onClose(); }} width={760}>
    <form className="space-y-4" onSubmit={guardar} noValidate>
      <p className="text-sm text-texto-debil">El prestador se define después, en la auditoría. Podés indicar el que propone el afiliado.</p>
      {error && <ErrorTicketera error={error} />}
      {opciones.error && <ErrorTicketera error={opciones.error} reintentar={opciones.refetch} />}

      <div><p className="mb-1.5 text-base font-semibold text-texto-suave">Afiliado</p>{afiliado
        ? <div className="flex items-center gap-3 rounded-md border border-borde bg-superficie-2 p-3"><div className="min-w-0 flex-1"><p className="font-semibold">{afiliado.nombre}</p><p className="text-sm text-texto-debil">{afiliado.numero} · Doc. {afiliado.documento}</p></div><Button type="button" size="sm" variant="ghost" onClick={() => elegirAfiliado(null)}>Cambiar</Button></div>
        : <div className="space-y-2">
          <Buscador valor={texto} onChange={setTexto} maxLength={120} aria-label="Buscar afiliado por nombre, número o documento" placeholder="Nombre, número o documento…" />
          <div className="overflow-hidden rounded-md border border-borde" aria-live="polite">{opciones.isFetching && !opciones.data ? <p className="p-3 text-sm text-texto-debil">Buscando…</p>
            : (catalogo.afiliados || []).length ? <>
              {!busqueda && <p className="bg-superficie-2 px-3 py-1.5 text-xs text-texto-debil">Sugeridos según la identificación del solicitante del ticket</p>}
              <ul>{catalogo.afiliados.map((a) => <li key={a.id}><button type="button" onClick={() => elegirAfiliado(a)} className="w-full border-t border-division px-3 py-2 text-left first:border-t-0 hover:bg-superficie-2"><span className="block text-sm font-semibold">{a.nombre}</span><span className="block text-xs text-texto-debil">{a.numero} · Doc. {a.documento}</span></button></li>)}</ul></>
            : <p className="p-3 text-sm text-texto-debil">{busqueda ? `Sin afiliados vigentes para «${busqueda}».` : "Buscá al afiliado por nombre, número o documento."}</p>}</div>
        </div>}</div>

      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Tipo de pedido"><Select value={formulario.tipo_pedido} onChange={(e) => editar({ tipo_pedido: e.target.value })}><option value="">Elegí un tipo</option>{(catalogo.tipos || []).map((t) => <option key={t.id} value={t.id}>{t.nombre}</option>)}</Select></Field>
        <Field label="Fecha de solicitud"><Input type="date" max={hoy} value={formulario.fecha_solicitud} onChange={(e) => editar({ fecha_solicitud: e.target.value })} /></Field>
        <Field label="Fecha de emisión de la indicación (opcional)"><Input type="date" max={fechaIndicacionMax(formulario, hoy)} value={formulario.fecha_indicacion} onChange={(e) => editar({ fecha_indicacion: e.target.value })} /></Field>
        <Field label="Médico solicitante"><Input maxLength={160} value={formulario.medico_solicitante} onChange={(e) => editar({ medico_solicitante: e.target.value })} /></Field>
        <Field label="Matrícula"><Input maxLength={40} value={formulario.matricula} onChange={(e) => editar({ matricula: e.target.value })} /></Field>
        <Field label="Diagnóstico CIE-10 (opcional)"><Input maxLength={10} placeholder="Ej.: M54.5" value={formulario.diagnostico_cie10} onChange={(e) => editar({ diagnostico_cie10: e.target.value })} /></Field>
        <Field label="Prestador propuesto por el afiliado (opcional)"><Select value={formulario.prestador} onChange={(e) => editar({ prestador: e.target.value })}><option value="">Sin prestador definido</option>{instituciones.map((i) => <option key={i.id} value={i.id}>{i.nombre}</option>)}</Select></Field>
        {!formulario.prestador && <Field label="Otro prestador (texto libre)"><Input maxLength={160} value={formulario.prestador_texto} onChange={(e) => editar({ prestador_texto: e.target.value })} /></Field>}
      </div>

      <fieldset className="space-y-2"><legend className="mb-1.5 text-base font-semibold text-texto-suave">Prestaciones</legend>
        {!afiliado && <p className="text-sm text-texto-debil">Elegí primero al afiliado para ver las prestaciones.</p>}
        {formulario.prestaciones.map((fila, i) => <div key={i} className="grid grid-cols-[1fr_6rem_auto] items-end gap-2">
          <Field label={`Prestación ${i + 1}`}><Select disabled={!afiliado} value={fila.comun} onChange={(e) => editarFila(i, { comun: e.target.value })}><option value="">Elegí una prestación</option>{prestaciones.filter((p) => String(p.id) === fila.comun || !formulario.prestaciones.some((o) => o.comun === String(p.id))).map((p) => <option key={p.id} value={p.id}>{p.etiqueta}</option>)}</Select></Field>
          <Field label="Cantidad"><Input type="number" min="1" step="1" value={fila.cantidad} onChange={(e) => editarFila(i, { cantidad: e.target.value })} /></Field>
          <Button type="button" variant="ghost" size="sm" disabled={formulario.prestaciones.length === 1} aria-label={`Quitar prestación ${i + 1}`} onClick={() => quitarFila(i)}>Quitar</Button>
        </div>)}
        {prestaciones.filter((p) => p.sinAutorizacion && formulario.prestaciones.some((fila) => fila.comun === String(p.id))).map((p) => <p key={p.id} role="status" className="rounded-md bg-superficie-2 p-3 text-sm">{mensajeSinAutorizacion(p)}</p>)}
        <Button type="button" size="sm" variant="secondary" disabled={!afiliado || formulario.prestaciones.length >= 20} onClick={() => editar({ prestaciones: [...formulario.prestaciones, filaPrestacion()] })}>Agregar prestación</Button>
      </fieldset>

      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Alerta"><Select value={formulario.alerta} onChange={(e) => editar({ alerta: e.target.value, ...(e.target.value === "amparo" ? {} : { amparo_limite: "", oficio: null }) })}>{(catalogo.alertas?.length ? catalogo.alertas : ALERTAS).map((a) => <option key={a.id} value={a.id}>{a.nombre}</option>)}</Select></Field>
        {amparo && <Field label="Fecha límite"><Input type="date" min={hoy} value={formulario.amparo_limite} onChange={(e) => editar({ amparo_limite: e.target.value })} /></Field>}
      </div>
      {amparo && <Field label="Oficio (PDF)"><Input type="file" accept="application/pdf,.pdf" onChange={(e) => editar({ oficio: e.target.files[0] || null })} /></Field>}

      <Field label="Observación (opcional)"><Textarea maxLength={1000} rows={3} value={formulario.justificacion} onChange={(e) => editar({ justificacion: e.target.value })} /></Field>
      <SelectorArchivos label="Indicación médica" archivos={formulario.indicacion_medica} onChange={(f) => editar({ indicacion_medica: f })} config={CONFIG_ARCHIVOS_PEDIDO} errores={erroresIndicacion} />
      <SelectorArchivos label="Documentación" archivos={formulario.documentacion} onChange={(f) => editar({ documentacion: f })} config={CONFIG_ARCHIVOS_PEDIDO} errores={erroresDocumentacion} />
      <SelectorArchivos label="Rechazo conformado del prestador capitado (opcional)" archivos={formulario.rechazo_conformado} onChange={(f) => editar({ rechazo_conformado: f })} config={CONFIG_ARCHIVOS_PEDIDO} errores={validarArchivosPedido(formulario.rechazo_conformado)} />

      {intentado && errores.length > 0 && <ul role="alert" className="space-y-1 rounded-md bg-badge-error-bg p-3 text-sm text-badge-error-fg">{errores.map((m) => <li key={m}>{m}</li>)}</ul>}
      <div className="flex gap-2"><Button type="submit" disabled={ocupado}>{ocupado ? "Creando…" : "Crear solicitud"}</Button><Button type="button" variant="secondary" disabled={ocupado} onClick={onClose}>Cancelar</Button></div>
    </form>
  </Modal>;
}
