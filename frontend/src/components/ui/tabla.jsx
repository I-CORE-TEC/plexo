import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { errorDeRespuesta, tokens } from "@/api/client";
import { query, useLista } from "@/api/queries";
import { Icon } from "@/components/icons";
import { Select } from "@/components/ui";
import { EstadoError, EstadoVacio, SkeletonTabla } from "@/components/ui/estados";
import { useToast } from "@/components/ui/toast";
import { cn } from "@/lib/cn";

const TAMANOS = [10, 25, 50, 100];
const CLAVE_DENSIDAD = "salud.densidad";

/**
 * Estado de la tabla en la URL: página y orden.
 *
 * Van en la URL y no en useState para que una vista filtrada se pueda **compartir
 * y recargar**: «mirá los casos de guardia ordenados por antigüedad» es un link,
 * no una instrucción. Se prefijan con `clave` para que dos tablas en la misma
 * pantalla no se pisen.
 *
 * La densidad NO va en la URL: es preferencia de la persona, no de la vista (no
 * querés imponerle tu densidad a quien abre tu link). Va en localStorage.
 */
export function useTablaUrl(clave, { ordenInicial = "", tamanoInicial = 10 } = {}) {
  const [params, setParams] = useSearchParams();
  const k = (n) => `${clave}_${n}`;

  const pagina = Math.max(1, Number(params.get(k("pag"))) || 1);
  const orden = params.get(k("ord")) ?? ordenInicial;
  const tamanoPedido = Number(params.get(k("tam")));
  const tamano = TAMANOS.includes(tamanoPedido) ? tamanoPedido : tamanoInicial;

  const set = useCallback(
    (cambios) => {
      const p = new URLSearchParams(params);
      for (const [n, v] of Object.entries(cambios)) {
        if (v === null || v === "" || v === undefined) p.delete(k(n));
        else p.set(k(n), String(v));
      }
      setParams(p, { replace: true });
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [params, setParams, clave],
  );

  const [densidad, setDensidadState] = useState(
    () => localStorage.getItem(CLAVE_DENSIDAD) || "comoda",
  );
  const setDensidad = (d) => {
    localStorage.setItem(CLAVE_DENSIDAD, d);
    setDensidadState(d);
  };

  return {
    pagina,
    orden,
    tamano,
    densidad,
    setDensidad,
    irA: (n) => set({ pag: n <= 1 ? null : n }),
    // Al reordenar se vuelve a la página 1: seguir en la 7 de un orden nuevo no
    // significa nada y desorienta.
    ordenarPor: (campo) => {
      const nuevo = orden === campo ? `-${campo}` : orden === `-${campo}` ? "" : campo;
      set({ ord: nuevo || null, pag: null });
    },
    cambiarTamano: (n) => set({ tam: n === tamanoInicial ? null : n, pag: null }),
  };
}

/** Encabezado de columna: botón si es ordenable, texto si no. */
function Encabezado({ col, orden, ordenarPor, compacta }) {
  const activo = orden === col.orden || orden === `-${col.orden}`;
  const desc = orden === `-${col.orden}`;
  const clases = cn(
    "whitespace-nowrap px-5 text-left text-sm font-semibold text-texto-suave",
    compacta ? "py-2" : "py-3",
    col.className,
    col.fija && "sticky right-0 z-20 bg-superficie-2 shadow-[-6px_0_8px_-7px_rgba(0,0,0,.35)]",
    // Sólo desde md: en móvil, dos columnas fijas dejan sin lugar al resto.
    col.fijaIzq && "md:sticky md:left-0 md:z-20 md:bg-superficie-2 md:shadow-[6px_0_8px_-7px_rgba(0,0,0,.35)]",
  );

  if (!col.orden) {
    return (
      <th scope="col" aria-label={col.label || (col.fija ? "Acciones" : undefined)} className={clases}>
        {col.label}{col.filtro}
      </th>
    );
  }
  return (
    <th
      scope="col"
      className={cn(clases, "p-0")}
      aria-sort={activo ? (desc ? "descending" : "ascending") : "none"}
    >
      <div className="flex items-center"><button
        type="button"
        onClick={() => ordenarPor(col.orden)}
        className={cn(
          "group flex w-full items-center gap-1.5 px-5 text-left text-sm font-semibold",
          compacta ? "py-2" : "py-3",
          activo ? "text-accent" : "text-texto-debil hover:text-texto-medio",
        )}
        // Sin esto, el nombre accesible del botón es solo «Caso»: no se anuncia
        // que ordena ni en qué sentido. Incluye el texto visible, como pide el
        // criterio «Label in Name» de WCAG.
        aria-label={`Ordenar por ${col.label}${activo ? (desc ? " (descendente)" : " (ascendente)") : ""}`}
        title={`Ordenar por ${col.label}`}
      >
        {col.label}
        <Icon
          name={activo ? (desc ? "arrowDown" : "arrowUp") : "ordenable"}
          size={13}
          className={activo ? "" : "opacity-0 transition-opacity group-hover:opacity-60"}
        />
      </button>{col.filtro}</div>
    </th>
  );
}

/** Pie con el rango visible y la navegación. */
function Paginador({ pagina, paginas, total, tamano, desde, hasta, irA, cambiarTamano }) {
  const btn =
    "flex size-8 items-center justify-center rounded-md border border-borde text-texto-suave " +
    "enabled:hover:bg-superficie-2 disabled:opacity-40 disabled:cursor-not-allowed";
  return (
    <div className="flex flex-wrap items-center justify-between gap-md border-t border-division px-5 py-2.5">
      <div className="text-base text-texto-debil">
        {total === 0 ? "Sin resultados" : <>Mostrando <b className="font-semibold text-texto-medio">{desde}–{hasta}</b> de <b className="font-semibold text-texto-medio">{total}</b></>}
      </div>
      <div className="flex items-center gap-md">
        <label className="flex items-center gap-1.5 text-sm text-texto-debil">
          Filas
          <Select
            value={tamano}
            onChange={(e) => cambiarTamano(Number(e.target.value))}
            className="h-8 w-20 bg-superficie px-1.5 text-base"
          >
            {TAMANOS.map((n) => <option key={n} value={n}>{n}</option>)}
          </Select>
        </label>
        <div className="flex items-center gap-1">
          <button className={btn} onClick={() => irA(1)} disabled={pagina <= 1} aria-label="Primera página"><Icon name="chevronsLeft" size={15} /></button>
          <button className={btn} onClick={() => irA(pagina - 1)} disabled={pagina <= 1} aria-label="Página anterior"><Icon name="chevronLeft" size={15} /></button>
          <span className="px-2 text-base tabular-nums text-texto-suave">{total === 0 ? "Sin páginas" : `${pagina} / ${paginas}`}</span>
          <button className={btn} onClick={() => irA(pagina + 1)} disabled={total === 0 || pagina >= paginas} aria-label="Página siguiente"><Icon name="chevronRight" size={15} /></button>
          <button className={btn} onClick={() => irA(paginas)} disabled={total === 0 || pagina >= paginas} aria-label="Última página"><Icon name="chevronsRight" size={15} /></button>
        </div>
      </div>
    </div>
  );
}

/**
 * Tabla de datos con paginación de servidor, orden y densidad.
 *
 * Presentacional: recibe las filas ya cargadas. Para el caso normal —listar un
 * recurso de la API— usar `TablaRecurso`, que le enchufa la consulta.
 */
export function DataTable({
  titulo,
  columnas,
  filas,
  total = 0,
  paginas = 1,
  estado,
  onRowClick,
  vacio = {},
  tabla,
  barra,
  barraAcciones,
  subbarra,
  onExportar,
  exportando,
  detalleFila,
  detalleSinRelleno = false,
  mantenerEncabezados = false,
  adaptable = false,
  barraUnaLinea = false,
}) {
  const { pagina, orden, tamano, densidad, setDensidad, irA, ordenarPor, cambiarTamano } = tabla;
  const compacta = densidad === "compacta";
  const { cargando, refrescando, error, reintentar } = estado;

  const desde = total === 0 ? 0 : (pagina - 1) * tamano + 1;
  const hasta = Math.min(pagina * tamano, total);

  return (
    <div className={cn("overflow-hidden rounded-lg border border-borde bg-superficie", adaptable && "finance-table")}>
      {/* La barra existe siempre: aunque no haya filtros, aloja la densidad. */}
      <div className={cn(barraAcciones ? "flex flex-wrap items-center gap-2 border-b border-division px-5 py-2.5" : "flex flex-wrap items-center justify-between gap-md border-b border-division px-5 py-2.5", barraUnaLinea && "lg:flex-nowrap")}>
        {/* Ocupa el ancho libre: si envuelve, envuelve adentro y la densidad no cae sola a otro renglón. */}
        <div className={cn(barraAcciones ? "flex w-fit max-w-full min-w-0 flex-none flex-wrap items-center gap-2" : "flex min-w-0 flex-1 flex-wrap items-center gap-md", barraUnaLinea && "lg:flex-nowrap")}>{barra}</div>
        <div className={cn("flex items-center gap-1", barraAcciones ? "w-fit max-w-full min-w-0 flex-none flex-wrap" : "shrink-0")}>
        {barraAcciones}
        {onExportar && (
          <button
            type="button"
            onClick={onExportar}
            disabled={exportando}
            className="flex items-center gap-1.5 rounded-md px-2 py-1 text-sm text-texto-debil hover:bg-superficie-2 hover:text-texto-medio disabled:opacity-50"
            title="Descargar lo que estás viendo, con los filtros aplicados"
          >
            <Icon name="download" size={15} />
            {exportando ? "Exportando…" : "Exportar"}
          </button>
        )}
        <button
          type="button"
          onClick={() => setDensidad(compacta ? "comoda" : "compacta")}
          className="flex items-center gap-1.5 rounded-md px-2 py-1 text-sm text-texto-debil hover:bg-superficie-2 hover:text-texto-medio"
          title={compacta ? "Ver más espaciado" : "Ver más filas en pantalla"}
        >
          <Icon name="rows" size={15} />
          {compacta ? "Cómoda" : "Compacta"}
        </button>
        </div>
      </div>
      {/* Lo aplicado (chips) va pegado a la barra que lo controla, no en otra tarjeta. */}
      {subbarra && <div className="border-b border-division px-5 py-2">{subbarra}</div>}

      {error && !mantenerEncabezados ? (
        <EstadoError error={error} onReintentar={reintentar} />
      ) : cargando && !mantenerEncabezados ? (
        <SkeletonTabla filas={Math.min(tamano, 10)} columnas={columnas.length} />
      ) : filas.length === 0 && !mantenerEncabezados ? (
        <EstadoVacio titulo={vacio.titulo || "Sin resultados"} detalle={vacio.detalle} accion={vacio.accion} />
      ) : (
        <>
          {/* El scroll horizontal vive acá dentro: el body de la página nunca
              debe desplazarse en horizontal. */}
          <div className={adaptable ? "finance-table-content" : "overflow-x-auto"}
            tabIndex={adaptable ? 0 : undefined} role={adaptable ? "region" : undefined}
            aria-label={adaptable ? `${titulo || "Tabla"}: desplazamiento horizontal` : undefined}>
            <table
              className={cn(
                "w-full border-collapse text-md",
                // Mientras llega otra página se atenúa en vez de desmontarse:
                // así la tabla no salta ni pierde el scroll.
                refrescando && "opacity-60 transition-opacity",
              )}
            >
              {titulo && <caption className="sr-only">{titulo}</caption>}
              <thead className="sticky top-0 z-10 bg-superficie-2">
                <tr>
                  {columnas.map((c) => (
                    <Encabezado key={c.key} col={c} orden={orden} ordenarPor={ordenarPor} compacta={compacta} />
                  ))}
                </tr>
              </thead>
              <tbody>
                {error ? <tr><td colSpan={columnas.length}><EstadoError error={error} onReintentar={reintentar} /></td></tr>
                  : cargando ? <tr><td colSpan={columnas.length}><SkeletonTabla filas={Math.min(tamano, 10)} columnas={columnas.length} /></td></tr>
                  : filas.length === 0 ? <tr><td colSpan={columnas.length}><EstadoVacio titulo={vacio.titulo || "Sin resultados"} detalle={vacio.detalle} accion={vacio.accion} /></td></tr> : filas.map((f) => (
                  <Fragment key={f.id}>
                  <tr
                    key={f.id}
                    onClick={onRowClick ? () => onRowClick(f) : undefined}
                    tabIndex={onRowClick ? 0 : undefined}
                    onKeyDown={
                      onRowClick
                        ? (e) => { if (e.key === "Enter") { e.preventDefault(); onRowClick(f); } }
                        : undefined
                    }
                    className={cn(
                      // El hover marca la fila entera siempre: la celda fija (acciones)
                      // ya lo hacía por `group-hover` y sola parecía un error.
                      "group border-t border-division hover:bg-superficie-2",
                      !compacta && "h-14",
                      onRowClick && "cursor-pointer focus-visible:bg-superficie-2",
                    )}
                  >
                    {columnas.map((c) => {
                      const contenido = c.render ? c.render(f) : f[c.key] ?? "—";
                      return (
                        <td
                          key={c.key}
                          data-label={adaptable ? c.label : undefined}
                          className={cn(
                            "px-5 align-middle",
                            compacta ? "py-2" : "py-2.5",
                            // Por defecto una celda no parte en dos líneas: en una
                            // tabla larga la altura despareja arruina el barrido
                            // visual, que es justo para lo que sirve la densidad.
                            !c.envolver && "whitespace-nowrap",
                            c.className,
                            c.fija && "sticky right-0 z-10 bg-superficie group-hover:bg-superficie-2 group-focus-visible:bg-superficie-2 shadow-[-6px_0_8px_-7px_rgba(0,0,0,.35)]",
                            c.fijaIzq && "md:sticky md:left-0 md:z-10 md:bg-superficie md:group-hover:bg-superficie-2 md:group-focus-visible:bg-superficie-2 md:shadow-[6px_0_8px_-7px_rgba(0,0,0,.35)]",
                          )}
                        >
                          {c.truncar ? (
                            <span className="block truncate" title={typeof contenido === "string" ? contenido : undefined}>
                              {contenido}
                            </span>
                          ) : (
                            contenido
                          )}
                        </td>
                      );
                    })}
                  </tr>
                  {detalleFila?.(f) && <tr className={detalleSinRelleno ? "bg-superficie-2" : "border-t border-division bg-superficie-2"}><td colSpan={columnas.length} className={detalleSinRelleno ? "p-0" : "p-lg"}>{detalleFila(f)}</td></tr>}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
          <Paginador
            pagina={pagina} paginas={paginas} total={total} tamano={tamano}
            desde={desde} hasta={hasta} irA={irA} cambiarTamano={cambiarTamano}
          />
        </>
      )}
    </div>
  );
}

/**
 * `DataTable` conectada a un recurso de la API. Es la forma normal de usarla:
 *
 *     <TablaRecurso clave="casos" recurso="casos" params={{ institucion }} columnas={[…]} />
 */
export function TablaRecurso({
  clave, recurso, params = {}, columnas, ordenInicial = "", onRowClick, vacio, barra,
  exportable = false, opcionesConsulta = {}, ambitoConsulta,
}) {
  const tabla = useTablaUrl(clave, { ordenInicial });
  const { pagina, orden, tamano } = tabla;

  const paramsConsulta = {
    ...params,
    page: pagina,
    pageSize: tamano,
    ordering: orden || undefined,
  };
  const q = useLista(recurso, paramsConsulta, {
    ...(ambitoConsulta ? { queryKey: ["lista", recurso, ...ambitoConsulta, paramsConsulta] } : {}),
    ...opcionesConsulta,
  });

  // Al cambiar un filtro hay que volver a la página 1: quedarse en la 7 de un
  // resultado que ahora tiene 2 páginas muestra una tabla vacía y parece un bug.
  const filtros = JSON.stringify(params);
  const filtrosPrevios = useRef(filtros);
  useEffect(() => {
    if (filtrosPrevios.current !== filtros) {
      filtrosPrevios.current = filtros;
      if (pagina !== 1) tabla.irA(1);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filtros]);

  // Si se borran filas y la página actual queda fuera de rango, volver atrás.
  useEffect(() => {
    if (!q.isLoading && pagina > q.paginas) tabla.irA(q.paginas);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q.paginas, q.isLoading]);

  /*
   * Descarga lo que se está viendo, con los MISMOS filtros y orden.
   *
   * Sin filtros el archivo no coincidiría con la pantalla y dejaría de servir
   * para lo único que se exporta: rendir cuentas de lo que uno ve.
   *
   * Va por `fetch` y no navegando a la URL porque la sesión es por token en
   * localStorage: una navegación no lleva la cabecera `Authorization` y el
   * servidor responde 401. El costo es sostener el archivo en memoria del lado
   * del cliente; el servidor igual lo transmite fila por fila, que es donde
   * importa (ahí puede haber cien mil casos y alguien atendiendo pacientes).
   */
  const [exportando, setExportando] = useState(false);
  const toast = useToast();

  async function exportar() {
    setExportando(true);
    try {
      const qs = query({ ...params, ordering: orden || undefined, formato: "csv" });
      const r = await fetch(`/api/${recurso}/${qs}`, {
        headers: { Authorization: `Bearer ${tokens.access}` },
      });
      if (!r.ok) throw await errorDeRespuesta(r);
      const blob = await r.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download =
        (r.headers.get("Content-Disposition") || "").match(/filename="([^"]+)"/)?.[1] ||
        `${recurso}.csv`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      // Se libera enseguida: el blob queda retenido hasta revocarlo.
      URL.revokeObjectURL(url);
    } catch (e) {
      toast.deError(e, "No se pudo descargar la planilla.");
    } finally {
      setExportando(false);
    }
  }

  return (
    <DataTable
      columnas={columnas}
      onExportar={exportable ? exportar : undefined}
      exportando={exportando}
      filas={q.filas}
      total={q.total}
      paginas={q.paginas}
      onRowClick={onRowClick}
      vacio={vacio}
      barra={barra}
      tabla={tabla}
      estado={{
        cargando: q.isLoading,
        refrescando: q.isPlaceholderData,
        error: q.error,
        reintentar: q.refetch,
      }}
    />
  );
}
