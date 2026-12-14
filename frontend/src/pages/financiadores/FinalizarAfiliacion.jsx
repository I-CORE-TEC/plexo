import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { errorFinanciador, rutaFinanciador } from "@/api/financiadores";
import { Button, Field, Input, Modal, Select, Spinner } from "@/components/ui";
import { MOTIVO_NOTIFICADO, cuerpoFinalizacion, opcionesMotivosBaja } from "@/lib/finCobertura";

const HOY = () => new Date().toLocaleDateString("en-CA");

// Baja de la afiliación (#216): el motivo de la tabla 02 sale del catálogo del
// financiador; sin catálogo (o si no se pudo leer) queda el texto libre de siempre.
export default function FinalizarAfiliacion({ fila, organizacion, guardar, onClose, onGuardado }) {
  const [form, setForm] = useState({ fecha: "", motivo_baja_codigo: "", motivo_notificado: "", motivo: "" });
  const [error, setError] = useState(null);
  const [guardando, setGuardando] = useState(false);
  const catalogo = useQuery({
    queryKey: ["motivos-baja-fin-cobertura", organizacion?.id],
    queryFn: () => api.get(rutaFinanciador(organizacion.id, "reglas-fin-cobertura")),
    enabled: organizacion?.id != null,
    gcTime: 0,
    retry: false,
  });
  const opciones = opcionesMotivosBaja(catalogo.data?.motivos);
  const conCatalogo = opciones.length > 0;
  const cambiar = (name) => (e) => setForm((previo) => ({ ...previo, [name]: e.target.value }));
  const pideNotificado = form.motivo_baja_codigo === MOTIVO_NOTIFICADO;

  async function enviar(e) {
    e.preventDefault(); setError(null); setGuardando(true);
    try { const resultado = await guardar(cuerpoFinalizacion({ ...form, afiliado: fila.id })); await onGuardado(resultado); }
    catch (err) { setError(err); }
    finally { setGuardando(false); }
  }

  return <Modal title="Finalizar afiliación" ayuda={`${fila.numero} · ${fila.nombre}. El fin prestacional se calcula con las reglas de fin de cobertura a partir de la fecha de baja; si no se indica, rige desde ahora. Se conservan identidad, cupos consumidos, reservas y cargos registrados. No genera deuda automática al paciente.`} onClose={guardando ? undefined : onClose} width={620}>
    <form className="space-y-4" onSubmit={enviar}>
      {error && <div role="alert" className="rounded-md border border-borde bg-badge-error-bg p-4 text-badge-error-fg"><p>{errorFinanciador(error)}</p></div>}
      <fieldset disabled={guardando} className="space-y-4">
        <Field label="Fecha de baja"><Input type="date" max={HOY()} value={form.fecha} onChange={cambiar("fecha")} /></Field>
        {catalogo.isLoading ? <Spinner label="Consultando motivos de baja…" /> : conCatalogo ? <>
          <Field label="Motivo de baja (tabla 02)"><Select value={form.motivo_baja_codigo} onChange={(e) => setForm((previo) => ({ ...previo, motivo_baja_codigo: e.target.value, motivo_notificado: "" }))}><option value="">Sin informar</option>{opciones.map((op) => <option key={op.id} value={op.id}>{op.nombre}</option>)}</Select></Field>
          {pideNotificado && <Field label="Motivo notificado" ayuda="Con el motivo 20 el fin de cobertura depende del motivo notificado."><Select value={form.motivo_notificado} onChange={cambiar("motivo_notificado")}><option value="">Sin informar</option>{opciones.map((op) => <option key={op.id} value={op.id}>{op.nombre}</option>)}</Select></Field>}
        </> : <>
          <Field label="Motivo de baja (tabla 02)"><Input maxLength={40} value={form.motivo_baja_codigo} onChange={cambiar("motivo_baja_codigo")} /></Field>
          <Field label="Motivo notificado (sólo motivo 20)"><Input maxLength={40} value={form.motivo_notificado} onChange={cambiar("motivo_notificado")} /></Field>
        </>}
        <Field label="Motivo"><Input required maxLength={255} value={form.motivo} onChange={cambiar("motivo")} /></Field>
      </fieldset>
      <div className="flex justify-end gap-2 border-t border-division pt-4"><Button type="button" variant="ghost" disabled={guardando} onClick={onClose}>Cancelar</Button><Button type="submit" disabled={guardando || catalogo.isLoading}>{guardando ? "Guardando…" : "Confirmar finalización"}</Button></div>
    </form>
  </Modal>;
}
