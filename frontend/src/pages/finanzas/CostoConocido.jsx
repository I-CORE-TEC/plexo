import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { importeARS } from "@/api/finanzas";
import { query } from "@/api/queries";
import { Ayuda, Badge, Button, Modal, Spinner } from "@/components/ui";
import { EstadoError, EstadoVacio } from "@/components/ui/estados";
import { fechaHora } from "@/lib/format";

// Consulta a pedido: cada apertura queda registrada a nombre de la persona.
// Un importe nulo es desconocido y se dice por qué; nunca se muestra como cero.
export default function CostoConocido({ objetivo, institucion, permisos, onClose, onVolver }) {
  const filtros = { institucion: institucion.id, ...objetivo };
  const consulta = useQuery({
    queryKey: ["finanzas", permisos.usuarioId, institucion.id, "costo-conocido", filtros],
    queryFn: () => api.get(`/hechos-costo/resumen/${query(filtros)}`),
    gcTime: 0, refetchOnWindowFocus: false,
  });
  const d = consulta.data;
  const titulo = objetivo.caso ? `Caso #${objetivo.caso}` : `Paciente #${objetivo.ciudadano}`;
  return <Modal title={`Costo conocido · ${titulo}`} onClose={onClose} width={680} footer={<>{onVolver && <Button variant="secondary" onClick={onVolver}>Volver a la atención</Button>}<Button variant="secondary" onClick={onClose}>Cerrar</Button></>}>
    {consulta.error ? <EstadoError error={consulta.error} onReintentar={consulta.refetch} titulo="No se pudo consultar el costo conocido" />
      : !d ? <Spinner label="Consultando costo conocido…" />
        : !d.atenciones && !d.operativos.length ? <EstadoVacio titulo="Sin costos visibles" detalle={`No encontramos atenciones completadas ni consumos dentro de tu acceso.${objetivo.caso ? " Revisá que el número sea correcto." : ""} No equivale a costo cero.`} />
          : <Detalle d={d} esPaciente={Boolean(objetivo.ciudadano)} />}
  </Modal>;
}

function Detalle({ d, esPaciente }) {
  const cifras = [
    ["Directo conocido", d.directo_conocido, "Sin costo directo conocido", "Lo que costó cada atención según los componentes configurados. Incluye sólo ajustes aprobados."],
    ["Compartido conocido", d.compartido_conocido, d.reparto_actualizando ? "Actualizando reparto" : "Sin gasto compartido atribuido", "La parte de los gastos generales, como luz o limpieza, que le corresponde a estas atenciones. Ya está en Gastos: no es un costo adicional."],
  ];
  return <div className="space-y-5">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><p className="font-semibold">{esPaciente && `${d.casos} ${d.casos === 1 ? "caso" : "casos"} · `}{d.atenciones} {d.atenciones === 1 ? "atención completada" : "atenciones completadas"}</p>
        {d.primera_atencion && <p className="mt-1 text-sm text-texto-debil">{d.atenciones === 1 ? fechaHora(d.primera_atencion) : `Del ${fechaHora(d.primera_atencion)} al ${fechaHora(d.ultima_atencion)}`}</p>}</div>
      <Badge tone="amber">Costo parcial</Badge>
    </div>
    <dl className="grid gap-4 rounded-md bg-superficie-2 p-4 sm:grid-cols-2">
      {cifras.map(([nombre, importe, ausente, ayuda]) => <div key={nombre}><dt className="flex items-center gap-1.5 text-sm text-texto-debil">{nombre}<Ayuda>{ayuda}</Ayuda></dt>
        <dd className={importe == null ? "mt-1 text-md" : "mt-1 break-all text-cifra font-semibold tabular-nums"}>{importe == null ? ausente : importeARS(importe)}</dd></div>)}
    </dl>
    {(d.atenciones_incompletas > 0 || d.ajustes_pendientes > 0) && <ul className="list-disc space-y-1 pl-5 text-sm">
      {d.atenciones_incompletas > 0 && <li>Atenciones con directos pendientes: {d.atenciones_incompletas} de {d.atenciones}. El directo puede ser mayor.</li>}
      {d.ajustes_pendientes > 0 && <li>{d.ajustes_pendientes} {d.ajustes_pendientes === 1 ? "ajuste por aprobar, sin incluir." : "ajustes por aprobar, sin incluir."}</li>}
    </ul>}
    {d.operativos.length > 0 && <section className="space-y-2"><h3 className="font-semibold">Consumos y servicios</h3>
      <table className="w-full text-sm"><thead><tr className="border-b border-division text-left text-texto-debil"><th scope="col" className="py-2 pr-3 font-medium">Fuente</th><th scope="col" className="py-2 pr-3 font-medium">Registros</th><th scope="col" className="py-2 text-right font-medium">Costo conocido</th></tr></thead>
        <tbody>{d.operativos.map((f) => <tr key={f.fuente} className="border-b border-division align-top"><th scope="row" className="py-2 pr-3 text-left font-normal">{f.nombre}</th><td className="py-2 pr-3">{f.hechos}{f.sin_valor > 0 && f.costo_conocido != null && <span className="block text-texto-debil">{f.sin_valor} sin valor</span>}</td><td className="py-2 text-right tabular-nums">{f.costo_conocido == null ? "Sin valor conocido" : importeARS(f.costo_conocido)}</td></tr>)}</tbody></table>
    </section>}
    <p className="text-sm text-texto-debil">{d.alcance}</p>
  </div>;
}
