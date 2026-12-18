import { useEffect, useId, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { claveTicketera, listarTickets } from "@/api/ticketera";
import { POR_PAGINA } from "@/api/queries";
import { Icon } from "@/components/icons";
import { Badge, Card, Field, Input, Select } from "@/components/ui";
import { EstadoVacio, SkeletonTabla } from "@/components/ui/estados";
import { Buscador, FiltroSelect, LimpiarFiltros } from "@/components/ui/filtros";
import { Paginacion } from "@/components/ui/paginacion";
import { cn } from "@/lib/cn";
import { fechaHora } from "@/lib/format";
import { ErrorTicketera } from "./componentes";
import { areasFiltro, consultaOrganizacion, etiquetaTomado, FILTRO_TOMADO, parametrosBandeja, tonoEstado } from "./logicaTicketera";

const FILTROS = ["estado", "area", "prioridad", "desde", "hasta", "tomado", "search"];
// Los de uso diario quedan en la barra; el resto, en el panel plegable «Filtros».
const AVANZADOS = ["area", "prioridad", "desde", "hasta"];
const COLUMNAS = ["Número", "Estado", "Prioridad", "Motivo", "Área", "Tomado", "Solicitante", "Actualizado"];
// En móvil cada fila pasa a ser una tarjeta con el rótulo de cada dato; desde md es una tabla.
const CELDA = "block px-4 py-1 before:mr-2 before:text-xs before:font-semibold before:text-texto-debil before:content-[attr(data-label)] md:table-cell md:py-3 md:before:content-none";

export default function ListaTickets({ vista, organizacion, usuarioId, contexto, base }) {
  const bandeja = vista === "bandeja";
  const [parametros, setParametros] = useSearchParams();
  const filtros = Object.fromEntries(FILTROS.filter((clave) => bandeja || clave === "search").map((clave) => [clave, parametros.get(clave) || ""]));
  const pagina = Math.max(1, Number(parametros.get("page")) || 1);
  const [texto, setTexto] = useState(filtros.search);
  const idPanel = useId();
  // Con un filtro avanzado ya aplicado (por ejemplo tras un F5) el panel arranca abierto.
  const [panelAbierto, setPanelAbierto] = useState(() => AVANZADOS.some((clave) => filtros[clave]));

  // Cambiar un filtro vuelve a la primera página; todo vive en la URL para sobrevivir al F5.
  function actualizar(cambios) {
    setParametros((actual) => {
      const siguiente = new URLSearchParams(actual);
      for (const [clave, valor] of Object.entries(cambios)) {
        if (valor === "" || valor == null) siguiente.delete(clave); else siguiente.set(clave, String(valor));
      }
      if (!("page" in cambios)) siguiente.delete("page");
      return siguiente;
    }, { replace: true });
  }

  useEffect(() => { setTexto(filtros.search); }, [filtros.search]);
  useEffect(() => {
    if (texto.trim() === filtros.search) return undefined;
    const id = setTimeout(() => actualizar({ search: texto.trim() }), 350);
    return () => clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [texto]);

  const params = parametrosBandeja({ ...filtros, page: pagina, page_size: POR_PAGINA });
  const consulta = useQuery({
    queryKey: claveTicketera(usuarioId, organizacion, "tickets", vista, params),
    queryFn: () => listarTickets(organizacion, { vista, ...params }),
    placeholderData: keepPreviousData,
  });
  const filas = consulta.data?.results || [];
  const total = consulta.data?.count ?? 0;
  const activos = FILTROS.filter((clave) => filtros[clave]).length;
  const avanzadosActivos = AVANZADOS.filter((clave) => filtros[clave]).length;

  useEffect(() => {
    if (pagina > 1 && consulta.error?.status === 404) actualizar({ page: "" });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [consulta.error, pagina]);

  const limpiar = () => { setTexto(""); actualizar(Object.fromEntries(FILTROS.map((clave) => [clave, ""]))); };
  const opciones = (lista, valor = "valor", rotulo = "etiqueta") => lista.map((item) => <option key={item[valor]} value={item[valor]}>{item[rotulo]}</option>);

  return <div className="space-y-4">
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <label className="sr-only" htmlFor={`buscar-${vista}`}>{bandeja ? "Buscar" : "Buscar por número"}</label>
        <Buscador id={`buscar-${vista}`} className="w-full sm:w-72" valor={texto} onChange={setTexto} placeholder={bandeja ? "Número, solicitante o descripción" : "Buscar por número: T-00012 o 12"} maxLength={160} />
        {bandeja && <>
          <div className="grid w-full grid-cols-2 gap-2 sm:flex sm:w-auto">
          <FiltroSelect className="w-full min-w-0 sm:w-[10.5rem]" etiqueta="Estado" todos="Todos los estados" valor={filtros.estado} onChange={(valor) => actualizar({ estado: valor })}
            opciones={contexto.estados.map((e) => ({ value: e.valor, label: e.etiqueta }))} />
          <FiltroSelect className="w-full min-w-0 sm:w-[12.5rem]" etiqueta="Tomado" todos="Tomados y sin tomar" valor={filtros.tomado} onChange={(valor) => actualizar({ tomado: valor })}
            opciones={FILTRO_TOMADO.map((t) => ({ value: t.valor, label: t.etiqueta }))} />
          </div>
          <button type="button" aria-expanded={panelAbierto} aria-controls={idPanel} onClick={() => setPanelAbierto((v) => !v)}
            className={cn("inline-flex h-8 items-center gap-2 rounded-md px-2.5 text-sm font-medium focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent", panelAbierto || avanzadosActivos ? "bg-accent-50 text-accent" : "text-texto-suave hover:bg-superficie-2")}>
            <Icon name="filter" size={15} />Filtros{avanzadosActivos > 0 && <span className="rounded-pill bg-accent px-1.5 text-xs font-semibold tabular-nums text-sobre-accent">{avanzadosActivos}</span>}
          </button>
        </>}
        <LimpiarFiltros activos={activos} onLimpiar={limpiar} />
      </div>
      {bandeja && panelAbierto && <div id={idPanel} role="group" aria-label="Más filtros" className="grid gap-3 rounded-md border border-borde bg-superficie p-4 sm:grid-cols-2 lg:grid-cols-4">
        <Field label="Área"><Select value={filtros.area} onChange={(e) => actualizar({ area: e.target.value })}><option value="">Todas</option>{opciones(areasFiltro(contexto), "id", "nombre")}</Select></Field>
        <Field label="Prioridad"><Select value={filtros.prioridad} onChange={(e) => actualizar({ prioridad: e.target.value })}><option value="">Todas</option>{opciones(contexto.prioridades)}</Select></Field>
        <Field label="Desde"><Input type="date" max={filtros.hasta || undefined} value={filtros.desde} onChange={(e) => actualizar({ desde: e.target.value })} /></Field>
        <Field label="Hasta"><Input type="date" min={filtros.desde || undefined} value={filtros.hasta} onChange={(e) => actualizar({ hasta: e.target.value })} /></Field>
      </div>}
    </div>
    <Card className="overflow-hidden">
      {consulta.isLoading ? <SkeletonTabla filas={6} columnas={COLUMNAS.length} />
        : consulta.error && !consulta.data ? <div className="p-4"><ErrorTicketera error={consulta.error} reintentar={consulta.refetch} /></div>
        : filas.length === 0 ? <EstadoVacio
          titulo={activos ? "No hay tickets con esos filtros" : bandeja ? "Tu bandeja está vacía" : "Todavía no cargaste tickets"}
          detalle={activos ? "Probá con otros filtros o limpialos para ver todos." : bandeja ? "Los tickets que lleguen a tus áreas aparecen acá." : "Cuando crees un ticket vas a poder seguirlo desde acá."} />
        : <div className={consulta.isPlaceholderData ? "opacity-60 transition-opacity" : undefined}>
          <table className="block w-full text-left text-sm md:table">
            <thead className="hidden bg-superficie-2 text-texto-debil md:table-header-group"><tr>{COLUMNAS.map((c) => <th key={c} scope="col" className="px-4 py-3">{c}</th>)}</tr></thead>
            <tbody className="block md:table-row-group">
              {filas.map((t) => <tr key={t.id} className="block border-t border-division py-2 first:border-t-0 md:table-row md:py-0">
                <td data-label="Número" className={CELDA}><Link className="whitespace-nowrap font-mono font-semibold text-accent hover:underline" to={`${base}/${t.id}?${consultaOrganizacion(organizacion)}`}>{t.codigo}</Link></td>
                <td data-label="Estado" className={CELDA}><Badge tone={tonoEstado(t.estado)}>{t.estado_etiqueta}</Badge></td>
                <td data-label="Prioridad" className={CELDA}>{t.prioridad === "alta" ? <Badge tone="error">Alta</Badge> : <span className="text-texto-tenue">Normal</span>}</td>
                <td data-label="Motivo" className={CELDA}>{t.motivo?.nombre}</td>
                <td data-label="Área" className={CELDA}>{t.area?.nombre}</td>
                <td data-label="Tomado" className={CELDA}>{t.tomado_por ? <span>{etiquetaTomado(t)}</span> : <Badge tone="amber">{etiquetaTomado(t)}</Badge>}</td>
                <td data-label="Solicitante" className={CELDA}>{t.solicitante_nombre}</td>
                <td data-label="Actualizado" className={`${CELDA} md:whitespace-nowrap`}>{fechaHora(t.actualizado)}</td>
              </tr>)}
            </tbody>
          </table>
        </div>}
      {!consulta.isLoading && !(consulta.error && !consulta.data) && <Paginacion pagina={pagina} total={total} tamanio={POR_PAGINA} onCambiar={(p) => actualizar({ page: p })} etiqueta={["ticket", "tickets"]} cargando={consulta.isFetching} />}
    </Card>
    {consulta.error && consulta.data && <ErrorTicketera error={consulta.error} reintentar={consulta.refetch} />}
  </div>;
}
