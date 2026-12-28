import { useEffect, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { api } from "@/api/client";
import { errorFinanciador } from "@/api/financiadores";
import { importeARS } from "@/api/finanzas";
import { Badge, Button, Card, Field, Input } from "@/components/ui";
import { EstadoVacio, SkeletonTabla } from "@/components/ui/estados";
import { Paginacion } from "@/components/ui/paginacion";
import { fechaHora } from "@/lib/format";
import { conFiltros, consultaBandeja, ESTADOS, leerFiltros, tonoEstado } from "./reintegros";

const POR_PAGINA = 25;

export default function Bandeja({ ruta, scope, params, setParams, buscarDe }) {
  const filtros = leerFiltros(params);
  const query = consultaBandeja(filtros);
  const consulta = useQuery({
    queryKey: [...scope, "bandeja", query], queryFn: () => api.get(`${ruta}?${query}`),
    placeholderData: keepPreviousData, gcTime: 0,
  });
  const cambiar = (cambios, opciones) => setParams(conFiltros(params, cambios), opciones);
  const data = consulta.data;
  const filas = data?.results || [];
  const filtrado = Boolean(filtros.estado || filtros.buscar || filtros.desde || filtros.hasta);
  // Una página que ya no existe (cambió la bandeja) vuelve a la primera.
  useEffect(() => {
    if (filtros.pagina > 1 && consulta.error?.status === 404) cambiar({ pagina: 1 }, { replace: true });
  });

  return <section aria-labelledby="reintegros-titulo" className="space-y-4">
    <h1 id="reintegros-titulo" className="text-cifra font-bold">Reintegros</h1>
    <Card className="space-y-4 p-4">
      <Filtros key={filtros.buscar} filtros={filtros} cambiar={cambiar} />
      <div role="group" aria-label="Filtrar por estado" className="flex flex-wrap gap-2">
        {[["", "Todos"], ...Object.entries(ESTADOS)].map(([estado, etiqueta]) => {
          const cuenta = estado ? data?.contadores?.[estado] : data?.total;
          return <Button key={estado || "todos"} type="button" size="sm" aria-pressed={filtros.estado === estado}
            variant={filtros.estado === estado ? "seleccionado" : "secondary"} onClick={() => cambiar({ estado })}>
            {etiqueta}{cuenta != null && ` (${cuenta})`}
          </Button>;
        })}
      </div>
    </Card>
    {consulta.isPending ? <Card><SkeletonTabla filas={5} columnas={5} /></Card>
      : consulta.isError ? <div role="alert" className="rounded-md bg-badge-error-bg p-4 text-badge-error-fg">
        <p>No pudimos cargar los reintegros. {errorFinanciador(consulta.error)}</p>
        <Button type="button" className="mt-3" size="sm" variant="secondary" onClick={() => consulta.refetch()}>Reintentar</Button>
      </div>
        : <Card className="overflow-hidden" aria-busy={consulta.isFetching}>
          {!filas.length ? <EstadoVacio titulo={filtrado ? "No hay reintegros con estos filtros" : "Todavía no hay reintegros"}
            detalle={filtrado ? "Probá con otro estado o borrá la búsqueda." : "Las solicitudes de los afiliados van a aparecer acá."}
            accion={filtrado && <Button type="button" variant="secondary" size="sm" onClick={() => cambiar({ estado: "", buscar: "", desde: "", hasta: "" })}>Ver todos</Button>} />
            : <div className="overflow-x-auto"><table className="w-full text-left text-sm">
              <thead className="bg-superficie-2"><tr>{["Trámite", "Afiliado", "Presentado", "Importe", "Estado"].map((label) =>
                <th key={label} scope="col" className="whitespace-nowrap px-3 py-3 font-semibold text-texto-suave">{label}</th>)}</tr></thead>
              <tbody>{filas.map((r) => <tr key={r.id} className="border-t border-division">
                <td className="whitespace-nowrap px-3 py-3"><Link className="font-semibold text-accent hover:underline" to={buscarDe({ reintegro: r.id })}>{r.numero}</Link></td>
                <td className="px-3 py-3">{r.afiliado}<span className="mt-1 block text-xs text-texto-debil">{r.numero_afiliado}</span></td>
                <td className="whitespace-nowrap px-3 py-3">{fechaHora(r.creado)}</td>
                <td className="whitespace-nowrap px-3 py-3">{importeARS(r.importe)}</td>
                <td className="px-3 py-3"><Badge tone={tonoEstado(r.estado)}>{r.estado_etiqueta}</Badge></td>
              </tr>)}</tbody>
            </table></div>}
          {data.count > 0 && <Paginacion pagina={filtros.pagina} total={data.count} tamanio={POR_PAGINA} cargando={consulta.isFetching}
            etiqueta={["reintegro", "reintegros"]} onCambiar={(pagina) => cambiar({ pagina })} />}
        </Card>}
  </section>;
}

// La búsqueda se aplica al enviar; las fechas, al elegirlas.
function Filtros({ filtros, cambiar }) {
  const [buscar, setBuscar] = useState(filtros.buscar);
  return <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); cambiar({ buscar: buscar.trim() }); }}>
    <div className="min-w-56 flex-1"><Field label="Buscar por trámite, afiliado o DNI">
      <Input type="search" maxLength={100} value={buscar} onChange={(e) => setBuscar(e.target.value)} />
    </Field></div>
    <Field label="Presentado desde"><Input type="date" value={filtros.desde} onChange={(e) => cambiar({ desde: e.target.value }, { replace: true })} /></Field>
    <Field label="Presentado hasta"><Input type="date" value={filtros.hasta} onChange={(e) => cambiar({ hasta: e.target.value }, { replace: true })} /></Field>
    <Button type="submit" variant="secondary">Buscar</Button>
  </form>;
}
