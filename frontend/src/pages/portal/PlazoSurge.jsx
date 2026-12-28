import { useEffect, useState } from "react";
import { Icon } from "@/components/icons";
import { diaMesAnio, esHoy, hora } from "./datos";

const fecha = new Intl.DateTimeFormat("es-AR", {
  day: "2-digit", month: "2-digit", year: "numeric", timeZone: "America/Argentina/Buenos_Aires",
});

export function useAhoraSurge() {
  const [ahora, setAhora] = useState(Date.now);
  useEffect(() => {
    const reloj = setInterval(() => setAhora(Date.now()), 30_000);
    return () => clearInterval(reloj);
  }, []);
  return ahora;
}

export function PlazoSurge({ solicitud, ahora = Date.now() }) {
  const { plazo_afiliado: plazo, autorizada_hasta: hasta, estado_codigo: estado } = solicitud;
  const vencido = plazo && Date.parse(plazo) <= ahora;
  const hoy = plazo && esHoy(plazo);
  const urgente = vencido || hoy;
  const accion = estado === "rechazado" ? "Plazo para apelar" : "Plazo para responder";
  // La vigencia es una fecha de calendario. El plazo de respuesta incluye hora.
  const vencida = hasta && fecha.format(new Date(ahora)).split("/").reverse().join("-") > hasta;

  return <>
    {plazo && <div className={`flex items-center gap-3 rounded-md px-3 py-2 ${urgente
      ? "bg-badge-error-bg text-badge-error-fg" : "bg-badge-amber-bg text-badge-amber-fg"}`}>
      <Icon name={urgente ? "alert" : "calendar"} size={20} className="shrink-0" />
      <div>
        <p className="text-xs font-medium">{vencido ? "Plazo vencido" : hoy ? "Vence hoy" : accion}</p>
        <time dateTime={plazo} className="block text-base font-bold tabular-nums">
          {fecha.format(new Date(plazo))} · {hora(plazo)} h
        </time>
      </div>
    </div>}
    {hasta && <p className={`flex flex-wrap items-center gap-2 rounded-md px-3 py-2 text-sm ${vencida
      ? "bg-badge-error-bg text-badge-error-fg" : "bg-accent-50 text-texto"}`}>
      <Icon name="calendar" size={16} />
      {vencida ? "La autorización venció el" : "Autorización válida hasta el"}
      <time dateTime={hasta} className="font-bold tabular-nums">{diaMesAnio(hasta)}</time>
    </p>}
  </>;
}
