import { cn } from "@/lib/cn";

const barra = "rounded-md bg-division motion-safe:animate-pulse";

/**
 * Esqueleto del armazón (menú lateral + barra superior) mientras se resuelve la
 * sesión o la organización (auditoría #325, H05). Evita mostrar un menú reducido
 * o un texto de error que después cambia: ocupa el mismo lugar que el Shell real.
 * `animate-pulse` sólo corre con movimiento permitido (prefers-reduced-motion).
 */
export function EsqueletoArmazon({ etiqueta = "Cargando…", children, className }) {
  return (
    <div className={cn("flex min-h-screen bg-fondo", className)} role="status" aria-busy="true" aria-label={etiqueta}>
      <aside aria-hidden="true" className="hidden h-screen w-[200px] shrink-0 flex-col gap-3 border-r border-borde bg-superficie p-3 md:flex xl:w-[264px]">
        <div className={cn(barra, "h-7 w-32")} />
        <div className={cn(barra, "mt-2 h-12 w-full")} />
        <div className="mt-3 flex flex-col gap-2">
          {Array.from({ length: 8 }, (_, i) => <div key={i} className={cn(barra, "h-8 w-full")} />)}
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <div aria-hidden="true" className="flex h-[64px] shrink-0 items-center gap-3 border-b border-borde bg-superficie px-lg sm:px-[24px]">
          <div className={cn(barra, "h-4 w-48")} />
          <div className="ml-auto flex gap-2.5"><div className={cn(barra, "size-[34px]")} /><div className={cn(barra, "h-9 w-20")} /></div>
        </div>
        <div className="flex-1 p-lg sm:p-[30px]">
          {children ?? (
            <div aria-hidden="true" className="space-y-4">
              <div className={cn(barra, "h-6 w-56")} />
              <div className={cn(barra, "h-40 w-full")} />
            </div>
          )}
          <span className="sr-only">{etiqueta}</span>
        </div>
      </div>
    </div>
  );
}
