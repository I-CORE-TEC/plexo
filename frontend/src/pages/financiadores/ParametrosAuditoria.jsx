import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import { errorFinanciador, filasDe, rutaFinanciador } from "@/api/financiadores";
import { Badge, Button, Card, Checkbox, Field, Input, Modal, Select, Spinner, Tabs, Textarea } from "@/components/ui";
import { EstadoVacio } from "@/components/ui/estados";
import { fechaHora } from "@/lib/format";
import {
  MAX_FILAS_PREVISTA, MAX_LARGO_MOTIVO, NOMBRE_NOMENCLADOR, RESULTADOS_PREVISTA, MIN_BUSQUEDA, agregarMotivo, alternarPrestacion, cuerpoParametros,
  estadoContrato, formularioDesde, puedeImportar, resumenImportacion, validarMotivos, validarParametros,
} from "./parametrosAuditoria.js";

const PESTANIAS = [
  { key: "plazos", label: "Plazos y vigencias" },
  { key: "motivos", label: "Motivos" },
  { key: "contratos", label: "Contratos capitados" },
  { key: "zonas", label: "Zonas de prestadores" },
  { key: "nomenclador", label: "Nomenclador" },
];
const fecha = (valor) => valor ? String(valor).slice(0, 10).split("-").reverse().join("/") : "—";
const hoy = () => new Date().toLocaleDateString("en-CA");
const th = "p-3 font-semibold";
const td = "p-3 align-top";

function Mensajes({ error, mensaje }) {
  return <>
    {mensaje && <div role="status" className="rounded-md bg-badge-green-bg p-3 text-badge-green-fg">{mensaje}</div>}
    {error && <div role="alert" className="rounded-md border border-borde bg-badge-error-bg p-3 text-badge-error-fg">{errorFinanciador(error)}</div>}
  </>;
}

function PlazosYVigencias({ datos, ruta, puedeEditar, guardado }) {
  const [form, setForm] = useState(() => formularioDesde(datos));
  const [errores, setErrores] = useState({});
  const [error, setError] = useState(null);
  const [ocupado, setOcupado] = useState(false);
  const campo = (nombre) => (e) => setForm({ ...form, [nombre]: e.target.value });
  async function enviar(e) {
    e.preventDefault();
    setError(null);
    const encontrados = validarParametros(form);
    setErrores(encontrados);
    if (Object.keys(encontrados).length) return;
    setOcupado(true);
    try { await guardado(await api.put(ruta, cuerpoParametros(form)), "Plazos y vigencias guardados."); }
    catch (err) { setError(err); }
    finally { setOcupado(false); }
  }
  return <form className="space-y-4" onSubmit={enviar} noValidate>
    <Mensajes error={error} />
    <fieldset disabled={!puedeEditar || ocupado} className="space-y-4">
      <Card className="grid gap-4 p-5 sm:grid-cols-3">
        <Field label="Vigencia de la indicación (días)" hint="Se cuenta desde la emisión de la indicación." error={errores.vigencia_indicacion_dias}>
          <Input type="number" min={1} max={365} step={1} value={form.vigencia_indicacion_dias} onChange={campo("vigencia_indicacion_dias")} />
        </Field>
        <Field label="Vigencia de la autorización (días)" hint="Se cuenta desde la fecha de la solicitud y sólo afecta a las autorizaciones nuevas." error={errores.vigencia_autorizacion_dias}>
          <Input type="number" min={1} max={365} step={1} value={form.vigencia_autorizacion_dias} onChange={campo("vigencia_autorizacion_dias")} />
        </Field>
        <Field label="Plazo a posteriori (días hábiles)" hint="Se cuenta en días hábiles (lunes a viernes)." error={errores.plazo_posteriori_dias_habiles}>
          <Input type="number" min={0} max={30} step={1} value={form.plazo_posteriori_dias_habiles} onChange={campo("plazo_posteriori_dias_habiles")} />
        </Field>
      </Card>
      <Card className="p-5">
        <h3 className="text-md font-semibold">Plazo de respuesta por área</h3>
        <p className="mb-3 mt-1 text-sm text-texto-suave">Días hábiles que tiene cada área para responder una solicitud (de 0 a 60).</p>
        <div className="grid gap-4 sm:grid-cols-3">
          {datos.areas.map((area) => <Field key={area.valor} label={area.etiqueta} error={errores[`area:${area.valor}`]}>
            <Input type="number" min={0} max={60} step={1} value={form.plazo_respuesta_areas[area.valor] ?? ""}
              onChange={(e) => setForm({ ...form, plazo_respuesta_areas: { ...form.plazo_respuesta_areas, [area.valor]: e.target.value } })} />
          </Field>)}
        </div>
      </Card>
    </fieldset>
    {puedeEditar && <div className="flex justify-end"><Button type="submit" disabled={ocupado}>{ocupado ? "Guardando…" : "Guardar plazos"}</Button></div>}
  </form>;
}

function ListaMotivos({ tipo, lista, onChange, puedeEditar }) {
  const [texto, setTexto] = useState("");
  const [problema, setProblema] = useState("");
  function agregar() {
    const resultado = agregarMotivo(lista, texto);
    setProblema(resultado.error);
    if (!resultado.error) { onChange(resultado.lista); setTexto(""); }
  }
  return <Card className="space-y-3 p-5">
    <h3 className="text-md font-semibold">{tipo.etiqueta}</h3>
    {lista.length === 0 ? <p className="text-sm text-texto-suave">Sin motivos configurados.</p>
      : <ul className="space-y-1" aria-label={`Motivos de ${tipo.etiqueta}`}>{lista.map((motivo, i) => <li key={motivo} className="flex items-center justify-between gap-2 rounded-md bg-superficie-2 px-3 py-1.5 text-sm">
        <span>{motivo}</span>
        {puedeEditar && <Button size="sm" variant="ghost" aria-label={`Quitar «${motivo}» de ${tipo.etiqueta}`} onClick={() => onChange(lista.filter((_, j) => j !== i))}>Quitar</Button>}
      </li>)}</ul>}
    {puedeEditar && <Field label="Agregar motivo" error={problema}>
      <div className="flex gap-2">
        <Input value={texto} maxLength={MAX_LARGO_MOTIVO} onChange={(e) => setTexto(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); agregar(); } }} />
        <Button type="button" variant="secondary" onClick={agregar}>Agregar</Button>
      </div>
    </Field>}
  </Card>;
}

function Motivos({ datos, ruta, puedeEditar, guardado }) {
  const [motivos, setMotivos] = useState(() => datos.motivos);
  const [error, setError] = useState(null);
  const [problema, setProblema] = useState("");
  const [ocupado, setOcupado] = useState(false);
  async function enviar() {
    setError(null);
    const fallo = datos.tipos_motivo.map((tipo) => validarMotivos(motivos[tipo.valor] || []) && `${tipo.etiqueta}: ${validarMotivos(motivos[tipo.valor] || [])}`).find(Boolean) || "";
    setProblema(fallo);
    if (fallo) return;
    setOcupado(true);
    try { await guardado(await api.put(ruta, { motivos }), "Motivos guardados."); }
    catch (err) { setError(err); }
    finally { setOcupado(false); }
  }
  return <div className="space-y-4">
    <p className="text-sm text-texto-suave">Listas que se ofrecen al auditor al resolver una solicitud. Hasta 50 motivos de 160 caracteres, sin repetidos.</p>
    <Mensajes error={error} />
    {problema && <p role="alert" className="text-sm text-badge-error-fg">{problema}</p>}
    <div className="grid gap-4 lg:grid-cols-2">
      {datos.tipos_motivo.map((tipo) => <ListaMotivos key={tipo.valor} tipo={tipo} lista={motivos[tipo.valor] || []} puedeEditar={puedeEditar} onChange={(lista) => setMotivos({ ...motivos, [tipo.valor]: lista })} />)}
    </div>
    {puedeEditar && <div className="flex justify-end"><Button disabled={ocupado} onClick={enviar}>{ocupado ? "Guardando…" : "Guardar motivos"}</Button></div>}
  </div>;
}

function Zonas({ datos, ruta, rutaPrestadores, puedeEditar, guardado, scope }) {
  const qc = useQueryClient();
  const [zonas, setZonas] = useState(() => datos.zonas);
  const [nueva, setNueva] = useState("");
  const [problema, setProblema] = useState("");
  const [error, setError] = useState(null);
  const [mensaje, setMensaje] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const prestadores = useQuery({ queryKey: [...scope, "auditoria-prestadores"], queryFn: () => api.get(rutaPrestadores), gcTime: 0 });
  function agregar() {
    const r = agregarMotivo(zonas, nueva);
    setProblema(r.error ? "Revisá la zona: no puede estar vacía ni repetida, admite hasta 160 caracteres y la lista hasta 50 zonas." : "");
    if (!r.error) { setZonas(r.lista); setNueva(""); }
  }
  async function guardarZonas() {
    setError(null); setMensaje(""); setOcupado(true);
    try { await guardado(await api.put(ruta, { zonas }), "Zonas guardadas."); await qc.invalidateQueries({ queryKey: [...scope, "auditoria-prestadores"] }); }
    catch (err) { setError(err); }
    finally { setOcupado(false); }
  }
  async function asignar(fila, zona) {
    setError(null); setMensaje("");
    try { await api.put(rutaPrestadores, { institucion: fila.institucion, zona }); await prestadores.refetch(); setMensaje(`Zona de ${fila.nombre} actualizada.`); }
    catch (err) { setError(err); }
  }
  const sinGuardar = JSON.stringify(zonas) !== JSON.stringify(datos.zonas);
  return <div className="space-y-4">
    <Mensajes error={error} mensaje={mensaje} />
    <Card className="space-y-3 p-5">
      <h3 className="text-md font-semibold">Zonas del financiador</h3>
      {zonas.length === 0 ? <p className="text-sm text-texto-suave">Todavía no definiste zonas.</p>
        : <ul className="flex flex-wrap gap-2" aria-label="Zonas">{zonas.map((zona, i) => <li key={zona} className="flex items-center gap-1 rounded-md bg-superficie-2 px-3 py-1.5 text-sm">{zona}
          {puedeEditar && <Button size="sm" variant="ghost" aria-label={`Quitar la zona ${zona}`} onClick={() => setZonas(zonas.filter((_, j) => j !== i))}>Quitar</Button>}</li>)}</ul>}
      {puedeEditar && <>
        <Field label="Agregar zona" error={problema}><div className="flex gap-2"><Input value={nueva} maxLength={MAX_LARGO_MOTIVO} onChange={(e) => setNueva(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); agregar(); } }} /><Button type="button" variant="secondary" onClick={agregar}>Agregar</Button></div></Field>
        <div className="flex justify-end"><Button disabled={ocupado || !sinGuardar} onClick={guardarZonas}>{ocupado ? "Guardando…" : "Guardar zonas"}</Button></div>
      </>}
    </Card>
    <section aria-label="Zona de cada prestador" className="space-y-3">
      <h3 className="text-md font-semibold">Zona de cada prestador</h3>
      {prestadores.isLoading ? <Spinner label="Consultando prestadores…" />
        : prestadores.error ? <Mensajes error={prestadores.error} />
          : (prestadores.data || []).length === 0 ? <Card><EstadoVacio titulo="Todavía no hay prestadores con convenio" /></Card>
            : <Card className="overflow-x-auto"><table className="w-full text-left text-sm"><caption className="sr-only">Zona asignada a cada prestador</caption>
              <thead className="bg-superficie-2"><tr><th scope="col" className={th}>Prestador</th><th scope="col" className={th}>Zona</th></tr></thead>
              <tbody>{prestadores.data.map((fila) => <tr key={fila.institucion} className="border-t border-division"><td className={td}>{fila.nombre}</td>
                <td className={td}><Select aria-label={`Zona de ${fila.nombre}`} value={fila.zona || ""} disabled={!puedeEditar || sinGuardar} onChange={(e) => asignar(fila, e.target.value)}>
                  <option value="">Sin zona</option>{[...new Set([...(fila.zona ? [fila.zona] : []), ...datos.zonas])].map((zona) => <option key={zona} value={zona}>{zona}</option>)}</Select></td></tr>)}</tbody></table></Card>}
      {sinGuardar && puedeEditar && <p className="text-xs text-texto-debil">Guardá las zonas antes de asignarlas a los prestadores.</p>}
    </section>
  </div>;
}

function FormularioContrato({ base, prestadores, zonas, rutaCatalogo, ruta, onClose, onGuardado }) {
  const edicion = base != null;
  const [form, setForm] = useState({
    institucion: base ? String(base.institucion) : "", zona: base?.zona ?? "", vigente_desde: base?.vigente_desde ?? hoy(),
    vigente_hasta: base?.vigente_hasta ?? "", observaciones: base?.observaciones ?? "", activo: base?.activo ?? true,
  });
  const [elegidas, setElegidas] = useState(() => base?.prestaciones || []);
  const [busqueda, setBusqueda] = useState("");
  const [resultados, setResultados] = useState([]);
  const [buscando, setBuscando] = useState(false);
  const [errorBusqueda, setErrorBusqueda] = useState(null);
  const [error, setError] = useState(null);
  const [problema, setProblema] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const cambiar = (campo) => (e) => setForm({ ...form, [campo]: e.target.value });
  const texto = busqueda.trim();
  useEffect(() => {
    if (texto.length < MIN_BUSQUEDA) { setResultados([]); setBuscando(false); setErrorBusqueda(null); return undefined; }
    let vigente = true;
    setBuscando(true);
    const espera = setTimeout(async () => {
      try {
        const data = await api.get(`${rutaCatalogo}?search=${encodeURIComponent(texto)}&page_size=20`);
        if (vigente) { setResultados(filasDe(data)); setErrorBusqueda(null); }
      } catch (err) { if (vigente) setErrorBusqueda(err); }
      finally { if (vigente) setBuscando(false); }
    }, 300);
    return () => { vigente = false; clearTimeout(espera); };
  }, [texto, rutaCatalogo]);
  const alternar = (p) => setElegidas((previo) => alternarPrestacion(previo, { id: p.id, codigo: p.codigo, nombre: p.nombre }));
  async function enviar(e) {
    e.preventDefault();
    setError(null);
    const faltante = !form.institucion ? "Elegí el prestador." : !form.vigente_desde ? "Indicá desde cuándo rige." : form.vigente_hasta && form.vigente_hasta < form.vigente_desde ? "La fecha final no puede ser anterior a la inicial." : elegidas.length === 0 ? "Elegí al menos una prestación." : "";
    setProblema(faltante);
    if (faltante) return;
    setOcupado(true);
    const body = { institucion: Number(form.institucion), zona: form.zona, prestaciones: elegidas.map((p) => p.id), vigente_desde: form.vigente_desde, vigente_hasta: form.vigente_hasta || null, observaciones: form.observaciones, ...(edicion ? { activo: form.activo } : {}) };
    try { await onGuardado(edicion ? await api.patch(`${ruta}${base.id}/`, body) : await api.post(ruta, body), edicion); }
    catch (err) { setError(err); }
    finally { setOcupado(false); }
  }
  return <Modal title={edicion ? "Editar contrato capitado" : "Nuevo contrato capitado"} onClose={ocupado ? undefined : onClose} width={680}>
    <form className="space-y-4" onSubmit={enviar} noValidate>
      <Mensajes error={error} />
      {problema && <p role="alert" className="text-sm text-badge-error-fg">{problema}</p>}
      <fieldset disabled={ocupado} className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Prestador"><Select value={form.institucion} onChange={cambiar("institucion")} disabled={edicion}><option value="">Seleccioná una opción</option>{prestadores.map((p) => <option key={p.institucion} value={String(p.institucion)}>{p.nombre}</option>)}</Select></Field>
          <Field label="Zona"><Select value={form.zona} onChange={cambiar("zona")}><option value="">Sin zona</option>{[...new Set([...(form.zona ? [form.zona] : []), ...zonas])].map((z) => <option key={z} value={z}>{z}</option>)}</Select></Field>
          <Field label="Vigente desde"><Input type="date" value={form.vigente_desde} onChange={cambiar("vigente_desde")} /></Field>
          <Field label="Vigente hasta (opcional)"><Input type="date" value={form.vigente_hasta} min={form.vigente_desde || undefined} onChange={cambiar("vigente_hasta")} /></Field>
        </div>
        <Field label={`Prestaciones incluidas (${elegidas.length} elegidas)`}>
          <Input type="search" aria-label="Buscar código o prestación" placeholder="Buscar código o prestación…" value={busqueda} onChange={(e) => setBusqueda(e.target.value)} />
        </Field>
        {elegidas.length > 0 && <ul className="flex flex-wrap gap-2" aria-label="Prestaciones elegidas">{elegidas.map((p) => <li key={p.id} className="flex items-center gap-1 rounded-md bg-superficie-2 px-2 py-1 text-xs">{p.codigo} · {p.nombre}
          <button type="button" className="rounded px-1 font-semibold text-texto-suave hover:text-texto" aria-label={`Quitar ${p.codigo} · ${p.nombre}`} onClick={() => alternar(p)}>×</button></li>)}</ul>}
        {texto.length > 0 && <div className="max-h-56 space-y-1 overflow-y-auto rounded-md border border-borde p-2" role="group" aria-label="Resultados de la búsqueda" aria-busy={buscando}>
          {texto.length < MIN_BUSQUEDA ? <p className="p-2 text-sm text-texto-suave">Escribí al menos {MIN_BUSQUEDA} caracteres.</p>
            : errorBusqueda ? <p role="alert" className="p-2 text-sm text-badge-error-fg">{errorFinanciador(errorBusqueda)}</p>
              : buscando ? <p className="p-2 text-sm text-texto-suave">Buscando…</p>
                : resultados.length === 0 ? <p className="p-2 text-sm text-texto-suave">Sin resultados.</p>
                  : resultados.map((p) => <Checkbox key={p.id} className="text-sm" checked={elegidas.some((e) => e.id === p.id)} onChange={() => alternar(p)} label={`${p.codigo} · ${p.nombre}`} />)}
        </div>}
        <Field label="Observaciones (opcional)"><Textarea maxLength={500} value={form.observaciones} onChange={cambiar("observaciones")} /></Field>
        {edicion && <Checkbox label="Contrato activo" checked={form.activo} onChange={(e) => setForm({ ...form, activo: e.target.checked })} />}
      </fieldset>
      <div className="flex justify-end gap-2 border-t border-division pt-4"><Button type="button" variant="ghost" disabled={ocupado} onClick={onClose}>Cancelar</Button><Button type="submit" disabled={ocupado}>{ocupado ? "Guardando…" : edicion ? "Guardar cambios" : "Crear contrato"}</Button></div>
    </form>
  </Modal>;
}

function Contratos({ datos, organizacion, puedeEditar, scope }) {
  const qc = useQueryClient();
  const ruta = rutaFinanciador(organizacion.id, "auditoria/contratos-capitados");
  const contratos = useQuery({ queryKey: [...scope, "auditoria-contratos"], queryFn: () => api.get(ruta), gcTime: 0 });
  const prestadores = useQuery({ queryKey: [...scope, "auditoria-prestadores"], queryFn: () => api.get(rutaFinanciador(organizacion.id, "auditoria/prestadores")), gcTime: 0 });
  const [modal, setModal] = useState(null);
  const [mensaje, setMensaje] = useState("");
  if (contratos.isLoading) return <Spinner label="Consultando contratos…" />;
  if (contratos.error) return <Mensajes error={contratos.error} />;
  const filas = contratos.data || [];
  const listo = Boolean(prestadores.data);
  return <div className="space-y-4">
    <Mensajes mensaje={mensaje} />
    <div className="flex flex-wrap items-center justify-between gap-3">
      <p className="text-sm text-texto-suave">Un contrato vencido o inactivo no se tiene en cuenta en las validaciones.</p>
      {puedeEditar && <Button disabled={!listo} onClick={() => setModal({ tipo: "nuevo" })}>Nuevo contrato</Button>}
    </div>
    {filas.length === 0 ? <Card><EstadoVacio titulo="Todavía no hay contratos capitados" /></Card>
      : <Card className="overflow-x-auto"><table className="w-full text-left text-sm"><caption className="sr-only">Contratos capitados</caption>
        <thead className="bg-superficie-2"><tr><th scope="col" className={th}>Prestador</th><th scope="col" className={th}>Zona</th><th scope="col" className={th}>Prestaciones</th><th scope="col" className={th}>Vigencia</th><th scope="col" className={th}>Estado</th>{puedeEditar && <th scope="col" className={th}>Acciones</th>}</tr></thead>
        <tbody>{filas.map((c) => { const estado = estadoContrato(c); return <tr key={c.id} className="border-t border-division">
          <td className={td}>{c.institucion_nombre}</td><td className={td}>{c.zona || "—"}</td>
          <td className={td}>{c.prestaciones.length}<span className="block text-xs text-texto-debil">{c.prestaciones.slice(0, 3).map((p) => p.codigo).join(", ")}{c.prestaciones.length > 3 ? "…" : ""}</span></td>
          <td className={td}>{fecha(c.vigente_desde)} – {c.vigente_hasta ? fecha(c.vigente_hasta) : "sin fin"}</td>
          <td className={td}><Badge tone={estado.tone}>{estado.label}</Badge></td>
          {puedeEditar && <td className={td}><Button size="sm" variant="ghost" disabled={!listo} aria-label={`Editar contrato de ${c.institucion_nombre}`} onClick={() => setModal({ tipo: "editar", contrato: c })}>Editar</Button></td>}
        </tr>; })}</tbody></table></Card>}
    {modal && <FormularioContrato base={modal.contrato} prestadores={prestadores.data || []} zonas={datos.zonas} rutaCatalogo={rutaFinanciador(organizacion.id, "catalogo")} ruta={ruta} onClose={() => setModal(null)}
      onGuardado={async (_, edicion) => { await qc.invalidateQueries({ queryKey: [...scope, "auditoria-contratos"] }); setMensaje(edicion ? "Contrato actualizado." : "Contrato creado."); setModal(null); }} />}
  </div>;
}

function Nomenclador({ organizacion, puedeEditar, scope }) {
  const qc = useQueryClient();
  const ruta = rutaFinanciador(organizacion.id, "auditoria/nomenclador");
  const historial = useQuery({ queryKey: [...scope, "auditoria-nomenclador"], queryFn: () => api.get(ruta), gcTime: 0 });
  const [archivo, setArchivo] = useState(null);
  const [nombre, setNombre] = useState(NOMBRE_NOMENCLADOR);
  const [version, setVersion] = useState("");
  const [vista, setVista] = useState(null);
  const [error, setError] = useState(null);
  const [mensaje, setMensaje] = useState("");
  const [ocupado, setOcupado] = useState("");
  const formulario = () => { const body = new FormData(); body.append("archivo", archivo); body.append("nombre", nombre.trim()); body.append("version", version.trim()); return body; };
  function cambiarArchivo(e) { setArchivo(e.target.files?.[0] || null); setVista(null); setMensaje(""); setError(null); }
  async function previsualizar() {
    setError(null); setMensaje(""); setOcupado("vista");
    try { setVista(await api.multipart(`${ruta}previsualizar/`, formulario())); }
    catch (err) { setVista(null); setError(err); }
    finally { setOcupado(""); }
  }
  async function importar() {
    setError(null); setOcupado("importar");
    try {
      const r = await api.multipart(`${ruta}importar/`, formulario());
      setMensaje(`Importación registrada: ${resumenImportacion(r.resumen)}`);
      setVista(null); setArchivo(null); setVersion("");
      await qc.invalidateQueries({ queryKey: [...scope, "auditoria-nomenclador"] });
    } catch (err) { setError(err); }
    finally { setOcupado(""); }
  }
  const listo = Boolean(archivo && nombre.trim() && version.trim());
  return <div className="space-y-6">
    <Mensajes error={error} mensaje={mensaje} />
    {puedeEditar && <Card className="space-y-4 p-5">
      <div><h3 className="text-md font-semibold">Importar nomenclador</h3>
        <p className="mt-1 text-sm text-texto-suave">Archivo .xlsx con las columnas Código, Descripción, Capítulo (opcional) y Equivalente (opcional, código ya cargado en el catálogo). Los códigos ya cargados no se modifican ni se duplican.</p></div>
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Archivo (.xlsx)"><Input key={historial.dataUpdatedAt} type="file" accept=".xlsx" onChange={cambiarArchivo} /></Field>
        <Field label="Nombre"><Input value={nombre} maxLength={160} onChange={(e) => { setNombre(e.target.value); setVista(null); }} /></Field>
        <Field label="Versión"><Input value={version} maxLength={60} required onChange={(e) => { setVersion(e.target.value); setVista(null); }} /></Field>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button variant="secondary" disabled={!listo || Boolean(ocupado)} onClick={previsualizar}>{ocupado === "vista" ? "Analizando…" : "Ver vista previa"}</Button>
        <Button disabled={!puedeImportar({ vista, admin: puedeEditar, version }) || Boolean(ocupado)} onClick={importar}>{ocupado === "importar" ? "Importando…" : "Importar"}</Button>
      </div>
      {vista && <div className="space-y-3">
        <p role="status" className="text-sm">{resumenImportacion(vista.resumen)}{vista.resumen.errores > 0 && " Corregí el archivo para poder importarlo."}</p>
        <div className="max-h-96 overflow-auto rounded-md border border-borde"><table className="w-full text-left text-sm"><caption className="sr-only">Vista previa del nomenclador</caption>
          <thead className="sticky top-0 bg-superficie-2"><tr><th scope="col" className={th}>Fila</th><th scope="col" className={th}>Código</th><th scope="col" className={th}>Descripción</th><th scope="col" className={th}>Resultado</th><th scope="col" className={th}>Detalle</th></tr></thead>
          <tbody>{vista.filas.slice(0, MAX_FILAS_PREVISTA).map((f) => { const r = RESULTADOS_PREVISTA[f.resultado] || RESULTADOS_PREVISTA.error; return <tr key={f.fila} className="border-t border-division"><td className={td}>{f.fila}</td><td className={td}>{f.codigo}</td><td className={td}>{f.descripcion}</td><td className={td}><Badge tone={r.tone}>{r.label}</Badge></td><td className={td}>{f.detalle || "—"}</td></tr>; })}</tbody></table></div>
        {vista.filas.length > MAX_FILAS_PREVISTA && <p className="text-xs text-texto-debil">Se muestran las primeras {MAX_FILAS_PREVISTA} de {vista.filas.length} filas.</p>}
      </div>}
    </Card>}
    <section aria-label="Historial de importaciones" className="space-y-3">
      <div className="flex items-center justify-between gap-3"><h3 className="text-md font-semibold">Historial de importaciones</h3>{historial.data && <span className="text-sm text-texto-suave">{historial.data.total_catalogo} prestaciones en el catálogo</span>}</div>
      {historial.isLoading ? <Spinner label="Consultando importaciones…" /> : historial.error ? <Mensajes error={historial.error} />
        : (historial.data?.importaciones || []).length === 0 ? <Card><EstadoVacio titulo="Todavía no se importó ningún nomenclador" /></Card>
          : <Card className="overflow-x-auto"><table className="w-full text-left text-sm"><caption className="sr-only">Importaciones del nomenclador</caption>
            <thead className="bg-superficie-2"><tr><th scope="col" className={th}>Nomenclador</th><th scope="col" className={th}>Versión</th><th scope="col" className={th}>Fecha</th><th scope="col" className={th}>Usuario</th><th scope="col" className={th}>Nuevas</th><th scope="col" className={th}>Equivalencias</th><th scope="col" className={th}>Ya cargadas</th></tr></thead>
            <tbody>{historial.data.importaciones.map((i) => <tr key={i.id} className="border-t border-division"><td className={td}>{i.nombre}</td><td className={td}>{i.version}</td><td className={td}>{i.creado ? fechaHora(i.creado) : "—"}</td><td className={td}>{i.usuario_nombre || "—"}</td><td className={td}>{i.nuevas}</td><td className={td}>{i.equivalencias}</td><td className={td}>{i.existentes}</td></tr>)}</tbody></table></Card>}
    </section>
  </div>;
}

export default function ParametrosAuditoria({ organizacion, scope }) {
  const qc = useQueryClient();
  const ruta = rutaFinanciador(organizacion.id, "auditoria/parametros");
  const clave = [...scope, "auditoria-parametros"];
  const consulta = useQuery({ queryKey: clave, queryFn: () => api.get(ruta), gcTime: 0 });
  const [pestania, setPestania] = useState("plazos");
  const [mensaje, setMensaje] = useState("");
  useEffect(() => { setMensaje(""); }, [pestania]);
  if (consulta.isLoading) return <Spinner label="Consultando parámetros de auditoría…" />;
  if (consulta.error) return <div role="alert" className="rounded-md border border-borde bg-badge-error-bg p-4 text-badge-error-fg"><p>{errorFinanciador(consulta.error)}</p><Button className="mt-3" size="sm" variant="secondary" onClick={() => consulta.refetch()}>Reintentar</Button></div>;
  const datos = { areas: [], tipos_motivo: [], zonas: [], motivos: {}, ...consulta.data };
  const puedeEditar = datos.puede_editar === true;
  async function guardado(respuesta, texto) {
    qc.setQueryData(clave, respuesta);
    setMensaje(texto);
  }
  return <div className="space-y-6">
    {!puedeEditar && <p role="status" className="rounded-md bg-superficie-2 p-3 text-sm text-texto-suave">Tenés acceso de sólo lectura. Los cambios los realiza la administración del financiador.</p>}
    {mensaje && <div role="status" className="rounded-md bg-badge-green-bg p-3 text-badge-green-fg">{mensaje}</div>}
    <Tabs variant="underline" className="overflow-x-auto" tabs={PESTANIAS} valor={pestania} onChange={setPestania} />
    <div role="tabpanel" aria-label={PESTANIAS.find((p) => p.key === pestania).label} key={`${pestania}:${consulta.dataUpdatedAt}`}>
      {pestania === "plazos" && <PlazosYVigencias datos={datos} ruta={ruta} puedeEditar={puedeEditar} guardado={guardado} />}
      {pestania === "motivos" && <Motivos datos={datos} ruta={ruta} puedeEditar={puedeEditar} guardado={guardado} />}
      {pestania === "contratos" && <Contratos datos={datos} organizacion={organizacion} puedeEditar={puedeEditar} scope={scope} />}
      {pestania === "zonas" && <Zonas datos={datos} ruta={ruta} rutaPrestadores={rutaFinanciador(organizacion.id, "auditoria/prestadores")} puedeEditar={puedeEditar} guardado={guardado} scope={scope} />}
      {pestania === "nomenclador" && <Nomenclador organizacion={organizacion} puedeEditar={puedeEditar} scope={scope} />}
    </div>
  </div>;
}
