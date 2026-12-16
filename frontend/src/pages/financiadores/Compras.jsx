import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { errorFinanciador } from "@/api/financiadores";
import { Badge, Button, Card, Checkbox, Field, Input, Modal, Select, Spinner } from "@/components/ui";
import { fechaHora } from "@/lib/format";
import { TIPOS_COMPRA } from "./DatosPedidoCompra";
import CotizacionCompra from "./CotizacionCompra";
import ParametrosCompras from "./ParametrosCompras";
import EntregaCompra from "./EntregaCompra";
import FacturaPagoCompra from "./FacturaPagoCompra";
import LegajoSurge from "./LegajoSurge";

const ESTADOS = {
  por_cotizar: "Por cotizar", en_aprobacion: "En aprobación", orden_emitida: "Orden emitida",
  esperando_pago: "Esperando pago anticipado", para_retirar: "Para retirar", entregado: "Entregado",
  factura_observada: "Factura observada", enviado_a_pago: "Enviado a pago", pagado: "Pagado", anulado: "Anulado",
};
const MOTIVOS = {
  desistimiento: "Desistimiento", baja_afiliado: "Baja del afiliado", fallecimiento: "Fallecimiento",
  cambio_indicacion: "Cambio de indicación", proveedor_sin_producto: "Proveedor sin producto",
};
const ACCIONES = {
  presupuesto_cargado: "Presupuesto cargado", presupuesto_elegido: "Proveedor elegido",
  gerencia_aprobo: "Gerencia aprobó la selección", gerencia_rechazo: "Gerencia rechazó la selección",
  gerencia_marcada: "Marca de Gerencia activada", gerencia_desmarcada: "Marca de Gerencia retirada",
  seleccion_retirada: "Selección retirada", orden_preparada: "Orden preparada", orden_emitida: "Orden emitida", orden_anulada: "Orden anulada",
  entrega_renovada: "Autorización de entrega renovada", entrega_emitida: "Autorización de entrega emitida",
  entrega_espera_pago: "Esperando pago anticipado", entrega_enviada: "Entrega habilitada para retiro",
  pago_anticipado_informado: "Pago anticipado informado", afiliado_avisado: "Afiliado avisado",
  remito_registrado: "Remito registrado", factura_proveedor_cargada: "Factura cargada",
  factura_nota_credito: "Nota de crédito solicitada", factura_aceptar: "Diferencia aceptada",
  factura_rechazar: "Factura rechazada", factura_enviada_a_pago: "Factura enviada a Tesorería",
  pago_proveedor_registrado: "Pago registrado", entrega_pendiente_tras_pago: "Pendiente emitir la autorización de entrega",
};
const SECCIONES = ["Pedido", "Presupuestos", "Orden", "Entrega", "Factura y pago", "Recupero", "Historial"];
const numCaso = (id) => `CC-${String(id).padStart(4, "0")}`;
const fecha = (valor) => valor?.split("-").reverse().join("/");

function AlertaCompra({ caso }) {
  const dias = caso.dias_amparo;
  if (dias != null) return <Badge tone="error">Amparo · {dias < 0 ? "Vencido" : dias === 0 ? "Vence hoy" : `Vence en ${dias} ${dias === 1 ? "día" : "días"}`}</Badge>;
  return caso.urgente ? <Badge tone="amber">Urgente</Badge> : "—";
}

function ErrorCompra({ error }) {
  return error && <p role="alert" className="rounded-md bg-badge-error-bg p-3 text-badge-error-fg">{errorFinanciador(error)}</p>;
}

export default function Compras({ organizacion, usuarioId }) {
  const ruta = `/financiadores/${organizacion.id}/compras/`;
  const scope = ["financiadores", usuarioId, organizacion.id, "compras"];
  const [filtros, setFiltros] = useState({ search: "", estado: "", tipo: "", recupero: false, page: 1 });
  const [paramsUrl, setParamsUrl] = useSearchParams();
  const idDesdeUrl = paramsUrl.get("caso");
  const [id, setId] = useState(/^\d+$/.test(idDesdeUrl || "") ? Number(idDesdeUrl) : null);
  function cerrarCaso() {
    setId(null);
    if (paramsUrl.has("caso")) {
      const params = new URLSearchParams(paramsUrl);
      params.delete("caso");
      setParamsUrl(params, { replace: true });
    }
  }
  const [configurar, setConfigurar] = useState(false);
  const [errorExportar, setErrorExportar] = useState(null);
  const cambiar = (campo, valor) => setFiltros((anteriores) => ({ ...anteriores, page: 1, [campo]: valor }));
  const params = new URLSearchParams(Object.entries(filtros).filter(([, valor]) => valor !== "" && valor !== false));
  const consulta = useQuery({ queryKey: [...scope, "bandeja", filtros], queryFn: () => api.get(`${ruta}?${params}`), gcTime: 0 });
  const filas = consulta.data?.results || [];
  async function exportarPagos() {
    setErrorExportar(null);
    try { await api.download(`${ruta}archivo-pagos/`, "pagos-proveedores.xlsx"); }
    catch (err) { setErrorExportar(err); }
  }
  return <section className="space-y-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-cifra font-bold">Bandeja de Compras</h1>
      <div className="flex flex-wrap gap-2">
        {consulta.data?.puede_exportar_pagos && <Button variant="secondary" onClick={exportarPagos}>Descargar archivo de pagos</Button>}
        {organizacion.gestiona_permisos_padron === true && <Button variant="secondary" onClick={() => setConfigurar(true)}>Parámetros de Compras</Button>}
      </div>
    </div>
    <Card className="grid items-end gap-3 p-4 sm:grid-cols-2 xl:grid-cols-4">
      <Field label="Buscar afiliado, caso u orden"><Input value={filtros.search} onChange={(e) => cambiar("search", e.target.value)} /></Field>
      <Field label="Estado"><Select value={filtros.estado} onChange={(e) => cambiar("estado", e.target.value)}>
        <option value="">Todos</option>{Object.entries(ESTADOS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </Select></Field>
      <Field label="Tipo de producto"><Select value={filtros.tipo} onChange={(e) => cambiar("tipo", e.target.value)}>
        <option value="">Todos</option>{Object.entries(TIPOS_COMPRA).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
      </Select></Field>
      <Checkbox label="Solo con recupero" checked={filtros.recupero} onChange={(e) => cambiar("recupero", e.target.checked)} />
    </Card>
    <ErrorCompra error={consulta.error || errorExportar} />
    {consulta.isLoading && <Spinner label="Cargando casos de compra…" />}
    {consulta.isSuccess && <Card className="overflow-x-auto">
      {!filas.length ? <p className="p-4 text-texto-debil">No hay casos de compra para estos filtros.</p> : <table className="w-full text-left text-sm">
        <thead><tr>{["Caso", "Alerta", "Afiliado", "Producto", "Estado", "Recupero", "Ingreso"].map((label) =>
          <th key={label} scope="col" className="px-3 py-3">{label}</th>)}</tr></thead>
        <tbody>{filas.map((c) => <tr key={c.id} className="border-t border-division">
          <td className="px-3 py-3"><Button variant="ghost" size="sm" onClick={() => setId(c.id)}>{numCaso(c.id)}</Button></td>
          <td className="px-3 py-3"><AlertaCompra caso={c} />{c.aviso_cobertura && <p className="mt-1 text-badge-amber-fg">La cobertura termina antes del retiro</p>}</td>
          <td className="px-3 py-3">{c.afiliado} · {c.numero_afiliado}</td><td className="px-3 py-3">{c.producto} × {c.cantidad}</td>
          <td className="px-3 py-3">{ESTADOS[c.estado]}{c.aviso_manual_pendiente && <p className="text-badge-amber-fg">Avisar al afiliado</p>}</td><td className="px-3 py-3">{c.con_recupero ? "Con recupero" : "Sin recupero"}</td>
          <td className="px-3 py-3">{fechaHora(c.creado)}</td>
        </tr>)}</tbody>
      </table>}
      {(consulta.data.previous || consulta.data.next) && <div className="flex items-center justify-end gap-3 p-3">
        <Button variant="secondary" size="sm" disabled={!consulta.data.previous} onClick={() => cambiar("page", filtros.page - 1)}>Anterior</Button>
        <span>Página {filtros.page}</span>
        <Button variant="secondary" size="sm" disabled={!consulta.data.next} onClick={() => cambiar("page", filtros.page + 1)}>Siguiente</Button>
      </div>}
    </Card>}
    {configurar && <ParametrosCompras ruta={`${ruta}parametros/`} scope={scope} onClose={() => setConfigurar(false)} />}
    {id && <FichaCompra ruta={`${ruta}${id}/`} scope={scope} id={id}
      seccionInicial={idDesdeUrl ? "Recupero" : "Pedido"} onClose={cerrarCaso} actualizarBandeja={consulta.refetch} />}
  </section>;
}

function FichaCompra({ ruta, scope, id, seccionInicial, onClose, actualizarBandeja }) {
  const [seccion, setSeccion] = useState(seccionInicial);
  const [anular, setAnular] = useState(false);
  const [motivo, setMotivo] = useState("");
  const [error, setError] = useState(null);
  const [guardando, setGuardando] = useState(false);
  const [marcando, setMarcando] = useState(false);
  const consulta = useQuery({ queryKey: [...scope, "detalle", id], queryFn: () => api.get(ruta), gcTime: 0 });
  const c = consulta.data;
  async function confirmar(e) {
    e.preventDefault();
    setGuardando(true);
    setError(null);
    try {
      await api.post(`${ruta}anular/`, { motivo });
      await Promise.all([consulta.refetch(), actualizarBandeja()]);
      setAnular(false);
      setSeccion("Historial");
    } catch (err) {
      setError(err);
    } finally {
      setGuardando(false);
    }
  }
  async function marcarGerencia(requiere) {
    setMarcando(true);
    setError(null);
    try {
      await api.post(`${ruta}marca-gerencia/`, { requiere_gerencia: requiere });
      await Promise.all([consulta.refetch(), actualizarBandeja()]);
    } catch (err) {
      setError(err);
    } finally {
      setMarcando(false);
    }
  }
  async function descargarOficio() {
    try { await api.download(`${ruta}oficio/`, `oficio-${numCaso(id)}.pdf`); }
    catch (err) { setError(err); }
  }
  return <Modal title={numCaso(id)} onClose={guardando ? undefined : onClose} width={790}>
    <div className="space-y-4">
      <ErrorCompra error={error || consulta.error} />
      {consulta.isLoading && <Spinner label="Cargando caso de compra…" />}
      {c && <>
        <div className="flex flex-wrap items-center gap-3"><strong>{c.producto}</strong><Badge tone="gray">{ESTADOS[c.estado]}</Badge><AlertaCompra caso={c} /></div>
        {c.aviso_cobertura && <p role="status" className="text-badge-amber-fg">La cobertura termina antes de la fecha de retiro.</p>}
        <nav aria-label="Secciones de la ficha" className="flex flex-wrap gap-2">
          {SECCIONES.map((nombre) => <Button key={nombre} size="sm" aria-pressed={seccion === nombre}
            variant={seccion === nombre ? "primary" : "secondary"} onClick={() => setSeccion(nombre)}>{nombre}</Button>)}
        </nav>
        {seccion === "Pedido" && <>
          <dl className="grid gap-3 sm:grid-cols-2">
            <div><dt>Afiliado</dt><dd>{c.afiliado} · {c.numero_afiliado}</dd></div>
            <div><dt>Autorización de origen</dt><dd>{c.autorizacion}</dd></div>
            <div><dt>Período de entrega</dt><dd>{c.periodo} · {c.cantidad} unidades</dd></div>
            <div><dt>Retiro previsto</dt><dd>{fecha(c.fecha_retiro)}</dd></div>
            <div><dt>Matrícula del prescriptor</dt><dd>{[c.matricula_numero, c.matricula_tipo, c.matricula_provincia].filter(Boolean).join(" · ")}</dd></div>
            {c.amparo_limite && <div><dt>Fecha límite del amparo</dt><dd>{fecha(c.amparo_limite)}</dd></div>}
          </dl>
          <p>Aprobación de Gerencia · {c.requiere_gerencia ? "Requerida (marca de Auditoría)" : "No requerida"}</p>
          {c.puede_marcar_gerencia && <Checkbox label="Requiere aprobación de Gerencia" checked={c.requiere_gerencia}
            disabled={marcando} onChange={(e) => marcarGerencia(e.target.checked)} />}
          {c.tiene_oficio && c.puede_descargar_oficio && <Button variant="secondary" onClick={descargarOficio}>Descargar oficio judicial</Button>}
        </>}
        {seccion === "Recupero" && <>
          <p>{c.con_recupero ? `Con recupero · ${c.resolucion_recupero}` : "Sin recupero"} · Determinado por Auditoría.</p>
          {c.con_recupero && <LegajoSurge ruta={`${ruta}surge/`} scope={[...scope, id]} />}
        </>}
        {seccion === "Historial" && <ol className="space-y-2">{c.historial.map((e) => <li key={e.id}>
          {fechaHora(e.creado)} · {e.usuario} · {e.anterior ? `${ESTADOS[e.anterior]} → ` : ""}{ESTADOS[e.nuevo]}
          {ACCIONES[e.accion] && ` · ${ACCIONES[e.accion]}`}{e.motivo && ` · ${MOTIVOS[e.motivo] || e.motivo}`}
        </li>)}</ol>}
        {["Presupuestos", "Orden"].includes(seccion) && <CotizacionCompra key={seccion} ruta={ruta} scope={[...scope, id]} seccion={seccion}
          alCambiar={() => Promise.all([consulta.refetch(), actualizarBandeja()])} />}
        {seccion === "Entrega" && <EntregaCompra ruta={ruta} scope={[...scope, id]}
          alCambiar={() => Promise.all([consulta.refetch(), actualizarBandeja()])} />}
        {seccion === "Factura y pago" && <FacturaPagoCompra ruta={ruta} scope={[...scope, id]} tipoProducto={c.tipo_producto}
          alCambiar={() => Promise.all([consulta.refetch(), actualizarBandeja()])} />}
        {!["Pedido", "Recupero", "Historial", "Presupuestos", "Orden", "Entrega", "Factura y pago"].includes(seccion) && <p className="text-texto-debil">Esta etapa todavía no está disponible.</p>}
        {c.puede_anular && (anular ? <form onSubmit={confirmar} className="space-y-3">
          <Field label="Motivo de anulación"><Select required value={motivo} disabled={guardando} onChange={(e) => setMotivo(e.target.value)}>
            <option value="">Seleccioná un motivo</option>
            {Object.entries(MOTIVOS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </Select></Field>
          <Button disabled={!motivo || guardando}>Confirmar anulación</Button>
          <Button type="button" variant="ghost" disabled={guardando} onClick={() => setAnular(false)}>Cancelar</Button>
        </form> : <Button variant="secondary" onClick={() => setAnular(true)}>Anular caso</Button>)}
      </>}
    </div>
  </Modal>;
}
