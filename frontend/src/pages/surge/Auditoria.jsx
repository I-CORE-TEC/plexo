import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";

import { api } from "@/api/client";
import { Badge, Button, Card, Field, Input, Select, Table } from "@/components/ui";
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
  const [pagina, setPagina] = useState(1);
  const [seleccion, setSeleccion] = useState(null);
  const base = `/surge/auditoria/${organizacion.id}`;
  const alcance = ["surge-auditoria", usuarioId, organizacion.id];
  const parametros = new URLSearchParams({ buscar: aplicada, estado, page: String(pagina) });
  const bandeja = useQuery({
    queryKey: [...alcance, "bandeja", aplicada, estado, pagina],
    queryFn: () => api.get(`${base}/solicitudes/?${parametros}`),
    gcTime: 0,
  });

  const columnas = [
    { key: "numero", label: "Solicitud" },
    { key: "afiliado", label: "Afiliado", render: (fila) => <><strong>{fila.afiliado}</strong><br />{fila.numero_afiliado}</> },
    { key: "prestacion", label: "Prestación" },
    { key: "estado", label: "Estado", render: (fila) => <Badge>{fila.estado_etiqueta}</Badge> },
    { key: "plazo_auditoria", label: "Plazo de auditoría", render: (fila) => mostrarFecha(fila.plazo_auditoria) },
    { key: "accion", label: "Acción", render: (fila) => <Button size="sm" variant="secondary"
      onClick={() => setSeleccion(fila.id)} aria-label={`Abrir ${fila.numero}`}>Abrir</Button> },
  ];

  if (seleccion) return <DetalleAuditoria id={seleccion} alcance={alcance} base={base} volver={() => setSeleccion(null)} />;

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

function DetalleAuditoria({ id, alcance, base, volver }) {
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
        <h1 className="text-cifra font-bold">{solicitud.numero} · {solicitud.prestacion}</h1>
        <p>{solicitud.afiliado} · {solicitud.numero_afiliado}</p>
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
      <Card className="space-y-3 p-4">
        <h2 className="font-semibold">Adjuntos</h2>
        {descargar.isError && <EstadoError error={descargar.error} />}
        {solicitud.adjuntos.length === 0 && <p className="text-sm text-texto-suave">La solicitud no tiene adjuntos.</p>}
        {solicitud.adjuntos.map((adjunto) => <div key={adjunto.id} className="flex flex-wrap items-center gap-3">
          <Button size="sm" variant="secondary" disabled={descargar.isPending}
            onClick={() => descargar.mutate(adjunto)}>Descargar {adjunto.nombre}</Button>
          {adjunto.vencimiento && <span className="text-sm">Vencimiento {adjunto.vencimiento.split("-").reverse().join("/")}</span>}
        </div>)}
      </Card>
    </>}
  </section>;
}
