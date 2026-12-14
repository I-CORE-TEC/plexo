import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { errorFinanciador } from "@/api/financiadores";
import { Badge, Button, Card, Field, Input, Select, Spinner, Textarea } from "@/components/ui";
import { fechaHora } from "@/lib/format";

const DECISIONES = { nota_credito: "Pedir nota de crédito", aceptar: "Aceptar con motivo", rechazar: "Rechazar factura" };
const CONTROL = { proveedor: "CUIT del proveedor", producto: "Producto", cantidad: "Cantidad", total: "Importe total (ARS)" };
const nombreFecha = (valor) => valor?.split("-").reverse().join("/");
const pesos = new Intl.NumberFormat("es-AR", { style: "currency", currency: "ARS" });

function Opciones({ nombre, etiqueta, opciones, value, onChange }) {
  return <Field label={etiqueta}><Select name={nombre} value={value} required onChange={onChange}>
    <option value="">Seleccioná una opción</option>
    {Object.entries(opciones).map(([id, text]) => <option key={id} value={id}>{text}</option>)}
  </Select></Field>;
}

function DocumentoForm({ orden, tipoProducto, esFactura, ocupado, enviar }) {
  const [trazable, setTrazable] = useState("");
  const [implantable, setImplantable] = useState("");
  const medicamento = tipoProducto === "medicamento";
  const protesis = tipoProducto === "protesis";
  return <form className="space-y-3 rounded-md border border-borde p-4" onSubmit={(e) => {
    e.preventDefault();
    const datos = new FormData(e.currentTarget);
    if (medicamento) {
      datos.set("trazable", trazable);
      const filas = (datos.get("series") || "").split(/\r?\n/).map((linea) => linea.trim()).filter(Boolean).map((linea) => {
        const coma = linea.indexOf(",");
        return { gtin: coma === -1 ? linea : linea.slice(0, coma).trim(), serie: coma === -1 ? "" : linea.slice(coma + 1).trim() };
      });
      datos.delete("series");
      datos.set("trazabilidad", JSON.stringify(filas));
    }
    if (!esFactura && protesis) datos.set("implantable", implantable);
    enviar(esFactura ? "factura-proveedor" : "remito", datos);
  }}>
    <fieldset disabled={ocupado} className="space-y-3">
      <legend className="font-semibold">{esFactura ? "Cargar factura del proveedor" : "Registrar remito firmado"}</legend>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="CUIT del proveedor"><Input name="cuit_proveedor" defaultValue={orden.cuit_proveedor} required maxLength={16} /></Field>
        <Field label={esFactura ? "Fecha de factura" : "Fecha de entrega"}><Input name="fecha" type="date" required /></Field>
        <Field label="Producto"><Input name="producto" defaultValue={orden.producto} required maxLength={500} /></Field>
        <Field label="Cantidad"><Input name="cantidad" defaultValue={orden.cantidad} type="number" min={1} max={100000} required /></Field>
        {esFactura ? <>
          <Opciones etiqueta="Tipo de factura" nombre="tipo" opciones={{ factura: "Factura", factura_credito: "Factura de crédito" }} />
          <Opciones etiqueta="Letra" nombre="letra" opciones={{ A: "A", B: "B", C: "C", M: "M" }} />
          <Field label="Punto de venta"><Input name="punto_venta" inputMode="numeric" pattern="[0-9]{1,5}" required /></Field>
          <Field label="Número de factura"><Input name="numero" inputMode="numeric" pattern="[0-9]{1,8}" required /></Field>
          <Field label="Importe total (ARS)"><Input name="importe" defaultValue={orden.total} type="number" step="0.01" min="0.01" required /></Field>
          <Field label="CAE"><Input name="cae" inputMode="numeric" pattern="[0-9]{14}" required /></Field>
          <Field label="Documento o número del afiliado en la factura"><Input name="identificacion_afiliado" maxLength={80} /></Field>
        </> : <Field label="Número de remito"><Input name="numero" required maxLength={80} /></Field>}
        {medicamento && <Opciones etiqueta="Medicamento trazable" opciones={{ true: "Sí", false: "No" }}
          value={trazable} onChange={(e) => setTrazable(e.target.value)} />}
        {!esFactura && protesis && <Opciones etiqueta="Prótesis implantable" opciones={{ true: "Sí", false: "No" }}
          value={implantable} onChange={(e) => setImplantable(e.target.value)} />}
        <Field label={esFactura ? "Factura en PDF" : "Remito firmado en PDF"}><Input name="pdf" type="file" accept=".pdf,application/pdf" required /></Field>
        {!esFactura && implantable === "true" && <Field label="Certificado de implante en PDF">
          <Input name="certificado" type="file" accept=".pdf,application/pdf" required />
        </Field>}
      </div>
      {trazable === "true" && <Field label="GTIN y números de serie" ayuda="Una unidad por línea. Separá el GTIN y el número de serie con una coma.">
        <Textarea name="series" rows={4} />
      </Field>}
      <Button disabled={ocupado}>{esFactura ? "Guardar factura" : "Guardar remito"}</Button>
    </fieldset>
  </form>;
}

function ControlFactura({ control }) {
  return <Card className="space-y-3 p-4">
    <h3 className="font-semibold">Control de tres vías</h3>
    {control.remito_pendiente && <p role="status" className="text-sm text-texto-debil">El remito se controla cuando se registra la entrega.</p>}
    <div className="overflow-x-auto"><table className="w-full text-left text-sm">
      <thead><tr>{["Dato", "Orden", "Remito", "Factura", "Control"].map((x) => <th scope="col" className="p-2" key={x}>{x}</th>)}</tr></thead>
      <tbody>{control.filas.map((f) => <tr className="border-t border-division" key={f.campo}>
        <th scope="row" className="p-2">{CONTROL[f.campo]}</th>
        <td className="p-2">{f.orden}</td><td className="p-2">{f.remito ?? "—"}</td><td className="p-2">{f.factura}</td>
        <td className="p-2"><Badge tone={f.coincide ? "green" : "error"}>{f.coincide ? "Coincide" : "Diferencia"}</Badge>
          {!f.coincide && f.diferencia_importe != null && <p>{pesos.format(f.diferencia_importe)}</p>}</td>
      </tr>)}</tbody>
    </table></div>
    {control.advertencias.map((texto) => <p key={texto} className="text-sm text-badge-amber-fg">{texto}</p>)}
  </Card>;
}

function Revision({ factura, ocupado, enviar }) {
  const [decision, setDecision] = useState("");
  return <form className="space-y-3" onSubmit={(e) => {
    e.preventDefault();
    enviar("revisar-factura", { factura_id: factura.id, decision, motivo: new FormData(e.currentTarget).get("motivo") });
  }}>
    <Opciones etiqueta="Acción de Jefatura" opciones={factura.pago ? { nota_credito: DECISIONES.nota_credito, aceptar: DECISIONES.aceptar } : DECISIONES}
      value={decision} onChange={(e) => setDecision(e.target.value)} />
    <Field label="Motivo de la revisión"><Textarea name="motivo" maxLength={500} required disabled={ocupado} /></Field>
    <Button disabled={!decision || ocupado}>Registrar revisión</Button>
  </form>;
}

function RegistrarPago({ factura, ocupado, enviar }) {
  return <form className="space-y-3" onSubmit={(e) => {
    e.preventDefault();
    const datos = new FormData(e.currentTarget);
    datos.set("factura_id", factura.id);
    enviar("registrar-pago", datos);
  }}>
    <fieldset disabled={ocupado} className="space-y-3">
      <legend className="font-semibold">Registrar pago de Tesorería</legend>
      <Field label="Fecha de pago"><Input name="fecha" type="date" required /></Field>
      <Field label="Número de orden de pago"><Input name="numero_orden_pago" maxLength={120} required /></Field>
      <Field label="Comprobante de pago en PDF"><Input name="comprobante" type="file" accept=".pdf,application/pdf" required /></Field>
      <Button disabled={ocupado}>Registrar constancia de pago</Button>
    </fieldset>
  </form>;
}

export default function FacturaPagoCompra({ ruta, scope, tipoProducto, alCambiar }) {
  const consulta = useQuery({ queryKey: [...scope, "factura-pago"], queryFn: () => api.get(`${ruta}factura-pago/`), gcTime: 0 });
  const [crear, setCrear] = useState("");
  const [error, setError] = useState(null);
  const [ocupado, setOcupado] = useState(false);
  const ficha = consulta.data;
  const factura = ficha?.factura;
  async function enviar(accion, datos) {
    if (ocupado) return;
    setOcupado(true);
    setError(null);
    try {
      await (datos instanceof FormData ? api.multipart(`${ruta}${accion}/`, datos) : api.post(`${ruta}${accion}/`, datos));
      await Promise.all([consulta.refetch(), alCambiar()]);
      setCrear("");
    } catch (err) {
      setError(err);
    } finally {
      setOcupado(false);
    }
  }
  async function descargar(tipo, id) {
    try { await api.download(`${ruta}documentos/${tipo}/${id}/pdf/`, `${tipo}-${id}.pdf`); }
    catch (err) { setError(err); }
  }
  return <section aria-label="Factura y pago" className="space-y-4">
    {(error || consulta.error) && <p role="alert" className="rounded-md bg-badge-error-bg p-3 text-badge-error-fg">{errorFinanciador(error || consulta.error)}</p>}
    {consulta.isLoading && <Spinner label="Cargando factura y pago…" />}
    {ficha && (!ficha.orden ? <p className="text-sm text-texto-debil">Todavía no hay una orden vigente.</p> : <>
      <p className="font-semibold">Orden {ficha.orden.numero}</p>
      <div className="flex flex-wrap gap-2">
        {ficha.puede_cargar_remito && <Button variant="secondary" onClick={() => setCrear(crear === "remito" ? "" : "remito")}>Registrar remito</Button>}
        {ficha.puede_cargar_factura && <Button variant="secondary" onClick={() => setCrear(crear === "factura" ? "" : "factura")}>Cargar factura</Button>}
      </div>
      {crear === "remito" && ficha.puede_cargar_remito && <DocumentoForm key="remito" orden={ficha.orden} tipoProducto={tipoProducto} ocupado={ocupado} enviar={enviar} />}
      {crear === "factura" && ficha.puede_cargar_factura && <DocumentoForm key="factura" orden={ficha.orden} tipoProducto={tipoProducto} esFactura ocupado={ocupado} enviar={enviar} />}
      {ficha.remito && <Card className="space-y-2 p-4">
        <h3 className="font-semibold">Remito {ficha.remito.numero}</h3>
        <p>{nombreFecha(ficha.remito.fecha)} · {ficha.remito.cantidad} unidades</p>
        {ficha.puede_descargar && <div className="flex flex-wrap gap-2">
          <Button variant="secondary" size="sm" onClick={() => descargar("remito", ficha.remito.id)}>Descargar remito</Button>
          {ficha.remito.tiene_certificado && <Button variant="secondary" size="sm" onClick={() => descargar("implante", ficha.remito.id)}>Descargar certificado de implante</Button>}
        </div>}
      </Card>}
      {factura && <Card className="space-y-2 p-4">
        <h3 className="font-semibold">{factura.referencia} · {pesos.format(factura.importe)}</h3>
        <p>Cargada por {factura.cargada_por} · Vence el {nombreFecha(factura.vencimiento)}</p>
        {factura.enviada_en && <p>Enviada a Tesorería por {factura.enviada_por} · {fechaHora(factura.enviada_en)}</p>}
        {ficha.puede_descargar && <Button variant="secondary" size="sm" onClick={() => descargar("factura", factura.id)}>Descargar factura</Button>}
        {factura.revisiones.map((r) => <p key={r.id}>{DECISIONES[r.decision]} · {r.usuario} · {r.motivo}</p>)}
      </Card>}
      {ficha.control && <ControlFactura control={ficha.control} />}
      {ficha.puede_revisar && <Revision factura={factura} ocupado={ocupado} enviar={enviar} />}
      {ficha.puede_enviar && <Button disabled={ocupado} onClick={() => enviar("enviar-a-pago", { factura_id: factura.id })}>Enviar a Tesorería</Button>}
      {ficha.puede_pagar && <RegistrarPago factura={factura} ocupado={ocupado} enviar={enviar} />}
      {factura?.pago && <Card className="space-y-2 p-4">
        <h3 className="font-semibold">Pago registrado</h3>
        <p>Orden de pago {factura.pago.numero_orden_pago} · {nombreFecha(factura.pago.fecha)} · {factura.pago.registrado_por}</p>
        {ficha.puede_descargar && <Button size="sm" variant="secondary" onClick={() => descargar("pago", factura.pago.id)}>Descargar comprobante</Button>}
      </Card>}
      {ficha.facturas_rechazadas.map((f) => <Card key={f.id} className="space-y-2 p-4">
        <p>{f.referencia} · Rechazada</p>
        {f.revisiones[0] && <p>{f.revisiones[0].motivo}</p>}
        {ficha.puede_descargar && <Button type="button" size="sm" variant="secondary" onClick={() => descargar("factura", f.id)}>Descargar factura rechazada</Button>}
      </Card>)}
    </>)}
  </section>;
}
