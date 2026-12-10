import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { Button } from "@/components/ui";
import { Icon } from "@/components/icons";
import { cn } from "@/lib/cn";

/**
 * Una acción principal visible y el resto en «Más acciones» (auditoría #325, H13).
 *
 *   <MenuAcciones
 *     principal={{ etiqueta: "Resolver", onClick: abrir }}
 *     items={[{ etiqueta: "Ver detalle", onClick: ver },
 *             { etiqueta: "Cerrar convenio", onClick: cerrar, peligroso: true }]} />
 *
 * Las acciones `peligroso` van siempre al final y en color de peligro. Sin
 * `principal`, sólo se muestra el menú. Teclado: Enter/Espacio/↓ abren, ↑/↓/Home/End
 * mueven, Esc cierra y devuelve el foco al botón. El panel es `fixed` para que
 * no lo recorte el `overflow` de una tabla.
 */
export function MenuAcciones({ principal, items = [], etiquetaMenu = "Más acciones", size = "sm", className }) {
  const [abierto, setAbierto] = useState(false);
  const [pos, setPos] = useState(null);
  const disparador = useRef(null);
  const panel = useRef(null);
  const id = useId();
  const visibles = items.filter(Boolean);
  // Estable: las no destructivas conservan su orden y las peligrosas van al final.
  const ordenados = [...visibles.filter((i) => !i.peligroso), ...visibles.filter((i) => i.peligroso)];

  function cerrar(devolverFoco = true) {
    setAbierto(false);
    if (devolverFoco) disparador.current?.focus();
  }

  useLayoutEffect(() => {
    if (!abierto) return;
    const caja = disparador.current.getBoundingClientRect();
    setPos({ top: caja.bottom + 4, right: Math.max(8, window.innerWidth - caja.right) });
  }, [abierto]);

  useEffect(() => {
    if (!abierto || !pos) return undefined;
    panel.current?.querySelector('[role="menuitem"]:not([disabled])')?.focus();
    const fuera = (e) => {
      if (!panel.current?.contains(e.target) && !disparador.current?.contains(e.target)) setAbierto(false);
    };
    const alMover = () => setAbierto(false);
    document.addEventListener("pointerdown", fuera);
    window.addEventListener("resize", alMover);
    window.addEventListener("scroll", alMover, true);
    return () => {
      document.removeEventListener("pointerdown", fuera);
      window.removeEventListener("resize", alMover);
      window.removeEventListener("scroll", alMover, true);
    };
  }, [abierto, pos]);

  function teclasMenu(e) {
    const botones = [...panel.current.querySelectorAll('[role="menuitem"]:not([disabled])')];
    const i = botones.indexOf(document.activeElement);
    const ir = (n) => { e.preventDefault(); botones[(n + botones.length) % botones.length]?.focus(); };
    if (e.key === "ArrowDown") ir(i + 1);
    else if (e.key === "ArrowUp") ir(i - 1);
    else if (e.key === "Home") ir(0);
    else if (e.key === "End") ir(botones.length - 1);
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); cerrar(); }
    else if (e.key === "Tab") setAbierto(false);
  }

  function teclasDisparador(e) {
    if (e.key === "ArrowDown" && !abierto) { e.preventDefault(); setAbierto(true); }
  }

  return (
    <div className={cn("inline-flex items-center gap-2", className)}>
      {principal && (
        <Button type="button" size={size} variant={principal.variant || "secondary"} disabled={principal.disabled} onClick={principal.onClick}>
          {principal.etiqueta}
        </Button>
      )}
      {ordenados.length > 0 && (
        <>
          <button
            ref={disparador}
            type="button"
            aria-haspopup="menu"
            aria-expanded={abierto}
            aria-controls={abierto ? id : undefined}
            aria-label={etiquetaMenu}
            title={etiquetaMenu}
            onClick={() => setAbierto((v) => !v)}
            onKeyDown={teclasDisparador}
            className="inline-flex size-9 items-center justify-center rounded-md border border-secundario-borde bg-secundario text-texto-suave transition-colors hover:bg-secundario-hover hover:text-texto"
          >
            <Icon name="mas" size={16} />
          </button>
          {abierto && pos && (
            <div
              ref={panel}
              id={id}
              role="menu"
              aria-label={etiquetaMenu}
              onKeyDown={teclasMenu}
              style={{ top: pos.top, right: pos.right }}
              className="fixed z-40 min-w-[11rem] overflow-hidden rounded-lg border border-borde bg-superficie py-1 shadow-dropdown animate-aparecer"
            >
              {ordenados.map((item) => (
                <button
                  key={item.etiqueta}
                  type="button"
                  role="menuitem"
                  tabIndex={-1}
                  disabled={item.deshabilitado}
                  onClick={() => { cerrar(); item.onClick?.(); }}
                  className={cn(
                    "flex w-full items-center gap-2 px-3 py-2 text-left text-md focus-visible:-outline-offset-2",
                    item.deshabilitado
                      ? "cursor-not-allowed text-sobre-deshabilitado"
                      : item.peligroso
                        ? "text-danger hover:bg-badge-error-bg"
                        : "text-texto-suave hover:bg-superficie-2 hover:text-texto",
                  )}
                >
                  {item.icon && <Icon name={item.icon} size={15} />}
                  {item.etiqueta}
                </button>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
