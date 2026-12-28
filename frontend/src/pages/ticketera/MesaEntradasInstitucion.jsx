import { useEffect, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { useParams, useSearchParams } from "react-router-dom";
import { api } from "@/api/client";
import { filasDe } from "@/api/financiadores";
import { useAuth } from "@/auth/AuthContext";
import { useInstitucion } from "@/auth/InstitutionContext";
import { Spinner } from "@/components/ui";
import Ticketera from "./Ticketera";

/**
 * «Mesa de entradas» de la institución actual. Reusa las pantallas del financiador con
 * `organizacion = { tipo: "institucion", id }`. Un enlace de aviso trae `?institucion=<id>`:
 * si la persona pertenece a esa institución y no es la actual, se cambia a ella antes de
 * mostrar el ticket; si no pertenece, se muestra la actual y el servidor responde 403/404.
 * Después el parámetro se quita de la URL para que el selector de institución mande.
 */
export default function MesaEntradasInstitucion() {
  const { user } = useAuth();
  const { institucion, setInstitucion } = useInstitucion();
  const { ticket } = useParams();
  const [parametros, setParametros] = useSearchParams();
  const pedida = parametros.get("institucion");
  const esMembresia = Boolean(pedida) && Object.hasOwn(user?.capacidades_por_institucion || {}, pedida);
  const hayCambio = esMembresia && String(institucion?.id) !== pedida;

  // Solo se consulta la lista cuando hay que cambiar de institución.
  const lista = useQuery({ queryKey: ["mesa-entradas", user?.id, "instituciones"], queryFn: () => api.get("/instituciones/"), enabled: hayCambio });
  const destino = useMemo(() => filasDe(lista.data).find((i) => String(i.id) === pedida), [lista.data, pedida]);

  useEffect(() => {
    if (hayCambio && destino) setInstitucion(destino);
  }, [hayCambio, destino]); // eslint-disable-line react-hooks/exhaustive-deps

  // Resuelto el enlace (ya es la actual, o la persona no pertenece a ella), se quita
  // `?institucion=`: si quedara, cambiar de institución con el selector volvería a forzarla.
  useEffect(() => {
    if (!pedida || hayCambio) return;
    const siguiente = new URLSearchParams(parametros);
    siguiente.delete("institucion");
    setParametros(siguiente, { replace: true });
  }, [pedida, hayCambio]); // eslint-disable-line react-hooks/exhaustive-deps

  // Mismo margen que el resto de las pantallas de la institución (p. ej. Bandeja).
  return <div className="px-lg pb-8 pt-[26px] sm:px-[30px] xl:px-10">
    {hayCambio && !lista.error && !(lista.data && !destino)
      ? <Spinner label="Cambiando de institución…" />
      : <Ticketera key={`${user.id}:${institucion.id}`} organizacion={{ tipo: "institucion", id: institucion.id }} usuarioId={user.id} ticketId={ticket} base="/mesa-de-entradas" />}
  </div>;
}
