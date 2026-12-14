import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import { errorFinanciador, opcionesFinanciador } from "@/api/financiadores";
import { Badge, Button, Card, Field, Input, Modal, Select, Spinner, Textarea } from "@/components/ui";
import { TIPOS_COMPRA } from "./DatosPedidoCompra";
import { ESTADOS_SURGE, fechaSurge, pesosSurge, textoAvisoSurge } from "./LegajoSurge";

export default function SeguimientoSurge({ organizacion, usuarioId }) {
  const ruta = `/financiadores/${organizacion.id}/recuperos-surge/`;
  const scope = ["financiadores", usuarioId, organizacion.id, "recuperos-surge"];
  const [filtros, setFiltros] = useState({ search: "", estado: "", page: 1 });
  const [configurar, setConfigurar] = useState(false);
  const [error, setError] = useState(null);
  const params = new URLSearchParams(Object.entries(filtros).filter(([, valor]) => valor !== ""));
  const consulta = useQuery({ queryKey: [...scope, filtros], queryFn: () => api.get(`${ruta}?${params}`), gcTime: 0 });
  const enlace = (caso) => `/financiadores/compras?financiador=${organizacion.id}&caso=${caso}`;
  async function descargar() {
    setError(null);
    try { await api.download(`${ruta}exportar/?${params}`, "seguimiento-surge.xlsx"); }
    catch (err) { setError(err); }
  }
  return <section className="space-y-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-cifra font-bold">Recuperos SURGE</h1>
      <div className="flex flex-wrap gap-2">
        <Button variant="secondary" onClick={descargar}>Exportar a Excel</Button>
        {organizacion.gestiona_permisos_padron === true && <Button variant="secondary" onClick={() => setConfigurar(true)}>Configurar recuperos</Button>}
      </div>
    </div>
    {(consulta.error || error) && <p role="alert" className="rounded-md bg-badge-error-bg p-3 text-badge-error-fg">{errorFinanciador(consulta.error || error)}</p>}
    <Card className="grid gap-3 p-4 sm:grid-cols-2">
      <Field label="Buscar afiliado, caso o solicitud SURGE"><Input value={filtros.search}
        onChange={(e) => setFiltros({ ...filtros, search: e.target.value, page: 1 })} /></Field>
      <Field label="Estado del recupero"><Select value={filtros.estado} onChange={(e) => setFiltros({ ...filtros, estado: e.target.value, page: 1 })}>
        <option value="">Todos</option>{Object.entries(ESTADOS_SURGE).map(([id, nombre]) => <option key={id} value={id}>{nombre}</option>)}
      </Select></Field>
    </Card>
    {consulta.isLoading && <Spinner label="Cargando recuperos…" />}
    {consulta.data?.resumen && <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {Object.entries(consulta.data.resumen).map(([estado, resumen]) => <Card key={estado} className="space-y-1 p-4">
        <h2 className="font-semibold">{ESTADOS_SURGE[estado]} · {resumen.cantidad}</h2>
        <p>Pagado {pesosSurge(resumen.pagado)} · Esperado {pesosSurge(resumen.esperado)}</p>
        <p>Otorgado {pesosSurge(resumen.otorgado)} · Diferencia {pesosSurge(resumen.no_recuperado)}</p>
      </Card>)}
    </div>}
    {consulta.data?.proximos_vencimientos?.length > 0 && <Card className="space-y-2 p-4">
      <h2 className="font-semibold">Próximos vencimientos</h2>
      <ul className="space-y-1">{consulta.data.proximos_vencimientos.map((f) => <li key={f.caso}>
        <Link className="font-semibold text-accent underline" to={enlace(f.caso)}>CC-{String(f.caso).padStart(4, "0")}</Link>
        { ` · ${f.afiliado} · ${fechaSurge(f.vence)}` }
      </li>)}</ul>
    </Card>}
    {consulta.isSuccess && <Card className="overflow-x-auto">
      {!consulta.data.results.length ? <p className="p-4 text-texto-debil">No hay recuperos para esta búsqueda.</p> : <table className="w-full text-left text-sm">
        <thead><tr>{["Caso", "Afiliado", "Solicitud SURGE", "Estado", "Pagado", "Otorgado", "No recuperado", "Avisos"].map((h) =>
          <th key={h} scope="col" className="p-3">{h}</th>)}</tr></thead>
        <tbody>{consulta.data.results.map((f) => <tr key={f.caso} className="border-t border-division">
          <td className="p-3"><Link className="font-semibold text-accent underline" to={enlace(f.caso)}>CC-{String(f.caso).padStart(4, "0")}</Link></td>
          <td className="p-3">{f.afiliado} · {f.numero_afiliado}</td><td className="p-3">{f.numero_surge || "—"}</td>
          <td className="p-3"><Badge tone={f.estado === "otorgado" ? "green" : "gray"}>{ESTADOS_SURGE[f.estado]}</Badge></td>
          <td className="p-3">{pesosSurge(f.pagado)}</td><td className="p-3">{pesosSurge(f.otorgado)}</td>
          <td className="p-3">{pesosSurge(f.no_recuperado)}{f.motivo && <p className="text-texto-debil">{f.motivo}</p>}</td>
          <td className="p-3">{f.avisos.map((a) => <p key={a.tipo} className="text-badge-amber-fg">{textoAvisoSurge(a)}</p>)}</td>
        </tr>)}</tbody>
      </table>}
      {(consulta.data.next || consulta.data.previous) && <div className="flex items-center justify-end gap-3 p-3">
        <Button variant="secondary" size="sm" disabled={!consulta.data.previous}
          onClick={() => setFiltros({ ...filtros, page: filtros.page - 1 })}>Anterior</Button>
        <span>Página {filtros.page}</span>
        <Button variant="secondary" size="sm" disabled={!consulta.data.next}
          onClick={() => setFiltros({ ...filtros, page: filtros.page + 1 })}>Siguiente</Button>
      </div>}
    </Card>}
    {configurar && <Configuracion ruta={ruta} scope={scope} orgId={organizacion.id} onClose={() => { setConfigurar(false); consulta.refetch(); }} />}
  </section>;
}

function Configuracion({ ruta, scope, orgId, onClose }) {
  const [tab, setTab] = useState("configuracion");
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState(null);
  const [guardado, setGuardado] = useState(false);
  const consulta = useQuery({ queryKey: [...scope, tab], queryFn: () => api.get(`${ruta}${tab}/`), gcTime: 0 });
  const catalogo = useQuery({ queryKey: [...scope, "catalogo"], queryFn: () => opcionesFinanciador(orgId, "catalogo"),
    enabled: tab === "topes", gcTime: 0 });
  async function enviar(datos) {
    setOcupado(true);
    setGuardado(false);
    setError(null);
    try { await api.put(`${ruta}${tab}/`, datos); await consulta.refetch(); setGuardado(true); }
    catch (err) { setError(err); }
    finally { setOcupado(false); }
  }
  return <Modal title="Configurar recuperos SURGE" onClose={ocupado ? undefined : onClose} width={760}>
    <div className="mb-3 flex flex-wrap gap-2">
      {[["configuracion", "Plazos"], ["checklists", "Checklists"], ["topes", "Valores máximos"]].map(([id, nombre]) =>
        <Button key={id} size="sm" variant={tab === id ? "primary" : "secondary"} disabled={ocupado} onClick={() => {
          setTab(id); setGuardado(false); setError(null);
        }}>{nombre}</Button>)}
    </div>
    {(error || consulta.error) && <p role="alert" className="text-badge-error-fg">{errorFinanciador(error || consulta.error)}</p>}
    {guardado && <p role="status">Configuración guardada.</p>}
    {consulta.isLoading && <Spinner label="Cargando configuración…" />}
    {consulta.isSuccess && tab === "configuracion" && <Plazos datos={consulta.data} ocupado={ocupado} enviar={enviar} />}
    {consulta.isSuccess && tab === "checklists" && <Checklists filas={consulta.data} ocupado={ocupado} enviar={enviar} />}
    {tab === "topes" && catalogo.error && <p role="alert">{errorFinanciador(catalogo.error)}</p>}
    {consulta.isSuccess && tab === "topes" && <Topes filas={consulta.data} catalogo={catalogo.data || []} ocupado={ocupado} enviar={enviar} />}
  </Modal>;
}

function Plazos({ datos, ocupado, enviar }) {
  return <form onSubmit={(e) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    enviar({
      plazo_meses: Number(form.get("plazo")), avisos_dias: form.get("avisos").split(",").map((x) => Number(x.trim())),
      sin_novedad_dias: Number(form.get("sin_novedad")), renovacion_meses: Number(form.get("renovacion")),
    });
  }}>
    <fieldset disabled={ocupado} className="space-y-3">
      <Field label="Meses para presentar"><Input type="number" name="plazo" min={1} max={60} required defaultValue={datos.plazo_meses} /></Field>
      <Field label="Avisos antes del vencimiento" ayuda="Ingresá los días separados por comas.">
        <Input name="avisos" required defaultValue={datos.avisos_dias.join(", ")} />
      </Field>
      <Field label="Días para avisar si el trámite sigue sin novedades"><Input type="number" name="sin_novedad" min={1} max={730} required defaultValue={datos.sin_novedad_dias} /></Field>
      <Field label="Meses entre renovaciones del legajo médico"><Input type="number" name="renovacion" min={1} max={60} required defaultValue={datos.renovacion_meses} /></Field>
      <Button disabled={ocupado}>Guardar plazos</Button>
    </fieldset>
  </form>;
}

function Checklists({ filas, ocupado, enviar }) {
  const [tipo, setTipo] = useState("medicamento");
  const [sistema, setSistema] = useState("");
  const [codigo, setCodigo] = useState("");
  const guardado = filas.find((fila) => fila.tipo_producto === tipo && fila.diagnostico_sistema === sistema && fila.diagnostico_codigo === codigo);
  const lineas = guardado?.requisitos.map((item) => `${item.clave}|${item.titulo}|${item.obligatorio ? "sí" : "no"}`).join("\n") || "";
  return <form onSubmit={(e) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    enviar({
      tipo_producto: tipo, diagnostico_sistema: sistema, diagnostico_codigo: codigo.trim(),
      requisitos: form.get("requisitos").split(/\r?\n/).map((x) => x.trim()).filter(Boolean).map((x) => {
        const [clave = "", titulo = "", obligatorio = "no"] = x.split("|").map((v) => v.trim());
        return { clave, titulo, obligatorio: obligatorio.toLowerCase() === "sí" };
      }),
    });
  }}>
    <fieldset disabled={ocupado} className="space-y-3">
      <Field label="Tipo de producto"><Select value={tipo} onChange={(e) => setTipo(e.target.value)}>
        {Object.entries(TIPOS_COMPRA).map(([id, nombre]) => <option key={id} value={id}>{nombre}</option>)}
      </Select></Field>
      <Field label="Sistema de diagnóstico"><Select value={sistema} onChange={(e) => { setSistema(e.target.value); setCodigo(""); }}>
        <option value="">General para este producto</option><option value="CIE-10">CIE-10</option><option value="SNOMED CT">SNOMED CT</option>
      </Select></Field>
      {sistema && <Field label="Código de patología"><Input value={codigo} onChange={(e) => setCodigo(e.target.value)} maxLength={40} required /></Field>}
      <Field label="Documentos adicionales" ayuda="Una fila por requisito con este formato: clave|Nombre del documento|sí o no.">
        <Textarea key={`${tipo}/${sistema}/${codigo}/${lineas}`} name="requisitos" rows={6} defaultValue={lineas}
          placeholder={"resumen_clinico|Resumen de historia clínica|sí\nestudios|Estudios complementarios|no"} />
      </Field>
      <Button disabled={ocupado}>Guardar checklist</Button>
    </fieldset>
  </form>;
}

function Topes({ filas, catalogo, ocupado, enviar }) {
  const [prestacion, setPrestacion] = useState("");
  return <div className="space-y-3">
    {filas.length > 0 && <ul className="space-y-1 text-sm">{filas.map((fila) => <li key={fila.id}>
      {fila.prestacion_nombre} · {fechaSurge(fila.vigente_desde)} · {pesosSurge(fila.importe)}
    </li>)}</ul>}
    <form onSubmit={(e) => {
      e.preventDefault();
      const form = new FormData(e.currentTarget);
      enviar({ prestacion: Number(prestacion), vigente_desde: form.get("desde"), importe: form.get("importe") });
    }}>
      <fieldset disabled={ocupado} className="space-y-3">
        <Field label="Prestación del catálogo común"><Select value={prestacion} required onChange={(e) => setPrestacion(e.target.value)}>
          <option value="">Seleccioná una prestación</option>
          {catalogo.map((p) => <option key={p.id} value={p.id}>{p.codigo} · {p.nombre}</option>)}
        </Select></Field>
        <Field label="Vigente desde"><Input type="date" name="desde" required /></Field>
        <Field label="Valor máximo (ARS)"><Input type="number" name="importe" min="0.01" step="0.01" required /></Field>
        <Button disabled={ocupado || !prestacion}>Guardar valor máximo</Button>
      </fieldset>
    </form>
  </div>;
}
