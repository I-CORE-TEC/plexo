// Componentes base de UI.
//
// Migrados a Tailwind sobre tokens SEMÁNTICOS, así que responden al tema. Todos
// siguen aceptando `style` además de `className`: las pantallas que faltan migrar
// les pasan estilos inline y no se pueden romper hasta que les toque el turno.
import { Fragment, cloneElement, isValidElement, useEffect, useLayoutEffect, useId, useMemo, useRef, useState, forwardRef } from "react";
import { createPortal } from "react-dom";

import { cn } from "@/lib/cn";
import { iniciales } from "@/lib/dominio";
import { aplanarOpciones, etiquetaDe, filtrarGrupos, opcionesPlanas } from "@/lib/opcionesSelect";
import { usePosicionPanel } from "./ui/usePosicionPanel";
import { Icon } from "./icons";
import { PERFIL } from "@/lib/marca";
import { registrarOstelDial } from "@/clientes/ostel/ostel-dial";
// Selectores inertes en el build base: solo estilan <ostel-dial>.
import "@/clientes/ostel/ostel-dial.css";

// --------------------------------------------------------------------------- //
// Acciones
// --------------------------------------------------------------------------- //
const BOTON_VARIANTE = {
  // El primario usa el relleno de marca con su color de texto: `accent` a secas
  // es claro en tema oscuro y el blanco encima no llegaría a contraste.
  primary: "plexo-cta text-sobre-accent",
  // Neutro, como en el DS: el violeta se reserva para la acción principal.
  secondary: "bg-secundario text-texto-suave border border-secundario-borde hover:bg-secundario-hover hover:text-texto",
  // Estado «seleccionado» de un toggle o filtro: sin degradé, que es de la
  // acción principal. Quien lo usa marca el estado con `aria-pressed`.
  seleccionado: "bg-accent-50 text-accent border border-accent-100 font-semibold",
  dashed: "border-[1.5px] border-dashed border-accent-100 text-accent hover:bg-accent-50",
  danger: "bg-danger-fuerte text-sobre-danger hover:brightness-110",
  ghost: "text-texto-suave hover:bg-superficie-2 hover:text-texto",
};

// `forwardRef` para devolver el foco al botón que abrió una vista (React 18).
export const Button = forwardRef(function Button({ variant = "primary", size = "md", className, children, disabled, ...props }, ref) {
  return (
    <button
      ref={ref}
      disabled={disabled}
      className={cn(
        "inline-flex items-center justify-center gap-1.5 rounded-md font-medium transition-colors",
        size === "sm" ? "h-9 px-3 text-md" : "h-10 px-4.5 text-md",
        disabled
          ? "cursor-not-allowed bg-deshabilitado text-sobre-deshabilitado"
          : BOTON_VARIANTE[variant] || BOTON_VARIANTE.primary,
        className,
      )}
      {...props}
    >
      {children}
    </button>
  );
});

export function IconButton({
  icon,
  label,
  size = "md",
  variant = "ghost",
  className,
  badge,
  children,
  ...props
}) {
  const lado = size === "sm" ? "size-8" : "size-9";
  const estilo =
    variant === "soft"
      ? "border border-secundario-borde bg-secundario text-texto-suave hover:bg-secundario-hover hover:text-texto"
      : "text-texto-debil hover:bg-superficie-2 hover:text-texto-suave";
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className={cn(
        "relative inline-flex shrink-0 items-center justify-center rounded-md transition-colors",
        lado,
        estilo,
        className,
      )}
      {...props}
    >
      {children || <Icon name={icon} size={size === "sm" ? 16 : 18} />}
      {badge != null && badge !== 0 && (
        <span className="absolute -right-1 -top-1 flex h-4 min-w-4 items-center justify-center rounded-pill bg-danger-fuerte px-1 text-micro font-bold text-sobre-danger">
          {badge > 9 ? "9+" : badge}
        </span>
      )}
    </button>
  );
}

export function Popover({ children, className, align = "right", onClose }) {
  return (
    <>
      <button
        type="button"
        aria-label="Cerrar"
        className="fixed inset-0 z-20 cursor-default"
        onClick={onClose}
        tabIndex={-1}
      />
      <div
        className={cn(
          "absolute top-11 z-30 overflow-hidden rounded-lg border border-borde bg-superficie shadow-dropdown animate-aparecer",
          align === "right" ? "right-0" : "left-0",
          className,
        )}
      >
        {children}
      </div>
    </>
  );
}

/**
 * Ayuda contextual «(?)».
 *
 * Reemplaza los párrafos explicativos que colgaban de un título: el texto vive
 * en el popover y el botón va EN LÍNEA con el título, así que no gasta un
 * renglón ni deja un hueco cuando nadie lo abre. Es `<span>` a propósito —
 * suele ir dentro de un `<h2>`/`<h3>`, donde un `<div>` sería HTML inválido.
 */
export function Ayuda({ children, etiqueta = "Ver ayuda", align = "left", className }) {
  const [abierto, setAbierto] = useState(false);
  const tooltip = useRef(null);

  useLayoutEffect(() => {
    if (!abierto) return undefined;
    const acomodar = () => {
      const elemento = tooltip.current;
      if (!elemento) return;
      elemento.style.transform = "";
      const caja = elemento.getBoundingClientRect();
      const desplazamiento = caja.left < 8 ? 8 - caja.left : Math.min(0, window.innerWidth - 8 - caja.right);
      elemento.style.transform = `translateX(${desplazamiento}px)`;
    };
    acomodar();
    window.addEventListener("resize", acomodar);
    return () => window.removeEventListener("resize", acomodar);
  }, [abierto, align]);

  // Escape cierra la ayuda, no lo que haya detrás. Va en CAPTURA y corta la
  // propagación: dentro de un diálogo, el Escape del `Modal` está en `window` y
  // sin esto cerraría el formulario entero —con lo cargado— por consultar una
  // aclaración.
  useEffect(() => {
    if (!abierto) return undefined;
    const alTeclear = (e) => {
      if (e.key !== "Escape") return;
      e.stopImmediatePropagation();
      setAbierto(false);
    };
    window.addEventListener("keydown", alTeclear, true);
    return () => window.removeEventListener("keydown", alTeclear, true);
  }, [abierto]);

  return (
    <span className={cn("relative inline-flex align-middle", className)}>
      <button
        type="button"
        aria-label={etiqueta}
        aria-expanded={abierto}
        title={etiqueta}
        onClick={(e) => { e.preventDefault(); setAbierto((v) => !v); }}
        className="group -m-1 inline-flex size-6 items-center justify-center rounded-full text-texto-debil transition-colors hover:text-accent"
      >
        {/* Área de toque de 24 px (WCAG 2.5.8) con el círculo visible de 16 px; el
            margen negativo evita que el botón agrande la línea del título. */}
        <span aria-hidden="true" className="inline-flex size-4 items-center justify-center rounded-full border border-borde text-micro font-bold leading-none transition-colors group-hover:border-accent">?</span>
      </button>
      {abierto && (
        <>
          <button
            type="button"
            aria-label="Cerrar ayuda"
            tabIndex={-1}
            className="fixed inset-0 z-20 cursor-default"
            onClick={() => setAbierto(false)}
          />
          <span
            ref={tooltip}
            role="tooltip"
            className={cn(
              "absolute top-6 z-30 block w-[min(22rem,70vw)] whitespace-normal rounded-lg border border-borde bg-superficie p-3",
              "text-sm font-normal leading-normal text-texto-suave shadow-dropdown",
              align === "right" ? "right-0" : "left-0",
            )}
          >
            {children}
          </span>
        </>
      )}
    </span>
  );
}

// --------------------------------------------------------------------------- //
// Indicadores
// --------------------------------------------------------------------------- //
// Mapa tono → clases. Tiene que ser un mapa de strings COMPLETOS y estáticos:
// Tailwind escanea el código fuente como texto, así que `bg-badge-${tono}-bg` no
// genera nada (no existe esa clase en el archivo). Es la convención para todo
// componente con variantes.
const BADGE_TONO = {
  neutral: "bg-badge-neutral-bg text-badge-neutral-fg",
  info: "bg-badge-info-bg text-badge-info-fg",
  amber: "bg-badge-amber-bg text-badge-amber-fg",
  green: "bg-badge-green-bg text-badge-green-fg",
  gray: "bg-badge-gray-bg text-badge-gray-fg",
  error: "bg-badge-error-bg text-badge-error-fg",
};

export function Badge({ tone = "neutral", className, children }) {
  return (
    <span
      className={cn(
        "inline-flex h-5 items-center gap-1 whitespace-nowrap rounded-sm border border-borde px-1.5",
        "text-xs font-medium leading-4",
        BADGE_TONO[tone] || BADGE_TONO.neutral,
        className,
      )}
    >
      {/* El punto toma el color del texto: una variante menos que mantener. */}
      <span className="size-1.5 rounded-full bg-current" />
      {children}
    </span>
  );
}

export function Card({ className, children, ...props }) {
  return (
    <div className={cn("rounded-lg border border-borde bg-superficie", className)} {...props}>
      {children}
    </div>
  );
}

export function Mono({ className, children, ...props }) {
  return <span className={cn("font-mono", className)} {...props}>{children}</span>;
}

export function Avatar({ nombre, i = 0, size = 32 }) {
  return (
    <span
      className="inline-flex shrink-0 items-center justify-center rounded-pill bg-accent-fuerte font-bold text-sobre-accent"
      style={{
        width: size,
        height: size,
        fontSize: size * 0.38,
        // `i` se conserva por compatibilidad; todos los avatares usan el mismo acento.
      }}
    >
      {iniciales(nombre)}
    </span>
  );
}

// --------------------------------------------------------------------------- //
// Formulario
// --------------------------------------------------------------------------- //
export function Field({ label, hint, ayuda, error, estable = false, children }) {
  const generado = useId();
  /*
   * `ayuda` es la alternativa a `hint` cuando la aclaración no justifica un
   * renglón propio debajo del control: el texto vive en el «(?)» del rótulo.
   *
   * Cuando la hay, el campo NO puede seguir envuelto en el <label>: un <button>
   * anidado rompe la asociación implícita y el control se queda sin nombre
   * accesible —en el árbol de accesibilidad el input aparece sin etiqueta y un
   * lector de pantalla anuncia «cuadro de edición» a secas—. Con ayuda se pasa a
   * asociación explícita por id, con el botón fuera del label.
   */
  // `estable`: usa siempre la asociación explícita. Sin ella, al aparecer o irse
  // un error cambia el envoltorio, React recrea el control y se pierde el foco.
  if (!ayuda && !error && !estable) {
    const idAyuda = `${generado}-ayuda`;
    const control = hint && isValidElement(children) && children.type !== Fragment ? cloneElement(children, {
      "aria-describedby": [children.props["aria-describedby"], idAyuda].filter(Boolean).join(" "),
    }) : children;
    return (
      <label className="block">
        {label && <div className="mb-1.5 text-base font-semibold text-texto-suave">{label}</div>}
        {control}
        {hint && <div id={idAyuda} className="mt-1 text-sm text-texto-tenue">{hint}</div>}
      </label>
    );
  }
  const propio = isValidElement(children) ? children.props.id : undefined;
  const id = propio || generado;
  const descripcion = [hint && `${id}-ayuda`, error && `${id}-error`].filter(Boolean).join(" ");
  const control = isValidElement(children) ? cloneElement(children, {
    id,
    "aria-invalid": error ? true : children.props["aria-invalid"],
    "aria-describedby": [children.props["aria-describedby"], descripcion].filter(Boolean).join(" ") || undefined,
  }) : children;
  return (
    <div className="block">
      {(label || ayuda) && <div className="mb-1.5 flex items-center gap-1.5 text-base font-semibold text-texto-suave">
        {label && <label htmlFor={id}>{label}</label>}
        {ayuda && <Ayuda>{ayuda}</Ayuda>}
      </div>}
      {control}
      {hint && <div id={`${id}-ayuda`} className="mt-1 text-sm text-texto-tenue">{hint}</div>}
      {error && <div id={`${id}-error`} className="mt-1 text-sm text-badge-error-fg">{error}</div>}
    </div>
  );
}

const CONTROL =
  "w-full rounded-md border border-campo-borde bg-superficie-2 text-texto outline-none " +
  "placeholder:text-texto-tenue focus:border-accent focus-visible:ring-2 focus-visible:ring-accent disabled:bg-superficie-2 disabled:text-texto-tenue";

/**
 * `forwardRef` porque hay pantallas que necesitan enfocar el campo a mano (el
 * buscador de nodos del editor se abre con Ctrl+F y tiene que quedar listo para
 * escribir). En React 18 un `ref` sobre un componente de función sin esto no
 * llega al <input> y el foco falla en silencio.
 */
export const Input = forwardRef(function Input({ className, size = "md", ...props }, ref) {
  return (
    <input
      ref={ref}
      className={cn(CONTROL, size === "sm" ? "h-9 px-3 text-md" : "h-10 px-3 text-md",
        // El selector nativo de archivos no centra su texto: se le da el alto de línea del campo.
        props.type === "file" && "py-0 file:mr-3 file:h-full file:border-0 file:border-r file:border-campo-borde file:bg-transparent file:pr-3 file:font-semibold file:text-texto-suave",
        className)}
      {...props}
    />
  );
});

export function Textarea({ className, ...props }) {
  return <textarea className={cn(CONTROL, "min-h-21 resize-y px-3 py-2.5 text-md", className)} {...props} />;
}

// Clases de layout (ancho, márgenes, flex…) van al contenedor; el resto, al campo.
const CLASE_LAYOUT = /^(?:[a-z0-9-]+:)*-?(?:w-|min-w-|max-w-|flex$|flex-|grow|shrink|basis-|m[trblxyse]?-|self-|col-|row-|order-|justify-self-|place-self-)/;

function repartirClases(className) {
  const contenedor = [];
  const campo = [];
  String(className || "").split(/\s+/).filter(Boolean).forEach((c) => (CLASE_LAYOUT.test(c) ? contenedor : campo).push(c));
  return [contenedor.join(" "), campo.join(" ")];
}

/**
 * Desplegable con buscador: se escribe en el mismo campo para filtrar y al hacer
 * clic en una opción queda elegida. Conserva la API del select nativo (hijos
 * <option>/<optgroup>, `value`/`defaultValue`, `onChange(e)` con `e.target.value`)
 * para que las pantallas no cambien. Contrato DOM en docs/FUNDACION-FRONTEND.md.
 */
export const Select = forwardRef(function Select({
  className, size = "md", children, value, defaultValue, onChange, onBlur, disabled = false, required = false,
  name, id, style, title, autoFocus, ...resto
}, refExterno) {
  const grupos = useMemo(() => aplanarOpciones(children), [children]);
  const controlado = value !== undefined;
  const [interno, setInterno] = useState(() => (defaultValue !== undefined
    ? String(defaultValue)
    : (opcionesPlanas(grupos).find((o) => !o.disabled)?.value ?? "")));
  const actual = controlado ? String(value ?? "") : interno;
  const [abierto, setAbierto] = useState(false);
  const [consulta, setConsulta] = useState(null); // null: se muestra la etiqueta elegida
  const [activo, setActivo] = useState(-1);
  const campo = useRef(null);
  const panel = useRef(null);
  const base = useId();
  const listaId = `${base}-lista`;
  const etiqueta = etiquetaDe(grupos, actual);
  const gruposVisibles = useMemo(() => filtrarGrupos(grupos, consulta ?? ""), [grupos, consulta]);
  const visibles = useMemo(() => opcionesPlanas(gruposVisibles), [gruposVisibles]);
  const posicion = usePosicionPanel({ abierto, deshabilitado: disabled, campo, panel, expandir: true });
  const [claseContenedor, claseCampo] = repartirClases(className);
  const vacioElegido = actual === "" && Boolean(etiqueta);

  const asignarRef = (el) => {
    campo.current = el;
    if (typeof refExterno === "function") refExterno(el);
    else if (refExterno) refExterno.current = el;
  };
  const primerHabilitado = (lista) => lista.findIndex((o) => !o.disabled);
  function cerrar() { setAbierto(false); setActivo(-1); setConsulta(null); }
  function abrir() {
    if (disabled || abierto) return;
    setConsulta(null);
    const elegida = visibles.findIndex((o) => o.value === actual && !o.disabled);
    setActivo(elegida >= 0 ? elegida : primerHabilitado(visibles));
    setAbierto(true);
  }
  function elegir(opcion) {
    if (!opcion || opcion.disabled) return;
    if (opcion.value !== actual) {
      if (!controlado) setInterno(opcion.value);
      const destino = { value: opcion.value, name, id };
      onChange?.({ type: "change", target: destino, currentTarget: destino, preventDefault() {}, stopPropagation() {} });
    }
    cerrar();
    campo.current?.focus();
  }
  function mover(paso) {
    if (!visibles.length) return;
    let i = activo;
    for (let n = 0; n < visibles.length; n += 1) {
      i = (i + paso + visibles.length) % visibles.length;
      if (!visibles[i].disabled) { setActivo(i); return; }
    }
  }

  useEffect(() => {
    if (abierto && activo >= 0) document.getElementById(`${listaId}-${activo}`)?.scrollIntoView({ block: "nearest" });
  }, [abierto, activo, listaId]);
  useEffect(() => {
    if (!abierto) return undefined;
    const salir = (event) => {
      if (!campo.current?.contains(event.target) && !panel.current?.contains(event.target)) cerrar();
    };
    document.addEventListener("pointerdown", salir);
    return () => document.removeEventListener("pointerdown", salir);
  }, [abierto]);

  let indice = -1;
  const opcionFila = (o) => {
    indice += 1;
    const i = indice;
    return <div key={`${o.value}-${i}`} id={`${listaId}-${i}`} role="option" data-value={o.value}
      aria-selected={o.value === actual} aria-disabled={o.disabled || undefined}
      onClick={() => elegir(o)} onMouseMove={() => { if (!o.disabled && activo !== i) setActivo(i); }}
      className={cn("break-words px-3 py-2 text-md",
        o.disabled ? "cursor-not-allowed text-texto-tenue" : "cursor-pointer hover:bg-superficie-2",
        i === activo && !o.disabled && "bg-superficie-2",
        o.value === actual && "font-semibold text-accent")}>
      {o.label || "\u00a0"}
    </div>;
  };

  return <div className={cn("relative block min-w-0 w-full", claseContenedor)} style={style}>
    <input ref={asignarRef} id={id} type="text" role="combobox" autoComplete="off" spellCheck={false}
      title={title} autoFocus={autoFocus} disabled={disabled}
      required={required && actual === ""}
      aria-expanded={abierto && !disabled} aria-controls={listaId} aria-autocomplete="list"
      aria-activedescendant={abierto && activo >= 0 ? `${listaId}-${activo}` : undefined}
      {...resto} data-value={actual}
      value={consulta ?? (vacioElegido ? "" : etiqueta)} placeholder={vacioElegido ? etiqueta : resto.placeholder}
      className={cn(CONTROL, size === "sm" ? "h-9 px-3 text-md" : "h-10 px-3 text-md", "cursor-pointer text-ellipsis", claseCampo, "pr-8")}
      onChange={(e) => {
        const texto = e.target.value;
        setConsulta(texto);
        setAbierto(true);
        setActivo(primerHabilitado(opcionesPlanas(filtrarGrupos(grupos, texto))));
      }}
      onFocus={(e) => e.target.select()}
      onClick={(e) => { e.currentTarget.select(); if (abierto) cerrar(); else abrir(); }}
      onBlur={(e) => { cerrar(); onBlur?.(e); }}
      onKeyDown={(e) => {
        if (e.key === "Escape") { if (abierto) { e.preventDefault(); e.stopPropagation(); cerrar(); } return; }
        if (e.key === "ArrowDown" || e.key === "ArrowUp") {
          e.preventDefault();
          if (!abierto) abrir(); else mover(e.key === "ArrowDown" ? 1 : -1);
          return;
        }
        if (e.key === "Enter") {
          e.preventDefault();
          if (abierto) elegir(visibles[activo]);
          else abrir();
          return;
        }
        if (e.key === "Tab") cerrar();
      }} />
    <Icon name="chevronRight" size={16} className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 rotate-90 text-texto-debil" />
    {name && <input type="hidden" name={name} value={actual} />}
    {abierto && !disabled && createPortal(<div ref={panel} data-select-panel
      style={{ position: "fixed", zIndex: 100, ...posicion, visibility: posicion ? "visible" : "hidden" }}
      className="overflow-y-auto rounded-md border border-borde bg-superficie py-1 shadow-dropdown"
      onMouseDown={(e) => e.preventDefault()}>
      <div id={listaId} role="listbox" aria-label={resto["aria-label"]} aria-labelledby={resto["aria-labelledby"]}>
        {gruposVisibles.map((g, n) => g.etiqueta === null
          ? <Fragment key={`s${n}`}>{g.opciones.map(opcionFila)}</Fragment>
          : <div key={`g${n}`} role="group" aria-label={g.etiqueta}>
            <div aria-hidden="true" className="px-3 pb-1 pt-2 text-xs font-semibold text-texto-suave">{g.etiqueta}</div>
            {g.opciones.map(opcionFila)}
          </div>)}
      </div>
      {!visibles.length && <p role="status" className="px-3 py-2 text-md text-texto-debil">Sin resultados</p>}
    </div>, document.body)}
  </div>;
});

export function Checkbox({ checked, onChange, label, className, ...props }) {
  return (
    <label className={cn("flex cursor-pointer items-center gap-2.5 text-md", className)}>
      <input
        type="checkbox"
        checked={checked}
        onChange={onChange}
        className="size-4 shrink-0 cursor-pointer accent-accent"
        {...props}
      />
      {label}
    </label>
  );
}

// --------------------------------------------------------------------------- //
// Estados
// --------------------------------------------------------------------------- //
export function Spinner({ label = "Cargando…" }) {
  // Perfiles con `dial` (OSTEL): <ostel-dial> reemplaza al indicador. Ya trae role="status".
  if (PERFIL.dial) {
    registrarOstelDial();
    return (
      <div className="flex flex-col items-center p-10 text-center">
        <ostel-dial mode="loading" size="40" label={label} />
      </div>
    );
  }
  return (
    <div className="flex flex-col items-center gap-3 p-10 text-center text-md text-texto-debil" role="status">
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" className="animate-spin" aria-hidden="true">
        <circle cx="12" cy="12" r="9" stroke="var(--color-division)" strokeWidth="3" />
        <path d="M21 12a9 9 0 0 0-9-9" stroke="var(--color-accent)" strokeWidth="3" strokeLinecap="round" />
      </svg>
      {label}
    </div>
  );
}

/** Alias histórico de `EstadoVacio`. Se conserva porque lo usan las pantallas
 *  que faltan migrar; al terminar la Fase 1 se borra. */
export function EmptyState({ title, hint }) {
  return (
    <div className="px-xxl py-12 text-center">
      <div className="text-lg font-bold text-texto-suave">{title}</div>
      {hint && <div className="mt-1.5 text-base text-texto-debil">{hint}</div>}
    </div>
  );
}

// --------------------------------------------------------------------------- //
// Pestañas
// --------------------------------------------------------------------------- //
/**
 * Pestañas de filtro. `tabs` = `[{ key, label, cuenta? }]`.
 *
 * Se marca con `role="tablist"` y flechas del teclado porque son controles de
 * navegación: con solo `<button>` sueltos, un lector de pantalla no anuncia
 * cuántas hay ni cuál está activa.
 */
export function Tabs({ tabs, valor, onChange, className, variant = "pills" }) {
  function alTeclado(e) {
    const i = tabs.findIndex((t) => t.key === valor);
    if (e.key === "ArrowRight") onChange(tabs[(i + 1) % tabs.length].key);
    if (e.key === "ArrowLeft") onChange(tabs[(i - 1 + tabs.length) % tabs.length].key);
  }
  return (
    <div
      role="tablist"
      onKeyDown={alTeclado}
      className={cn(variant === "underline" ? "flex w-full gap-1 border-b border-division" : "inline-flex gap-1 rounded-lg bg-superficie-2 p-1", className)}
    >
      {tabs.map((t) => {
        const activa = t.key === valor;
        return (
          <button
            key={t.key}
            role="tab"
            aria-selected={activa}
            tabIndex={activa ? 0 : -1}
            onClick={() => onChange(t.key)}
            className={cn("px-4 py-2 text-md font-semibold transition-colors",
              variant === "underline"
                ? cn("border-b-2", activa ? "border-accent text-accent" : "border-transparent text-texto-debil hover:text-texto-suave")
                : cn("rounded-md", activa ? "bg-superficie text-accent shadow-card" : "text-texto-debil hover:text-texto-suave"),
            )}
          >
            {t.label}
            {t.cuenta != null && " "}
            {t.cuenta != null && (
              <span className={cn("ml-0.5 text-xs tabular-nums", activa ? "text-accent" : "text-texto-tenue")}>
                {t.cuenta}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}

// --------------------------------------------------------------------------- //
// Diálogo
// --------------------------------------------------------------------------- //
// Lo que el navegador enfoca con Tab. `[tabindex="-1"]` queda afuera a propósito:
// es enfocable por código pero no por teclado, y el propio contenedor del diálogo
// lo usa.
const ENFOCABLES =
  'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),' +
  'textarea:not([disabled]),[tabindex]:not([tabindex="-1"])';

export function Modal({ title, ayuda, acciones, onClose, children, footer, width = 460 }) {
  const ref = useRef(null);

  // Montaje: foco al diálogo, scroll del fondo bloqueado, y al cerrar el foco
  // vuelve a donde estaba. Va separado del atajo de teclado porque `onClose`
  // suele cambiar de identidad en cada render del padre, y si todo viviera en el
  // mismo efecto cada re-render le sacaría el foco a quien está tipeando.
  useEffect(() => {
    const previo = document.activeElement;
    ref.current?.focus();
    // Bloquea el scroll del fondo: si no, la rueda mueve la página de atrás y el
    // diálogo parece flotar sobre contenido que se desliza.
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = overflow;
      // Al cerrar, el foco queda en el <body> y la próxima tabulación arranca
      // desde el principio de la página en vez de desde el botón que abrió el
      // diálogo: quien opera con teclado tiene que volver a recorrer la barra
      // lateral entera para seguir donde estaba.
      previo?.focus?.();
    };
  }, []);

  useEffect(() => {
    const onKey = (e) => {
      // El bloqueo por inactividad conserva el árbol oculto para recuperar el
      // borrador. Un diálogo oculto no debe capturar Tab/Escape del reingreso.
      if (!ref.current || ref.current.getClientRects().length === 0) return;
      // Con un diálogo encima (montado después, en un portal), sólo el de arriba
      // atiende Escape y Tab: si no, Escape cerraría los dos.
      const abiertos = [...document.querySelectorAll('[role="dialog"][aria-modal="true"]')]
        .filter((d) => d.getClientRects().length > 0);
      if (abiertos[abiertos.length - 1] !== ref.current) return;
      if (e.key === "Escape") { onClose?.(); return; }
      if (e.key !== "Tab" || !ref.current) return;
      // El foco cicla DENTRO del diálogo. Sin esto, un par de tabulaciones de
      // más lo sacan a la barra lateral con el diálogo todavía abierto: un Enter
      // ahí cambia de pantalla y se pierde el recuento o la baja a medio cargar,
      // sin aviso ni confirmación. Para un lector de pantalla es peor: con
      // `aria-modal` el resto de la página está oculta, así que el foco recorre
      // elementos que no se anuncian y la persona no sabe dónde está.
      const lista = [...ref.current.querySelectorAll(ENFOCABLES)]
        .filter((el) => el.getClientRects().length > 0);
      if (!lista.length) {
        e.preventDefault();
        ref.current.focus();
        return;
      }
      const activo = document.activeElement;
      const adentro = ref.current.contains(activo);
      const primero = lista[0];
      const ultimo = lista[lista.length - 1];
      if (e.shiftKey) {
        // Desde el primero (o desde el contenedor) hacia atrás se saldría al
        // fondo: se va al último.
        if (!adentro || activo === primero || activo === ref.current) {
          e.preventDefault();
          ultimo.focus();
        }
      } else if (!adentro || activo === ultimo) {
        e.preventDefault();
        primero.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div
      onMouseDown={onClose}
      className="fixed inset-0 z-50 flex items-center justify-center bg-velo p-lg animate-velo"
    >
      <div
        ref={ref}
        role="dialog"
        aria-modal="true"
        aria-label={typeof title === "string" ? title : undefined}
        tabIndex={-1}
        onMouseDown={(e) => e.stopPropagation()}
        style={{ width }}
        className="max-h-[90vh] max-w-full overflow-auto rounded-lg border border-borde bg-superficie shadow-modal outline-none animate-aparecer"
      >
        <div className="flex items-center justify-between border-b border-division px-xl py-lg">
          <div className="flex items-center gap-2 text-lg font-bold">{title}{ayuda && <Ayuda>{ayuda}</Ayuda>}</div>
          <div className="flex items-center gap-3">
            {acciones}
            <button onClick={onClose} aria-label="Cerrar" className="flex rounded-sm p-1 text-texto-debil hover:text-texto">
              <Icon name="x" size={18} />
            </button>
          </div>
        </div>
        <div className="p-xl">{children}</div>
        {footer && (
          <div className="flex justify-end gap-2.5 border-t border-division px-xl py-lg">{footer}</div>
        )}
      </div>
    </div>
  );
}

/**
 * Confirmación de una acción que no se puede deshacer.
 *
 * Existe para que cada pantalla no vuelva a inventar su propio modal de «¿seguro?»
 * con textos y botones distintos. El botón de confirmar dice QUÉ hace («Cancelar
 * caso»), no «Aceptar»: en un diálogo de cancelación, un botón que dice
 * «Cancelar» es ambiguo hasta el absurdo.
 */
export function ConfirmDialog({
  title, children, confirmar = "Confirmar", volver = "Volver",
  peligroso = false, cargando = false, deshabilitado = false, onConfirmar, onClose,
}) {
  return (
    <Modal
      title={title}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={cargando}>{volver}</Button>
          <Button variant={peligroso ? "danger" : "primary"} onClick={onConfirmar} disabled={cargando || deshabilitado}>
            {cargando ? "…" : confirmar}
          </Button>
        </>
      }
    >
      <div className="text-md text-texto-suave">{children}</div>
    </Modal>
  );
}

// --------------------------------------------------------------------------- //
// Tabla simple
// --------------------------------------------------------------------------- //
/**
 * Tabla sin paginación. Solo para listas cortas y acotadas por naturaleza (los
 * boxes de un área, las opciones de un formulario).
 *
 * Para cualquier listado de un recurso va `TablaRecurso` de `ui/tabla.jsx`: esta
 * no pagina, y mostrar los primeros 25 de una lista larga descartando el resto
 * en silencio fue exactamente el bug que motivó la fundación nueva.
 */
export function Table({ columns, rows, onRowClick, vacio = "Sin registros" }) {
  if (!rows.length) return <EmptyState title={vacio} />;
  return (
    <div className="overflow-x-auto rounded-md border border-borde bg-superficie shadow-card">
      <table className="w-full border-collapse text-md">
        <thead>
          <tr className="h-11 bg-superficie-2 text-left">
            {columns.map((c) => (
              <th key={c.key} scope="col" className="whitespace-nowrap px-5 py-2 text-sm font-medium text-texto-suave">
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr
              key={r.id}
              onClick={onRowClick ? () => onRowClick(r) : undefined}
              className={cn(
                "h-14 border-t border-division",
                onRowClick && "cursor-pointer hover:bg-superficie-2",
              )}
            >
              {columns.map((c) => (
                <td key={c.key} className="px-5 py-2 align-middle">
                  {c.render ? c.render(r) : r[c.key]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// --------------------------------------------------------------------------- //
// Stepper
// --------------------------------------------------------------------------- //
export function Stepper({ steps, current, completo = false }) {
  return (
    <div className="flex items-center" role="list" aria-label="Etapas del caso">
      {steps.map((s, i) => {
        const hecho = i < current || (completo && i === current);
        const actual = i === current && !completo;
        return (
          <div key={i} role="listitem" aria-label={`${s.label}: ${hecho ? "completada" : actual ? "actual" : "pendiente"}`}
            className={cn("flex items-center", i < steps.length - 1 && "flex-1")}>
            <div className="flex flex-col items-center gap-1.5">
              <div
                aria-hidden="true"
                className={cn(
                  "flex size-7 shrink-0 items-center justify-center rounded-pill text-sm font-bold",
                  hecho && "bg-accent-fuerte text-sobre-accent",
                  actual && "border-2 border-accent bg-superficie text-accent ring-4 ring-accent/15",
                  !hecho && !actual && "border-2 border-borde bg-superficie text-texto-tenue",
                )}
              >
                {hecho ? "✓" : i + 1}
              </div>
              <div aria-hidden="true"
                className={cn(
                  "whitespace-nowrap text-sm",
                  actual ? "font-bold text-accent" : hecho ? "font-medium text-texto-suave" : "font-medium text-texto-tenue",
                )}
              >
                {s.label}
              </div>
            </div>
            {i < steps.length - 1 && (
              <div className={cn("mb-[22px] h-0.5 min-w-6 flex-1 mx-3", hecho ? "bg-accent" : "bg-borde")} />
            )}
          </div>
        );
      })}
    </div>
  );
}
