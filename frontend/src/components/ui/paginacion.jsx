import { Button } from "@/components/ui";
import { cn } from "@/lib/cn";
import { textoConteo, totalPaginas as calcularPaginas } from "@/lib/paginacion";

/**
 * Paginación única de los listados (auditoría #325, H12).
 *
 *   <Paginacion pagina={pagina} total={total} tamanio={25} onCambiar={setPagina}
 *               etiqueta={["afiliado", "afiliados"]} cargando={consulta.isFetching} />
 *
 * Siempre muestra el conteo «Mostrando X–Y de N …», aunque no haya resultados o
 * entre todo en una página: quien mira siempre sabe cuánto hay. `onCambiar`
 * recibe el número de página (1-based), así que sirve tal cual con `setPagina`
 * o con `irA` de `useTablaUrl`. `totalPaginas` es opcional: se deriva de
 * `total` y `tamanio`; pasalo sólo si el servidor lo informa.
 */
export function Paginacion({
  pagina,
  total,
  tamanio,
  onCambiar,
  etiqueta = ["resultado", "resultados"],
  totalPaginas,
  cargando = false,
  className,
}) {
  const paginas = totalPaginas ?? calcularPaginas({ total, tamanio });
  return (
    <nav
      aria-label="Paginación"
      className={cn("flex flex-wrap items-center justify-between gap-3 border-t border-division p-4 text-sm", className)}
    >
      <p className="text-texto-suave" aria-live="polite">
        {textoConteo({ pagina, tamanio, total, etiqueta })}
        {total > 0 && <span className="text-texto-tenue"> · Página {pagina} de {paginas}</span>}
      </p>
      <div className="flex gap-2">
        <Button type="button" size="sm" variant="secondary" disabled={pagina <= 1 || cargando} onClick={() => onCambiar(pagina - 1)}>
          Anterior
        </Button>
        <Button type="button" size="sm" variant="secondary" disabled={total === 0 || pagina >= paginas || cargando} onClick={() => onCambiar(pagina + 1)}>
          Siguiente
        </Button>
      </div>
    </nav>
  );
}
