import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { Button, Card } from "@/components/ui";
import { EstadoError, Skeleton } from "@/components/ui/estados";

export default function CircuitoApelaciones({ organizacion, usuarioId }) {
  const url = `/surge/auditoria/${organizacion.id}/circuito-apelaciones/`;
  const consulta = useQuery({
    queryKey: ["surge-circuito-apelaciones", usuarioId, organizacion.id],
    queryFn: () => api.get(url), gcTime: 0,
  });

  return <section className="space-y-4">
    <header>
      <h1 className="text-cifra font-bold">Circuito de apelaciones SURGE</h1>
      <p className="text-sm text-texto-suave">{organizacion.nombre}</p>
    </header>
    {consulta.isPending && <Skeleton className="h-32" />}
    {consulta.isError && <EstadoError error={consulta.error} onReintentar={consulta.refetch} />}
    {consulta.data && <EditorCircuito datos={consulta.data} url={url} />}
  </section>;
}

function EditorCircuito({ datos, url }) {
  const [activa, setActiva] = useState(datos.segunda_instancia_activa);
  const [integrantes, setIntegrantes] = useState(datos.integrantes);
  const guardar = useMutation({
    mutationFn: () => api.put(url, { segunda_instancia_activa: activa, integrantes }),
    onSuccess: (respuesta) => {
      setActiva(respuesta.segunda_instancia_activa);
      setIntegrantes(respuesta.integrantes);
    },
  });

  return <Card className="space-y-4 p-5">
    <form className="space-y-4" onSubmit={(evento) => {
      evento.preventDefault();
      guardar.mutate();
    }}>
      <fieldset className="space-y-4" disabled={guardar.isPending}>
        <label className="flex items-center gap-2 font-semibold">
          <input type="checkbox" checked={activa} onChange={(evento) => {
            guardar.reset();
            setActiva(evento.target.checked);
          }} />
          Derivar nuevas apelaciones a Auditoría 2
        </label>
        {activa && <p className="text-sm text-texto-suave">Si no hay otro integrante activo, la apelación vuelve al auditor de la decisión.</p>}
        <fieldset className="space-y-2">
          <legend className="font-semibold">Integrantes habilitados</legend>
          {datos.elegibles.length === 0 && <p className="text-sm text-texto-suave">No hay cuentas activas para designar.</p>}
          {datos.elegibles.map((integrante) => <label key={integrante.id} className="flex items-center gap-2">
            <input type="checkbox" checked={integrantes.includes(integrante.id)} onChange={(evento) => {
              guardar.reset();
              setIntegrantes(evento.target.checked
                ? [...integrantes, integrante.id]
                : integrantes.filter((id) => id !== integrante.id));
            }} />
            {integrante.nombre}
          </label>)}
        </fieldset>
      </fieldset>
      {guardar.isError && <EstadoError error={guardar.error} />}
      {guardar.isSuccess && <p role="status">Circuito guardado.</p>}
      <Button type="submit" disabled={guardar.isPending}>Guardar circuito</Button>
    </form>
  </Card>;
}
