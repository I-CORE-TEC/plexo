import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { errorFinanciador } from "@/api/financiadores";
import { Button, Checkbox, Field, Input, Modal, Spinner, Textarea } from "@/components/ui";

export default function ParametrosCompras({ ruta, scope, onClose }) {
  const consulta = useQuery({ queryKey: [...scope, "parametros"], queryFn: () => api.get(ruta), gcTime: 0 });
  const [error, setError] = useState(null);
  const [ocupado, setOcupado] = useState(false);
  async function guardar(e) {
    e.preventDefault();
    const datos = new FormData(e.currentTarget);
    setOcupado(true);
    setError(null);
    try {
      await api.put(ruta, {
        minimo_presupuestos: Number(datos.get("minimo")),
        vigencia_entrega_dias: Number(datos.get("vigencia")),
        aviso_entrega_email: datos.has("aviso_email"),
        motivos_excepcion: datos.get("motivos").split(/\r?\n/).map((linea) => linea.trim()).filter(Boolean),
      });
      onClose();
    } catch (err) {
      setError(err);
    } finally {
      setOcupado(false);
    }
  }

  return <Modal title="Parámetros de Compras" onClose={ocupado ? undefined : onClose} width={620}>
    {(error || consulta.error) && <p role="alert" className="mb-3 text-badge-error-fg">{errorFinanciador(error || consulta.error)}</p>}
    {consulta.isLoading && <Spinner label="Cargando parámetros…" />}
    {consulta.data && <form onSubmit={guardar}>
      <fieldset disabled={ocupado} className="space-y-3">
        <Field label="Mínimo de proveedores con presupuesto" ayuda="De 0 a 5. Con 0 se puede elegir proveedor sin cargar presupuestos."><Input name="minimo" type="number" min={0} max={5}
          required defaultValue={consulta.data.minimo_presupuestos} /></Field>
        <Field label="Motivos para hacer una excepción" ayuda="Escribí un motivo por línea.">
          <Textarea name="motivos" defaultValue={consulta.data.motivos_excepcion.join("\n")} rows={6} />
        </Field>
        <Field label="Vigencia de la autorización de entrega en días">
          <Input name="vigencia" type="number" required min={1} max={365} defaultValue={consulta.data.vigencia_entrega_dias} />
        </Field>
        <Checkbox name="aviso_email" label="Avisar al afiliado por correo cuando tenga dirección registrada"
          defaultChecked={consulta.data.aviso_entrega_email} />
        <Button disabled={ocupado}>Guardar parámetros</Button>
      </fieldset>
    </form>}
  </Modal>;
}
