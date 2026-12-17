import { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { errorFinanciador } from "@/api/financiadores";
import { Button, Checkbox, Field, Input, Modal, Spinner } from "@/components/ui";
import { Icon } from "@/components/icons";
import SelectorBuscable from "@/components/ui/SelectorBuscable";
import { MAX_MOTIVOS, agregarMotivo, opcionesMotivos, sugerenciasMotivos } from "./motivosExcepcion";

function MotivosExcepcion({ configurados, motivos, onChange }) {
  const [busqueda, setBusqueda] = useState("");
  const [sugerencias] = useState(() => sugerenciasMotivos(configurados));
  const lleno = motivos.length >= MAX_MOTIVOS;
  const contenedor = useRef(null);
  function quitar(indice) {
    onChange(motivos.filter((_, i) => i !== indice));
    // Sin esto el foco cae en <body> al desmontarse el botón: va al chip siguiente o al buscador.
    requestAnimationFrame(() => {
      const botones = contenedor.current?.querySelectorAll("button[data-quitar-motivo]") ?? [];
      (botones[Math.min(indice, botones.length - 1)] ?? contenedor.current?.querySelector("[role=combobox]"))?.focus();
    });
  }
  return <div ref={contenedor} className="space-y-2">
      <SelectorBuscable label="Motivos para hacer una excepción" value={null} onChange={(opcion) => opcion && onChange(agregarMotivo(motivos, opcion.motivo))}
        search={busqueda} onSearchChange={setBusqueda} disabled={lleno} placeholder="Buscar o escribir un motivo"
        options={opcionesMotivos({ sugerencias, seleccionados: motivos, busqueda })} emptyMessage="No hay más motivos sugeridos. Escribí uno para agregarlo." />
      <p className="text-sm text-texto-tenue">Buscá un motivo sugerido o escribí uno nuevo y elegilo de la lista.</p>
      {lleno && <p className="text-xs text-texto-suave">Llegaste al máximo de {MAX_MOTIVOS} motivos. Quitá alguno para agregar otro.</p>}
      {motivos.length ? <ul className="flex flex-wrap gap-1.5" aria-label="Motivos seleccionados">
        {motivos.map((motivo, indice) => <li key={motivo} className="inline-flex max-w-full items-center gap-1 rounded-sm border border-borde bg-superficie-2 py-0.5 pl-2 pr-1 text-sm">
          <span className="break-words">{motivo}</span>
          <button type="button" data-quitar-motivo aria-label={`Quitar motivo ${motivo}`} onClick={() => quitar(indice)}
            className="inline-flex size-5 items-center justify-center rounded-sm text-texto-suave hover:bg-superficie hover:text-texto focus-visible:outline focus-visible:outline-2">
            <Icon name="x" size={12} />
          </button>
        </li>)}
      </ul> : <p className="text-sm text-texto-suave">Sin motivos: no se podrá hacer una excepción al mínimo de presupuestos.</p>}
    </div>;
}

export default function ParametrosCompras({ ruta, scope, onClose }) {
  const consulta = useQuery({ queryKey: [...scope, "parametros"], queryFn: () => api.get(ruta), gcTime: 0 });
  const [error, setError] = useState(null);
  const [ocupado, setOcupado] = useState(false);
  const [motivosEditados, setMotivosEditados] = useState(null);
  const motivos = motivosEditados ?? consulta.data?.motivos_excepcion ?? [];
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
        motivos_excepcion: motivos,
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
        <MotivosExcepcion configurados={consulta.data.motivos_excepcion} motivos={motivos} onChange={setMotivosEditados} />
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
