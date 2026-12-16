import { useEffect, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { claveTicketera, listarTickets } from "@/api/ticketera";
import { POR_PAGINA } from "@/api/queries";
import { Badge, Card, Field, Input, Select } from "@/components/ui";
import { EstadoVacio, SkeletonTabla } from "@/components/ui/estados";
import { Buscador, LimpiarFiltros } from "@/components/ui/filtros";
import { Paginacion } from "@/components/ui/paginacion";
import { fechaHora } from "@/lib/format";
import { ErrorTicketera } from "./componentes";
import { areasFiltro, etiquetaTomado, FILTRO_TOMADO, parametrosBandeja, tonoEstado } from "./logicaTicketera";

const FILTROS = ["estado", "area", "prioridad", "desde", "hasta", "tomado", "search"];
const COLUMNAS = ["Número", "Estado", "Prioridad", "Motivo", "Área", "Tomado", "Solicitante", "Actualizado"];
// En móvil cada fila pasa a ser una tarjeta con el rótulo de cada dato; desde md es una tabla.
const CELDA = "block px-4 py-1 before:mr-2 before:text-xs before:font-semibold before:text-texto-debil before:content-[attr(data-label)] md:table-cell md:py-3 md:before:content-none";

export default function ListaTickets({ vista, financiadorId, usuarioId, contexto, base }) {
  const bandeja = vista === "bandeja";
  const [parametros, setParametros] = useSearchParams();
  const filtros = Object.fromEntries(FILTROS.filter((clave) => bandeja || clave === "search").map((clave) => [clave, parametros.get(clave) || ""]));
  const pagina = Math.max(1, Number(parametros.get("page")) || 1);
  const [texto, setTexto] = useState(filtros.search);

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
    queryKey: claveTicketera(usuarioId, financiadorId, "tickets", vista, params),
    queryFn: () => listarTickets(financiadorId, { vista, ...params }),
    placeholderData: keepPreviousData,
  });
  const filas = consulta.data?.results || [];
  const total = consulta.data?.count ?? 0;
  const activos = FILTROS.filter((clave) => filtros[clave]).length;

  useEffect(() => {
    if (pagina > 1 && consulta.error?.status === 404) actualizar({ page: "" });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [consulta.error, pagina]);

  const limpiar = () => { setTexto(""); actualizar(Object.fromEntries(FILTROS.map((clave) => [clave, ""]))); };
  const opciones = (lista, valor = "valor", rotulo = "etiqueta") => lista.map((item) => <option key={item[valor]} value={item[valor]}>{item[rotulo]}</option>);

  return <div className="space-y-4">
    <div className="flex flex-wrap items-end gap-3">
      <div className="w-full sm:w-72">
        <label className="mb-1.5 block text-base font-semibold text-texto-suave" htmlFor={`buscar-${vista}`}>{bandeja ? "Buscar" : "Buscar por número"}</label>
        <Buscador id={`buscar-${vista}`} valor={texto} onChange={setTexto} placeholder={bandeja ? "Número, solicitante o descripción" : "T-00012 o 12"} maxLength={160} />
      </div>
      {bandeja && <>
        <div className="w-full sm:w-44"><Field label="Estado"><Select value={filtros.estado} onChange={(e) => actualizar({ estado: e.target.value })}><option value="">Todos</option>{opciones(contexto.estados)}</Select></Field></div>
        <div className="w-full sm:w-48"><Field label="Área"><Select value={filtros.area} onChange={(e) => actualizar({ area: e.target.value })}><option value="">Todas</option>{opciones(areasFiltro(contexto), "id", "nombre")}</Select></Field></div>
        <div className="w-full sm:w-40"><Field label="Prioridad"><Select value={filtros.prioridad} onChange={(e) => actualizar({ prioridad: e.target.value })}><option value="">Todas</option>{opciones(contexto.prioridades)}</Select></Field></div>
        <div className="w-full sm:w-40"><Field label="Tomado"><Select value={filtros.tomado} onChange={(e) => actualizar({ tomado: e.target.value })}><option value="">Todos</option>{opciones(FILTRO_TOMADO)}</Select></Field></div>
        <div className="w-full sm:w-40"><Field label="Desde"><Input type="date" max={filtros.hasta || undefined} value={filtros.desde} onChange={(e) => actualizar({ desde: e.target.value })} /></Field></div>
        <div className="w-full sm:w-40"><Field label="Hasta"><Input type="date" min={filtros.desde || undefined} value={filtros.hasta} onChange={(e) => actualizar({ hasta: e.target.value })} /></Field></div>
      </>}
      <LimpiarFiltros activos={activos} onLimpiar={limpiar} />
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
                <td data-label="Número" className={CELDA}><Link className="whitespace-nowrap font-mono font-semibold text-accent hover:underline" to={`${base}/${t.id}?financiador=${financiadorId}`}>{t.codigo}</Link></td>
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
