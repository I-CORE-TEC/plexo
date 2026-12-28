import { useLayoutEffect, useRef, useState } from "react";
import { Icon } from "@/components/icons";
import { Boton, Campo, CLASE_CAMPO, Tarjeta, TEXTO } from "../portal/ui";
import { claveRespuesta, evaluarFormulario, tipoDeCampo } from "./secciones";

const formatos = { "application/pdf": "PDF", "image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WebP",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "DOCX" };
const predeterminados = ["application/pdf", "image/jpeg", "image/png", "image/webp"];
const etiqueta = fila => fila.etiqueta || fila.clave || (fila.documento ? "Documento nuevo" : "Campo nuevo");
const fecha = valor => String(valor).split("-").reverse().join("/");

function PasosFormulario({ titulos, actual, navegarLibre, enviando, ir }) {
  const lista = useRef(null);
  const activo = useRef(null);

  // La vista previa angosta y los cuestionarios largos pueden necesitar desplazamiento horizontal.
  useLayoutEffect(() => {
    const contenedor = lista.current;
    const paso = activo.current;
    contenedor.scrollLeft = paso.offsetLeft + (paso.offsetWidth - contenedor.clientWidth) / 2;
  }, [actual, titulos.length]);

  return <>
    <p className="sr-only" aria-live="polite">
      Paso {actual + 1} de {titulos.length} · {titulos[actual]}
    </p>
    <ol ref={lista} aria-label="Pasos del formulario" className="relative flex overflow-x-auto py-2">
      {titulos.map((titulo, i) => {
        const presente = i === actual;
        const completo = i < actual && !navegarLibre;
        const accesible = !enviando && !presente && (navegarLibre || completo);
        const contenido = <>
          <span aria-hidden="true" className={`relative flex size-8 items-center justify-center rounded-full border-2 text-sm font-semibold ${presente
            ? "border-accent-fuerte bg-accent-fuerte text-white ring-4 ring-accent-100"
            : completo ? "border-accent bg-superficie text-accent" : "border-borde bg-superficie text-texto-suave"}`}>
            {completo ? <svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
              <path d="m4 10 4 4 8-8" />
            </svg> : i + 1}
          </span>
          <span className={`px-1 text-center text-xs leading-4 [overflow-wrap:anywhere] ${presente
            ? "font-semibold text-accent" : completo ? "font-medium text-accent" : "text-texto-suave"}`}>
            {titulo}
          </span>
        </>;
        return <li key={i} ref={presente ? activo : null} aria-current={presente ? "step" : undefined}
          className="relative min-w-28 flex-1">
          {i > 0 && <span aria-hidden="true" className={`absolute right-[calc(50%+1rem)] top-[15px] h-0.5 w-[calc(100%-2rem)] ${i <= actual ? "bg-accent" : "bg-borde"}`} />}
          {accesible
            ? <button type="button" onClick={() => ir(i)} aria-label={titulo}
                className="relative flex w-full flex-col items-center gap-2 hover:underline focus-visible:outline-accent focus-visible:-outline-offset-2">
                {contenido}
              </button>
            : <div className="relative flex flex-col items-center gap-2">{contenido}</div>}
        </li>;
      })}
    </ol>
  </>;
}

export default function FormularioPorPasos({ esquema, enviar, enviando = false, error, navegarLibre = false, vistaAuditor }) {
  const [respuestas, setRespuestas] = useState(() => esquema.respuestas_previas ?? {});
  const [archivos, setArchivos] = useState({});
  const [vencimientos, setVencimientos] = useState({});
  const [grupos, setGrupos] = useState({});
  const [busquedas, setBusquedas] = useState({});
  const [paso, setPaso] = useState(0);
  const [mensaje, setMensaje] = useState("");
  const cabecera = useRef(null);
  const { secciones, activas } = evaluarFormulario(esquema, respuestas, archivos, grupos);
  const actual = Math.min(paso, secciones.length);
  const resumen = actual === secciones.length;

  function ir(indice) {
    setMensaje("");
    setPaso(indice);
    requestAnimationFrame(() => {
      cabecera.current?.focus({ preventScroll: true });
      cabecera.current?.scrollIntoView({ block: "nearest" });
    });
  }

  function avanzar(evento) {
    evento.preventDefault();
    if (enviando) return;
    if (resumen) {
      enviar?.({ secciones, respuestas, archivos, vencimientos });
      return;
    }
    const ultimoItem = secciones.findLastIndex(s => s.filas.some(f => f.item));
    if (actual === ultimoItem && !secciones.some(s => s.filas.some(f => f.item && respuestas[claveRespuesta(f)]))) {
      setMensaje("Ingresá la cantidad de al menos un ítem.");
      return;
    }
    ir(actual + 1);
  }

  function cambiarFilas(id, ids) {
    const siguientes = { ...grupos, [id]: ids };
    setGrupos(siguientes);
    limpiar(respuestas, archivos, siguientes);
  }

  function limpiar(datos, adjuntos, gruposActuales) {
    const visibles = new Set(evaluarFormulario(esquema, datos, adjuntos, gruposActuales).secciones
      .flatMap(s => s.filas.filter(f => !f.marca).map(claveRespuesta)));
    const conservar = valores => Object.fromEntries(Object.entries(valores).filter(([k]) => visibles.has(k)));
    setArchivos(conservar(adjuntos));
    setVencimientos(conservar);
  }

  function control(fila, clave) {
    const valor = respuestas[clave] ?? "";
    const cambiar = evento => {
      const nuevo = evento.target.value;
      setMensaje("");
      const siguientes = { ...respuestas, [clave]: nuevo };
      limpiar(siguientes, archivos, grupos);
      setRespuestas(siguientes);
    };
    const comunes = { "aria-label": etiqueta(fila), className: CLASE_CAMPO, required: Boolean(fila.obligatorio) };
    if (fila.documento || fila.tipo === "archivo") {
      const admitidos = fila.formatos || predeterminados;
      const limite = fila.limite_mb ?? 20;
      return <>
        <input {...comunes} type="file" accept={admitidos.join(",")}
          required={fila.obligatorio && !fila.reutilizable && !archivos[clave]} onChange={e => {
            const archivo = e.target.files[0];
            let motivo = "";
            if (archivo?.size > limite * 1024 * 1024) motivo = `El archivo supera los ${limite} MB.`;
            else if (archivo?.type && !admitidos.includes(archivo.type)) motivo = "Elegí un formato admitido.";
            e.target.setCustomValidity(motivo);
            if (motivo) e.target.reportValidity();
            limpiar(respuestas, { ...archivos, [clave]: archivo }, grupos);
            setVencimientos(previos => ({ ...previos, [clave]: "" }));
          }} />
        <span className="mt-1 block text-xs text-texto-suave">{admitidos.map(f => formatos[f] || f).join(", ")} · Hasta {limite} MB</span>
      </>;
    }
    if (fila.tipo === "multiple" || (fila.tipo === "seleccion" && fila.presentacion === "buscador")) {
      const elegidas = Array.isArray(valor) ? valor : valor ? [valor] : [];
      const filtro = busquedas[clave] || "";
      return <div className="space-y-2">
        {fila.presentacion === "buscador" && <input type="search" className={CLASE_CAMPO} placeholder="Buscar opción"
          value={filtro} onChange={e => setBusquedas({ ...busquedas, [clave]: e.target.value })} />}
        <div className="flex max-h-48 flex-wrap gap-2 overflow-y-auto">{(fila.opciones || []).map(opcion => {
          const activa = elegidas.includes(opcion);
          if (!activa && !opcion.toLowerCase().includes(filtro.toLowerCase())) return null;
          return <label key={opcion} className={`flex items-center gap-2 rounded-md border px-3 py-2 text-sm ${activa ? "border-accent bg-accent-50" : "border-borde"}`}>
            <input type="checkbox" aria-label={opcion} checked={activa} required={fila.obligatorio && !elegidas.length}
              onChange={() => cambiar({ target: { value: fila.tipo === "seleccion" ? activa ? "" : opcion :
                activa ? elegidas.filter(v => v !== opcion) : [...elegidas, opcion] } })} />
            {opcion}
          </label>;
        })}</div>
      </div>;
    }
    if (fila.tipo === "seleccion") {
      return <select {...comunes} value={valor} onChange={cambiar}>
        <option value="">Seleccioná</option>
        {(fila.opciones || []).filter(Boolean).map((opcion, i) => <option key={i}>{opcion}</option>)}
      </select>;
    }
    if (tipoDeCampo(fila) === "texto_largo") {
      return <textarea {...comunes} className={`${CLASE_CAMPO} min-h-28 resize-y py-3`} rows={4}
        value={valor} onChange={cambiar} />;
    }
    return <input {...comunes} type={{ numero: "number", fecha: "date" }[fila.tipo] || "text"}
      value={valor} min={fila.minimo ?? undefined} max={fila.maximo ?? undefined}
      step={fila.tipo === "numero" ? "any" : undefined} onChange={cambiar} />;
  }

  function respuesta(fila, clave) {
    const dato = respuestas[clave];
    if (archivos[clave]) return archivos[clave].name + (vencimientos[clave] ? " · Vence el " + fecha(vencimientos[clave]) : "");
    if (fila.reutilizable) return "Documento vigente del expediente anterior";
    if (Array.isArray(dato)) return dato.join(", ") || "Sin completar";
    if (dato == null || dato === "") return "Sin completar";
    return fila.tipo === "fecha" ? fecha(dato) : String(dato);
  }

  // Conservá las respuestas y los archivos al alternar las dos vistas de configuración.
  return <>
    {vistaAuditor?.(activas, respuestas)}
    <form hidden={Boolean(vistaAuditor)} className="space-y-4" onSubmit={avanzar}>
    <div ref={cabecera} tabIndex={-1} className="outline-none">
      <PasosFormulario titulos={[...secciones.map(s => s.titulo), "Confirmación"]} actual={actual}
        navegarLibre={navegarLibre} enviando={enviando} ir={ir} />
    </div>
    {secciones.map(({ id, filas, titulo, subtitulo, repetible, ids, etiqueta_fila, texto_boton }, i) => (
      <fieldset key={id} aria-label={titulo} hidden={actual !== i} disabled={enviando || actual !== i}>
        <Tarjeta className="space-y-3 p-4">
          <h2 className={TEXTO.cabecera}>{titulo}</h2>
          {subtitulo && <p className={TEXTO.cuerpo}>{subtitulo}</p>}
          {filas.some(f => f.obligatorio) && <p className={TEXTO.filaDetalle}>Los campos con * son obligatorios.</p>}
          {filas.map(fila => {
            if (fila.marca) return <div key={"marca-" + fila.filaId} className="flex items-center justify-between border-t border-borde pt-3">
              <strong>{etiqueta_fila || "Fila"} {fila.indice+1}</strong>
              <button type="button" className="text-sm text-accent" onClick={() => cambiarFilas(id, ids.filter(v => v !== fila.filaId))}>Quitar fila</button>
            </div>;
            const clave = claveRespuesta(fila);
            if (fila.tipo === "informacion") return <p key={clave} className="whitespace-pre-wrap rounded-md bg-superficie-2 p-3 text-sm">{fila.etiqueta}</p>;
            return <div key={clave} className="space-y-2">
              <Campo etiqueta={etiqueta(fila) + (fila.obligatorio ? " *" : "")} ayuda={fila.ayuda}>{control(fila, clave)}</Campo>
              {fila.reutilizable && !archivos[clave] && <p className="text-sm text-texto-suave">
                Se usará el documento vigente del expediente anterior. Podés adjuntar uno nuevo.
              </p>}
              {archivos[clave] && <Campo etiqueta="Fecha de vencimiento del adjunto (opcional)">
                <input className={CLASE_CAMPO} type="date" value={vencimientos[clave] ?? ""}
                  onChange={e => setVencimientos(previos => ({ ...previos, [clave]: e.target.value }))} />
              </Campo>}
            </div>;
          })}
          {repetible && <Boton type="button" variante="secundario" disabled={ids.length >= 50}
            onClick={() => cambiarFilas(id, [...ids, crypto.randomUUID()])}>{texto_boton || "Agregar fila"}</Boton>}
        </Tarjeta>
      </fieldset>
    ))}
    {resumen && <>
      <h2 className={TEXTO.cabecera}>Revisá tu solicitud</h2>
      {secciones.map(({ id, titulo, filas }, i) => <Tarjeta key={id} className="p-4">
        <div className="flex items-center justify-between gap-3">
          <h3 className={TEXTO.filaTitulo}>{titulo}</h3>
          <button type="button" className="inline-flex items-center gap-1 text-sm text-accent" disabled={enviando}
            aria-label={`Editar ${titulo}`} onClick={() => ir(i)}><Icon name="edit" size={15} />Editar</button>
        </div>
        <dl className="mt-2 divide-y divide-borde">{filas.map(fila => {
          if (fila.tipo === "informacion") return null;
          if (fila.marca) return <div key={"resumen-" + fila.filaId} className="pt-3 font-semibold">{secciones[i].etiqueta_fila || "Fila"} {fila.indice+1}</div>;
          const clave = claveRespuesta(fila);
          return <div key={clave} className="flex flex-wrap justify-between gap-2 py-2 text-sm">
            <dt className="text-texto-suave">{etiqueta(fila)}</dt>
            <dd className="whitespace-pre-wrap break-words font-medium">{respuesta(fila, clave)}</dd>
          </div>;
        })}</dl>
      </Tarjeta>)}
      {!enviar && <p role="status" className="text-sm text-texto-suave">Fin de la vista previa. No se enviará ninguna solicitud.</p>}
      {error}
    </>}
    {mensaje && <p role="alert" className="text-sm text-danger-fuerte">{mensaje}</p>}
    <div className="flex gap-3">
      {actual > 0 && <Boton variante="secundario" disabled={enviando} onClick={() => ir(actual - 1)}>Anterior</Boton>}
      {!resumen ? <Boton key="siguiente" type="submit">Siguiente</Boton> :
        enviar && <Boton key="enviar" type="submit" disabled={enviando}>{enviando ? "Enviando…" : "Enviar solicitud"}</Boton>}
    </div>
    </form>
  </>;
}
