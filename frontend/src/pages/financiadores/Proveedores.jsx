import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { errorFinanciador } from "@/api/financiadores";
import { Button, Card, Checkbox, Field, Input, Modal, Select, Spinner } from "@/components/ui";

const RUBROS = { medicamentos: "Medicamentos", protesis: "Prótesis", ortesis: "Órtesis" };
const CAMPOS = [
  ["razon_social", "Razón social", 200], ["cuit", "CUIT", 16],
  ["condicion_iva", "Condición frente al IVA", 80], ["contacto", "Contacto", 160, "text", false],
  ["correo_ordenes", "Correo para órdenes", 254, "email"],
  ["ingresos_brutos", "Ingresos brutos", 40, "text", false],
];
const AREAS = { presupuesto: "Presupuesto", facturacion: "Facturación", tesoreria: "Tesorería" };
const MAX_CONTACTOS = 15;
const BANCO = [["banco", "Banco", 120], ["titular", "Titular", 200], ["cbu", "CBU", 22]];
const ETIQUETAS = Object.fromEntries([...CAMPOS, ...BANCO, ["rubros", "Rubros"], ["modalidad", "Modalidad de pago"],
  ["plazo_dias", "Plazo en días"], ["activo", "Activo"], ["puntos_retiro", "Puntos de retiro"],
  ["contactos", "Contactos por área"]]);
const NUEVO = { rubros: [], modalidad: "anticipado", plazo_dias: "", activo: true, puntos_retiro: [], contactos: [] };

function ErrorProveedor({ error }) {
  return error && <p role="alert" className="rounded-md bg-badge-error-bg p-3 text-badge-error-fg">{errorFinanciador(error)}</p>;
}

function Campos({ campos, datos, cambiar }) {
  return campos.map(([id, label, maxLength, type = "text", required = true]) =>
    <Field key={id} label={label}><Input type={type} maxLength={maxLength} required={required}
      value={datos[id] ?? ""} onChange={(e) => cambiar(id, e.target.value)} /></Field>);
}

export default function Proveedores({ organizacion, usuarioId }) {
  const ruta = `/financiadores/${organizacion.id}/proveedores/`;
  const scope = ["financiadores", usuarioId, organizacion.id, "proveedores"];
  const [edicion, setEdicion] = useState(null);
  const [importar, setImportar] = useState(false);
  const [pagina, setPagina] = useState(1);
  const puedeEditar = ["admin", "operador"].includes(organizacion.rol);
  const consulta = useQuery({ queryKey: [...scope, pagina], queryFn: () => api.get(`${ruta}?page=${pagina}`), gcTime: 0 });
  const filas = consulta.data?.results || [];
  return <section className="space-y-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-cifra font-bold">Proveedores</h1>
      {puedeEditar && <div className="flex flex-wrap gap-2">
        <Button variant="secondary" onClick={() => setImportar(true)}>Importar Excel</Button>
        <Button onClick={() => setEdicion("nuevo")}>Nuevo proveedor</Button>
      </div>}
    </div>
    <ErrorProveedor error={consulta.error} />
    {consulta.isLoading ? <Spinner label="Cargando proveedores…" /> : consulta.isSuccess && <Card className="overflow-x-auto">
      {filas.length ? <table className="w-full text-left text-sm">
        <thead><tr>{["Razón social", "CUIT", "Rubros", "Estado", "Ficha"].map((label) =>
          <th key={label} scope="col" className="px-4 py-3">{label}</th>)}</tr></thead>
        <tbody>{filas.map((p) => <tr key={p.id} className="border-t border-division">
          <td className="px-4 py-3">{p.razon_social}</td><td className="px-4 py-3">{p.cuit}</td>
          <td className="px-4 py-3">{p.rubros.map((r) => RUBROS[r]).join(", ")}</td>
          <td className="px-4 py-3">{p.activo ? "Activo" : "Inactivo"}</td>
          <td className="px-4 py-3"><Button size="sm" variant="ghost" onClick={() => setEdicion(p.id)}
            aria-label={`Ver ficha de ${p.razon_social}`}>Ver ficha</Button></td>
        </tr>)}</tbody>
      </table> : <p className="p-4 text-texto-suave">Todavía no hay proveedores registrados.</p>}
      {(consulta.data?.previous || consulta.data?.next) && <div className="flex items-center justify-end gap-3 p-4">
        <Button variant="secondary" size="sm" disabled={!consulta.data.previous} onClick={() => setPagina(pagina - 1)}>Anterior</Button>
        <span>Página {pagina}</span>
        <Button variant="secondary" size="sm" disabled={!consulta.data.next} onClick={() => setPagina(pagina + 1)}>Siguiente</Button>
      </div>}
    </Card>}
    {edicion && <Ficha key={edicion} id={edicion} ruta={ruta} scope={scope} editar={puedeEditar}
      onClose={() => setEdicion(null)} onGuardado={consulta.refetch} />}
    {importar && <Importar ruta={ruta} onClose={() => setImportar(false)} onGuardado={consulta.refetch} />}
  </section>;
}

function Ficha({ id, ruta, scope, editar, onClose, onGuardado }) {
  const nuevo = id === "nuevo";
  const detalle = useQuery({ queryKey: [...scope, "ficha", id], queryFn: () => api.get(`${ruta}${id}/`), enabled: !nuevo, gcTime: 0 });
  const [seccion, setSeccion] = useState("general");
  return <Modal title={nuevo ? "Nuevo proveedor" : detalle.data?.razon_social || "Ficha de proveedor"} onClose={onClose} width={760}>
    <ErrorProveedor error={detalle.error} />
    {detalle.isLoading && <Spinner label="Cargando ficha…" />}
    {!nuevo && detalle.data && <div className="mb-4 flex flex-wrap gap-2" aria-label="Secciones de la ficha">
      {[["general", "Datos generales"], ["historial", "Historial"], ...(detalle.data.puede_tesoreria ? [["banco", "Datos bancarios"]] : [])].map(([key, label]) =>
        <Button key={key} variant={key === seccion ? "primary" : "secondary"} aria-pressed={key === seccion} onClick={() => setSeccion(key)}>{label}</Button>)}
    </div>}
    {(nuevo || detalle.data) && seccion === "general" && <EditarProveedor inicial={detalle.data || NUEVO} editar={editar}
      guardar={(body) => nuevo ? api.post(ruta, body) : api.patch(`${ruta}${id}/`, body)}
      onGuardado={async () => { await onGuardado(); onClose(); }} />}
    {seccion === "historial" && <Historial ruta={`${ruta}${id}/historial/`} scope={[...scope, id]} />}
    {seccion === "banco" && detalle.data?.puede_tesoreria && <Banco ruta={`${ruta}${id}/datos-bancarios/`} scope={[...scope, id]} />}
  </Modal>;
}

function EditarProveedor({ inicial, editar, guardar, onGuardado }) {
  const [datos, setDatos] = useState(inicial);
  const [error, setError] = useState(null);
  const [guardando, setGuardando] = useState(false);
  const cambiar = (id, valor) => setDatos((actual) => ({ ...actual, [id]: valor }));
  const cambiarPunto = (indice, campo, valor) => cambiar("puntos_retiro",
    datos.puntos_retiro.map((p, i) => i === indice ? { ...p, [campo]: valor } : p));
  const cambiarContacto = (indice, campo, valor) => cambiar("contactos",
    datos.contactos.map((c, i) => i === indice ? { ...c, [campo]: valor } : c));
  async function enviar(e) {
    e.preventDefault();
    setError(null);
    setGuardando(true);
    try {
      const body = Object.fromEntries([...CAMPOS.map(([campo]) => campo), ...Object.keys(NUEVO)].map((campo) => [campo, datos[campo]]));
      body.plazo_dias = datos.modalidad === "cuenta_corriente" ? Number(datos.plazo_dias) : null;
      await guardar(body);
      await onGuardado();
    } catch (err) {
      setError(err);
    } finally {
      setGuardando(false);
    }
  }
  return <form onSubmit={enviar} className="space-y-4">
    <ErrorProveedor error={error} />
    <fieldset disabled={!editar || guardando} className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2"><Campos campos={CAMPOS} datos={datos} cambiar={cambiar} /></div>
      <fieldset className="space-y-2">
        <legend className="mb-2 font-semibold">Rubros</legend>
        {Object.entries(RUBROS).map(([id, label]) => <Checkbox key={id} label={label} checked={datos.rubros.includes(id)}
          onChange={(e) => cambiar("rubros", e.target.checked ? [...datos.rubros, id] : datos.rubros.filter((r) => r !== id))} />)}
      </fieldset>
      <Field label="Modalidad habitual de pago"><Select value={datos.modalidad} onChange={(e) => cambiar("modalidad", e.target.value)}>
        <option value="anticipado">Pago anticipado</option><option value="cuenta_corriente">Cuenta corriente</option>
      </Select></Field>
      {datos.modalidad === "cuenta_corriente" && <Field label="Plazo en días"><Input type="number" min={1} max={32767}
        required value={datos.plazo_dias ?? ""} onChange={(e) => cambiar("plazo_dias", e.target.value)} /></Field>}
      <fieldset className="space-y-3">
        <legend className="mb-2 font-semibold">Contactos por área</legend>
        {(datos.contactos || []).map((c, indice) => <div key={indice} className="grid gap-2 rounded-md border border-borde p-3 sm:grid-cols-2">
          <Field label={`Área del contacto ${indice + 1}`}><Select value={c.area} onChange={(e) => cambiarContacto(indice, "area", e.target.value)}>
            {Object.entries(AREAS).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </Select></Field>
          <Field label={`Nombre del contacto ${indice + 1}`}><Input required maxLength={160} value={c.nombre}
            onChange={(e) => cambiarContacto(indice, "nombre", e.target.value)} /></Field>
          <Field label={`Teléfono del contacto ${indice + 1}`}><Input type="tel" maxLength={40} required={!c.correo} value={c.telefono ?? ""}
            onChange={(e) => cambiarContacto(indice, "telefono", e.target.value)} /></Field>
          <Field label={`Correo del contacto ${indice + 1}`}><Input type="email" maxLength={254} required={!c.telefono} value={c.correo ?? ""}
            onChange={(e) => cambiarContacto(indice, "correo", e.target.value)} /></Field>
          {editar && <Button type="button" variant="ghost" onClick={() => cambiar("contactos", datos.contactos.filter((_, i) => i !== indice))}>Quitar contacto {indice + 1}</Button>}
        </div>)}
        {editar && <Button type="button" variant="secondary" disabled={(datos.contactos || []).length >= MAX_CONTACTOS}
          onClick={() => cambiar("contactos", [...(datos.contactos || []), { area: "presupuesto", nombre: "", telefono: "", correo: "" }])}>Agregar contacto</Button>}
      </fieldset>
      <Checkbox label="Proveedor activo" checked={datos.activo} onChange={(e) => cambiar("activo", e.target.checked)} />
      <fieldset className="space-y-3">
        <legend className="mb-2 font-semibold">Puntos de retiro</legend>
        {datos.puntos_retiro.map((p, indice) => <div key={p.id || `nuevo-${indice}`} className="grid gap-2 rounded-md border border-borde p-3 sm:grid-cols-2">
          <Field label={`Nombre del punto ${indice + 1}`}><Input required maxLength={160} value={p.nombre}
            onChange={(e) => cambiarPunto(indice, "nombre", e.target.value)} /></Field>
          <Field label={`Dirección del punto ${indice + 1}`}><Input required maxLength={255} value={p.direccion}
            onChange={(e) => cambiarPunto(indice, "direccion", e.target.value)} /></Field>
          <Checkbox label={`Punto ${indice + 1} activo`} checked={p.activo}
            onChange={(e) => cambiarPunto(indice, "activo", e.target.checked)} />
          {!p.id && <Button type="button" variant="ghost" onClick={() => cambiar("puntos_retiro", datos.puntos_retiro.filter((_, i) => i !== indice))}>Quitar punto nuevo</Button>}
        </div>)}
        {editar && <Button type="button" variant="secondary" disabled={datos.puntos_retiro.length >= 100}
          onClick={() => cambiar("puntos_retiro", [...datos.puntos_retiro, { nombre: "", direccion: "", activo: true }])}>Agregar punto de retiro</Button>}
      </fieldset>
      {editar && <Button disabled={!datos.rubros.length || guardando}>{guardando ? "Guardando…" : "Guardar proveedor"}</Button>}
    </fieldset>
  </form>;
}

function Banco({ ruta, scope }) {
  const consulta = useQuery({ queryKey: [...scope, "banco"], queryFn: () => api.get(ruta), gcTime: 0 });
  const [cambios, setCambios] = useState({});
  const [error, setError] = useState(null);
  const [guardando, setGuardando] = useState(false);
  const [guardado, setGuardado] = useState(false);
  const datos = { ...consulta.data, ...cambios };
  async function enviar(e) {
    e.preventDefault();
    setGuardando(true);
    setError(null);
    try {
      await api.put(ruta, datos);
      await consulta.refetch();
      setCambios({});
      setGuardado(true);
    } catch (err) {
      setError(err);
    } finally {
      setGuardando(false);
    }
  }
  return <form onSubmit={enviar} className="space-y-3">
    <ErrorProveedor error={error || consulta.error} />
    {consulta.isLoading && <Spinner label="Cargando datos bancarios…" />}
    {guardado && <p role="status">Datos bancarios guardados.</p>}
    {consulta.isSuccess && <fieldset disabled={guardando} className="space-y-3">
      <Campos campos={BANCO} datos={datos} cambiar={(id, valor) => { setGuardado(false); setCambios({ ...cambios, [id]: valor }); }} />
      <Button disabled={guardando}>Guardar datos bancarios</Button>
    </fieldset>}
  </form>;
}

function textoHistorial(valor) {
  if (valor == null || valor === "") return "Sin informar";
  if (typeof valor === "boolean") return valor ? "Sí" : "No";
  if (Array.isArray(valor)) return valor.map((item) => typeof item === "object"
    ? item.area ? `${AREAS[item.area] || item.area}: ${item.nombre} · ${[item.telefono, item.correo].filter(Boolean).join(" / ")}`
      : `${item.nombre} · ${item.direccion} · ${item.activo ? "Activo" : "Inactivo"}`
    : RUBROS[item] || item).join("; ") || "Sin informar";
  return String(valor);
}

function Historial({ ruta, scope }) {
  const [pagina, setPagina] = useState(1);
  const consulta = useQuery({ queryKey: [...scope, "historial", pagina], queryFn: () => api.get(`${ruta}?page=${pagina}`), gcTime: 0 });
  return <div className="space-y-3">
    <ErrorProveedor error={consulta.error} />
    {consulta.isLoading && <Spinner label="Cargando historial…" />}
    {consulta.isSuccess && !consulta.data.results.length && <p>Todavía no hay cambios registrados.</p>}
    {consulta.data?.results.map(({ id, usuario, creado, anterior, nuevo }) => <Card key={id} className="space-y-2 p-4">
      <p className="font-semibold">{usuario} · {new Date(creado).toLocaleString("es-AR")}</p>
      <ul className="space-y-1 text-sm">{Object.keys(nuevo).filter((campo) => ETIQUETAS[campo] && JSON.stringify(nuevo[campo]) !== JSON.stringify(anterior[campo]))
        .map((campo) => <li key={campo}>{ETIQUETAS[campo]} · {textoHistorial(anterior[campo])} → {textoHistorial(nuevo[campo])}</li>)}</ul>
    </Card>)}
    {consulta.data?.previous && <Button variant="secondary" onClick={() => setPagina(pagina - 1)}>Anterior</Button>}
    {consulta.data?.next && <Button variant="secondary" onClick={() => setPagina(pagina + 1)}>Siguiente</Button>}
  </div>;
}

function Importar({ ruta, onClose, onGuardado }) {
  const [archivo, setArchivo] = useState(null);
  const [vista, setVista] = useState(null);
  const [resultado, setResultado] = useState(null);
  const [error, setError] = useState(null);
  const [ocupado, setOcupado] = useState(false);
  async function enviar(e) {
    e.preventDefault();
    setOcupado(true);
    setError(null);
    try {
      const body = new FormData();
      body.append("archivo", archivo);
      if (vista) body.append("confirmacion", vista.confirmacion);
      const respuesta = await api.multipart(`${ruta}importacion/`, body);
      if (vista) {
        setResultado(respuesta);
        await onGuardado();
      } else setVista(respuesta);
    } catch (err) {
      setError(err);
    } finally {
      setOcupado(false);
    }
  }
  async function descargar() {
    try { await api.download(`${ruta}plantilla/`, "plantilla-proveedores.xlsx"); }
    catch (err) { setError(err); }
  }
  const filas = resultado?.errores || vista?.filas || [];
  return <Modal title="Importar proveedores desde Excel" onClose={ocupado ? undefined : onClose} width={700}>
    <form onSubmit={enviar} className="space-y-4">
      <ErrorProveedor error={error} />
      <Button type="button" variant="secondary" onClick={descargar}>Descargar plantilla</Button>
      <Field label="Planilla de proveedores"><Input type="file" accept=".xlsx" required disabled={ocupado}
        onChange={(e) => { setArchivo(e.target.files[0]); setVista(null); setResultado(null); setError(null); }} /></Field>
      {resultado && <p role="status">{resultado.creados} proveedores incorporados · {resultado.errores.length} filas rechazadas.</p>}
      {vista && !resultado && <p role="status">{filas.filter((f) => !f.error).length} filas válidas · {filas.filter((f) => f.error).length} filas rechazadas.</p>}
      {filas.length > 0 && <div className="max-h-80 overflow-auto"><table className="w-full text-left text-sm">
        <thead><tr><th scope="col">Fila</th><th scope="col">Resultado</th></tr></thead>
        <tbody>{filas.map((f) => <tr key={f.fila} className="border-t border-division">
          <td className="py-2">{f.fila}</td><td className="py-2">{f.error ? (typeof f.error === "string" ? f.error : Object.entries(f.error)
            .map(([campo, mensaje]) => `${ETIQUETAS[campo] || campo} · ${mensaje}`).join(" / ")) : `${f.razon_social} · ${f.cuit} · Válida`}</td>
        </tr>)}</tbody>
      </table></div>}
      {!resultado && <Button disabled={ocupado || !archivo || Boolean(vista && !filas.some((fila) => !fila.error))}>
        {ocupado ? "Procesando…" : vista ? "Importar filas válidas" : "Ver vista previa"}
      </Button>}
    </form>
  </Modal>;
}
