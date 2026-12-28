import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { claveTicketera, obtenerContexto } from "@/api/ticketera";
import { Ayuda, Button, Spinner, Tabs } from "@/components/ui";
import { ErrorTicketera } from "./componentes";
import ConfiguracionTicketera from "./ConfiguracionTicketera";
import DetalleTicket from "./DetalleTicket";
import ListaTickets from "./ListaTickets";
import NuevoTicket from "./NuevoTicket";
import { pestanasVisibles } from "./logicaTicketera";

const ETIQUETAS = { mios: "Mis tickets", bandeja: "Bandeja", configuracion: "Configuración" };
const AYUDA = "Registrá pedidos y consultas, seguí su estado y, si integrás un área, atendé los que llegan a tu bandeja. Cada ticket tiene un número de seguimiento y un historial que no se puede editar.";

/**
 * Sección «Mesa de entradas». Recibe la organización por parámetros (`organizacion` =
 * `{ tipo, id }` y `base`) para poder montarse también en otras organizaciones. Qué se ve y qué se puede
 * hacer lo decide el servidor (`permisos` del contexto y `acciones` de cada ticket).
 */
export default function Ticketera({ organizacion, usuarioId, ticketId, base }) {
  const [parametros, setParametros] = useSearchParams();
  const consulta = useQuery({
    queryKey: claveTicketera(usuarioId, organizacion, "contexto"),
    queryFn: () => obtenerContexto(organizacion),
    gcTime: 0,
  });
  const contexto = consulta.data;
  const pestanas = pestanasVisibles(contexto?.permisos);
  const [creando, setCreando] = useState(false);
  const pedida = parametros.get("vista");
  const vista = pestanas.includes(pedida) ? pedida : "mios";

  function cambiarVista(clave) {
    const siguiente = new URLSearchParams();
    const { tipo } = organizacion;
    if (parametros.get(tipo)) siguiente.set(tipo, parametros.get(tipo));
    siguiente.set("vista", clave);
    setParametros(siguiente);
  }

  return <div className="space-y-5">
    <div className="flex flex-wrap items-start justify-between gap-4">
      <div>
        <div className="flex items-center gap-2"><h1 className="text-cifra font-bold">Mesa de entradas</h1><Ayuda etiqueta="Ayuda sobre Mesa de entradas">{AYUDA}</Ayuda></div>
        <p className="mt-1 text-sm text-texto-suave">Pedidos y consultas de {contexto?.organizacion?.nombre || "tu organización"}, con seguimiento por número.</p>
      </div>
      {contexto && !consulta.error && !ticketId && <Button onClick={() => setCreando(true)}>Nuevo ticket</Button>}
    </div>
    {consulta.isLoading ? <Spinner label="Cargando la mesa de entradas…" />
      : consulta.error ? <ErrorTicketera error={consulta.error} reintentar={consulta.refetch} />
      : ticketId ? <DetalleTicket key={ticketId} ticketId={ticketId} organizacion={organizacion} usuarioId={usuarioId} contexto={contexto} base={base} />
      : <>
        <div className="overflow-x-auto whitespace-nowrap"><Tabs variant="underline" valor={vista} onChange={cambiarVista} tabs={pestanas.map((clave) => ({ key: clave, label: ETIQUETAS[clave] }))} /></div>
        {vista === "configuracion" ? <ConfiguracionTicketera organizacion={organizacion} contexto={contexto} usuarioId={usuarioId} />
          : <ListaTickets key={vista} vista={vista} organizacion={organizacion} usuarioId={usuarioId} contexto={contexto} base={base} />}
      </>}
    {creando && contexto && <NuevoTicket organizacion={organizacion} usuarioId={usuarioId} contexto={contexto} base={base} onClose={() => setCreando(false)} />}
  </div>;
}
