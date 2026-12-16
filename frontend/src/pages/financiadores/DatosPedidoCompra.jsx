import { Button, Checkbox, Field, Input, Select } from "@/components/ui";

export const TIPOS_COMPRA = { medicamento: "Medicamento", protesis: "Prótesis", ortesis: "Órtesis" };

export function datosCompraIniciales(tipo = "") {
  return { tipo_producto: tipo, tiene_recupero: "", matricula_tipo: "nacional", urgente: false, requiere_gerencia: false, periodos: [] };
}

export default function DatosPedidoCompra({ datos, cambiar, solicitud, desde, hasta, adjuntos, cambiarAdjunto }) {
  const { tipo_producto: tipo, periodos } = datos;
  const texto = (campo, label, maxLength, required = true) => <Field label={label}><Input
    value={datos[campo] || ""} maxLength={maxLength} required={required} onChange={(e) => cambiar(campo, e.target.value)} /></Field>;
  const select = (campo, label, opciones, required = true) => <Field label={label}><Select
    value={datos[campo] ?? ""} required={required} disabled={campo === "tipo_producto" && Boolean(solicitud.tipo_producto_compra)}
    onChange={(e) => cambiar(campo, e.target.value)}>
    {Object.entries(opciones).map(([id, nombre]) => <option key={id} value={id}>{nombre}</option>)}
  </Select></Field>;
  const pdf = (campo, label, required) => <Field label={label}><Input key={campo} type="file" accept="application/pdf,.pdf"
    required={required && !adjuntos[campo]} onChange={(e) => cambiarAdjunto(campo, e.target.files[0] || null)} /></Field>;
  function cambiarPeriodo(indice, campo, valor) {
    cambiar("periodos", periodos.map((p, i) => i === indice ? { ...p, [campo]: valor } : p));
  }

  return <fieldset className="space-y-3 rounded-md border border-borde p-4">
    <legend className="px-1 font-semibold">Pedido de compra</legend>
    {select("tipo_producto", "Tipo de producto", { "": "Seleccioná un tipo", ...TIPOS_COMPRA })}
    {tipo === "medicamento" ? <div className="grid gap-3 sm:grid-cols-2">
      {texto("droga", "Droga", 160)}{texto("nombre_comercial", "Nombre comercial", 160)}
    </div> : tipo && texto("descripcion_tecnica", "Descripción técnica", 500)}
    {select("tiene_recupero", "¿Tiene recupero SURGE?", { "": "Seleccioná una opción", si: "Sí", no: "No" })}
    {datos.tiene_recupero === "si" && texto("resolucion_recupero", "Resolución aplicada", 160)}
    <div className="grid gap-3 sm:grid-cols-2">
      {texto("cuir", "CUIR de la receta electrónica", 100, false)}
      {!datos.cuir && pdf("receta_papel", "Receta en papel (PDF)", !solicitud.prescripcion_pdf)}
      {texto("matricula_numero", "Matrícula del prescriptor", 40)}
      {select("matricula_tipo", "Tipo de matrícula", { nacional: "Nacional", provincial: "Provincial" })}
      {datos.matricula_tipo === "provincial" && texto("matricula_provincia", "Provincia de la matrícula", 80)}
      {select("diagnostico_sistema", "Sistema del diagnóstico", { "": "Sin informar", "CIE-10": "CIE-10", "SNOMED CT": "SNOMED CT" }, false)}
      {datos.diagnostico_sistema && texto("diagnostico_codigo", "Código de diagnóstico", 40)}
      {texto("diagnostico_descripcion", "Descripción del diagnóstico", 300, false)}
    </div>
    <Checkbox label="Pedido urgente" checked={solicitud.urgente || datos.urgente} disabled={solicitud.urgente}
      onChange={(e) => cambiar("urgente", e.target.checked)} />
    <Checkbox label="Requiere aprobación de Gerencia" checked={Boolean(datos.requiere_gerencia)}
      onChange={(e) => cambiar("requiere_gerencia", e.target.checked)} />
    {solicitud.amparo_limite ? <p>Amparo registrado · Fecha límite {solicitud.amparo_limite.split("-").reverse().join("/")}</p> : <>
      <Field label="Fecha límite del amparo judicial"><Input type="date" value={datos.amparo_limite || ""}
        onChange={(e) => cambiar("amparo_limite", e.target.value)} /></Field>
      {datos.amparo_limite && pdf("oficio", "Oficio judicial (PDF)", true)}
    </>}
    <fieldset className="space-y-2">
      <legend className="font-semibold">Períodos de entrega</legend>
      <p className="text-sm text-texto-debil">Si no cargás períodos, se crea un caso por el total autorizado con retiro desde el inicio de la vigencia.</p>
      {periodos.map((p, indice) => <div key={indice} className="flex flex-wrap items-end gap-2">
        <Field label={`Fecha de retiro del período ${indice + 1}`}><Input type="date" required min={desde || undefined}
          max={hasta || undefined} value={p.fecha_retiro} onChange={(e) => cambiarPeriodo(indice, "fecha_retiro", e.target.value)} /></Field>
        <Field label={`Cantidad del período ${indice + 1}`}><Input type="number" min={1} step={1} required
          value={p.cantidad} onChange={(e) => cambiarPeriodo(indice, "cantidad", e.target.value)} /></Field>
        <Button type="button" variant="ghost" aria-label={`Quitar período ${indice + 1}`}
          onClick={() => cambiar("periodos", periodos.filter((_, i) => i !== indice))}>Quitar</Button>
      </div>)}
      <Button type="button" variant="secondary" disabled={periodos.length >= 60}
        onClick={() => cambiar("periodos", [...periodos, { fecha_retiro: "", cantidad: "1" }])}>Agregar período</Button>
    </fieldset>
  </fieldset>;
}
