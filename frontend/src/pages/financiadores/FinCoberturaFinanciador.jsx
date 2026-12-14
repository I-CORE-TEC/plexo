import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import { errorFinanciador, rutaFinanciador } from "@/api/financiadores";
import { Badge, Button, Card, Field, Input, Modal, Select, Spinner } from "@/components/ui";
import { EstadoVacio } from "@/components/ui/estados";
import { fechaHora } from "@/lib/format";
import { cuerpoRegla, etiquetaCalculo, etiquetaMotivo, etiquetaRegimen, separarReglas, textoSinReglas, validarRegla } from "@/lib/finCobertura";

const fecha = (valor) => valor ? String(valor).slice(0, 10).split("-").reverse().join("/") : "—";
const hoy = () => new Date().toLocaleDateString("en-CA");

function ErrorFin({ error, reintentar }) {
  return <div role="alert" className="rounded-md border border-borde bg-badge-error-bg p-4 text-badge-error-fg"><p>{errorFinanciador(error)}</p>{reintentar && <Button className="mt-3" size="sm" variant="secondary" onClick={reintentar}>Reintentar</Button>}</div>;
}

function FormularioRegla({ base, datos, onClose, onGuardado }) {
  const edicion = base != null;
  const [form, setForm] = useState({ motivo: base?.motivo ?? "", regimen: base?.regimen ?? "", calculo: base?.calculo ?? "", meses: base?.calculo === "fin_de_mes_mas_n" ? String(base.meses) : "", vigente_desde: hoy(), motivo_cambio: "" });
  const [errores, setErrores] = useState({});
  const [error, setError] = useState(null);
  const [guardando, setGuardando] = useState(false);
  const cambiar = (campo) => (e) => setForm({ ...form, [campo]: e.target.value });
  async function enviar(e) {
    e.preventDefault();
    setError(null);
    const encontrados = validarRegla(form);
    setErrores(encontrados);
    if (Object.keys(encontrados).length) return;
    setGuardando(true);
    try { await onGuardado(cuerpoRegla(form, edicion ? base.id : undefined)); }
    catch (err) { setError(err); }
    finally { setGuardando(false); }
  }
  return <Modal title={edicion ? "Editar regla de fin de cobertura" : "Nueva regla de fin de cobertura"} ayuda={edicion ? "Editar crea una versión nueva y cierra la anterior; el historial se conserva." : "La regla rige desde la fecha indicada. Las bajas anteriores conservan la regla que tenían."} onClose={guardando ? undefined : onClose} width={620}>
    <form className="space-y-4" onSubmit={enviar} noValidate>
      {error && <ErrorFin error={error} />}
      <fieldset disabled={guardando} className="space-y-4">
        <Field label="Motivo de baja (tabla 02)" error={errores.motivo}>
          {/* Sin catálogo tabla 02 cargado, el código se escribe; vacío significa cualquier motivo. */}
          {datos.motivos.length === 0 && !edicion ? <Input value={form.motivo} onChange={cambiar("motivo")} maxLength={40} placeholder="Vacío = cualquier motivo" />
            : <Select value={form.motivo} onChange={cambiar("motivo")} disabled={edicion}>
              <option value="">Cualquier motivo</option>
              {form.motivo && !datos.motivos.some((item) => item.codigo === form.motivo) && <option value={form.motivo}>{form.motivo}</option>}
              {datos.motivos.map((item) => <option key={item.codigo} value={item.codigo}>{item.codigo} · {item.descripcion}</option>)}
            </Select>}
        </Field>
        <Field label="Régimen" error={errores.regimen}>
          <Select value={form.regimen} onChange={cambiar("regimen")} disabled={edicion}>
            <option value="">Cualquier régimen</option>
            {datos.regimenes.map((item) => <option key={item.valor} value={item.valor}>{etiquetaRegimen(item.valor, datos.regimenes)}</option>)}
          </Select>
        </Field>
        <Field label="Cálculo del fin de cobertura" error={errores.calculo}>
          <Select value={form.calculo} onChange={cambiar("calculo")} required>
            <option value="">Seleccioná una opción</option>
            {datos.calculos.map((item) => <option key={item.valor} value={item.valor}>{item.etiqueta}</option>)}
          </Select>
        </Field>
        {form.calculo === "fin_de_mes_mas_n" && <Field label="Meses adicionales (N)" error={errores.meses}>
          <Input type="number" min={1} max={120} step={1} value={form.meses} onChange={cambiar("meses")} required />
        </Field>}
        <Field label="Vigente desde" error={errores.vigente_desde}>
          <Input type="date" value={form.vigente_desde} onChange={cambiar("vigente_desde")} />
        </Field>
        <Field label="Motivo del cambio" error={errores.motivo_cambio}>
          <Input maxLength={255} value={form.motivo_cambio} onChange={cambiar("motivo_cambio")} required />
        </Field>
      </fieldset>
      <div className="flex justify-end gap-2 border-t border-division pt-4"><Button type="button" variant="ghost" disabled={guardando} onClick={onClose}>Cancelar</Button><Button type="submit" disabled={guardando}>{guardando ? "Guardando…" : edicion ? "Guardar nueva versión" : "Crear regla"}</Button></div>
    </form>
  </Modal>;
}

function FormularioRetiro({ regla, onClose, onGuardado }) {
  const [motivoCambio, setMotivoCambio] = useState("");
  const [vigenteHasta, setVigenteHasta] = useState(hoy());
  const [error, setError] = useState(null);
  const [problema, setProblema] = useState("");
  const [guardando, setGuardando] = useState(false);
  async function enviar(e) {
    e.preventDefault();
    setError(null);
    const motivo = motivoCambio.trim();
    if (!motivo || motivo.length > 255) { setProblema(!motivo ? "Indicá el motivo del cambio." : "El motivo del cambio admite hasta 255 caracteres."); return; }
    setProblema("");
    setGuardando(true);
    try { await onGuardado({ regla: regla.id, ...(vigenteHasta ? { vigente_hasta: vigenteHasta } : {}), motivo_cambio: motivo }); }
    catch (err) { setError(err); }
    finally { setGuardando(false); }
  }
  return <Modal title="Retirar regla de fin de cobertura" ayuda="La regla deja de aplicarse a bajas posteriores a la fecha indicada. Las bajas anteriores conservan su fin de cobertura." onClose={guardando ? undefined : onClose} width={560}>
    <form className="space-y-4" onSubmit={enviar} noValidate>
      {error && <ErrorFin error={error} />}
      <fieldset disabled={guardando} className="space-y-4">
        <p className="text-sm">{etiquetaCalculo(regla)}</p>
        <Field label="Vigente hasta"><Input type="date" value={vigenteHasta} onChange={(e) => setVigenteHasta(e.target.value)} /></Field>
        <Field label="Motivo del cambio" error={problema}><Input maxLength={255} value={motivoCambio} onChange={(e) => setMotivoCambio(e.target.value)} required /></Field>
      </fieldset>
      <div className="flex justify-end gap-2 border-t border-division pt-4"><Button type="button" variant="ghost" disabled={guardando} onClick={onClose}>Cancelar</Button><Button type="submit" disabled={guardando}>{guardando ? "Guardando…" : "Retirar regla"}</Button></div>
    </form>
  </Modal>;
}

export default function FinCoberturaFinanciador({ organizacion, scope }) {
  const qc = useQueryClient();
  const ruta = rutaFinanciador(organizacion.id, "reglas-fin-cobertura");
  const consulta = useQuery({ queryKey: [...scope, "reglas-fin-cobertura"], queryFn: () => api.get(ruta), gcTime: 0 });
  const [modal, setModal] = useState(null);
  const [mensaje, setMensaje] = useState("");
  const [errorAccion, setErrorAccion] = useState(null);
  const [precargando, setPrecargando] = useState(false);

  if (consulta.isLoading) return <Spinner label="Consultando reglas de fin de cobertura…" />;
  if (consulta.error) return <ErrorFin error={consulta.error} reintentar={() => consulta.refetch()} />;
  const datos = { reglas: [], motivos: [], regimenes: [], calculos: [], ...consulta.data };
  const puedeEditar = datos.puede_editar === true;
  const { vigentes, historial } = separarReglas(datos.reglas);

  async function guardado(texto) {
    await qc.invalidateQueries({ queryKey: [...scope, "reglas-fin-cobertura"] });
    setMensaje(texto);
    setModal(null);
  }
  async function precargar() {
    setErrorAccion(null);
    setPrecargando(true);
    try {
      const resultado = await api.post(rutaFinanciador(organizacion.id, "precargar-reglas-fin-cobertura"), {});
      await guardado(`Se precargaron ${resultado?.creadas ?? 0} reglas OSTEL.`);
    } catch (err) { setErrorAccion(err); }
    finally { setPrecargando(false); }
  }
  const celda = "p-3 align-top";
  const th = "p-3 font-semibold";
  return <div className="space-y-6">
    {mensaje && <div role="status" className="rounded-md bg-badge-green-bg p-3 text-badge-green-fg">{mensaje}</div>}
    {errorAccion && <ErrorFin error={errorAccion} />}
    <Card className="p-5">
      <p className="text-sm">El fin de cobertura de un afiliado dado de baja se calcula desde la fecha de baja según su motivo y régimen. Se aplica la regla más específica: motivo y régimen, luego sólo motivo, luego sólo régimen.</p>
      <p className="mt-2 text-sm text-texto-suave">{textoSinReglas(datos.reglas.length)}</p>
    </Card>
    <section aria-label="Reglas vigentes" className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3"><h2 className="text-md font-semibold">Reglas vigentes</h2>
        {puedeEditar && <div className="flex flex-wrap gap-2">{datos.reglas.length === 0 && <Button variant="secondary" disabled={precargando} onClick={precargar}>{precargando ? "Precargando…" : "Precargar reglas OSTEL"}</Button>}<Button onClick={() => setModal({ tipo: "nueva" })}>Nueva regla</Button></div>}
      </div>
      {vigentes.length === 0 ? <Card><EstadoVacio titulo="Todavía no hay reglas de fin de cobertura" detalle={datos.reglas.length === 0 ? "Cargá reglas para extender la cobertura según el motivo de baja." : "Todas las reglas fueron retiradas: una baja termina la cobertura el último día del mes de la baja."} /></Card>
        : <Card className="overflow-x-auto"><table className="w-full text-left text-sm"><caption className="sr-only">Reglas de fin de cobertura vigentes</caption>
          <thead className="bg-superficie-2"><tr><th scope="col" className={th}>Motivo</th><th scope="col" className={th}>Régimen</th><th scope="col" className={th}>Fin de cobertura</th><th scope="col" className={th}>Vigente desde</th>{puedeEditar && <th scope="col" className={th}>Acciones</th>}</tr></thead>
          <tbody>{vigentes.map((regla) => <tr key={regla.id} className="border-t border-division">
            <td className={celda}>{etiquetaMotivo(regla.motivo, datos.motivos)}</td>
            <td className={celda}>{etiquetaRegimen(regla.regimen, datos.regimenes)}</td>
            <td className={celda}>{etiquetaCalculo(regla)}</td>
            <td className={celda}>{fecha(regla.vigente_desde)}</td>
            {puedeEditar && <td className={celda}><div className="flex gap-1"><Button size="sm" variant="ghost" aria-label={`Editar regla ${etiquetaMotivo(regla.motivo, datos.motivos)} · ${etiquetaRegimen(regla.regimen, datos.regimenes)}`} onClick={() => setModal({ tipo: "editar", regla })}>Editar</Button><Button size="sm" variant="ghost" aria-label={`Retirar regla ${etiquetaMotivo(regla.motivo, datos.motivos)} · ${etiquetaRegimen(regla.regimen, datos.regimenes)}`} onClick={() => setModal({ tipo: "retirar", regla })}>Retirar</Button></div></td>}
          </tr>)}</tbody></table></Card>}
    </section>
    <section aria-label="Historial de cambios" className="space-y-3">
      <h2 className="text-md font-semibold">Historial de cambios</h2>
      {historial.length === 0 ? <Card><EstadoVacio titulo="Todavía no hay cambios registrados" /></Card>
        : <Card className="overflow-x-auto"><table className="w-full text-left text-sm"><caption className="sr-only">Historial de versiones de las reglas</caption>
          <thead className="bg-superficie-2"><tr><th scope="col" className={th}>Regla</th><th scope="col" className={th}>Vigencia</th><th scope="col" className={th}>Autor</th><th scope="col" className={th}>Fecha</th><th scope="col" className={th}>Motivo del cambio</th></tr></thead>
          <tbody>{historial.map((regla) => <tr key={regla.id} className="border-t border-division">
            <td className={celda}>{etiquetaMotivo(regla.motivo, datos.motivos)} · {etiquetaRegimen(regla.regimen, datos.regimenes)}<span className="block text-xs text-texto-debil">{etiquetaCalculo(regla)}</span></td>
            <td className={celda}>Desde {fecha(regla.vigente_desde)}{regla.vigente_hasta ? ` hasta ${fecha(regla.vigente_hasta)}` : ""}{regla.vigente_hasta == null && <> <Badge tone="green">Vigente</Badge></>}</td>
            <td className={celda}>{regla.creado_por_nombre || "—"}</td>
            <td className={celda}>{regla.creado ? fechaHora(regla.creado) : "—"}</td>
            <td className={celda}>{regla.motivo_cambio || "—"}</td>
          </tr>)}</tbody></table></Card>}
    </section>
    {modal?.tipo === "nueva" && <FormularioRegla datos={datos} onClose={() => setModal(null)} onGuardado={async (body) => { await api.post(ruta, body); await guardado("Regla creada. Se conservó el historial."); }} />}
    {modal?.tipo === "editar" && <FormularioRegla base={modal.regla} datos={datos} onClose={() => setModal(null)} onGuardado={async (body) => { await api.post(ruta, body); await guardado("Se creó una nueva versión de la regla. La anterior quedó en el historial."); }} />}
    {modal?.tipo === "retirar" && <FormularioRetiro regla={modal.regla} onClose={() => setModal(null)} onGuardado={async (body) => { await api.post(rutaFinanciador(organizacion.id, "cerrar-regla-fin-cobertura"), body); await guardado("Regla retirada. Se conservó el historial."); }} />}
  </div>;
}
