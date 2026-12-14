import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { errorFinanciador } from "@/api/financiadores";
import { Badge, Button, Card, Field, Input, Select, Spinner, Textarea } from "@/components/ui";

const MODALIDADES = { anticipado: "Pago anticipado", cuenta_corriente: "Cuenta corriente" };
const DECISION = {
  pendiente: "Pendiente de Gerencia", habilitada: "Habilitada para emitir",
  rechazada: "Rechazada", retirada: "Retirada por Compras", consumida: "Orden emitida",
};
const importe = new Intl.NumberFormat("es-AR", { style: "currency", currency: "ARS" });
const fecha = (valor) => valor?.slice(0, 10).split("-").reverse().join("/");

function Pago({ datos, cambiar }) {
  return <div className="grid gap-3 sm:grid-cols-2">
    <Field label="Modalidad de pago"><Select value={datos.modalidad} required onChange={(e) => cambiar("modalidad", e.target.value)}>
      {Object.entries(MODALIDADES).map(([id, nombre]) => <option key={id} value={id}>{nombre}</option>)}
    </Select></Field>
    {datos.modalidad === "cuenta_corriente" && <Field label="Plazo de pago en días">
      <Input type="number" min={1} max={32767} required value={datos.plazo_pago ?? ""} onChange={(e) => cambiar("plazo_pago", e.target.value)} />
    </Field>}
  </div>;
}

export default function CotizacionCompra({ ruta, scope, seccion, alCambiar }) {
  const consulta = useQuery({ queryKey: [...scope, "cotizacion"], queryFn: () => api.get(`${ruta}cotizacion/`), gcTime: 0 });
  const [error, setError] = useState(null);
  const [ocupado, setOcupado] = useState(false);
  const [formulario, setFormulario] = useState("");
  const [ordenAnular, setOrdenAnular] = useState(null);
  const cotizacion = consulta.data;
  async function enviar(accion, cuerpo) {
    if (ocupado) return;
    setOcupado(true);
    setError(null);
    try {
      await (cuerpo instanceof FormData ? api.multipart(`${ruta}${accion}/`, cuerpo) : api.post(`${ruta}${accion}/`, cuerpo));
      await Promise.all([consulta.refetch(), alCambiar()]);
      setFormulario("");
      setOrdenAnular(null);
    } catch (err) {
      setError(err);
    } finally {
      setOcupado(false);
    }
  }
  async function descargar(recurso, nombre) {
    setError(null);
    try { await api.download(`${ruta}${recurso}/`, nombre); }
    catch (err) { setError(err); }
  }

  return <section className="space-y-4" aria-label={seccion}>
    {(error || consulta.error) && <p role="alert" className="rounded-md bg-badge-error-bg p-3 text-badge-error-fg">{errorFinanciador(error || consulta.error)}</p>}
    {consulta.isLoading && <Spinner label="Cargando cotización…" />}
    {cotizacion && seccion === "Presupuestos" && <>
      <p className="text-sm text-texto-debil">Mínimo de proveedores: {cotizacion.parametros.minimo_presupuestos}
        {cotizacion.parametros.umbral_gerencia && ` · Gerencia a partir de ${importe.format(cotizacion.parametros.umbral_gerencia)}`}</p>
      {cotizacion.presupuestos.length ? <div className="overflow-x-auto"><table className="w-full text-left text-sm">
        <thead><tr>{["Proveedor", "Total", "Entrega", "Modalidad", "Documento"].map((label) => <th key={label} scope="col" className="p-2">{label}</th>)}</tr></thead>
        <tbody>{cotizacion.presupuestos.map((p) => <tr key={p.id} className="border-t border-division">
          <td className="p-2">{p.proveedor_nombre}{!p.elegible && <p className="text-texto-debil">Proveedor no elegible</p>}</td>
          <td className="p-2">{importe.format(p.total)} {p.menor_precio && <Badge tone="green">Menor precio</Badge>}</td>
          <td className="p-2">{p.plazo_entrega} días</td><td className="p-2">{MODALIDADES[p.modalidad]}</td>
          <td className="p-2"><Button size="sm" variant="secondary" onClick={() => descargar(`presupuestos/${p.id}/pdf`, `presupuesto-${p.id}.pdf`)}>PDF</Button></td>
        </tr>)}</tbody>
      </table></div> : <p className="text-sm text-texto-debil">Todavía no hay presupuestos cargados.</p>}
      {cotizacion.puede_cargar && (cotizacion.proveedores.length
        ? <Button variant="secondary" aria-expanded={formulario === "cargar"} onClick={() => setFormulario(formulario === "cargar" ? "" : "cargar")}>Cargar presupuesto</Button>
        : <p className="text-sm text-texto-debil">No hay proveedores activos del rubro de este caso.</p>)}
      {formulario === "cargar" && cotizacion.puede_cargar && <Cargar proveedores={cotizacion.proveedores} ocupado={ocupado} enviar={enviar} />}
      {cotizacion.puede_elegir && cotizacion.presupuestos.some((p) => p.elegible) && <Elegir cotizacion={cotizacion} ocupado={ocupado} enviar={enviar} />}
      {cotizacion.seleccion && <Card className="space-y-2 p-4">
        <h3 className="font-semibold">Selección de proveedor</h3>
        <p>{cotizacion.seleccion.presupuesto.proveedor_nombre} · {DECISION[cotizacion.seleccion.estado]}</p>
        {cotizacion.seleccion.requiere_por_precio && <p>Requiere Gerencia por elegir un presupuesto de mayor precio.</p>}
        {cotizacion.seleccion.requiere_por_monto && <p>Requiere Gerencia por el importe de la compra.</p>}
        {cotizacion.seleccion.motivo_decision && <p>Decisión de Gerencia · {cotizacion.seleccion.motivo_decision}</p>}
        {cotizacion.puede_decidir && <MotivoAccion ocupado={ocupado} label="Motivo de la decisión" acciones={[
          ["Aprobar selección", (motivo) => enviar("decision-gerencia", { seleccion_id: cotizacion.seleccion.id, aprobar: true, motivo })],
          ["Rechazar selección", (motivo) => enviar("decision-gerencia", { seleccion_id: cotizacion.seleccion.id, aprobar: false, motivo })],
        ]} />}
        {cotizacion.puede_retirar && <MotivoAccion ocupado={ocupado} label="Motivo para retirar la selección" acciones={[
          ["Retirar selección", (motivo) => enviar("retirar-seleccion", { seleccion_id: cotizacion.seleccion.id, motivo })],
        ]} />}
      </Card>}
    </>}
    {cotizacion && seccion === "Orden" && <>
      {(cotizacion.puede_emitir || cotizacion.puede_preparar) && <Emitir key={cotizacion.seleccion.id}
        cotizacion={cotizacion} ocupado={ocupado} enviar={enviar} />}
      {!cotizacion.puede_emitir && !cotizacion.puede_preparar && !cotizacion.ordenes.length && <p className="text-sm text-texto-debil">La orden estará disponible cuando haya un presupuesto habilitado y Jefatura lo emita.</p>}
      {cotizacion.ordenes.map((o) => <Card key={o.id} className="space-y-2 p-4">
        <h3 className="font-semibold">{o.numero} · {o.anulada_en ? "Anulada" : "Emitida"}</h3>
        <p>{fecha(o.fecha)} · {o.datos_emitidos.proveedor} · {importe.format(o.total)}</p>
        <p>{MODALIDADES[o.modalidad]} · {o.entrega}</p>
        {o.anulada_en && <p>Motivo de anulación · {o.motivo_anulacion}</p>}
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="secondary" onClick={() => descargar(`ordenes/${o.id}/pdf`, `${o.numero}.pdf`)}>Descargar orden</Button>
          {o.anulada_en && <Button size="sm" variant="secondary" onClick={() => descargar(`ordenes/${o.id}/aviso-anulacion`, `aviso-${o.numero}.pdf`)}>Descargar aviso al proveedor</Button>}
          {!o.anulada_en && cotizacion.puede_anular_orden && <Button size="sm" variant="ghost" aria-expanded={ordenAnular === o.id}
            onClick={() => setOrdenAnular(ordenAnular === o.id ? null : o.id)}>Anular orden</Button>}
        </div>
        {ordenAnular === o.id && <MotivoAccion ocupado={ocupado} label="Motivo de anulación de la orden" acciones={[
          ["Confirmar anulación", (motivo) => enviar("anular-orden", { orden_id: o.id, motivo })],
        ]} />}
      </Card>)}
    </>}
  </section>;
}

function Cargar({ proveedores, ocupado, enviar }) {
  const [datos, setDatos] = useState({ proveedor_id: "", modalidad: "anticipado", plazo_pago: "" });
  function cambiar(campo, valor) {
    const proveedor = campo === "proveedor_id" && proveedores.find((p) => String(p.id) === valor);
    setDatos((previo) => ({ ...previo, [campo]: valor, ...(proveedor ? { modalidad: proveedor.modalidad, plazo_pago: proveedor.plazo_pago } : {}) }));
  }
  return <form className="space-y-3 rounded-md border border-borde p-4" onSubmit={(e) => {
    e.preventDefault();
    const body = new FormData(e.currentTarget);
    body.set("proveedor_id", datos.proveedor_id);
    body.set("modalidad", datos.modalidad);
    if (datos.modalidad === "cuenta_corriente") body.set("plazo_pago", datos.plazo_pago);
    enviar("presupuestos", body);
  }}>
    <fieldset disabled={ocupado} className="space-y-3">
      <Field label="Proveedor"><Select value={datos.proveedor_id} required onChange={(e) => cambiar("proveedor_id", e.target.value)}>
        <option value="">Seleccioná un proveedor</option>{proveedores.map((p) => <option key={p.id} value={p.id}>{p.razon_social}</option>)}
      </Select></Field>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Total (ARS)"><Input name="total" type="number" required min="0.01" step="0.01" /></Field>
        <Field label="Plazo de entrega en días"><Input name="plazo_entrega" type="number" required min={0} max={32767} /></Field>
      </div>
      <Pago datos={datos} cambiar={cambiar} />
      <Field label="Presupuesto en PDF"><Input type="file" name="documento" required accept="application/pdf,.pdf" /></Field>
      <Button disabled={!datos.proveedor_id || ocupado}>Guardar presupuesto</Button>
    </fieldset>
  </form>;
}

function Elegir({ cotizacion, ocupado, enviar }) {
  const [id, setId] = useState("");
  const [excepcion, setExcepcion] = useState("");
  const seleccionado = cotizacion.presupuestos.find((p) => String(p.id) === id);
  return <form className="space-y-3 rounded-md border border-borde p-4" onSubmit={(e) => {
    e.preventDefault();
    const body = new FormData(e.currentTarget);
    enviar("elegir-presupuesto", { presupuesto_id: Number(id), motivo_excepcion: excepcion, motivo_otro_precio: body.get("motivo_otro_precio") || "" });
  }}>
    <fieldset disabled={ocupado} className="space-y-3">
      <legend className="font-semibold">Elegir proveedor</legend>
      <Field label="Presupuesto elegido"><Select required value={id} onChange={(e) => setId(e.target.value)}>
        <option value="">Seleccioná un presupuesto</option>{cotizacion.presupuestos.filter((p) => p.elegible).map((p) =>
          <option key={p.id} value={p.id}>{p.proveedor_nombre} · {importe.format(p.total)}</option>)}
      </Select></Field>
      <Field label="Motivo para seguir con menos presupuestos"><Select value={excepcion} onChange={(e) => setExcepcion(e.target.value)}>
        <option value="">Sin excepción</option>{cotizacion.parametros.motivos_excepcion.map((motivo) => <option key={motivo} value={motivo}>{motivo}</option>)}
      </Select></Field>
      {seleccionado && !seleccionado.menor_precio && <Field label="Motivo para elegir otro precio"><Textarea required name="motivo_otro_precio" maxLength={500} /></Field>}
      <Button disabled={!id || ocupado}>Confirmar proveedor</Button>
    </fieldset>
  </form>;
}

function Emitir({ cotizacion, ocupado, enviar }) {
  const seleccion = cotizacion.seleccion;
  const guardada = seleccion.preparacion || {};
  const [datos, setDatos] = useState({
    modalidad: guardada.modalidad || seleccion.presupuesto.modalidad,
    plazo_pago: guardada.plazo_pago ?? seleccion.presupuesto.plazo_pago,
    punto: String(guardada.punto_id || ""), entrega: guardada.entrega || "",
  });
  const cambiar = (campo, valor) => setDatos((previo) => ({ ...previo, [campo]: valor }));
  return <form className="space-y-3 rounded-md border border-borde p-4" onSubmit={(e) => {
    e.preventDefault();
    const accion = e.nativeEvent.submitter?.value;
    enviar(accion, { seleccion_id: seleccion.id, modalidad: datos.modalidad,
      plazo_pago: datos.modalidad === "cuenta_corriente" ? Number(datos.plazo_pago) : null,
      punto_id: datos.punto ? Number(datos.punto) : null, entrega: datos.punto ? "" : datos.entrega });
  }}>
    <fieldset disabled={ocupado} className="space-y-3">
      <legend className="font-semibold">{cotizacion.puede_emitir ? "Emitir orden de compra" : "Preparar orden de compra"}</legend>
      <p>{seleccion.presupuesto.proveedor_nombre} · {importe.format(seleccion.presupuesto.total)}</p>
      {guardada.modalidad && <p role="status" className="text-sm text-texto-debil">La orden tiene una preparación guardada.</p>}
      <Pago datos={datos} cambiar={cambiar} />
      {cotizacion.puntos.length > 0 && <Field label="Punto de retiro del proveedor"><Select value={datos.punto} onChange={(e) => cambiar("punto", e.target.value)}>
        <option value="">Ingresar otro lugar de entrega</option>{cotizacion.puntos.map((p) =>
          <option key={p.id} value={p.id}>{p.nombre} · {p.direccion}</option>)}
      </Select></Field>}
      {!datos.punto && <Field label="Lugar de entrega"><Input value={datos.entrega} required maxLength={255} onChange={(e) => cambiar("entrega", e.target.value)} /></Field>}
      <div className="flex flex-wrap gap-2">
        {cotizacion.puede_emitir && <Button type="submit" value="emitir-orden" disabled={ocupado}>Emitir orden</Button>}
        {cotizacion.puede_preparar && <Button type="submit" value="preparar-orden" variant="secondary" disabled={ocupado}>Guardar preparación</Button>}
      </div>
    </fieldset>
  </form>;
}

function MotivoAccion({ label, ocupado, acciones }) {
  const [motivo, setMotivo] = useState("");
  return <fieldset disabled={ocupado} className="space-y-2">
    <Field label={label}><Textarea value={motivo} maxLength={500} onChange={(e) => setMotivo(e.target.value)} /></Field>
    <div className="flex flex-wrap gap-2">{acciones.map(([nombre, accion], i) => <Button
      key={nombre} variant={i === 0 ? "primary" : "secondary"} disabled={!motivo.trim() || ocupado} onClick={() => accion(motivo.trim())}>{nombre}</Button>)}</div>
  </fieldset>;
}
