import { useId, useMemo, useState } from "react";
import { Link, Navigate, useParams } from "react-router-dom";

import { ApiError } from "@/api/client";
import {
  mensajePortal, useComentarTicketPortal, useContextoTicketsPortal, useCrearTicketPortal,
  useDescargarAdjuntoTicket, useTicketPortal, useTicketsPortal,
} from "@/api/portal";
import { Icon } from "@/components/icons";

import { Alerta, Aviso, Consulta, Exito, Vacio } from "./comun";
import { Boton, Cabecera, Campo, CLASE_CAMPO, Insignia, RADIO, TAMANO, Tarjeta, TEXTO } from "./ui";

// Consultas y reclamos del afiliado a su obra social (#358). Las reglas (qué
// obra social, qué motivos, si se puede responder) las decide el backend; acá
// sólo se muestran. Nunca llegan comentarios internos.

const ZONA = "America/Argentina/Buenos_Aires";
const fecha = (iso) => (iso ? new Date(iso).toLocaleString("es-AR", { timeZone: ZONA, day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }) : "");

const CLASE_TEXTAREA = "mt-1.5 min-h-28 w-full rounded-md border border-borde bg-fondo px-3.5 py-3 text-[16px] leading-6 font-normal text-texto focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent-100";

const cerrado = (t) => Boolean(t.cerrado) || t.estado === "solucionado";
const esperaDato = (t) => t.estado === "esperando_dato";
const tonoEstado = (t) => (cerrado(t) ? "gris" : t.esperando_respuesta || esperaDato(t) ? "ambar" : "acento");

function EstadoTicket({ ticket }) {
  return <Insignia tono={tonoEstado(ticket)}>{ticket.estado_etiqueta || ticket.estado}</Insignia>;
}

const tamanoLegible = (bytes) => (bytes >= 1048576 ? `${(bytes / 1048576).toFixed(1).replace(".", ",")} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`);

/** Primer problema de los archivos elegidos contra lo que admite el backend, o "". */
function problemaDeArchivos(archivos, reglas) {
  if (!reglas) return "";
  const permitidas = (reglas.extensiones || []).map((e) => e.toLowerCase().replace(/^\./, ""));
  if (archivos.length > reglas.max_por_envio) return `Podés adjuntar hasta ${reglas.max_por_envio} archivos por envío.`;
  for (const a of archivos) {
    const ext = a.name.includes(".") ? a.name.split(".").pop().toLowerCase() : "";
    if (permitidas.length && !permitidas.includes(ext)) return `«${a.name}» no se puede adjuntar. Formatos admitidos: ${permitidas.join(", ")}.`;
    if (a.size > reglas.max_bytes) return `«${a.name}» pesa más de ${tamanoLegible(reglas.max_bytes)}.`;
  }
  return "";
}

/** Selector de archivos con su validación del lado del cliente. `onCambio` recibe los archivos válidos. */
function Adjuntos({ reglas, onCambio }) {
  const [error, setError] = useState("");
  const [elegidos, setElegidos] = useState([]);
  const id = useId();
  const alElegir = (e) => {
    const lista = Array.from(e.target.files || []);
    const problema = problemaDeArchivos(lista, reglas);
    setError(problema);
    if (problema) {
      e.target.value = "";
      setElegidos([]);
      onCambio([]);
      return;
    }
    setElegidos(lista);
    onCambio(lista);
  };
  const ayuda = reglas ? `Opcional. Hasta ${reglas.max_por_envio} archivos de ${tamanoLegible(reglas.max_bytes)} (${(reglas.extensiones || []).join(", ")}).` : "Opcional.";
  return <div>
    <Campo etiqueta="Adjuntos" ayuda={ayuda}>
      <input type="file" multiple onChange={alElegir} aria-invalid={error ? true : undefined} aria-describedby={error ? id : undefined}
        accept={(reglas?.extensiones || []).map((e) => `.${e.replace(/^\./, "")}`).join(",") || undefined}
        className={`mt-1.5 block w-full ${TAMANO.t15cuerpo} font-normal text-texto file:mr-3 file:min-h-10 file:rounded-md file:border file:border-borde file:bg-superficie file:px-3 file:text-sm file:font-medium focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent`} />
    </Campo>
    {error && <p id={id} role="alert" className="mt-1.5 text-xs text-badge-error-fg">{error}</p>}
    {!error && elegidos.length > 0 && <p className={`mt-1.5 ${TEXTO.filaDetalle}`}>{elegidos.map((a) => a.name).join(", ")}</p>}
  </div>;
}

function ListaAdjuntos({ adjuntos }) {
  const descargar = useDescargarAdjuntoTicket();
  if (!adjuntos?.length) return null;
  return <div>
    <ul className="mt-2 space-y-1">
      {adjuntos.map((a) => {
        const bajando = descargar.isPending && descargar.variables?.id === a.id;
        return <li key={a.id}>
          <button type="button" onClick={() => descargar.mutate(a)} disabled={bajando} aria-label={`Descargar ${a.nombre}`}
            className={`flex min-h-10 w-full items-center gap-2 rounded-md px-2 text-left ${TAMANO.t13} font-medium text-accent hover:bg-accent-50 focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-50`}>
            <Icon name="download" size={16} className="flex-none" />
            <span className="min-w-0 flex-1 truncate">{a.nombre}</span>
            <span className="flex-none font-normal text-texto-tenue">{tamanoLegible(a.tamano)}</span>
          </button>
        </li>;
      })}
    </ul>
    <Alerta>{descargar.isError ? mensajePortal(descargar.error, "No pudimos descargar el archivo.") : null}</Alerta>
  </div>;
}

export function MisTickets() {
  const tickets = useTicketsPortal();
  return <>
    <Cabecera titulo="Mis consultas y reclamos" atras="/mi/inicio" />
    <div className="mb-4"><Boton to="/mi/tickets/nuevo" icono="plus">Nueva consulta</Boton></div>
    <Consulta consulta={tickets} cargando="Cargando tus consultas…" error="No pudimos cargar tus consultas."
      vacio={<Vacio icono="inbox" titulo="Todavía no hiciste consultas">Cuando le escribas a tu obra social, vas a seguir la respuesta acá.</Vacio>}>
      {(lista) => <ul className="space-y-3">{lista.map((t) => <li key={t.id}><ItemTicket ticket={t} /></li>)}</ul>}
    </Consulta>
  </>;
}

function ItemTicket({ ticket: t }) {
  const espera = t.esperando_respuesta;
  return <Link to={`/mi/tickets/${t.id}`} className={`flex w-full items-center gap-3 ${RADIO.tarjeta} border ${espera ? "border-badge-amber-fg bg-badge-amber-bg" : "border-borde bg-superficie"} p-4 text-left hover:border-accent-100 focus-visible:outline-2 focus-visible:outline-accent`}>
    <span className="min-w-0 flex-1">
      <span className={`block ${TAMANO.t13} font-semibold text-accent`}>{t.codigo}</span>
      <strong className={`block ${TAMANO.t15} font-semibold`}>{t.motivo?.nombre}</strong>
      <span className={`block ${TEXTO.filaDetalle}`}>{t.financiador?.nombre}</span>
      <span className={`mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 ${TEXTO.filaDetalle}`}>
        <EstadoTicket ticket={t} />
        <span>Actualizado el {fecha(t.actualizado)}</span>
      </span>
      {espera && <span className={`mt-1 block ${TAMANO.t13} font-semibold text-badge-amber-fg`}>Tu obra social espera tu respuesta</span>}
    </span>
    <Icon name="chevronRight" size={16} className="flex-none text-texto-suave" />
  </Link>;
}

export function NuevoTicket() {
  const contexto = useContextoTicketsPortal();
  return <>
    <Cabecera titulo="Nueva consulta" atras="/mi/tickets" />
    <Consulta consulta={contexto} cargando="Cargando…" error="No pudimos cargar el formulario.">
      {(ctx) => (ctx.financiadores?.length
        ? <FormularioTicket contexto={ctx} />
        : <Alerta>No encontramos una cobertura vigente a tu nombre, así que por ahora no podés enviar consultas desde acá. Si creés que es un error, acercate a la mesa de entradas de tu institución.</Alerta>)}
    </Consulta>
  </>;
}

function FormularioTicket({ contexto }) {
  const { financiadores, adjuntos: reglas } = contexto;
  const crear = useCrearTicketPortal();
  const [financiador, setFinanciador] = useState(financiadores.length === 1 ? String(financiadores[0].id) : "");
  const [motivo, setMotivo] = useState("");
  const [descripcion, setDescripcion] = useState("");
  const [archivos, setArchivos] = useState([]);
  const elegido = financiadores.find((f) => String(f.id) === financiador);
  const motivos = elegido?.motivos || [];

  if (crear.isSuccess) {
    const t = crear.data;
    return <div className="space-y-4">
      <Exito>Recibimos tu consulta. Tu número es <strong>{t.codigo}</strong>.</Exito>
      <p className={TEXTO.cuerpo}>{t.financiador?.nombre} te va a responder por acá.</p>
      <div className="space-y-3 pt-2">
        <Boton to={`/mi/tickets/${t.id}`}>Ver {t.codigo}</Boton>
        <Boton variante="secundario" to="/mi/tickets">Volver a mis consultas</Boton>
      </div>
    </div>;
  }

  const enviar = (e) => {
    e.preventDefault();
    if (crear.isPending || !financiador || !motivo || !descripcion.trim()) return;
    crear.mutate({ financiador, motivo, descripcion: descripcion.trim(), archivos });
  };

  return <form onSubmit={enviar} noValidate>
    <p className={TEXTO.cuerpo}>Contale a tu obra social qué necesitás. Te respondemos por acá.</p>
    {financiadores.length > 1 && <Campo etiqueta="Obra social">
      <select required value={financiador} onChange={(e) => { setFinanciador(e.target.value); setMotivo(""); }} className={CLASE_CAMPO}>
        <option value="">Elegí una obra social</option>
        {financiadores.map((f) => <option key={f.id} value={f.id}>{f.nombre}</option>)}
      </select>
    </Campo>}
    {financiadores.length === 1 && <p className={`mt-4 ${TEXTO.nota}`}>Obra social: <strong>{financiadores[0].nombre}</strong></p>}
    <Campo etiqueta="Motivo">
      <select required value={motivo} onChange={(e) => setMotivo(e.target.value)} disabled={!financiador} className={CLASE_CAMPO}>
        <option value="">{financiador ? "Elegí un motivo" : "Primero elegí la obra social"}</option>
        {motivos.map((m) => <option key={m.id} value={m.id}>{m.nombre}</option>)}
      </select>
    </Campo>
    <Campo etiqueta="Descripción">
      <textarea required value={descripcion} onChange={(e) => setDescripcion(e.target.value)} className={CLASE_TEXTAREA} />
    </Campo>
    <Adjuntos reglas={reglas} onCambio={setArchivos} />
    <Alerta>{crear.isError ? mensajePortal(crear.error, "No pudimos enviar tu consulta.") : null}</Alerta>
    <div className="pt-6">
      <Boton type="submit" disabled={crear.isPending || !financiador || !motivo || !descripcion.trim()}>{crear.isPending ? "Enviando…" : "Enviar consulta"}</Boton>
    </div>
  </form>;
}

export function DetalleTicket() {
  const { id } = useParams();
  const ticket = useTicketPortal(id);
  if (ticket.error instanceof ApiError && ticket.error.status === 404) return <Navigate to="/mi/tickets" replace />;
  return <>
    <Cabecera titulo="Tu consulta" atras="/mi/tickets" />
    <Consulta consulta={ticket} cargando="Cargando tu consulta…" error="No pudimos cargar tu consulta.">
      {(t) => <Ticket ticket={t} />}
    </Consulta>
  </>;
}

function Ticket({ ticket: t }) {
  const comentarios = t.comentarios || [];
  const pedido = esperaDato(t) ? [...comentarios].reverse().find((c) => c.es_pedido_dato) : null;
  return <div className="space-y-4">
    {esperaDato(t) && <section aria-label="Tu obra social necesita un dato" className={`${RADIO.tarjeta} border border-badge-amber-fg bg-badge-amber-bg p-4 text-badge-amber-fg`}>
      <h2 className={`${TAMANO.t17} font-bold`}>{t.financiador?.nombre} necesita un dato tuyo</h2>
      {pedido && <p className={`mt-1 whitespace-pre-line ${TAMANO.t15cuerpo}`}>{pedido.texto}</p>}
      <p className={`mt-2 ${TAMANO.t13} font-medium`}>Respondé abajo para que sigan con tu consulta.</p>
    </section>}
    <Tarjeta className="overflow-hidden">
      <div className="border-b border-borde px-4 py-3.5">
        <p className={`${TAMANO.t13} font-semibold text-accent`}>{t.codigo}</p>
        <h2 className={`${TAMANO.t17} font-semibold`}>{t.motivo?.nombre}</h2>
      </div>
      <Dato titulo="Estado"><EstadoTicket ticket={t} /></Dato>
      <Dato titulo="Obra social">{t.financiador?.nombre}</Dato>
      {t.area?.nombre && <Dato titulo="Área">{t.area.nombre}</Dato>}
      <Dato titulo="Enviada el" ultimo>{fecha(t.creado)}</Dato>
    </Tarjeta>
    <Tarjeta className="p-4">
      <h2 className={`${TAMANO.t15} font-semibold`}>Tu consulta</h2>
      <p className={`mt-1 whitespace-pre-line ${TAMANO.t15cuerpo} text-texto-suave`}>{t.descripcion}</p>
      <ListaAdjuntos adjuntos={t.adjuntos} />
    </Tarjeta>
    <section aria-label="Conversación">
      <h2 className={`mb-2 ${TAMANO.t15} font-semibold`}>Conversación</h2>
      {comentarios.length === 0
        ? <p className={TEXTO.nota}>Todavía no hay respuestas.</p>
        : <ol className="space-y-3">{comentarios.map((c) => <Comentario key={c.id} comentario={c} />)}</ol>}
    </section>
    {cerrado(t) && <Aviso>Esta consulta está solucionada y cerrada. Si necesitás algo más, hacé una consulta nueva.</Aviso>}
    {t.acciones?.comentar && <FormularioRespuesta ticket={t} />}
  </div>;
}

function Dato({ titulo, children, ultimo = false }) {
  return <div className={`flex items-center justify-between gap-3 px-4 py-3 ${ultimo ? "" : "border-b border-borde"}`}>
    <span className={`${TAMANO.t13} text-texto-tenue`}>{titulo}</span>
    <span className={`${TAMANO.t15} text-right font-medium`}>{children}</span>
  </div>;
}

function Comentario({ comentario: c }) {
  const propio = c.lado === "afiliado";
  return <li className={`${RADIO.tarjeta} border p-4 ${propio ? "border-accent-100 bg-accent-50" : "border-borde bg-superficie"} ${c.es_pedido_dato ? "border-badge-amber-fg" : ""}`}>
    <p className={`flex flex-wrap items-baseline justify-between gap-x-2 ${TAMANO.t13}`}>
      <strong className="font-semibold text-texto">{c.autor}</strong>
      <span className="text-texto-tenue">{fecha(c.creado)}</span>
    </p>
    {c.es_pedido_dato && <p className="mt-1"><Insignia tono="ambar">Pedido de datos</Insignia></p>}
    <p className={`mt-1 whitespace-pre-line ${TAMANO.t15cuerpo}`}>{c.texto}</p>
    <ListaAdjuntos adjuntos={c.adjuntos} />
  </li>;
}

function FormularioRespuesta({ ticket }) {
  const contexto = useContextoTicketsPortal();
  const comentar = useComentarTicketPortal(ticket.id);
  const [texto, setTexto] = useState("");
  const [archivos, setArchivos] = useState([]);
  const [reinicio, setReinicio] = useState(0);
  const vacio = useMemo(() => !texto.trim(), [texto]);
  const enviar = (e) => {
    e.preventDefault();
    if (comentar.isPending || vacio) return;
    comentar.mutate({ texto: texto.trim(), archivos }, {
      onSuccess: () => { setTexto(""); setArchivos([]); setReinicio((n) => n + 1); },
    });
  };
  return <form onSubmit={enviar} noValidate aria-label="Responder">
    <h2 className={`${TAMANO.t15} font-semibold`}>Responder</h2>
    <Campo etiqueta="Tu respuesta">
      <textarea required value={texto} onChange={(e) => setTexto(e.target.value)} className={CLASE_TEXTAREA} />
    </Campo>
    <Adjuntos key={reinicio} reglas={contexto.data?.adjuntos} onCambio={setArchivos} />
    <Alerta>{comentar.isError ? mensajePortal(comentar.error, "No pudimos enviar tu respuesta.") : null}</Alerta>
    <div className="pt-4">
      <Boton type="submit" disabled={comentar.isPending || vacio}>{comentar.isPending ? "Enviando…" : "Enviar respuesta"}</Boton>
    </div>
  </form>;
}
