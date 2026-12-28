import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/api/client";
import { Badge, Button, Card, Field, Input, Modal, Select, Table, Textarea } from "@/components/ui";
import { EstadoError, Skeleton } from "@/components/ui/estados";

const estados = {
  "": "Todas", pendiente: "Pendiente", observado: "Observada", confirmacion: "Esperando confirmación",
  apelacion: "En apelación", aceptado: "Aceptado", rechazado: "Rechazado",
};
const contadores = {
  pendientes: "Pendientes", apelaciones: "En apelación", observadas: "Observadas", vencen_hoy: "Vencen hoy",
};
const fecha = new Intl.DateTimeFormat("es-AR", { dateStyle: "short", timeZone: "America/Argentina/Buenos_Aires" });
const mostrarFecha = (valor) => fecha.format(new Date(valor));

export default function Auditoria({ organizacion, usuarioId }) {
  const [busqueda, setBusqueda] = useState("");
  const [aplicada, setAplicada] = useState("");
  const [estado, setEstado] = useState("");
  const [alerta, setAlerta] = useState("");
  const [pagina, setPagina] = useState(1);
  const [seleccion, setSeleccion] = useState(null);
  const base = `/surge/auditoria/${organizacion.id}`;
  const alcance = ["surge-auditoria", usuarioId, organizacion.id];
  const parametros = new URLSearchParams({ buscar: aplicada, estado, alerta, page: String(pagina) });
  const bandeja = useQuery({
    queryKey: [...alcance, "bandeja", aplicada, estado, alerta, pagina],
    queryFn: () => api.get(`${base}/solicitudes/?${parametros}`),
    gcTime: 0,
  });

  const columnas = [
    { key: "numero", label: "Solicitud" },
    { key: "afiliado", label: "Afiliado", render: (fila) => <><strong>{fila.afiliado}</strong><br />{fila.numero_afiliado}</> },
    { key: "prestacion", label: "Prestación" },
    { key: "estado", label: "Estado", render: (fila) => <Badge>{fila.estado_etiqueta}</Badge> },
    { key: "plazo_auditoria", label: "Plazo de auditoría", render: (fila) => mostrarFecha(fila.plazo_auditoria) },
    { key: "alertas", label: "Alertas", render: (fila) => <div className="flex flex-wrap gap-1">
      {fila.alertas?.map((aviso) => <Badge key={aviso.codigo} tone="amber">{aviso.etiqueta}</Badge>)}
    </div> },
    { key: "accion", label: "Acción", render: (fila) => <Button size="sm" variant="secondary"
      onClick={() => setSeleccion(fila.id)} aria-label={`Abrir ${fila.numero}`}>Abrir</Button> },
  ];

  if (seleccion) return <DetalleAuditoria id={seleccion} alcance={alcance} base={base} abrir={setSeleccion} volver={() => setSeleccion(null)} />;

  return <section className="space-y-4">
    <header>
      <h1 className="text-cifra font-bold">Bandeja de auditoría SURGE</h1>
      <p className="text-sm text-texto-suave">{organizacion.nombre}</p>
    </header>
    <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
      {Object.entries(contadores).map(([clave, etiqueta]) =>
        <Card key={clave} className="p-4"><p className="text-sm text-texto-suave">{etiqueta}</p>
          <p className="text-xl font-bold">{bandeja.data?.contadores?.[clave] ?? "—"}</p>
        </Card>)}
    </div>
    <form className="flex flex-wrap items-end gap-3" onSubmit={(evento) => {
      evento.preventDefault();
      setAplicada(busqueda.trim());
      setPagina(1);
    }}>
      <Field label="Buscar">
        <Input aria-label="Buscar" placeholder="Afiliado, número o prestación" value={busqueda}
          maxLength={100} onChange={(evento) => setBusqueda(evento.target.value)} />
      </Field>
      <Field label="Estado"><Select aria-label="Estado" value={estado} onChange={(evento) => {
        setEstado(evento.target.value);
        setPagina(1);
      }}>
        {Object.entries(estados).map(([valor, etiqueta]) => <option key={valor} value={valor}>{etiqueta}</option>)}
      </Select></Field>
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
    {bandeja.isPending ? <Skeleton className="h-32" /> : bandeja.isError
      ? <EstadoError error={bandeja.error} onReintentar={bandeja.refetch} />
      : <>
        <Table columns={columnas} rows={bandeja.data.results} vacio="No hay solicitudes para estos filtros." />
        <div className="flex items-center gap-3">
          <Button size="sm" variant="secondary" disabled={!bandeja.data.previous} onClick={() => setPagina(pagina - 1)}>Anterior</Button>
          <span>Página {pagina}</span>
          <Button size="sm" variant="secondary" disabled={!bandeja.data.next} onClick={() => setPagina(pagina + 1)}>Siguiente</Button>
        </div>
      </>}
  </section>;
}

function DetalleAuditoria({ id, alcance, base, abrir, volver }) {
  const qc = useQueryClient();
  const [modalExtra, setModalExtra] = useState(false);
  const detalle = useQuery({
    queryKey: [...alcance, "detalle", id], queryFn: () => api.get(`${base}/solicitudes/${id}/`), gcTime: 0,
  });
  const descargar = useMutation({
    mutationFn: (adjunto) => api.download(`${base}/adjuntos/${adjunto.id}/`, adjunto.nombre),
  });
  const solicitud = detalle.data;

  return <section className="space-y-4">
    <Button variant="secondary" onClick={volver}>Volver a la bandeja</Button>
    {detalle.isPending && <Skeleton className="h-32" />}
    {detalle.isError && <EstadoError error={detalle.error} onReintentar={detalle.refetch} />}
    {solicitud && <>
      <header className="space-y-1">
        <Badge>{solicitud.estado_etiqueta}</Badge>
        {solicitud.segunda_instancia && <Badge>Auditoría 2</Badge>}
        <h1 className="text-cifra font-bold">{solicitud.numero} · {solicitud.prestacion}</h1>
        <p>{solicitud.afiliado} · {solicitud.numero_afiliado}</p>
        {solicitud.autorizada_hasta && <p className="text-sm">Vigencia hasta {solicitud.autorizada_hasta.split("-").reverse().join("/")}</p>}
        <p className="text-sm text-texto-suave">Formulario v{solicitud.version}
          {solicitud.version_requisitos != null && ` · Requisitos del financiador v${solicitud.version_requisitos}`}
        </p>
      </header>
      <Card className="space-y-3 p-4">
        <h2 className="font-semibold">Respuestas del afiliado</h2>
        <dl className="grid gap-3 sm:grid-cols-2">{solicitud.respuestas.map((respuesta) =>
          <div key={respuesta.clave}><dt className="text-sm text-texto-suave">{respuesta.etiqueta}</dt>
            <dd className="break-words">{respuesta.valor ?? "—"}</dd></div>)}</dl>
      </Card>
      {solicitud.expedientes_vinculados?.length > 0 && <Card className="space-y-3 p-4">
        <h2 className="font-semibold">Expedientes vinculados</h2>
        {solicitud.expedientes_vinculados.map((expediente) => <div key={expediente.id} className="flex flex-wrap items-center gap-3">
          <span>{expediente.es_anterior ? "Expediente anterior" : "Pedido adicional"}</span>
          <Button size="sm" variant="secondary" onClick={() => abrir(expediente.id)}>{expediente.numero}</Button>
          <Badge>{expediente.estado_etiqueta}</Badge>
        </div>)}
      </Card>}
      {solicitud.alertas?.length > 0 && <Card className="space-y-2 p-4">
        <h2 className="font-semibold">Alertas de revisión</h2>
        <ul className="list-disc space-y-1 pl-5 text-sm">{solicitud.alertas.map((aviso) =>
          <li key={aviso.codigo}>{aviso.detalle}</li>)}</ul>
      </Card>}
      {solicitud.puede_vincular_empadronamiento && <VincularEmpadronamiento
        key={solicitud.id} solicitud={solicitud} base={base} alcance={alcance} />}
      {solicitud.items_sesiones_extra?.length > 0 && <Button variant="secondary"
        onClick={() => setModalExtra(true)}>Registrar sesiones extra</Button>}
      {modalExtra && <SesionesExtra solicitud={solicitud} base={base} cerrar={() => setModalExtra(false)}
        alGuardar={async () => { setModalExtra(false); await qc.invalidateQueries({queryKey: alcance}); }} />}
      <DecisionAuditoria key={`${solicitud.id}:${solicitud.estado}`} solicitud={solicitud} base={base}
        alGuardar={() => qc.invalidateQueries({ queryKey: alcance })} />
      <Card className="space-y-3 p-4">
        <h2 className="font-semibold">Historial</h2>
        {!solicitud.historial.length && <p className="text-sm text-texto-suave">Todavía no hay movimientos.</p>}
        {solicitud.historial.map((evento) => <div key={evento.id} className="border-t border-borde pt-2">
          <p className="font-medium">{evento.estado} · {evento.actor} · {mostrarFecha(evento.fecha)}</p>
          {evento.cantidades?.nombre_item_apelado && <p>Ítem apelado: {evento.cantidades.nombre_item_apelado}</p>}
        {evento.motivo && <p className="whitespace-pre-wrap break-words">{evento.motivo}</p>}
          {evento.adjuntos?.map((adjunto) => <Button key={adjunto.id} size="sm" variant="secondary"
            disabled={descargar.isPending} onClick={() => descargar.mutate(adjunto)}>Descargar {adjunto.nombre}</Button>)}
          {Object.entries(evento.cantidades?.campos_auditoria ?? {}).map(([nombre, valor]) =>
            <p key={nombre}>{solicitud.campos_auditoria?.find((campo) => campo.nombre === nombre)?.etiqueta || nombre.replace(/^campo_/, "")} · {valor}</p>)}
          {evento.cantidades?.extra && <p>{evento.cantidades.nombre} · {evento.cantidades.extra} sesiones extra</p>}
          {evento.cantidades?.pedido && <p>Pedido: {evento.cantidades.pedido} · Autorizado: {evento.cantidades.autorizado}</p>}
          {evento.cantidades?.items?.map((item) => <div key={item.clave} className="mt-2">
            <p className="font-medium">{item.nombre} · Pedido {item.pedido} · Autorizado {item.autorizado}</p>
            {item.motivo && <p className="whitespace-pre-wrap break-words">{item.motivo}</p>}
          </div>)}
        </div>)}
      </Card>
      {solicitud.avisos.length > 0 && <Card className="space-y-2 p-4">
        <h2 className="font-semibold">Avisos por correo</h2>
        {solicitud.avisos.map((aviso) => <p key={aviso.id}>{aviso.evento} · {aviso.estado} · {mostrarFecha(aviso.fecha)}</p>)}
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


function DecisionAuditoria({ solicitud, base, alGuardar }) {
  const [accion, setAccion] = useState(({ aceptado: "reabrir", apelacion: "autorizar" })[solicitud.estado] ?? "observar");
  const [motivo, setMotivo] = useState("");
  const [cantidad, setCantidad] = useState(solicitud.cantidad_pedida ?? "");
  const [respuestas, setRespuestas] = useState({});
  const [archivos, setArchivos] = useState({});
  const items = solicitud.items_pedidos ?? [];
  const [decisiones, setDecisiones] = useState(() => Object.fromEntries(
    items.map((item) => [item.clave, { cantidad: item.pedido, motivo: "" }]),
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
    <h2 className="font-semibold">Decisión de Auditoría Médica</h2>
    <form onSubmit={(evento) => {
      evento.preventDefault();
      decision.mutate({
        accion, motivo, ...(conCantidad ? { cantidad } : {}), ...(porItem ? { decisiones } : {}),
        ...(accion === "autorizar" ? { respuestas } : {}),
      });
    }} className="space-y-3">
      <Field label="Acción">
        <Select aria-label="Acción" value={accion} onChange={(evento) => setAccion(evento.target.value)} disabled={decision.isPending}>
          {solicitud.estado === "aceptado" ? <option value="reabrir">Reabrir expediente</option> : <>
            {solicitud.estado === "pendiente" && <option value="observar">Observar</option>}
            <option value="autorizar">Autorizar</option><option value="rechazar">Rechazar</option>
          </>}
        </Select>
      </Field>
      {conCantidad && <Field label={`Cantidad autorizada de ${solicitud.cantidad_pedida} pedidas`}>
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
          {campo.tipo === "archivo"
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
      <Field label={accion === "observar" ? "Mensaje para el afiliado" : "Motivo"}>
        <Textarea aria-label="Motivo de la decisión" value={motivo} required={accion !== "autorizar" || parcial}
          maxLength={2000} onChange={(evento) => setMotivo(evento.target.value)} disabled={decision.isPending} />
      </Field>
      {decision.isError && <EstadoError error={decision.error} />}
      <Button type="submit" disabled={decision.isPending}>{decision.isPending ? "Guardando…" : "Registrar decisión"}</Button>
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
