import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";

import { api } from "@/api/client";
import { errorFinanciador } from "@/api/financiadores";
import { Badge, Button, Card, Checkbox, Field, Input, Modal, Select, Spinner, Tabs, Textarea } from "@/components/ui";
import EtiquetaPlazo from "@/components/financiadores/EtiquetaPlazo";
import { ChipsFiltrosPadron } from "@/components/financiadores/FiltrosPadron";
import { EstadoVacio } from "@/components/ui/estados";
import { Buscador } from "@/components/ui/filtros";
import { fechaCalendario, fechaHora, plural } from "@/lib/format";
import { esAbierta } from "@/lib/plazoAutorizacion";
import DetalleAutorizacion, { etiquetaOrigen, ErrorAutorizacion, EstadoAutorizacion, ESTADOS_AUTORIZACION, PaginasAutorizacion } from "./DetalleAutorizacion";
import { POR_PAGINA } from "@/api/queries";
import InternacionesFinanciador from "./InternacionesFinanciador";
import { AREAS, TIPOS, areasBandeja, resumenArea } from "./circuito/circuito";

const CAMPOS = ["estado", "grupo", "hospital", "origen", "urgente", "desde", "hasta", "search", "area", "tipo", "mias"];
const ORIGENES_ETIQUETA = { manual: "Origen: manual", ticket: "Origen: ticket", institucion: "Origen: institución" };
const VACIOS = Object.fromEntries(CAMPOS.map((campo) => [campo, ""]));

export default function AutorizacionesFinanciador({ organizacion, scope }) {
  const [parametros, setParametros] = useSearchParams();
  const qc = useQueryClient();
  const filtros = Object.fromEntries(CAMPOS.map((campo) => [campo, parametros.get(campo) || ""]));
  if (!CAMPOS.some((campo) => parametros.has(campo))) filtros.estado = "pendiente";
  const [internaciones, verInternaciones] = useState(false);
  const [texto, setTexto] = useState(filtros.search);
  const [masFiltros, setMasFiltros] = useState(false);
  const [detalle, setDetalle] = useState(null);
  const [nuevaManual, setNuevaManual] = useState(false);
  const [mensaje, setMensaje] = useState("");
  const n = Number(parametros.get("page") || 1);
  const pagina = Number.isSafeInteger(n) && n > 0 ? n : 1;
  const query = new URLSearchParams({ financiador: organizacion.id, page: pagina, page_size: POR_PAGINA });
  Object.entries(filtros).forEach(([campo, valor]) => { if (valor) query.set(campo, valor); });
  // Los contadores respetan los filtros salvo el estado: es lo que eligen las pestañas.
  const queryConteos = new URLSearchParams({ financiador: organizacion.id });
  Object.entries(filtros).forEach(([campo, valor]) => { if (valor && !["estado", "grupo"].includes(campo)) queryConteos.set(campo, valor); });
  const consulta = useQuery({
    queryKey: [...scope, "autorizaciones", query.toString()],
    queryFn: () => api.get(`/autorizaciones-cobertura/?${query}`),
    gcTime: 0, retry: false,
  });
  const conteos = useQuery({
    queryKey: [...scope, "autorizaciones-conteos", queryConteos.toString()],
    queryFn: () => api.get(`/autorizaciones-cobertura/conteos/?${queryConteos}`),
    gcTime: 0, retry: false,
  });
  const circuito = useQuery({
    queryKey: [...scope, "circuito-autorizaciones", organizacion.id],
    queryFn: () => api.get(`/autorizaciones-cobertura/circuito/?financiador=${organizacion.id}`),
    retry: false,
  });
  const areas = areasBandeja(circuito.data);
  const puedeVerInternaciones = circuito.data?.areas_designadas?.some((area) => ["administrativa", "medica"].includes(area));
  const resumen = filtros.area ? resumenArea(conteos.data) : "";
  const filas = consulta.data?.results || [];
  const pestaña = filtros.grupo === "resueltas" ? "resueltas" : filtros.estado === "pendiente" ? "pendiente" : filtros.estado === "observada" ? "observada" : "todas";
  function aplicar(valores, page = 1) {
    const nuevos = new URLSearchParams({ financiador: organizacion.id });
    Object.entries(valores).forEach(([campo, valor]) => { if (valor) nuevos.set(campo, valor); });
    if (page > 1) nuevos.set("page", page);
    setParametros(nuevos);
  }
  // El texto se aplica al dejar de tipear; lo demás, al cambiar. El temporizador
  // lee el último estado para no pisar un filtro elegido mientras se escribía.
  const ultimo = useRef();
  ultimo.current = { filtros, aplicar };
  useEffect(() => { setTexto((t) => (t.trim() === filtros.search ? t : filtros.search)); }, [filtros.search]);
  useEffect(() => {
    if (texto.trim() === ultimo.current.filtros.search) return undefined;
    const espera = setTimeout(() => ultimo.current.aplicar({ ...ultimo.current.filtros, search: texto.trim() }), 300);
    return () => clearTimeout(espera);
  }, [texto]);
  const cambiar = (campo) => (event) => aplicar({ ...filtros, [campo]: event.target.value });
  const instituciones = consulta.data?.opciones?.instituciones || [];
  const nombreInstitucion = instituciones.find((h) => String(h.id) === filtros.hospital)?.nombre || `Institución ${filtros.hospital}`;
  const activos = [
    filtros.area && { clave: "area", etiqueta: `Área: ${AREAS[filtros.area] || filtros.area}` },
    filtros.tipo && { clave: "tipo", etiqueta: `Tipo: ${TIPOS.find(([valor]) => valor === filtros.tipo)?.[1] || filtros.tipo}` },
    filtros.mias && { clave: "mias", etiqueta: "Sólo mías" },
    filtros.search && { clave: "search", etiqueta: `Búsqueda: ${filtros.search}` },
    filtros.hospital && { clave: "hospital", etiqueta: nombreInstitucion },
    filtros.origen && { clave: "origen", etiqueta: ORIGENES_ETIQUETA[filtros.origen] || "Origen: institución" },
    filtros.urgente && { clave: "urgente", etiqueta: filtros.urgente === "true" ? "Urgentes" : "No urgentes" },
    filtros.desde && { clave: "desde", etiqueta: `Desde ${fechaCalendario(filtros.desde)}` },
    filtros.hasta && { clave: "hasta", etiqueta: `Hasta ${fechaCalendario(filtros.hasta)}` },
    filtros.estado && !["pendiente", "observada"].includes(filtros.estado) && { clave: "estado", etiqueta: `Estado: ${ESTADOS_AUTORIZACION[filtros.estado] || filtros.estado}` },
  ].filter(Boolean);
  const limpiar = () => aplicar({ ...VACIOS, estado: filtros.estado, grupo: filtros.grupo });
  const pestañas = [["pendiente", "Pendientes"], ["observada", "Observadas"], ["resueltas", "Resueltas"], ["todas", "Todas"]].map(([key, label]) => ({ key, label, cuenta: conteos.data?.[key] }));
  function cambiarPestaña(valor) {
    aplicar({ ...filtros, estado: ["pendiente", "observada"].includes(valor) ? valor : "", grupo: ["resueltas", "todas"].includes(valor) ? valor : "" });
  }
  // Tras resolver, sigue la próxima solicitud abierta y resoluble de esta página; si no hay, cierra.
  async function guardado(texto, { accion, id } = {}) {
    const actual = filas.findIndex((fila) => fila.id === id);
    const siguiente = accion === "resolver" ? [...filas.slice(actual + 1), ...filas.slice(0, Math.max(actual, 0))]
      .find((fila) => fila.id !== id && esAbierta(fila.estado) && fila.puede_resolver) : null;
    setDetalle(siguiente ? siguiente.id : null); setMensaje(texto);
    await qc.invalidateQueries({ queryKey: scope });
  }
  if (internaciones && puedeVerInternaciones) return <div className="space-y-4">
    <Button variant="secondary" onClick={() => verInternaciones(false)}>Volver a solicitudes</Button>
    <InternacionesFinanciador financiador={organizacion.id} scope={scope} circuito={circuito.data} />
  </div>;
  return <div className="space-y-5">
    {puedeVerInternaciones && <Button variant="secondary" onClick={() => verInternaciones(true)}>Internaciones</Button>}
    {mensaje && <p role="status" className="rounded-md bg-badge-green-bg p-3 text-sm text-badge-green-fg">{mensaje}</p>}
    {organizacion.carga_solicitudes_manuales && <Button type="button" onClick={() => setNuevaManual(true)}>Nueva solicitud manual</Button>}
    <Tabs variant="underline" tabs={pestañas} valor={pestaña} onChange={cambiarPestaña} />
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-[1.4fr_1fr_1fr_auto]">
        <Buscador aria-label="Buscar afiliado o referencia" placeholder="Buscar afiliado o referencia" maxLength={120} valor={texto} onChange={setTexto} />
        <Select aria-label="Institución" value={filtros.hospital} onChange={cambiar("hospital")}><option value="">Institución: todas</option>{filtros.hospital && !instituciones.some((h) => String(h.id) === filtros.hospital) && <option value={filtros.hospital}>Institución {filtros.hospital}</option>}{instituciones.map((h) => <option key={h.id} value={h.id}>{h.nombre}</option>)}</Select>
        <Select aria-label="Origen" value={filtros.origen} onChange={cambiar("origen")}><option value="">Origen: todas</option><option value="institucion">Institución</option><option value="manual">Manual</option><option value="ticket">Ticket</option></Select>
        <Select aria-label="Urgencia" value={filtros.urgente} onChange={cambiar("urgente")}><option value="">Urgencia: todas</option><option value="true">Urgentes</option><option value="false">No urgentes</option></Select>
        <button type="button" className="text-sm font-medium text-accent hover:underline" aria-expanded={masFiltros} onClick={() => setMasFiltros((valor) => !valor)}>Más filtros</button>
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Área"><Select value={filtros.area} onChange={cambiar("area")}><option value="">Todas las áreas</option>{filtros.area && !areas.some((a) => a.id === filtros.area) && <option value={filtros.area}>{AREAS[filtros.area] || filtros.area}</option>}{areas.map((a) => <option key={a.id} value={a.id}>{a.nombre}</option>)}</Select></Field>
        <Field label="Tipo"><Select value={filtros.tipo} onChange={cambiar("tipo")}>{TIPOS.map(([valor, nombre]) => <option key={valor} value={valor}>{nombre}</option>)}</Select></Field>
        <Checkbox label="Sólo mías" checked={filtros.mias === "true"} onChange={(event) => aplicar({ ...filtros, mias: event.target.checked ? "true" : "" })} />
      </div>
      {resumen && <p role="status" className="text-sm font-semibold text-texto-suave">{resumen}</p>}
      {masFiltros && <div className="grid gap-3 rounded-md border border-borde bg-superficie p-4 sm:grid-cols-3"><Field label="Estado de autorización"><Select value={filtros.estado} onChange={(event) => aplicar({ ...filtros, estado: event.target.value, grupo: event.target.value ? "" : "todas" })}><option value="">Todos los estados</option>{Object.entries(ESTADOS_AUTORIZACION).map(([valor, nombre]) => <option key={valor} value={valor}>{nombre}</option>)}</Select></Field><Field label="Solicitada desde"><Input type="date" value={filtros.desde} onChange={cambiar("desde")} /></Field><Field label="Solicitada hasta"><Input type="date" min={filtros.desde || undefined} value={filtros.hasta} onChange={cambiar("hasta")} /></Field></div>}
      <div className="flex flex-wrap items-center gap-2">
        <ChipsFiltrosPadron activos={activos} pendientes={texto.trim() !== filtros.search} quitar={(clave) => aplicar({ ...filtros, [clave]: "", ...(clave === "estado" ? { grupo: "todas" } : {}) })} limpiar={limpiar} />
        <Button type="button" variant="ghost" className="ml-auto" disabled={consulta.isFetching} onClick={() => { consulta.refetch(); conteos.refetch(); }}>Actualizar bandeja</Button>
      </div>
    </div>
    <Card className="overflow-hidden">{consulta.isLoading ? <Spinner label="Consultando autorizaciones…" /> : consulta.error ? <div className="p-4"><ErrorAutorizacion error={consulta.error} reintentar={consulta.refetch} />{pagina > 1 && <Button className="mt-3" variant="secondary" onClick={() => aplicar(filtros)}>Volver a la primera página</Button>}</div> : <>
      {!filas.length ? <EstadoVacio titulo="No hay solicitudes para estos filtros" detalle="Las solicitudes aparecerán en esta bandeja." /> : <div className="overflow-x-auto"><table className="w-full text-left text-sm"><thead className="border-b border-division bg-superficie-2 text-texto-debil"><tr>{["Afiliado", "Prestación", "Institución", "Etapa", "Alerta", "Solicitada", "Plazo", ""].map((nombre) => <th key={nombre} scope="col" className="px-4 py-3 font-semibold">{nombre}</th>)}</tr></thead><tbody>{filas.map((fila) => <tr key={fila.id} className="border-b border-division last:border-0">
        <td className="px-4 py-3 align-top"><span className="font-medium text-texto">{fila.afiliado_nombre}</span><p className="mt-1 text-xs text-texto-debil">{fila.afiliado_numero}</p></td>
        <td className="px-4 py-3 align-top">{fila.prestacion_nombre}<p className="mt-1 text-xs text-texto-debil">{plural(fila.cantidad_solicitada, "unidad", "unidades")} · <EstadoAutorizacion estado={fila.estado} /></p></td>
        <td className="px-4 py-3 align-top">{fila.institucion_nombre || <span className="text-texto-debil">Sin prestador</span>}{fila.origen !== "institucion" && <p className="mt-1"><Badge tone="gray">{etiquetaOrigen(fila)}</Badge></p>}</td>
        <td className="px-4 py-3 align-top">{fila.situacion || "—"}{["pendiente", "observada"].includes(fila.estado) && fila.etapa_texto && !(fila.situacion || "").includes(fila.etapa_texto) && <p className="mt-1 text-xs text-texto-debil">{fila.etapa_texto}</p>}<p className="mt-1 text-xs text-texto-debil">{fila.origen === "manual" ? "Origen manual" : "Origen institución"}</p></td>
        <td className="px-4 py-3 align-top">{fila.alerta ? <Badge tone={fila.urgente || fila.amparo_limite ? "error" : "amber"}>{fila.alerta}</Badge> : <span className="text-texto-debil">Sin alerta</span>}</td>
        <td className="px-4 py-3 align-top">{fechaHora(fila.creado)}<p className="mt-1 text-xs text-texto-debil">{fila.creado_por_nombre}</p></td>
        <td className="px-4 py-3 align-top">{fila.plazo_texto ? <>{fila.plazo_texto}{esAbierta(fila.estado) && fila.plazo_respuesta && <p className="mt-1 text-xs text-texto-debil">Respuesta al financiador: {fechaHora(fila.plazo_respuesta)}</p>}</> : esAbierta(fila.estado) && fila.plazo_respuesta ? <><EtiquetaPlazo plazo={fila.plazo_respuesta} estado={fila.estado} /><p className="mt-1 text-xs text-texto-debil">{fechaHora(fila.plazo_respuesta)}</p></> : <span className="text-texto-debil">—</span>}</td>
        <td className="px-4 py-3 align-top"><Button size="sm" variant="secondary" onClick={() => setDetalle(fila.id)}>{fila.puede_resolver ? "Resolver" : fila.acciones_circuito?.length ? "Gestionar" : "Ver"}</Button></td>
      </tr>)}</tbody></table></div>}
      <PaginasAutorizacion consulta={consulta} pagina={pagina} cambiar={(page) => aplicar(filtros, page)} />
    </>}</Card>
    {detalle && <DetalleAutorizacion id={detalle} ambito={{ financiador: organizacion.id }} scope={scope} consultaPrescripciones={organizacion.consulta_prescripciones === true} onClose={() => setDetalle(null)} onVerSolicitud={setDetalle} onGuardado={guardado} />}
    {nuevaManual && <NuevaSolicitudManual organizacion={organizacion} scope={scope} onClose={() => setNuevaManual(false)} onGuardado={async (id) => { setNuevaManual(false); await qc.invalidateQueries({ queryKey: scope }); setDetalle(id); }} />}
  </div>;
}

function NuevaSolicitudManual({ organizacion, scope, onClose, onGuardado }) {
  const [afiliado, setAfiliado] = useState(null);
  const [formulario, setFormulario] = useState({ institucion: "", comun: "", cantidad: "1", justificacion: "", urgente: false, amparo_limite: "", oficio: null });
  const [error, setError] = useState(null);
  const [ocupado, setOcupado] = useState(false);
  const clave = useRef(crypto.randomUUID());
  const enVuelo = useRef(false);
  const parametros = new URLSearchParams({ financiador: organizacion.id });
  if (afiliado && formulario.institucion) {
    parametros.set("afiliado", afiliado.id);
    parametros.set("hospital", formulario.institucion);
  }
  const opciones = useQuery({ queryKey: [...scope, "opciones-autorizacion-manual", parametros.toString()],
    queryFn: () => api.get(`/autorizaciones-cobertura/opciones-manual/?${parametros}`), retry: false });
  const editar = (campo, valor) => {
    setFormulario((anterior) => ({ ...anterior, [campo]: valor, ...(campo === "institucion" ? { comun: "" } : {}) }));
    clave.current = crypto.randomUUID();
  };
  const elegirAfiliado = (elegido) => {
    setAfiliado(elegido);
    setFormulario((anterior) => ({ ...anterior, comun: "" }));
    clave.current = crypto.randomUUID();
  };
  async function guardar(event) {
    event.preventDefault();
    if (enVuelo.current) return;
    enVuelo.current = true; setOcupado(true); setError(null);
    try {
      const url = `/autorizaciones-cobertura/manual/?financiador=${organizacion.id}`;
      const datos = {
        afiliado: afiliado.id, institucion: Number(formulario.institucion), comun: Number(formulario.comun),
        cantidad: Number(formulario.cantidad), justificacion: formulario.justificacion.trim(), urgente: formulario.urgente,
        clave: clave.current,
      };
      let respuesta;
      if (formulario.amparo_limite) {
        const archivo = new FormData();
        for (const [campo, valor] of Object.entries(datos)) archivo.append(campo, valor);
        archivo.append("amparo_limite", formulario.amparo_limite);
        archivo.append("oficio", formulario.oficio);
        respuesta = await api.multipart(url, archivo);
      } else respuesta = await api.post(url, datos);
      await onGuardado(respuesta.id);
    } catch (e) { setError(e); }
    finally { enVuelo.current = false; setOcupado(false); }
  }
  return <Modal title="Nueva solicitud manual" onClose={onClose} width={680}>
    <form className="space-y-4" onSubmit={guardar}>
      <p className="text-sm text-texto-debil">Preautorización para una prestación futura. Elegí una institución con convenio vigente.</p>
      {error && <div role="alert" className="rounded-md bg-badge-error-bg p-3 text-sm text-badge-error-fg">{errorFinanciador(error)}</div>}
      {opciones.error && <ErrorAutorizacion error={opciones.error} reintentar={opciones.refetch} />}
      <div><p className="mb-1.5 text-base font-semibold text-texto-suave">Afiliado</p>{afiliado
        ? <div className="flex items-center gap-3 rounded-md border border-borde bg-superficie-2 p-3"><div className="min-w-0 flex-1"><p className="font-semibold">{afiliado.nombre}</p><p className="text-sm text-texto-debil">{afiliado.numero} · Doc. {afiliado.documento}</p></div><button type="button" className="text-sm font-semibold text-accent hover:underline" onClick={() => elegirAfiliado(null)}>Cambiar</button></div>
        : <BuscadorAfiliado financiador={organizacion.id} scope={scope} onElegir={elegirAfiliado} />}</div>
      <Field label="Institución"><Select required value={formulario.institucion} onChange={(e) => editar("institucion", e.target.value)}><option value="">Seleccioná una institución</option>{(opciones.data?.instituciones || []).map((i) => <option key={i.id} value={i.id}>{i.nombre}</option>)}</Select></Field>
      <Field label="Prestación común que requiere autorización"><Select required value={formulario.comun} disabled={!afiliado || !formulario.institucion || opciones.isFetching} onChange={(e) => editar("comun", e.target.value)}><option value="">Seleccioná una prestación</option>{(opciones.data?.prestaciones || []).map((p) => <option key={p.id} value={p.id}>{p.codigo} · {p.nombre}</option>)}</Select></Field>
      <Field label="Cantidad"><Input required type="number" min="1" max="100000" step="1" value={formulario.cantidad} onChange={(e) => editar("cantidad", e.target.value)} /></Field>
      <Field label="Motivo o justificación"><Textarea required maxLength={1000} value={formulario.justificacion} onChange={(e) => editar("justificacion", e.target.value)} /></Field>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={formulario.urgente} onChange={(e) => editar("urgente", e.target.checked)} />Urgente</label>
      <Field label="Fecha límite del amparo judicial"><Input type="date" value={formulario.amparo_limite}
        onChange={(e) => editar("amparo_limite", e.target.value)} /></Field>
      {formulario.amparo_limite && <Field label="Oficio judicial (PDF)"><Input type="file" required
        accept="application/pdf,.pdf" onChange={(e) => editar("oficio", e.target.files[0] || null)} /></Field>}

      <div className="flex gap-2"><Button type="submit" disabled={!afiliado || ocupado || opciones.isFetching}>{ocupado ? "Guardando…" : "Crear solicitud"}</Button><Button type="button" variant="secondary" disabled={ocupado} onClick={onClose}>Cancelar</Button></div>
    </form>
  </Modal>;
}

// Un solo campo: se escribe para buscar en el padrón y se elige de la lista.
function BuscadorAfiliado({ financiador, scope, onElegir }) {
  const [texto, setTexto] = useState("");
  const busqueda = texto.trim();
  const resultados = useQuery({ queryKey: [...scope, "afiliados-autorizacion-manual", busqueda],
    queryFn: () => api.get(`/autorizaciones-cobertura/opciones-manual/?${new URLSearchParams({ financiador, search: busqueda })}`),
    enabled: busqueda.length > 0, retry: false });
  const afiliados = resultados.data?.afiliados || [];
  return <div className="space-y-2">
    <Buscador valor={texto} onChange={setTexto} maxLength={120} autoFocus aria-label="Buscar afiliado por nombre, número o documento" placeholder="Nombre, número o documento…" />
    {busqueda && <div className="overflow-hidden rounded-md border border-borde">{resultados.isLoading
      ? <p className="p-3 text-sm text-texto-debil">Buscando…</p>
      : resultados.error ? <div className="p-3"><ErrorAutorizacion error={resultados.error} reintentar={resultados.refetch} /></div>
      : afiliados.length ? <ul>{afiliados.map((a) => <li key={a.id}><button type="button" onClick={() => onElegir(a)} className="w-full border-t border-division px-3 py-2 text-left first:border-t-0 hover:bg-superficie-2"><span className="block text-sm font-semibold">{a.nombre}</span><span className="block text-xs text-texto-debil">{a.numero} · Doc. {a.documento}</span></button></li>)}</ul>
      : <p className="p-3 text-sm text-texto-debil">Sin afiliados vigentes para «{busqueda}».</p>}</div>}
  </div>;
}
