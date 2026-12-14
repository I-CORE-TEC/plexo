import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { errorFinanciador } from "@/api/financiadores";
import { Badge, Button, Card, Checkbox, Field, Input, Select, Spinner, Textarea } from "@/components/ui";
import { fechaHora } from "@/lib/format";

export const ESTADOS_SURGE = {
  incompleto: "Documentación incompleta", listo: "Listo para presentar", presentado: "Presentado",
  aceptado: "Aceptado", otorgado: "Recupero otorgado", rechazado_total: "Rechazado total", vencido: "Vencido",
};
export const pesosSurge = (valor) => valor == null ? "—" : new Intl.NumberFormat("es-AR", { style: "currency", currency: "ARS" }).format(valor);
export const fechaSurge = (valor) => valor ? valor.split("-").reverse().join("/") : "—";
export const textoAvisoSurge = (aviso) => ({
  vencimiento: `Vence en ${aviso.dias} ${aviso.dias === 1 ? "día" : "días"}`,
  sin_novedad: `${aviso.dias} días desde la presentación sin novedades`,
  renovacion_medica: "Renovación del legajo médico pendiente",
}[aviso.tipo]);
const ACCIONES = { presentar: "Presentado", aceptar: "Aceptado por SURGE", rechazar_parcial: "Rechazo parcial",
  rechazar_total: "Rechazo total", subsanar: "Subsanación registrada", otorgar: "Recupero otorgado",
  adjuntar: "Documento actualizado", empadronamiento: "Empadronamiento actualizado", diagnostico_completado: "Diagnóstico de origen completado" };
const EMPADRONADO = { pendiente: "Pendiente", presentado: "Presentado", aceptado: "Aceptado", rechazado: "Rechazado" };

function Adjuntar({ item, ocupado, enviar }) {
  return <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => {
    e.preventDefault();
    const datos = new FormData(e.currentTarget);
    datos.set("clave", item.clave);
    enviar("documento", datos);
  }}>
    <Field label={`${item.titulo} en PDF`}><Input name="pdf" required type="file" accept=".pdf,application/pdf" /></Field>
    <Button disabled={ocupado}>Guardar PDF</Button>
  </form>;
}

function Cronico({ ficha, ocupado, enviar }) {
  const [cronico, setCronico] = useState(ficha.cronico);
  const [estado, setEstado] = useState(ficha.empadronamiento?.estado || "pendiente");
  return <form className="space-y-3" onSubmit={(e) => {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const mes = form.get("ultimo_mes_tratamiento");
    enviar("cronico", {
      cronico, ultimo_mes_tratamiento: mes ? `${mes}-01` : null,
      ...(cronico ? { estado, estado_fecha: form.get("estado_fecha"), ultimo_legajo_medico: form.get("ultimo_legajo_medico") || null } : {}),
    });
  }}>
    <Field label="Último mes de tratamiento" ayuda="Si queda vacío, se usa el último período del pedido o la entrega registrada.">
      <Input name="ultimo_mes_tratamiento" type="month" defaultValue={ficha.ultimo_mes_tratamiento?.slice(0, 7) || ""} />
    </Field>
    <Checkbox checked={cronico} label="Tratamiento crónico" onChange={(e) => setCronico(e.target.checked)} />
    {cronico && <>
      <Field label="Estado del empadronamiento"><Select value={estado} onChange={(e) => setEstado(e.target.value)}>
        {Object.entries(EMPADRONADO).map(([id, nombre]) => <option value={id} key={id}>{nombre}</option>)}
      </Select></Field>
      <Field label="Fecha del estado"><Input name="estado_fecha" type="date" required defaultValue={ficha.empadronamiento?.estado_fecha || ""} /></Field>
      <Field label="Fecha del último legajo médico"><Input name="ultimo_legajo_medico" type="date" defaultValue={ficha.empadronamiento?.ultimo_legajo_medico || ""} /></Field>
    </>}
    <Button disabled={ocupado}>Guardar datos del tratamiento</Button>
  </form>;
}

function Transicion({ ficha, action, ocupado, enviar }) {
  const [respuesta, setRespuesta] = useState("aceptar");
  const accion = action === "respuesta" ? respuesta : action;
  const conFecha = accion === "presentar" || accion === "otorgar";
  const conMotivo = accion !== "presentar";
  return <form className="space-y-3 rounded-md border border-borde p-4" onSubmit={(e) => {
    e.preventDefault();
    const datos = new FormData(e.currentTarget);
    enviar("estado", {
      accion, motivo: datos.get("motivo") || "", numero: datos.get("numero") || "",
      fecha: datos.get("fecha") || null, importe: datos.get("importe") || null,
    });
  }}>
    {action === "respuesta" && <Field label="Resultado en SURGE"><Select value={respuesta} onChange={(e) => setRespuesta(e.target.value)}>
      <option value="aceptar">Aceptado</option><option value="rechazar_parcial">Rechazado parcial</option><option value="rechazar_total">Rechazado total</option>
    </Select></Field>}
    {accion === "presentar" && <Field label="Número de solicitud SURGE"><Input name="numero" maxLength={120} required /></Field>}
    {conFecha && <Field label={accion === "presentar" ? "Fecha de presentación" : "Fecha de ingreso"}>
      <Input name="fecha" type="date" required max={accion === "presentar" ? ficha.vence : undefined} />
    </Field>}
    {accion === "otorgar" && <Field label="Importe otorgado (ARS)"><Input name="importe" type="number" step="0.01"
      min="0.01" max={ficha.pagado || undefined} required /></Field>}
    {conMotivo && <Field label="Motivo"><Textarea name="motivo" maxLength={500} required={accion !== "aceptar" && accion !== "otorgar"} /></Field>}
    <Button disabled={ocupado}>Registrar {accion === "presentar" ? "presentación" : accion === "otorgar" ? "ingreso" : accion === "subsanar" ? "subsanación" : "respuesta"}</Button>
  </form>;
}

function Diagnostico({ ocupado, enviar }) {
  const [sistema, setSistema] = useState("CIE-10");
  return <form className="space-y-3" onSubmit={(e) => {
    e.preventDefault();
    const datos = new FormData(e.currentTarget);
    enviar("diagnostico", { sistema, codigo: datos.get("codigo"), descripcion: datos.get("descripcion") });
  }}>
    <Field label="Sistema de diagnóstico"><Select value={sistema} onChange={(e) => setSistema(e.target.value)}>
      <option value="CIE-10">CIE-10</option><option value="SNOMED CT">SNOMED CT</option>
    </Select></Field>
    <Field label="Código de diagnóstico"><Input name="codigo" maxLength={40} required /></Field>
    <Field label="Descripción del diagnóstico"><Input name="descripcion" maxLength={300} /></Field>
    <Button disabled={ocupado}>Guardar diagnóstico</Button>
  </form>;
}

export default function LegajoSurge({ ruta, scope }) {
  const consulta = useQuery({ queryKey: [...scope, "surge"], queryFn: () => api.get(ruta), gcTime: 0 });
  const [error, setError] = useState(null);
  const [ocupado, setOcupado] = useState(false);
  const [editar, setEditar] = useState("");
  const legajo = consulta.data;
  async function enviar(accion, datos) {
    setOcupado(true);
    setError(null);
    try {
      await (datos instanceof FormData ? api.multipart(`${ruta}${accion}/`, datos) : api.post(`${ruta}${accion}/`, datos));
      await consulta.refetch();
      setEditar("");
    } catch (err) {
      setError(err);
    } finally {
      setOcupado(false);
    }
  }
  async function descargar() {
    setError(null);
    try { await api.download(`${ruta}pdf/`, "legajo-surge.pdf"); }
    catch (err) { setError(err); }
  }
  return <section aria-label="Legajo SURGE" className="space-y-4">
    {(error || consulta.error) && <p role="alert" className="rounded-md bg-badge-error-bg p-3 text-badge-error-fg">{errorFinanciador(error || consulta.error)}</p>}
    {consulta.isLoading && <Spinner label="Cargando legajo…" />}
    {legajo && <>
      <div className="flex flex-wrap items-center gap-3"><h3 className="font-semibold">Legajo SURGE</h3>
        <Badge tone={legajo.estado === "listo" || legajo.estado === "otorgado" ? "green" : "gray"}>{ESTADOS_SURGE[legajo.estado]}</Badge>
        {legajo.puede_descargar && <Button size="sm" variant="secondary" onClick={descargar}>Descargar legajo PDF</Button>}
      </div>
      <dl className="grid gap-2 sm:grid-cols-2">
        <div><dt>Fecha límite</dt><dd>{fechaSurge(legajo.vence)}</dd></div>
        <div><dt>Pagado</dt><dd>{pesosSurge(legajo.pagado)}</dd></div>
        <div><dt>Esperado</dt><dd>{pesosSurge(legajo.esperado)}</dd></div>
        <div><dt>Otorgado</dt><dd>{pesosSurge(legajo.otorgado)}</dd></div>
        {legajo.numero_surge && <div><dt>Solicitud SURGE</dt><dd>{legajo.numero_surge} · {fechaSurge(legajo.presentado_en)}</dd></div>}
        {legajo.matricula && <div><dt>Matrícula</dt><dd>{[legajo.matricula, legajo.matricula_tipo, legajo.matricula_provincia].filter(Boolean).join(" · ")}</dd></div>}
        {legajo.cuir && <div><dt>CUIR</dt><dd>{legajo.cuir}</dd></div>}
        {legajo.diagnostico_codigo && <div><dt>Diagnóstico</dt><dd>{[legajo.diagnostico_sistema, legajo.diagnostico_codigo, legajo.diagnostico_descripcion].filter(Boolean).join(" · ")}</dd></div>}
      </dl>
      {legajo.avisos.map((aviso) => <p key={aviso.tipo} className="text-badge-amber-fg">{textoAvisoSurge(aviso)}</p>)}
      {legajo.requiere_subsanar && <p role="status">Rechazo parcial pendiente de subsanar · {legajo.motivo}</p>}
      {legajo.checklist && <Card className="space-y-2 p-4">
        <h4 className="font-semibold">Documentación</h4>
        <ul className="space-y-3">{legajo.checklist.map((item) => <li key={item.clave} className="border-t border-division pt-2">
          <div className="flex flex-wrap items-center gap-2"><span>{item.titulo}</span>
            <Badge tone={item.completo ? "green" : item.obligatorio ? "amber" : "gray"}>
              {item.completo ? item.fuente : item.obligatorio ? "Falta" : "Opcional"}
            </Badge>
            {legajo.puede_armar && item.editable && <Button variant="ghost" size="sm" aria-expanded={editar === item.clave}
              aria-label={`Adjuntar ${item.titulo}`} onClick={() => setEditar(editar === item.clave ? "" : item.clave)}>
              {item.completo ? "Actualizar PDF" : "Adjuntar PDF"}
            </Button>}
          </div>
          {editar === item.clave && <Adjuntar item={item} ocupado={ocupado} enviar={enviar} />}
        </li>)}</ul>
      </Card>}
      {legajo.cronico && <p>Empadronamiento {EMPADRONADO[legajo.empadronamiento?.estado] || "sin registrar"} · Renovación médica {fechaSurge(legajo.renovar_medico)}</p>}
      <div className="flex flex-wrap gap-2">
        {legajo.puede_completar_diagnostico && <Button variant="secondary" onClick={() => setEditar(editar === "diagnostico" ? "" : "diagnostico")}>Completar diagnóstico</Button>}
        {legajo.puede_armar && <Button variant="secondary" onClick={() => setEditar(editar === "cronico" ? "" : "cronico")}>Configurar tratamiento</Button>}
        {legajo.puede_presentar && <Button onClick={() => setEditar("presentar")}>Registrar presentación manual</Button>}
        {legajo.puede_subsanar && <Button onClick={() => setEditar("subsanar")}>Registrar subsanación</Button>}
        {legajo.puede_registrar_respuesta && <Button onClick={() => setEditar("respuesta")}>Registrar respuesta de SURGE</Button>}
        {legajo.puede_otorgar && <Button onClick={() => setEditar("otorgar")}>Registrar recupero otorgado</Button>}
      </div>
      {editar === "diagnostico" && <Diagnostico ocupado={ocupado} enviar={enviar} />}
      {editar === "cronico" && <Cronico ficha={legajo} ocupado={ocupado} enviar={enviar} />}
      {["presentar", "subsanar", "respuesta", "otorgar"].includes(editar) && <Transicion key={editar} ficha={legajo} action={editar} ocupado={ocupado} enviar={enviar} />}
      {legajo.historial.length > 0 && <details>
        <summary>Historial del legajo</summary>
        <ul className="mt-2 space-y-1 text-sm">{legajo.historial.map((e, i) => <li key={i}>
          {fechaHora(e.creado)} · {e.usuario} · {ACCIONES[e.accion]}{e.datos.motivo ? ` · ${e.datos.motivo}` : ""}
        </li>)}</ul>
      </details>}
    </>}
  </section>;
}
