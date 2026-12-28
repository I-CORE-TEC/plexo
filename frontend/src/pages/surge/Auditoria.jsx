import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Icon } from "@/components/icons";
import { fechaCalendario } from "@/lib/format";
import { api } from "@/api/client";
import { Badge, Button, Card, Field, Input, Modal, Select, Table, Textarea } from "@/components/ui";
import { EstadoError, Skeleton } from "@/components/ui/estados";

import { tipoDeCampo } from "./secciones";
import FechaMovimiento from "./FechaMovimiento";

const estados = {
  "": "Todas", pendiente: "Pendiente", observado: "Observada", confirmacion: "Esperando confirmación",
  apelacion: "En apelación", aceptado: "Aceptado", rechazado: "Rechazado",
};
const contadores = {
  pendientes: "Pendientes", apelaciones: "En apelación", observadas: "Observadas", vencen_hoy: "Vencen hoy",
};
const fecha = new Intl.DateTimeFormat("es-AR", { dateStyle: "short", timeZone: "America/Argentina/Buenos_Aires" });
const mostrarFecha = (valor) => valor ? fecha.format(new Date(valor)) : "—";

export default function Auditoria({ organizacion, usuarioId, filtro = "", titulo }) {
  const externo = organizacion.perfil_surge === "externo";
  const recibos = filtro === "mis_resoluciones";
  const [confirmacion, setConfirmacion] = useState("");
  const [busqueda, setBusqueda] = useState("");
  const [aplicada, setAplicada] = useState("");
  const [estado, setEstado] = useState(filtro);
  const [alerta, setAlerta] = useState("");
  const [pagina, setPagina] = useState(1);
  const [orden, setOrden] = useState("");
  const [seleccion, setSeleccion] = useState(null);
  const base = `/surge/auditoria/${organizacion.id}`;
  const alcance = ["surge-auditoria", usuarioId, organizacion.id];
  const parametros = new URLSearchParams({ buscar: aplicada, estado, alerta, page: String(pagina) });
  if (orden) parametros.set("orden", orden);
  const bandeja = useQuery({
    queryKey: [...alcance, "bandeja", aplicada, estado, alerta, pagina, orden],
    queryFn: () => api.get(`${base}/solicitudes/?${parametros}`),
    gcTime: 0,
  });

  const estiloInsignia = "h-auto min-h-5 whitespace-normal py-0.5 [&>span]:shrink-0";
  const columnas = recibos ? [
    { key: "numero", label: "Solicitud" },
    { key: "fecha", label: "Fecha de resolución", render: fila => <FechaMovimiento fecha={fila.fecha} /> },
    { key: "resultado", label: "Resultado" },
  ] : [
    { key: "numero", label: "Solicitud" },
    { key: "creada_en", label: "Fecha de presentación", render: fila =>
      <time dateTime={fila.creada_en} className="whitespace-nowrap tabular-nums">{mostrarFecha(fila.creada_en)}</time> },
    { key: "afiliado", label: "Afiliado", render: (fila) => <><strong>{fila.afiliado}</strong><br />{fila.numero_afiliado}</> },
    { key: "prestacion", label: "Prestación" },
    { key: "estado", label: "Estado", render: (fila) => <Badge className={estiloInsignia} tone={fila.estado === "aceptado" ? "green" : "neutral"}>
      {fila.confirmada_por_afiliado ? "Confirmada por el afiliado" : fila.estado_etiqueta}
    </Badge> },
    { key: "plazo_auditoria", label: "Plazo de auditoría", render: (fila) =>
      ["pendiente", "apelacion"].includes(fila.estado) ? mostrarFecha(fila.plazo_auditoria) : "—" },
    { key: "alertas", label: "Alertas", render: (fila) => <div className="flex flex-wrap gap-1">
      {fila.alertas?.map((aviso) => <Badge key={aviso.codigo} tone="amber" className={estiloInsignia}>{aviso.etiqueta}</Badge>)}
    </div> },
    { key: "accion", label: "Acción", render: (fila) => <Button size="sm" variant="secondary" className="whitespace-nowrap"
      onClick={() => { setConfirmacion(""); setSeleccion(fila.id); }} aria-label={`Abrir ${fila.numero}`}>Abrir</Button> },
  ];

  function ordenar(valor) {
    setPagina(1);
    setOrden(valor);
  }

  const prioridad = recibos ? "Resoluciones más recientes primero"
    : ["resueltas", "aceptado", "rechazado"].includes(estado) ? "Cierres más recientes primero"
    : ["pendiente", "apelacion"].includes(estado) ? "Vencimientos más próximos primero"
    : ["observado", "confirmacion"].includes(estado) ? "Por plazo del afiliado"
    : "Por prioridad · Pendientes y en apelación primero, por vencimiento";

  const columnasOrdenables = columnas.map(columna => {
    const { key, label } = columna;
    if (key === "accion") return columna;
    const activa = orden === key || orden === "-" + key;
    const descendente = orden === "-" + key;
    const invertir = activa ? !descendente : ["alertas", "creada_en", "fecha"].includes(key);
    const nombre = key === "alertas" ? "cantidad de alertas" : label;
    const accion = `Ordenar por ${nombre} (${invertir ? "descendente" : "ascendente"})`;
    return { ...columna, label: (
      <button type="button" title={accion} aria-label={activa ? nombre + (descendente ? ", orden descendente. " : ", orden ascendente. ") + accion : accion} onClick={() => ordenar((invertir ? "-" : "") + key)}
        className={`inline-flex items-center gap-1 text-left hover:text-accent ${activa ? "font-semibold text-accent" : ""}`}>
        <span className="max-w-28 whitespace-normal leading-tight">{label}</span>
        {activa ? <Icon name={descendente ? "arrowDown" : "arrowUp"} size={15} /> :
          <span aria-hidden="true" className="text-texto-tenue">↕</span>}
      </button>
    ) };
  });

  if (seleccion) return <DetalleAuditoria id={seleccion} alcance={alcance} base={base} abrir={setSeleccion} volver={() => setSeleccion(null)}
    alResolver={numero => {
      setSeleccion(null);
      setPagina(1);
      setBusqueda("");
      setAplicada("");
      setAlerta("");
      setConfirmacion("Se registró tu decisión sobre " + numero + ".");
    }} />;

  return <section className="space-y-4">
    <header>
      <h1 className="text-cifra font-bold">{filtro ? titulo : "Bandeja de auditoría SURGE"}</h1>
      <p className="text-sm text-texto-suave">{organizacion.nombre}</p>
    </header>
    {confirmacion && <p role="status" className="rounded-lg bg-badge-green-bg p-4 font-medium text-badge-green-fg">{confirmacion}</p>}
    {!recibos && <>
      {(!filtro || externo) && <div className={externo ? "grid grid-cols-2 gap-3" : "grid grid-cols-2 gap-3 md:grid-cols-4"}>
        {Object.entries(externo ? { apelaciones: "Pendientes", vencen_hoy: "Vencen hoy" } : contadores).map(([clave, etiqueta]) =>
          <Card key={clave} className="p-4"><p className="text-sm text-texto-suave">{etiqueta}</p>
            <p className="text-xl font-bold">{bandeja.data?.contadores?.[clave] ?? "—"}</p>
          </Card>)}
      </div>}
      <form className="flex flex-wrap items-end gap-3" onSubmit={(evento) => {
        evento.preventDefault();
        setAplicada(busqueda.trim());
        setPagina(1);
      }}>
        <Field label="Buscar">
          <Input aria-label="Buscar" placeholder="Afiliado, número o prestación" value={busqueda}
            maxLength={100} onChange={(evento) => setBusqueda(evento.target.value)} />
        </Field>
        {!filtro && <Field label="Estado"><Select aria-label="Estado" value={estado} onChange={(evento) => {
          setEstado(evento.target.value);
          setPagina(1);
        }}>
          {Object.entries(estados).map(([valor, etiqueta]) => <option key={valor} value={valor}>{etiqueta}</option>)}
        </Select></Field>}
        <Field label="Alerta"><Select aria-label="Alerta" value={alerta} onChange={(evento) => {
          setAlerta(evento.target.value);
          setPagina(1);
        }}>
          <option value="">Todas las solicitudes</option>
          <option value="todas">Con alguna alerta</option>
          {Object.entries(bandeja.data?.tipos_alerta ?? {}).map(([codigo, etiqueta]) =>
            <option key={codigo} value={codigo}>{etiqueta}</option>)}
        </Select></Field>
        <Button type="submit">Buscar</Button>
      </form>
    </>}
    <div className="flex items-center justify-between gap-3 text-sm text-texto-suave">
      {orden ? <button type="button" className="font-semibold text-accent hover:underline" onClick={() => ordenar("")}>
        {recibos ? "Volver a las resoluciones más recientes" : "Volver al orden por prioridad"}
      </button> : <span>{prioridad}</span>}
      {bandeja.data && <span>{bandeja.data.count} {bandeja.data.count === 1 ? "resultado" : "resultados"}</span>}
    </div>
    {bandeja.isPending ? <Skeleton className="h-32" /> : bandeja.isError
      ? <EstadoError error={bandeja.error} onReintentar={bandeja.refetch} />
      : <>
        <div className="[&_th]:px-2.5 [&_td]:px-2.5 [&_td]:text-sm [&_td:last-child]:whitespace-nowrap [&_td:first-child]:whitespace-nowrap">
          <Table columns={columnasOrdenables} rows={bandeja.data.results} vacio="No hay solicitudes para estos filtros." />
        </div>
        <div className="flex items-center gap-3">
          <Button size="sm" variant="secondary" disabled={!bandeja.data.previous} onClick={() => setPagina(pagina - 1)}>Anterior</Button>
          <span>Página {pagina}</span>
          <Button size="sm" variant="secondary" disabled={!bandeja.data.next} onClick={() => setPagina(pagina + 1)}>Siguiente</Button>
        </div>
      </>}
  </section>;
}

function ConfirmacionAfiliado({ solicitud, confirmacion }) {
  const decision = solicitud.historial.findLast(evento => evento.accion === "autorizar_parcial");
  const cantidades = decision?.cantidades;
  return <section className="flex items-start gap-3 rounded-lg bg-badge-green-bg p-4 text-badge-green-fg">
    <Icon name="shieldCheck" size={24} className="shrink-0" />
    <div className="min-w-0 flex-1 space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold">El afiliado aceptó la autorización parcial</h2>
        <FechaMovimiento fecha={confirmacion.fecha} />
      </div>
      {cantidades?.pedido && <p>Cantidad autorizada <strong>{Number(cantidades.autorizado)} de {Number(cantidades.pedido)}</strong></p>}
      {cantidades?.items?.map(item => <p key={item.clave}>{item.nombre} · <strong>{Number(item.autorizado)} de {Number(item.pedido)}</strong></p>)}
      <p className="text-sm">No queda ninguna decisión de auditoría pendiente.
        {solicitud.autorizada_hasta && <> Vigencia hasta el <strong>{fechaCalendario(solicitud.autorizada_hasta)}</strong>.</>}
      </p>
    </div>
  </section>;
}

const unidades = new Intl.NumberFormat("es-AR", { maximumFractionDigits: 4 });

function datosApelacion(solicitud) {
  if (solicitud?.estado !== "apelacion") return null;
  const apelacion = solicitud.historial.findLast(e => e.accion === "apelar");
  const decision = solicitud.historial.findLast(e => ["autorizar_parcial", "rechazar"].includes(e.accion));
  if (!apelacion || !decision) return null;
  const datos = decision.cantidades ?? {};
  const item = datos.items?.find(i => i.clave === apelacion.cantidades?.item_apelado);
  const pedido = item?.pedido ?? datos.pedido ?? solicitud.cantidad_pedida;
  const autorizado = item?.autorizado ?? datos.autorizado ?? (decision.accion === "rechazar" ? 0 : null);
  return { apelacion, decision, item, pedido, autorizado, respuestas: datos.campos_auditoria ?? {} };
}

function ResumenApelacion({ solicitud, revision, descargar }) {
  const { apelacion, decision, item, pedido, autorizado, respuestas } = revision;
  const conCantidad = pedido != null && autorizado != null;
  const motivos = [...new Set([decision.motivo, item?.motivo].filter(Boolean))];
  return <Card className="space-y-4 p-5" role="region" aria-label="Revisión de la apelación">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h2 className="text-lg font-semibold">Revisión de la apelación{item && " · " + item.nombre}</h2>
      {solicitud.plazo_auditoria && <Badge tone="amber">Resolver hasta el {mostrarFecha(solicitud.plazo_auditoria)}</Badge>}
    </div>
    {conCantidad && <dl className="grid grid-cols-3 gap-4 rounded-md bg-superficie-2 p-4">
      {[
        ["Pedido original", pedido],
        ["Autorizado en la decisión anterior", autorizado],
        ["Diferencia en revisión", Number(pedido) - Number(autorizado)],
      ].map(([titulo, valor]) => <div key={titulo}>
        <dt className="text-sm text-texto-suave">{titulo}</dt>
        <dd className="text-xl font-bold tabular-nums">{unidades.format(valor)}</dd>
      </div>)}
    </dl>}
    {conCantidad && !item && solicitud.alertas?.some(a => a.codigo === "cantidad_mayor") &&
      <p className="flex items-center gap-2 text-sm text-badge-amber-fg">
        <Icon name="alert" size={16} />La alerta corresponde a la diferencia entre lo solicitado y lo autorizado anteriormente.
      </p>}
    <div className="grid gap-5 lg:grid-cols-2">
      {[decision, apelacion].map(evento => <div key={evento.id} className="min-w-0 space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="font-semibold">{evento === apelacion ? "Apelación del afiliado" :
            decision.accion === "rechazar" ? "Rechazo anterior" : "Autorización parcial anterior"}</h3>
          <FechaMovimiento fecha={evento.fecha} />
        </div>
        {(evento === apelacion ? [apelacion.motivo] : motivos).map(texto =>
          <p key={texto} className="whitespace-pre-wrap break-words text-sm">{texto}</p>)}
        {evento === decision && solicitud.autorizada_hasta && <p className="text-sm text-texto-suave">
          Vigencia de la decisión anterior hasta el {fechaCalendario(solicitud.autorizada_hasta)}
        </p>}
        {evento.adjuntos?.map(adjunto => <Button key={adjunto.id} size="sm" variant="secondary"
          disabled={descargar.isPending} onClick={() => descargar.mutate(adjunto)}>
          <Icon name="download" size={15} /><span className="break-all">{adjunto.nombre}</span>
        </Button>)}
      </div>)}
    </div>
    {Object.keys(respuestas).length > 0 && <div className="space-y-2 border-t border-borde pt-3">
      <h3 className="font-semibold">Respuestas de la auditoría anterior</h3>
      <dl className="grid gap-3 text-sm lg:grid-cols-2">
        {Object.entries(respuestas).map(([nombre, valor]) => <div key={nombre}>
          <dt className="text-texto-suave">{solicitud.campos_auditoria?.find(c => c.nombre === nombre)?.etiqueta || nombre.replace(/^campo_/, "")}</dt>
          <dd className="whitespace-pre-wrap break-words font-medium">{valor}</dd>
        </div>)}
      </dl>
    </div>}
  </Card>;
}

function TopeAfiliado({ tope, revision }) {
  const pedido = Number(tope.pedido);
  const autorizado = Number(tope.autorizado);
  return <Card className="space-y-3 p-4">
    <div className="flex flex-wrap items-center gap-2">
      <h2 className="font-semibold">Tope por afiliado · {tope.periodo}</h2>
      {tope.superado ? <Badge tone="amber">Supera el tope</Badge> :
        pedido > 0 && <Badge tone="green">Dentro del tope</Badge>}
    </div>
    <dl className="flex flex-wrap gap-x-12 gap-y-2">
      {[
        [revision ? "Confirmado en otras solicitudes" : "Ya autorizado", autorizado],
        ...(pedido > 0 ? [[revision ? "Pedido original completo" : "Pedido actual", pedido], ["Total si se autoriza todo", autorizado + pedido]] : []),
        ["Tope de la prestación", tope.limite],
      ].map(([titulo, valor]) => <div key={titulo}>
        <dt className="text-sm text-texto-suave">{titulo}</dt>
        <dd className="text-lg font-semibold tabular-nums">{unidades.format(valor)}</dd>
      </div>)}
    </dl>
    {revision && Number(revision.autorizado) > 0 && <p className="text-sm text-texto-suave">
      La autorización parcial sigue en revisión. Se cuenta una sola vez, cuando queda confirmada.
    </p>}
    {tope.superado && pedido > 0 && <p className="text-sm">Podés autorizar el pedido completo, reducir la cantidad o rechazarlo.</p>}
  </Card>;
}

function DetalleAuditoria({ id, alcance, base, abrir, volver, alResolver }) {
  const qc = useQueryClient();
  const [modalExtra, setModalExtra] = useState(false);
  const detalle = useQuery({
    queryKey: [...alcance, "detalle", id], queryFn: () => api.get(`${base}/solicitudes/${id}/`), gcTime: 0,
  });
  const descargar = useMutation({
    mutationFn: (adjunto) => api.download(`${base}/adjuntos/${adjunto.id}/`, adjunto.nombre),
  });
  const solicitud = detalle.data;
  const revision = datosApelacion(solicitud);
  const alertas = solicitud?.alertas?.filter(aviso => aviso.codigo !== "tope_afiliado" &&
    !(aviso.codigo === "cantidad_mayor" && revision?.pedido != null && !revision.item && revision.autorizado != null));
  const cierre = solicitud?.estado === "aceptado" && solicitud.historial.findLast(evento => evento.accion !== "sesiones_extra");
  const confirmada = cierre?.accion === "confirmar";

  return <section className="space-y-4">
    <Button variant="secondary" onClick={volver}>Volver a la bandeja</Button>
    {detalle.isPending && <Skeleton className="h-32" />}
    {detalle.isError && <EstadoError error={detalle.error} onReintentar={detalle.refetch} />}
    {solicitud && <>
      <header className="space-y-1">
        <Badge tone={solicitud.estado === "aceptado" ? "green" : "neutral"}>{solicitud.estado_etiqueta}</Badge>
        {solicitud.segunda_instancia && <Badge>Auditoría 2</Badge>}
        <h1 className="text-cifra font-bold">{solicitud.numero} · {solicitud.prestacion}</h1>
        <p>{solicitud.afiliado} · {solicitud.numero_afiliado}</p>
        {!confirmada && !revision && solicitud.autorizada_hasta && <p className="text-sm">Vigencia hasta {solicitud.autorizada_hasta.split("-").reverse().join("/")}</p>}
        <p className="text-sm text-texto-suave">Formulario v{solicitud.version}
          {solicitud.version_requisitos != null && ` · Requisitos del financiador v${solicitud.version_requisitos}`}
        </p>
      </header>
      {revision && <>
        <ResumenApelacion solicitud={solicitud} revision={revision} descargar={descargar} />
        {solicitud.tope && <TopeAfiliado tope={solicitud.tope} revision={revision} />}
      </>}
      {confirmada && <ConfirmacionAfiliado solicitud={solicitud} confirmacion={cierre} />}
      <Card className="space-y-3 p-4">
        <h2 className="font-semibold">Respuestas del afiliado</h2>
        <dl className="grid gap-3 sm:grid-cols-2">{solicitud.respuestas.map((respuesta) =>
          <div key={respuesta.clave}><dt className="text-sm text-texto-suave">{respuesta.etiqueta}</dt>
            <dd className="whitespace-pre-wrap break-words">{Array.isArray(respuesta.valor) ? respuesta.valor.join(", ") : respuesta.valor ?? "—"}</dd></div>)}</dl>
      </Card>
      {solicitud.expedientes_vinculados?.length > 0 && <Card className="space-y-3 p-4">
        <h2 className="font-semibold">Expedientes vinculados</h2>
        {solicitud.expedientes_vinculados.map((expediente) => <div key={expediente.id} className="flex flex-wrap items-center gap-3">
          <span>{expediente.es_anterior ? "Expediente anterior" : "Pedido adicional"}</span>
          <Button size="sm" variant="secondary" onClick={() => abrir(expediente.id)}>{expediente.numero}</Button>
          <Badge>{expediente.estado_etiqueta}</Badge>
        </div>)}
      </Card>}
      {!revision && solicitud.tope && <TopeAfiliado tope={solicitud.tope} />}
      {alertas?.length > 0 && <Card className="space-y-2 p-4">
        <h2 className="font-semibold">Alertas de revisión</h2>
        <ul className="list-disc space-y-1 pl-5 text-sm">{alertas.map((aviso) =>
          <li key={aviso.codigo}>{aviso.detalle}</li>)}</ul>
      </Card>}
      {solicitud.puede_vincular_empadronamiento && <VincularEmpadronamiento
        key={solicitud.id} solicitud={solicitud} base={base} alcance={alcance} />}
      {solicitud.items_sesiones_extra?.length > 0 && <Button variant="secondary"
        onClick={() => setModalExtra(true)}>Registrar sesiones extra</Button>}
      {modalExtra && <SesionesExtra solicitud={solicitud} base={base} cerrar={() => setModalExtra(false)}
        alGuardar={async () => { setModalExtra(false); await qc.invalidateQueries({queryKey: alcance}); }} />}
      {solicitud.estado === "aceptado" ? <details>
        <summary className="cursor-pointer text-sm font-medium text-texto-suave">Reabrir expediente</summary>
        <DecisionAuditoria solicitud={solicitud} base={base} alGuardar={() => qc.invalidateQueries({ queryKey: alcance })} />
      </details> : <DecisionAuditoria key={`${solicitud.id}:${solicitud.estado}:${revision?.apelacion.id}`} revision={revision} solicitud={solicitud} base={base}
        alGuardar={resultado => {
          if (!resultado.volver_a_bandeja) return qc.invalidateQueries({ queryKey: alcance });
          alResolver(resultado.numero);
          return qc.invalidateQueries({ queryKey: [...alcance, "bandeja"] });
        }} />}
      <Card className="space-y-3 p-4">
        <h2 className="font-semibold">Historial</h2>
        {!solicitud.historial.length && <p className="text-sm text-texto-suave">Todavía no hay movimientos.</p>}
        {solicitud.historial.slice().reverse().map((evento) => <div key={evento.id} className="border-t border-borde pt-2">
          <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
            {evento.accion === "confirmar"
              ? <Badge tone="green">El afiliado aceptó lo autorizado</Badge>
              : <p className="font-medium">{evento.estado} · {evento.actor}</p>}
            <FechaMovimiento fecha={evento.fecha} />
          </div>
          {evento.cantidades?.nombre_item_apelado && <p>Ítem apelado: {evento.cantidades.nombre_item_apelado}</p>}
          {evento.motivo && <p className="whitespace-pre-wrap break-words">{evento.motivo}</p>}
          {evento.adjuntos?.map((adjunto) => <Button key={adjunto.id} size="sm" variant="secondary"
            disabled={descargar.isPending} onClick={() => descargar.mutate(adjunto)}>Descargar {adjunto.nombre}</Button>)}
          {Object.entries(evento.cantidades?.campos_auditoria ?? {}).map(([nombre, valor]) =>
            <p className="whitespace-pre-wrap break-words" key={nombre}>{solicitud.campos_auditoria?.find((campo) => campo.nombre === nombre)?.etiqueta || nombre.replace(/^campo_/, "")} · {valor}</p>)}
          {evento.cantidades?.extra && <p>{evento.cantidades.nombre} · {evento.cantidades.extra} sesiones extra</p>}
          {evento.cantidades?.pedido && <p>Pedido: {Number(evento.cantidades.pedido)} · Autorizado: {Number(evento.cantidades.autorizado)}</p>}
          {evento.cantidades?.items?.map((item) => <div key={item.clave} className="mt-2">
            <p className="font-medium">{item.nombre} · Pedido {item.pedido} · Autorizado {item.autorizado}</p>
            {item.motivo && <p className="whitespace-pre-wrap break-words">{item.motivo}</p>}
          </div>)}
        </div>)}
      </Card>
      {solicitud.avisos.length > 0 && <Card className="space-y-2 p-4">
        <h2 className="font-semibold">Avisos por correo</h2>
        {solicitud.avisos.map((aviso) => <div key={aviso.id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
          <p>{aviso.evento} · {aviso.estado}</p>
          <FechaMovimiento fecha={aviso.fecha} />
        </div>)}
      </Card>}
      <Card className="space-y-3 p-4">
        <h2 className="font-semibold">Adjuntos</h2>
        {descargar.isError && <EstadoError error={descargar.error} />}
        {solicitud.adjuntos.length === 0 && <p className="text-sm text-texto-suave">La solicitud no tiene adjuntos.</p>}
        {solicitud.adjuntos.map((adjunto) => <div key={adjunto.id} className="flex flex-wrap items-center gap-3">
          <Button size="sm" variant="secondary" disabled={descargar.isPending}
            onClick={() => descargar.mutate(adjunto)}>Descargar {adjunto.nombre}</Button>
          {adjunto.reutilizado && <Badge>Del expediente anterior</Badge>}
          {adjunto.vencimiento && <span className="text-sm">Vencimiento {adjunto.vencimiento.split("-").reverse().join("/")}</span>}
        </div>)}
      </Card>
    </>}
  </section>;
}


function DecisionAuditoria({ solicitud, base, alGuardar, revision }) {
  const [accion, setAccion] = useState(({ aceptado: "reabrir", apelacion: "autorizar" })[solicitud.estado] ?? "observar");
  const [motivo, setMotivo] = useState("");
  const [cantidad, setCantidad] = useState(() => {
    if (!revision) return solicitud.cantidad_pedida ?? "";
    return Number(revision.autorizado) > 0 ? String(Number(revision.autorizado)) : "";
  });
  const [respuestas, setRespuestas] = useState(() => Object.fromEntries(
    (solicitud.campos_auditoria ?? []).filter(c => c.tipo !== "archivo" && revision?.respuestas[c.nombre] != null)
      .map(c => [c.nombre, String(revision.respuestas[c.nombre])]),
  ));
  const [archivos, setArchivos] = useState({});
  const items = solicitud.items_pedidos ?? [];
  const [decisiones, setDecisiones] = useState(() => Object.fromEntries(
    items.map(item => [item.clave, {
      cantidad: revision?.item?.clave === item.clave ? String(Number(revision.autorizado)) : item.pedido,
      motivo: "",
    }]),
  ));
  const decision = useMutation({
    mutationFn: (cuerpo) => {
      const destino = `${base}/solicitudes/${solicitud.id}/decision/`;
      const adjuntos = Object.entries(archivos).filter(([, archivo]) => archivo);
      if (cuerpo.accion !== "autorizar" || !adjuntos.length) return api.post(destino, cuerpo);
      const multipart = new FormData();
      Object.entries(cuerpo).forEach(([clave, valor]) =>
        multipart.set(clave, typeof valor === "object" ? JSON.stringify(valor) : valor));
      adjuntos.forEach(([clave, archivo]) => multipart.set(clave, archivo));
      return api.multipart(destino, multipart);
    },
    onSuccess: alGuardar,
  });
  if (!["pendiente", "aceptado", "apelacion"].includes(solicitud.estado)) return null;

  const porItem = accion === "autorizar" && items.length > 0;
  const conCantidad = accion === "autorizar" && !porItem && solicitud.cantidad_pedida != null;
  function editarItem(clave, cambio) {
    setDecisiones((previas) => ({ ...previas, [clave]: { ...previas[clave], ...cambio } }));
  }
  const parcial = conCantidad && Number(cantidad) < Number(solicitud.cantidad_pedida);
  return <Card className="space-y-3 p-4">
    {accion !== "reabrir" && <h2 className="font-semibold">{revision ? "Nueva decisión sobre la apelación" : "Decisión de Auditoría Médica"}</h2>}
    <form onSubmit={(evento) => {
      evento.preventDefault();
      decision.mutate({
        accion, motivo, ...(conCantidad ? { cantidad } : {}), ...(porItem ? { decisiones } : {}),
        ...(accion === "autorizar" ? { respuestas } : {}),
      });
    }} className="space-y-3">
      {accion !== "reabrir" && <Field label="Acción">
        <Select aria-label="Acción" value={accion} onChange={(evento) => setAccion(evento.target.value)} disabled={decision.isPending}>
            {solicitud.estado === "pendiente" && <option value="observar">Observar</option>}
            <option value="autorizar">Autorizar</option><option value="rechazar">Rechazar</option>
        </Select>
      </Field>}
      {revision && accion === "autorizar" && <p className="text-sm text-texto-suave">
        {(conCantidad || porItem) && "Indicá el total que autorizás ahora. "}
        {porItem ? "Solo se modifica el ítem apelado." : "Esta decisión reemplaza a la anterior."}
        {Object.keys(revision.respuestas).length > 0 && " Revisá las respuestas anteriores y modificá las que correspondan."}
      </p>}
      {conCantidad && <Field label={revision ? `Total a autorizar de ${solicitud.cantidad_pedida} solicitadas` : `Cantidad autorizada de ${solicitud.cantidad_pedida} pedidas`}>
        <Input aria-label="Cantidad autorizada" type="number" step="0.0001" min="0.0001" max={solicitud.cantidad_pedida}
          value={cantidad} required onChange={(evento) => setCantidad(evento.target.value)} disabled={decision.isPending} />
      </Field>}
      {porItem && items.map((item) => <fieldset key={item.clave} className="space-y-2 rounded-md border border-borde p-3">
        <legend className="font-semibold">{item.nombre} · Pedido {item.pedido}</legend>
        <Field label="Cantidad autorizada"><Input aria-label={`Cantidad autorizada de ${item.nombre}`}
          type="number" min="0" max={item.pedido} step="0.0001" required disabled={decision.isPending}
          value={decisiones[item.clave].cantidad}
          onChange={(evento) => editarItem(item.clave, { cantidad: evento.target.value })} /></Field>
        <Field label="Motivo de la reducción o el rechazo"><Textarea aria-label={`Motivo para ${item.nombre}`}
          required={Number(decisiones[item.clave].cantidad) < Number(item.pedido)}
          maxLength={2000} disabled={decision.isPending} value={decisiones[item.clave].motivo}
          onChange={(evento) => editarItem(item.clave, { motivo: evento.target.value })} /></Field>
      </fieldset>)}
      {accion === "autorizar" && solicitud.campos_auditoria?.map((campo) => {
        const etiqueta = campo.etiqueta || campo.clave;
        const cambiar = (evento) => setRespuestas({ ...respuestas, [campo.nombre]: evento.target.value });
        const props = { "aria-label": etiqueta, required: campo.obligatorio, disabled: decision.isPending };
        return <Field key={campo.nombre} label={etiqueta} hint={campo.ayuda}>
          {tipoDeCampo(campo) === "texto_largo"
            ? <Textarea {...props} rows={4} maxLength={2000} value={respuestas[campo.nombre] ?? ""} onChange={cambiar} />
            : campo.tipo === "archivo"
            ? <Input {...props} type="file" accept=".pdf,.png,.jpg,.jpeg,.webp,.docx"
                onChange={(evento) => setArchivos({ ...archivos, [campo.nombre]: evento.target.files[0] })} />
            : campo.tipo === "seleccion"
              ? <Select {...props} value={respuestas[campo.nombre] ?? ""} onChange={cambiar}>
                  <option value="">Seleccioná</option>{campo.opciones.map((opcion, i) => <option key={i}>{opcion}</option>)}
                </Select>
              : <Input {...props} type={{ numero: "number", fecha: "date" }[campo.tipo] || "text"}
                  min={campo.minimo ?? undefined} max={campo.maximo ?? undefined} step={campo.tipo === "numero" ? "any" : undefined}
                  value={respuestas[campo.nombre] ?? ""} onChange={cambiar} />}
        </Field>;
      })}
      <Field label={accion === "observar" ? "Mensaje para el afiliado" : revision ? "Motivo de la nueva decisión" : "Motivo"}>
        <Textarea aria-label="Motivo de la decisión" value={motivo} required={accion !== "autorizar" || parcial}
          maxLength={2000} onChange={(evento) => setMotivo(evento.target.value)} disabled={decision.isPending} />
      </Field>
      {decision.isError && <EstadoError error={decision.error} />}
      <Button type="submit" disabled={decision.isPending}>{decision.isPending ? "Guardando…" : accion === "reabrir" ? "Confirmar reapertura" : "Registrar decisión"}</Button>
    </form>
  </Card>;
}


function SesionesExtra({ solicitud, base, cerrar, alGuardar }) {
  const [clave] = useState(() => crypto.randomUUID());
  const [datos, setDatos] = useState({ item: solicitud.items_sesiones_extra[0].clave, cantidad: "", motivo: "" });
  const registrar = useMutation({
    mutationFn: () => api.post(`${base}/solicitudes/${solicitud.id}/sesiones-extra/`, { ...datos, clave }),
    onSuccess: alGuardar,
  });
  const cambiar = (nombre) => (evento) => setDatos((previo) => ({ ...previo, [nombre]: evento.target.value }));
  return <Modal title="Registrar sesiones extra" onClose={registrar.isPending ? undefined : cerrar}>
    <form className="space-y-3" onSubmit={(evento) => { evento.preventDefault(); registrar.mutate(); }}>
      <fieldset className="space-y-3" disabled={registrar.isPending}>
        <Field label="Ítem"><Select aria-label="Ítem" value={datos.item} onChange={cambiar("item")}>
          {solicitud.items_sesiones_extra.map((item) => <option key={item.clave} value={item.clave}>{item.nombre}</option>)}
        </Select></Field>
        <Field label="Sesiones adicionales"><Input aria-label="Sesiones adicionales" type="number" step="1" min="1"
          required value={datos.cantidad} onChange={cambiar("cantidad")} /></Field>
        {solicitud.tope && Number(datos.cantidad) > 0 && Number(solicitud.tope.autorizado) + Number(datos.cantidad) > solicitud.tope.limite &&
          <p role="status" className="rounded-md bg-badge-amber-bg p-3 text-sm text-badge-amber-fg">
            Estas sesiones superan el tope de {unidades.format(solicitud.tope.limite)} unidades. Podés registrarlas de todos modos.
          </p>}
        <Field label="Motivo"><Textarea aria-label="Motivo" required maxLength={2000}
          value={datos.motivo} onChange={cambiar("motivo")} /></Field>
      </fieldset>
      {registrar.isError && <EstadoError error={registrar.error} />}
      <Button type="submit" disabled={registrar.isPending}>Registrar sesiones</Button>
    </form>
  </Modal>;
}

function VincularEmpadronamiento({ solicitud, base, alcance }) {
  const [seleccion, setSeleccion] = useState(solicitud.empadronamiento?.id ?? "");
  const qc = useQueryClient();
  const url = `${base}/solicitudes/${solicitud.id}/empadronamiento/`;
  const opciones = useQuery({ queryKey: [...alcance, "empadronamientos", solicitud.id], queryFn: () => api.get(url), gcTime: 0 });
  const guardar = useMutation({
    mutationFn: () => api.put(url, { empadronamiento_id: seleccion }),
    onSuccess: () => qc.invalidateQueries({ queryKey: alcance }),
  });
  return <Card className="space-y-3 p-4">
    <h2 className="font-semibold">Empadronamiento en Recuperos SURGE</h2>
    {solicitud.empadronamiento?.vence && <p>Vence el {solicitud.empadronamiento.vence.split("-").reverse().join("/")}</p>}
    {opciones.isPending && <Skeleton className="h-10" />}
    {opciones.isError && <EstadoError error={opciones.error} onReintentar={opciones.refetch} />}
    {opciones.data?.length === 0 && <p className="text-sm">Todavía no hay empadronamientos aceptados para este afiliado.</p>}
    {opciones.data?.length > 0 && <form className="space-y-3" onSubmit={(evento) => { evento.preventDefault(); guardar.mutate(); }}>
      <Field label="Empadronamiento aprobado"><Select aria-label="Empadronamiento aprobado" value={seleccion}
        disabled={guardar.isPending} onChange={(evento) => setSeleccion(evento.target.value)}>
        <option value="">Seleccioná</option>
        {opciones.data.map((registro) => <option key={registro.id} value={registro.id}>
          {registro.codigo} · {registro.aprobado_en}
        </option>)}
      </Select></Field>
      {guardar.isError && <EstadoError error={guardar.error} />}
      <Button type="submit" disabled={guardar.isPending || !seleccion}>Vincular empadronamiento</Button>
    </form>}
  </Card>;
}
