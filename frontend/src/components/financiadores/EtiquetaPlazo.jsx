import { Badge } from "@/components/ui";
import { ETIQUETA_PLAZO, esAbierta, estadoPlazo } from "@/lib/plazoAutorizacion";

/** «A tiempo» · «Vence hoy» · «Vencida». Sólo tiene sentido mientras la solicitud sigue abierta. */
export default function EtiquetaPlazo({ plazo, estado }) {
  if (estado && !esAbierta(estado)) return null;
  const etiqueta = ETIQUETA_PLAZO[estadoPlazo(plazo)];
  return etiqueta ? <Badge tone={etiqueta.tono}>{etiqueta.texto}</Badge> : null;
}
