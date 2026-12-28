import { Icon } from "@/components/icons";

const zona = "America/Argentina/Buenos_Aires";
const dia = new Intl.DateTimeFormat("es-AR", {
  timeZone: zona, day: "2-digit", month: "2-digit", year: "numeric",
});
const hora = new Intl.DateTimeFormat("es-AR", {
  timeZone: zona, hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});

export default function FechaMovimiento({ fecha }) {
  if (!fecha) return null;
  const instante = new Date(fecha);
  if (Number.isNaN(instante.getTime())) return null;
  return <time dateTime={fecha} className="inline-flex items-center gap-1.5 whitespace-nowrap text-xs font-medium tabular-nums text-texto-suave">
    <Icon name="calendar" size={14} />
    {dia.format(instante)} · {hora.format(instante)} h
  </time>;
}
