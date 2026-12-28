import { useId, useRef } from "react";

import { validarArchivo } from "./reintegros";
import { Boton, Campo, CLASE_CAMPO, TAMANO, TEXTO } from "./ui";

/**
 * Un documento a adjuntar: elegir, cambiar o quitar. Los formatos y el límite son
 * los que informa la API; el problema se muestra en el mismo documento.
 */
export function DocumentoArchivo({ nombre, ayuda, obligatorio, archivo, error, reglas, alElegir, alFallar, alQuitar, children }) {
  const id = useId();
  const elegir = useRef(null);
  const camara = useRef(null);
  const fotos = reglas.formatos.filter((f) => f.startsWith("image/"));

  function recibir(evento) {
    const elegido = evento.target.files[0];
    // Vaciar el input deja volver a elegir el mismo archivo.
    evento.target.value = "";
    if (!elegido) return;
    const problema = validarArchivo(elegido, reglas);
    if (problema) alFallar(problema);
    else alElegir(elegido);
  }
  const boton = (texto, ref, extra) => <Boton chico variante="secundario" aria-label={`${texto}: ${nombre}`}
    aria-describedby={error ? id : undefined} onClick={() => ref.current.click()} {...extra}>{texto}</Boton>;

  return <fieldset aria-describedby={error ? id : undefined}
    className={`min-w-0 rounded-md border bg-superficie p-3 ${error ? "border-danger-fuerte" : "border-borde"}`}>
    <legend className="sr-only">{nombre}</legend>
    <p aria-hidden="true" className={`${TEXTO.filaTitulo} [overflow-wrap:anywhere]`}>{nombre}</p>
    {(ayuda || obligatorio !== undefined) && <p className={TEXTO.filaDetalle}>
      {obligatorio === undefined ? "" : obligatorio ? "Obligatorio. " : "Opcional. "}{ayuda}
    </p>}
    {children}
    {archivo && <p className={`mt-2 font-medium [overflow-wrap:anywhere] ${TAMANO.t13}`}>{archivo.name}</p>}
    {error && <p id={id} className="mt-2 text-xs text-badge-error-fg [overflow-wrap:anywhere]">{error}</p>}
    <div className="mt-2 flex gap-2">
      {archivo ? <>
        {boton("Cambiar", elegir)}
        {boton("Quitar", null, { onClick: alQuitar })}
      </> : <>
        {fotos.length > 0 && boton("Sacar foto", camara)}
        {boton("Elegir archivo", elegir)}
      </>}
    </div>
    <input ref={elegir} type="file" accept={reglas.formatos.join(",")} onChange={recibir} tabIndex={-1} className="sr-only" aria-label={`Archivo de ${nombre}`} />
    {fotos.length > 0 && <input ref={camara} type="file" accept={fotos.join(",")} capture="environment" onChange={recibir} tabIndex={-1} className="sr-only" aria-label={`Foto de ${nombre}`} />}
  </fieldset>;
}

export function AvisoCalidad({ reglas }) {
  return <div className="rounded-md bg-badge-amber-bg p-3 text-sm text-badge-amber-fg">
    <p><strong>Cuidá la calidad de las fotos.</strong> Usá buena luz, sin sombras, y que se vean los cuatro bordes. Si no se lee, la solicitud puede rechazarse en la primera revisión.</p>
    <p className="mt-2">Podés subir fotos o PDF de hasta {reglas.limite_mb} MB cada uno.</p>
  </div>;
}

/** Como `CampoTexto`, para un texto largo o una lista: el error va fuera del `label`. */
export function ConError({ etiqueta, ayuda, error, children }) {
  const id = useId();
  const atributos = { "aria-invalid": error ? true : undefined, "aria-describedby": error ? id : undefined };
  return <div>
    <Campo etiqueta={etiqueta} ayuda={ayuda}>{children(atributos, error ? "border-danger-fuerte" : "")}</Campo>
    {error && <p id={id} className="mt-1.5 text-xs text-badge-error-fg">{error}</p>}
  </div>;
}

export function Area({ etiqueta, ayuda, error, ...resto }) {
  return <ConError etiqueta={etiqueta} ayuda={ayuda} error={error}>{(atributos, borde) => (
    <textarea {...resto} {...atributos} className={`${CLASE_CAMPO} h-auto py-2.5 ${borde}`} />
  )}</ConError>;
}
