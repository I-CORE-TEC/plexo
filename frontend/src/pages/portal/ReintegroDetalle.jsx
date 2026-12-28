import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "react-router-dom";

import { importeARS } from "@/api/finanzas";
import { guardarArchivo, mensajePortal, portal } from "@/api/portal";
import { fechaCalendario } from "@/lib/format";

import { Alerta, Consulta, Exito } from "./comun";
import { Area, AvisoCalidad, DocumentoArchivo } from "./ReintegroArchivo";
import { armarRespuesta, claveDeEnvio, erroresDelServidor, huellaEnvio } from "./reintegros";
import { CLAVE_REINTEGROS, Dato, EstadoReintegro, fechaDe, fechaYHora, useOpcionesReintegro } from "./Reintegros";
import { Boton, Cabecera, Tarjeta, TAMANO, TEXTO } from "./ui";

export function DetalleReintegro() {
  const { id } = useParams();
  return <Ficha key={id} id={id} />;
}

function Ficha({ id }) {
  const ficha = useQuery({ queryKey: [...CLAVE_REINTEGROS, "detalle", id], queryFn: () => portal.get(`/reintegros/${id}/`) });
  const [respondido, setRespondido] = useState(false);
  const descarga = useMutation({
    mutationFn: async (adjunto) => {
      const { blob, nombre } = await portal.archivo(`/reintegros/adjuntos/${adjunto.id}/`);
      guardarArchivo(blob, nombre || adjunto.nombre);
    },
  });

  return <div className="flex flex-1 flex-col gap-4">
    <Cabecera titulo={ficha.data?.numero || "Reintegro"} atras="/mi/reintegros" />
    <Consulta consulta={ficha} cargando="Cargando tu reintegro…" error="No pudimos cargar el reintegro.">{(r) => <>
      <div><EstadoReintegro reintegro={r} /></div>
      {respondido && <Exito>Recibimos tu documentación.</Exito>}
      {r.estado === "documentacion" && r.pedido && <Pedido key={r.pedido.creado} id={id} pedido={r.pedido} alResponder={() => setRespondido(true)} />}
      {r.estado === "rechazado" && <Titular titulo="No pudimos aprobar tu reintegro">
        {r.rechazo && <p className="whitespace-pre-line [overflow-wrap:anywhere]">Motivo: {r.rechazo.motivo}</p>}
      </Titular>}
      {(r.estado === "mesa" || r.estado === "auditoria") && <>
        <Titular titulo="Estamos revisando tu pedido"><p>Solicitud enviada {fechaYHora(r.creado)}</p></Titular>
        <Recorrido estado={r.estado} />
      </>}
      {r.estado === "autorizado" && <Titular titulo="Autorizamos tu reintegro">
        <p>{r.importe_reconocido ? "La liquidación está cerrada y pasó a Tesorería." : "Ya está en liquidación."} Que esté autorizado no significa que el dinero ya se haya transferido.</p>
      </Titular>}
      <Tarjeta className="px-4 py-1">
        <dl>
          <Dato nombre="Prestador">{r.prestador}</Dato>
          <Dato nombre="Factura">{r.numero_factura} del {fechaCalendario(r.fecha_factura)}</Dato>
          <Dato nombre="Importe de la factura">{importeARS(r.importe)}</Dato>
          {r.importe_reconocido && <Dato nombre="Importe a reintegrar">{importeARS(r.importe_reconocido)}</Dato>}
          {r.cbu_terminacion && <Dato nombre="Cuenta de destino">CBU terminado en {r.cbu_terminacion}</Dato>}
          {r.estado === "rechazado" && r.rechazo && <Dato nombre="Fecha del rechazo">{fechaDe(r.rechazo.creado)}</Dato>}
          <Dato nombre="Motivo del reintegro">{r.motivo}</Dato>
          <Dato nombre="Afiliado">{r.afiliado} · {r.numero_afiliado}</Dato>
          <Dato nombre="Obra social">{r.financiador}</Dato>
        </dl>
      </Tarjeta>
      {r.adjuntos.length > 0 && <section aria-labelledby="reintegro-adjuntos" className="space-y-2">
        <h2 id="reintegro-adjuntos" className={TEXTO.filaTitulo}>Tus documentos</h2>
        {descarga.isError && <Alerta>{mensajePortal(descarga.error, "No pudimos descargar el adjunto.")}</Alerta>}
        {r.adjuntos.map((adjunto) => <Tarjeta key={adjunto.id} className="space-y-2 p-3">
          <p className={`font-medium [overflow-wrap:anywhere] ${TAMANO.t13}`}>{adjunto.documento}: {adjunto.nombre}</p>
          <Boton chico variante="secundario" icono="download" aria-label={`Descargar ${adjunto.documento}`}
            disabled={descarga.isPending} onClick={() => descarga.mutate(adjunto)}>Descargar</Boton>
        </Tarjeta>)}
      </section>}
      <div className="mt-auto space-y-3 pt-4">
        {r.estado === "rechazado" && <Boton to="/mi/tickets">Consultar a la obra social</Boton>}
        <Boton variante="secundario" to="/mi/reintegros">Volver a Mis reintegros</Boton>
      </div>
    </>}</Consulta>
  </div>;
}

function Titular({ titulo, children }) {
  return <div>
    <h2 className={TEXTO.titulo}>{titulo}</h2>
    <div className={`mt-2 ${TEXTO.cuerpo}`}>{children}</div>
  </div>;
}

// El afiliado ve la auditoría como un solo paso.
const PASOS = [
  ["Mesa de Entradas", "Revisamos los documentos y tu afiliación."],
  ["Auditoría", "Evaluamos el pedido."],
  ["Autorización"],
  ["Liquidación"],
];

function Recorrido({ estado }) {
  const actual = estado === "mesa" ? 0 : 1;
  return <Tarjeta className="p-4">
    <ol className="space-y-3">
      {PASOS.map(([nombre, detalle], i) => <li key={nombre} aria-current={i === actual ? "step" : undefined} className="flex gap-3">
        <span aria-hidden="true" className={`mt-1 size-3 flex-none rounded-full ${i <= actual ? "bg-accent-fuerte" : "bg-accent-100"}`} />
        <span>
          <strong className={`block ${TEXTO.filaTitulo}`}>{nombre}</strong>
          <span className={TEXTO.filaDetalle}>{i < actual ? "Completado" : i > actual ? "Pendiente" : detalle}</span>
        </span>
      </li>)}
    </ol>
  </Tarjeta>;
}

/** Responder a un pedido de documentación. Comparte la regla de la clave del alta. */
function Pedido({ id, pedido, alResponder }) {
  const qc = useQueryClient();
  const opciones = useOpcionesReintegro();
  const [archivos, setArchivos] = useState({});
  const [comentario, setComentario] = useState("");
  const [errores, setErrores] = useState({});
  const [general, setGeneral] = useState("");
  const clave = useRef(null);
  const enviando = useRef(false);
  // Cuántos intentos fallaron: cada uno vuelve a llevar el foco al resumen.
  const [intento, setIntento] = useState(0);
  const resumen = useRef(null);
  useEffect(() => { resumen.current?.focus(); }, [intento]);

  const fallar = (nuevos, mensaje) => {
    setErrores(nuevos);
    setGeneral(mensaje);
    setIntento((n) => n + 1);
  };
  const envio = useMutation({
    networkMode: "always",
    mutationFn: (form) => portal.enviar(`/reintegros/${id}/`, form),
    onSuccess: (ficha) => {
      alResponder();
      qc.setQueryData([...CLAVE_REINTEGROS, "detalle", id], ficha);
      qc.invalidateQueries({ queryKey: CLAVE_REINTEGROS });
    },
    onError: (error) => {
      // Otra persona movió el trámite: se relee la ficha.
      if (error.status === 409) qc.invalidateQueries({ queryKey: [...CLAVE_REINTEGROS, "detalle", id] });
      const delServidor = error.status === 400 ? erroresDelServidor(error.data) : null;
      if (delServidor) {
        const { nombre_otro_1, otro_1, ...resto } = delServidor.errores;
        fallar({ ...resto, otro: otro_1 || nombre_otro_1 }, resto.adjuntos || "Revisá los documentos marcados.");
      } else {
        fallar({}, `${mensajePortal(error, "Revisá tu conexión e intentá de nuevo.")} Tus documentos siguen cargados en esta pantalla.`);
      }
    },
    onSettled: () => { enviando.current = false; },
  });

  function enviar(evento) {
    evento.preventDefault();
    if (enviando.current) return;
    const faltan = Object.fromEntries(pedido.documentos.filter((d) => !archivos[d.clave]).map((d) => [d.clave, "Adjuntá este documento."]));
    if (Object.keys(faltan).length) return fallar(faltan, "Faltan documentos. Revisá los que están marcados.");
    enviando.current = true;
    setGeneral("");
    clave.current = claveDeEnvio(clave.current, huellaEnvio(comentario, archivos));
    envio.mutate(armarRespuesta({ clave: clave.current.clave, comentario, archivos }));
  }

  return <section className="space-y-3">
    <Titular titulo="Necesitamos documentación">
      <p className="whitespace-pre-line [overflow-wrap:anywhere]">Motivo: {pedido.motivo}</p>
      <p className="mt-1">Lo pidió {pedido.area} el {fechaDe(pedido.creado)}.</p>
    </Titular>
    <Consulta consulta={opciones} cargando="Cargando…" error="No pudimos preparar la carga de documentos.">{(reglas) => <form noValidate onSubmit={enviar} className="space-y-3">
      <AvisoCalidad reglas={reglas} />
      {general && <div ref={resumen} tabIndex={-1} className="outline-none"><Alerta>{general}</Alerta></div>}
      <fieldset disabled={envio.isPending} className="min-w-0 space-y-3">
        {pedido.documentos.map((documento) => <DocumentoArchivo key={documento.clave} nombre={documento.nombre} ayuda={documento.ayuda} reglas={reglas}
          archivo={archivos[documento.clave]} error={errores[documento.clave]}
          alElegir={(archivo) => { setArchivos((a) => ({ ...a, [documento.clave]: archivo })); setErrores((e) => ({ ...e, [documento.clave]: undefined })); }}
          alFallar={(mensaje) => setErrores((e) => ({ ...e, [documento.clave]: mensaje }))}
          alQuitar={() => setArchivos((a) => ({ ...a, [documento.clave]: undefined }))} />)}
        <Area etiqueta="Comentario (opcional)" rows={3} maxLength={1000} value={comentario} onChange={(e) => setComentario(e.target.value)} />
      </fieldset>
      <Boton type="submit" disabled={envio.isPending}>{envio.isPending ? "Enviando…" : "Enviar documentación"}</Boton>
    </form>}</Consulta>
  </section>;
}
