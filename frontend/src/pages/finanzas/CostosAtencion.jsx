import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import { POR_PAGINA, query, useLista } from "@/api/queries";
import { importeARS, opcionesFinanzas } from "@/api/finanzas";
import { Ayuda, Badge, Button, Card, Checkbox, Field, Input, Modal, Select, Spinner, Textarea } from "@/components/ui";
import { DataTable, useTablaUrl } from "@/components/ui/tabla";
import { EstadoError, EstadoVacio } from "@/components/ui/estados";
import { fechaHora } from "@/lib/format";
import { AyudaFinanzas } from "./ControlesFinanzas";
import CostoConocido from "./CostoConocido";
import { DecisionAprobacion, EstadoAprobacion, TrazaAprobacion } from "./AprobacionFinanzas";

function ordenarValoresPorVigencia(valores, ahora = Date.now()) {
  // El costeo elige el intervalo que contiene el instante, por inicio e id
  // descendentes. Un sucesor futuro no invalida el valor que corresponde hoy.
  const porFecha = [...valores].sort((a, b) => Date.parse(b.vigente_desde) - Date.parse(a.vigente_desde) || b.id - a.id);
  const vigente = porFecha.find((v) => Date.parse(v.vigente_desde) <= ahora && (!v.vigente_hasta || Date.parse(v.vigente_hasta) > ahora));
  const prioridad = { vigente: 0, programado: 1, historico: 2 };
  return porFecha.map((valor) => ({ valor, estado: valor.id === vigente?.id ? "vigente" : Date.parse(valor.vigente_desde) > ahora ? "programado" : "historico" }))
    .sort((a, b) => prioridad[a.estado] - prioridad[b.estado]);
}

function fechaHoraLocalActual() {
  const ahora = new Date();
  const dos = (numero) => String(numero).padStart(2, "0");
  return `${ahora.getFullYear()}-${dos(ahora.getMonth() + 1)}-${dos(ahora.getDate())}T${dos(ahora.getHours())}:${dos(ahora.getMinutes())}`;
}

// Los importes provienen del servidor. No se infiere un total hospitalario ni
// se mezclan cargos, pagos y atribuciones con el costo directo.
export default function CostosAtencion({ institucion, permisos, mes, area, areas, onGasto }) {
  const tabla = useTablaUrl("costos", { tamanoInicial: POR_PAGINA });
  const [caso, setCaso] = useState("");
  const [detalle, setDetalle] = useState(null);
  const [resumen, setResumen] = useState(null);
  const casoInvalido = Boolean(caso) && !/^[1-9]\d*$/.test(caso);
  const filtros = { institucion: institucion.id, periodo_economico: `${mes}-01`, caso: caso || undefined,
    ...(area === "null" ? { area_sin_asignar: true } : { area: area || undefined }),
    page: tabla.pagina, pageSize: tabla.tamano, ordering: tabla.orden || "-ocurrida_en,-id" };
  const consulta = useLista("hechos-costo", filtros, { queryKey: ["finanzas", permisos.usuarioId, institucion.id, "costos", filtros], placeholderData: undefined, gcTime: 0, refetchInterval: 3000 });
  const detalleActual = consulta.filas.find((r) => r.id === detalle?.id);
  useEffect(() => {
    if (detalle && (!detalleActual || consulta.error)) setDetalle(null);
  }, [detalle, detalleActual, consulta.error]);
  useEffect(() => { setDetalle(null); }, [mes, area, tabla.pagina]);
  const nombreArea = (id) => areas.find((a) => a.id === id)?.nombre || (id == null ? "Institucional — sin área asignada" : "Área no disponible");
  return <section className="space-y-4" aria-label="Costos por atención">
    <DataTable adaptable columnas={[
      { key: "id", label: "Atención", orden: "id", render: (r) => <div><strong>Registro #{r.id}</strong>{r.caso ? <Link className="block text-sm text-accent underline underline-offset-2" to={`/casos/${r.caso}`}>Caso #{r.caso}</Link> : <p className="text-sm text-texto-debil">Sin caso disponible</p>}</div> },
      { key: "ocurrida_en", label: "Fecha de atención", orden: "ocurrida_en", render: (r) => fechaHora(r.ocurrida_en) },
      { key: "area", label: "Área", render: (r) => nombreArea(r.area) },
      { key: "total_conocido", label: "Costo directo conocido", render: (r) => <span className="font-mono">{importeARS(r.total_conocido)}</span> },
      { key: "total_compartido_conocido", label: "Gasto compartido asignado", render: (r) => <span className="font-mono">{r.reparto_actualizando ? "Actualizando reparto" : importeARS(r.total_compartido_conocido)}</span> },
      { key: "estado_costo", label: "Alcance", render: (r) => <Badge tone={r.total_directo_es_completo ? "info" : "amber"}>{r.total_directo_es_completo ? "Directos completos" : "Directos pendientes"}</Badge> },
      { key: "detalle", label: "Detalle", render: (r) => <Button variant="ghost" size="sm" onClick={() => setDetalle(r)}>Ver composición</Button> },
    ]} filas={consulta.filas} total={consulta.total} paginas={consulta.paginas} tabla={tabla} mantenerEncabezados
      estado={{ cargando: consulta.isLoading, refrescando: consulta.refrescando, error: consulta.error, reintentar: consulta.refetch }}
      barra={<><Field label="Número de caso" estable error={casoInvalido ? "Ingresá un número entero, mayor que cero." : undefined}><Input type="number" min="1" value={caso} onChange={(e) => { setCaso(e.target.value); setDetalle(null); tabla.irA(1); }} placeholder="Todos los casos" /></Field>{caso && !casoInvalido && <Button variant="secondary" size="sm" className="h-auto min-h-9 py-1.5" onClick={() => setResumen({ objetivo: { caso } })}>Ver costo de todo el caso</Button>}<AyudaFinanzas titulo="Qué costo muestra cada atención"><p>Directo conocido incluye los componentes configurados y sus ajustes. Compartido es la parte de gastos aprobados atribuida a esta atención, no un gasto adicional.</p><p>Esta lista es sólo de atenciones completadas. Los consumos de farmacia (precio promedio ponderado), estudios y traslados se ven por fuente en el Resumen, bloque «Costo conocido por fuente».</p><p>“Directos completos” sólo confirma esos componentes. No significa costo total del paciente ni del hospital. No se muestran historias clínicas ni cobros.</p><p>Quienes pueden corregir costos registran un ajuste (importe y motivo) desde “Ver composición”, en cada componente. Un ajuste no modifica el importe original.</p></AyudaFinanzas></>}
      vacio={{ titulo: "Sin atenciones financieras visibles para estos filtros", detalle: "Las atenciones aparecen al completarse en el flujo clínico. Revisá el mes, el área y tus permisos." }} />
    {detalleActual && !consulta.error && <DetalleCosto fila={detalleActual} permisos={permisos} nombreArea={nombreArea(detalleActual.area)} onGasto={onGasto ? (id) => { setDetalle(null); onGasto(id); } : undefined} onResumen={(objetivo) => { setDetalle(null); setResumen({ objetivo, origen: detalleActual }); }} onClose={() => setDetalle(null)} />}
    {resumen && <CostoConocido objetivo={resumen.objetivo} institucion={institucion} permisos={permisos} onClose={() => setResumen(null)}
      onVolver={resumen.origen ? () => { setDetalle(resumen.origen); setResumen(null); } : undefined} />}
  </section>;
}

function DetalleCosto({ fila, permisos, nombreArea, onGasto, onResumen, onClose }) {
  const qc = useQueryClient();
  const [decision, setDecision] = useState(null);
  const [ajuste, setAjuste] = useState(null);
  const puedeAprobar = (ajuste) => !permisos.isFetching && ajuste.area !== undefined
    && typeof ajuste.sensible === "boolean"
    && permisos.permite("aprobar_costos", ajuste.area, ajuste.sensible);
  async function guardado() {
    await qc.invalidateQueries({ queryKey: ["finanzas", permisos.usuarioId, fila.institucion] });
    setDecision(null);
  }
  function decidir(ajuste, rechazar) {
    setDecision({ titulo: `${rechazar ? "Rechazar" : "Aprobar"} ajuste de costo #${ajuste.id}`, rechazar,
      url: `/ajustes-costo/${ajuste.id}/${rechazar ? "rechazar" : "aprobar"}/`,
    });
  }
  const puedeCorregir = !permisos.isFetching && permisos.permite("corregir_costos", fila.area, true);
  const hayFaltanteSnapshot = fila.faltantes.some((f) => f.motivo === "snapshot_incompleto");
  async function ajustado() {
    await qc.invalidateQueries({ queryKey: ["finanzas", permisos.usuarioId, fila.institucion] });
    setAjuste(null);
  }
  if (ajuste && puedeCorregir) return <Modal title={`Costo de atención · Caso #${fila.caso}`} width={560}>
    <FormularioAjuste key={ajuste.tipo} {...ajuste} fila={fila} onVolver={() => setAjuste(null)} onGuardado={ajustado} />
  </Modal>;
  if (decision) return <Modal title={`Costo de atención · Caso #${fila.caso}`} width={560}>
    <DecisionAprobacion key={decision.url} {...decision} onClose={() => setDecision(null)} onGuardado={guardado} />
  </Modal>;
  return <Modal title={`Costo de atención · Caso #${fila.caso}`} onClose={onClose} width={780} footer={<Button variant="secondary" onClick={onClose}>Cerrar detalle</Button>}><div className="space-y-6">
    <div className="flex flex-wrap items-start justify-between gap-3"><div><p className="font-semibold">{nombreArea}</p><p className="mt-1 text-sm text-texto-debil">Atención · {fechaHora(fila.ocurrida_en)}</p></div><Badge tone={fila.total_directo_es_completo ? "green" : "amber"}>{fila.total_directo_es_completo ? "Directos completos" : "Faltan costos directos"}</Badge></div>
    <div className="flex flex-wrap gap-2">{fila.caso && <Button size="sm" variant="secondary" onClick={() => onResumen({ caso: fila.caso })}>Ver costo de todo el caso</Button>}{fila.ciudadano && <Button size="sm" variant="secondary" onClick={() => onResumen({ ciudadano: fila.ciudadano })}>Ver costo de todo el paciente</Button>}</div>
    <section aria-label="Importes conocidos de la atención" className="grid gap-4 rounded-md bg-superficie-2 p-4 sm:grid-cols-2">
      <div><div className="flex items-center gap-1.5"><p className="text-sm text-texto-debil">Directo conocido</p><Ayuda>Incluye sólo ajustes aprobados de componentes.</Ayuda></div><p className="mt-1 break-all text-cifra font-semibold tabular-nums">{importeARS(fila.total_conocido)}</p></div>
      <div><div className="flex items-center gap-1.5"><p className="text-sm text-texto-debil">Compartido conocido</p><Ayuda>Parte de gastos aprobados atribuida aquí.</Ayuda></div><p className="mt-1 break-all text-cifra font-semibold tabular-nums">{fila.reparto_actualizando ? "Actualizando reparto" : importeARS(fila.total_compartido_conocido)}</p></div>
    </section>
    <section className="space-y-3"><h3 className="font-semibold">Componentes directos</h3>
      {!fila.imputaciones.length ? <p className="text-sm text-texto-debil">Todavía no hay componentes imputados. No equivale a costo cero.</p> : fila.imputaciones.map((i) => <div key={i.componente} className="border-b border-division pb-3"><div className="flex flex-wrap items-start justify-between gap-3"><div><strong>{i.componente_nombre}</strong><p className="mt-1 text-sm text-texto-debil">Una vez por atención · Importe original</p></div><span className="tabular-nums">{importeARS(i.importe)}</span></div>{puedeCorregir && i.id != null && <div className="mt-2"><Button size="sm" variant="secondary" aria-label={`Registrar ajuste de ${i.componente_nombre}`} onClick={() => setAjuste({ tipo: "ajuste", imputacion: i })}>Registrar ajuste</Button></div>}{i.ajustes.length > 0 && <ul className="mt-3 space-y-3 border-l-2 border-division pl-3">{i.ajustes.map((a) => <li key={a.id} className="space-y-2 text-sm"><div className="flex flex-wrap justify-between gap-2"><span>Ajuste · {a.motivo}</span><span className="tabular-nums">{importeARS(a.importe)}</span></div><EstadoAprobacion fila={a} /><TrazaAprobacion fila={a} />{a.estado === "pendiente_aprobacion" && puedeAprobar(a) && <div className="flex flex-wrap gap-2"><Button size="sm" variant="secondary" onClick={() => decidir(a, false)}>Aprobar ajuste de costo</Button><Button size="sm" variant="ghost" onClick={() => decidir(a, true)}>Rechazar ajuste de costo</Button></div>}</li>)}</ul>}</div>)}
    </section>
    <section className="space-y-3"><h3 className="font-semibold">Gastos compartidos atribuidos</h3>
      {fila.reparto_actualizando ? <p role="status" className="border-l-2 border-badge-amber-fg pl-3 text-sm">Actualizando reparto. Las atribuciones anteriores no se presentan como vigentes.</p> : <>{!fila.repartos_compartidos.length ? <p className="text-sm text-texto-debil">Sin atribuciones visibles. Esto no garantiza que no haya gastos pendientes.</p> : fila.repartos_compartidos.map((r) => <div key={r.reparto} className="flex flex-wrap justify-between gap-3 border-b border-division pb-3"><div>{onGasto ? <button className="font-medium text-accent underline underline-offset-2" onClick={() => onGasto(r.gasto)}>{r.concepto} · Gasto #{r.gasto}</button> : <strong>{r.concepto}</strong>}<p className="mt-1 text-sm text-texto-debil">Mes {r.periodo_economico.slice(0, 7)} · Reparto versión {r.version}</p></div><span className="tabular-nums">{importeARS(r.importe)}</span></div>)}</>}
    </section>
    <section className="border-t border-division pt-4"><div className="mb-3 flex items-center justify-between gap-2"><h3 className="font-semibold">Alcance y pendientes</h3><AyudaFinanzas titulo="Qué significa costo conocido"><p>{fila.limite}</p><p>Estos importes no son aranceles ni dinero cobrado. Directos completos sólo confirma los componentes configurados; no significa costo total del paciente ni del hospital.</p></AyudaFinanzas></div><ul className="list-disc space-y-1 pl-5 text-sm">{fila.faltantes.map((f, n) => <li key={`${f.motivo}:${n}`}>{f.motivo_display}{f.componente_nombre || f.componente_codigo ? ` · ${f.componente_nombre || f.componente_codigo}` : ""}</li>)}</ul>{puedeCorregir && hayFaltanteSnapshot && <div className="mt-3"><Button size="sm" variant="secondary" onClick={() => setAjuste({ tipo: "snapshot" })}>Corregir snapshot de componentes</Button></div>}<p className="mt-4 text-sm text-texto-debil">Última revisión · {fila.actualizado_en ? fechaHora(fila.actualizado_en) : "Pendiente"}</p></section>
  </div></Modal>;
}

export function ConfiguracionCostos({ institucion, permisos, onClose }) {
  const qc = useQueryClient();
  const [seleccion, setSeleccion] = useState("");
  const [componente, setComponente] = useState(null);
  const [form, setForm] = useState(null);
  const opciones = (recurso, filtros = {}) => ({ queryKey: ["finanzas", permisos.usuarioId, institucion.id, "config-costos", recurso, filtros], queryFn: () => opcionesFinanzas(recurso, institucion.id, filtros), gcTime: 0 });
  const prestaciones = useQuery(opciones("prestaciones-costo"));
  const atenciones = useQuery({ queryKey: ["finanzas", permisos.usuarioId, institucion.id, "atenciones-disponibles"], queryFn: () => api.get(`/prestaciones-costo/atenciones-disponibles/${query({ institucion: institucion.id })}`), gcTime: 0 });
  const componentes = useQuery({ ...opciones("componentes-costo", { prestacion: seleccion }), enabled: Boolean(seleccion) });
  const valores = useQuery({ ...opciones("valores-componentes", { componente: componente?.id }), enabled: Boolean(componente) });
  const puedePendientes = permisos.permite("configurar_componentes", null);
  const pendientes = useQuery({ queryKey: ["finanzas", permisos.usuarioId, institucion.id, "config-costos", "pendientes-valor"], queryFn: () => api.get(`/componentes-costo/pendientes-valor/${query({ institucion: institucion.id })}`), enabled: puedePendientes, gcTime: 0 });
  const pendientesValor = pendientes.data || [];
  const cargarValor = (p) => { setSeleccion(String(p.prestacion)); setComponente({ id: p.componente, nombre: p.componente_nombre, sensible: Boolean(p.sensible), activo: true, prestacion: p.prestacion }); };
  const valoresOrdenados = ordenarValoresPorVigencia(valores.data || []);
  const prestacion = prestaciones.data?.find((p) => String(p.id) === seleccion);
  const puedeConfigurar = !permisos.isFetching && permisos.permite("configurar_componentes", null);
  // Reactivar una atención cuyo nodo ya tiene otra configuración activa
  // sumaría dos veces sus componentes en cada atención nueva.
  const nodoOcupado = Boolean(prestacion && !prestacion.activo
    && prestaciones.data?.some((p) => p.id !== prestacion.id && p.activo && p.nodo === prestacion.nodo));
  const error = prestaciones.error || atenciones.error || componentes.error || valores.error;
  const refrescar = () => qc.invalidateQueries({ queryKey: ["finanzas", permisos.usuarioId, institucion.id] });
  const terminar = async (resultado, tipo) => {
    if (tipo === "prestacion") { setSeleccion(String(resultado.id)); setComponente(null); }
    if (tipo === "componente") setComponente(resultado);
    setForm(null);
    await refrescar();
  };
  return <Modal title="Configurar costos por atención" ayuda="Configurá qué se cuenta una vez al completar cada atención. No crea cargos ni pagos y no reescribe los costos históricos." onClose={form ? undefined : onClose} width={840}>
    {form ? <FormularioCosto key={`${form.tipo}:${form.fila?.id || "nuevo"}`} {...form} institucion={institucion} permisos={permisos} prestacion={prestacion} componente={componente} atenciones={atenciones.data || []} prestaciones={prestaciones.data || []} onClose={() => { setForm(null); refrescar(); }} onGuardado={terminar} /> : <div className="space-y-4">
      {error && <EstadoError error={error} onReintentar={refrescar} titulo="No se pudo consultar la configuración de costos" />}
      {prestaciones.isLoading || atenciones.isLoading ? <Spinner label="Consultando atenciones y costos configurados…" /> : <>
        <div className="flex flex-wrap items-end gap-3"><div className="min-w-[240px] flex-1"><Field label="Atención configurada"><Select value={seleccion} onChange={(e) => { setSeleccion(e.target.value); setComponente(null); }}><option value="">Elegí una atención</option>{prestaciones.data?.map((p) => <option key={p.id} value={p.id}>{p.nombre}{p.activo ? "" : " · Inactiva"}</option>)}</Select></Field></div><Button disabled={Boolean(error)} onClick={() => setForm({ tipo: "prestacion" })}>Configurar otra atención</Button></div>
        {pendientesValor.length > 0 && <section aria-labelledby="pendientes-config-titulo" className="space-y-2 rounded-md border border-badge-amber-fg/30 bg-badge-amber-bg p-3"><h3 id="pendientes-config-titulo" className="font-semibold">Pendientes de configuración</h3><ul className="space-y-2">{pendientesValor.map((p) => <li key={p.componente} className="flex flex-wrap items-center justify-between gap-2 text-sm"><div className="min-w-0"><strong>{p.componente_nombre} · {p.prestacion_nombre}</strong><p>{p.atenciones} {p.atenciones === 1 ? "atención sin valor vigente" : "atenciones sin valor vigente"}</p></div><Button size="sm" variant="secondary" aria-label={`Cargar valor de ${p.componente_nombre}`} onClick={() => cargarValor(p)}>Cargar valor</Button></li>)}</ul></section>}
        {!prestacion ? <EstadoVacio titulo="Empezá por una atención publicada" detalle="Luego agregá sus componentes (por ejemplo, materiales) y el valor con su vigencia. Cada paso se guarda explícitamente." /> : <>
          <div className="flex flex-wrap items-center justify-between gap-3"><h3 className="font-semibold">Componentes de {prestacion.nombre}</h3><div className="flex flex-wrap items-center gap-2">{prestacion.activo ? <><Button variant="secondary" disabled={Boolean(error)} onClick={() => setForm({ tipo: "componente" })}>Agregar componente</Button>{puedeConfigurar && <Button variant="ghost" disabled={Boolean(error)} onClick={() => setForm({ tipo: "estado", objetivo: "prestacion", fila: prestacion })}>Dar de baja la atención</Button>}</> : <><Badge tone="gray">Inactiva: sólo historial</Badge>{puedeConfigurar && <Button variant="ghost" disabled={Boolean(error) || nodoOcupado} onClick={() => setForm({ tipo: "estado", objetivo: "prestacion", fila: prestacion })}>Reactivar la atención</Button>}</>}</div></div>
          {nodoOcupado && <p className="text-sm text-texto-debil">Otra configuración activa ya usa esta atención del flujo. Dala de baja antes de reactivar esta, así los componentes no se cuentan dos veces.</p>}
          {componentes.isLoading ? <Spinner label="Consultando componentes…" /> : !componentes.data?.length ? <p className="text-md text-texto-debil">Todavía no tiene componentes. La atención no tendrá un costo directo completo hasta configurarlos y darles un valor.</p> : <div className="flex flex-wrap gap-2">{componentes.data.map((c) => <Button key={c.id} variant={componente?.id === c.id ? "secondary" : "ghost"} onClick={() => setComponente(c)}>{c.nombre}{c.sensible ? " · Sensible" : ""}{c.activo ? "" : " · Inactivo"}</Button>)}</div>}
          {componente && <Card className="space-y-3 p-4"><div className="flex flex-wrap items-center justify-between gap-2"><div className="flex flex-wrap items-center gap-2"><h3 className="font-semibold">Valores y vigencias · {componente.nombre}</h3>{!componente.activo && <Badge tone="gray">Componente inactivo</Badge>}</div>{prestacion.activo && permisos.permite("configurar_componentes", null, componente.sensible) && <div className="flex flex-wrap gap-2"><Button size="sm" variant="secondary" disabled={valores.isFetching || Boolean(error)} onClick={() => setForm({ tipo: "valor" })}>Agregar intervalo de valor</Button><Button size="sm" variant="ghost" disabled={Boolean(error)} onClick={() => setForm({ tipo: "estado", objetivo: "componente", fila: componente })}>{componente.activo ? "Dar de baja el componente" : "Reactivar el componente"}</Button></div>}</div>
            {!componente.activo && <p className="text-sm text-texto-debil">Las atenciones nuevas no lo incluyen. Podés seguir cargando valores para las atenciones que ya lo tenían.</p>}
            {valores.isLoading ? <Spinner label="Consultando valores…" /> : !valores.data?.length ? <p className="text-md text-texto-debil">Falta el valor de este componente. Agregalo antes de registrar las atenciones de prueba.</p> : <ul aria-label="Valores del componente" className="space-y-3">{valoresOrdenados.map(({ valor: v, estado }) => {
              const reemplazado = valores.data.some((otro) => otro.reemplaza === v.id);
              const etiqueta = { vigente: ["Vigente hoy", "green"], programado: ["Programado", "info"], historico: ["Histórico", "gray"] }[estado];
              return <li key={v.id} className={`flex flex-wrap justify-between gap-3 border-t border-division pt-3 ${estado === "historico" ? "text-texto-debil" : ""}`}><div className="space-y-1"><div className="flex flex-wrap items-center gap-2"><strong className="font-mono">{importeARS(v.importe)}</strong><Badge tone={etiqueta[1]}>{etiqueta[0]}</Badge></div><p className="text-sm text-texto-debil">Desde {fechaHora(v.vigente_desde)} · Hasta {v.vigente_hasta ? fechaHora(v.vigente_hasta) : "sin fin"}{reemplazado ? " · Tiene sucesor; este registro se conserva" : ""}</p>{v.fuente && <p className="text-sm">Referencia: {v.fuente}</p>}{v.motivo_correccion && <p className="text-sm">Motivo: {v.motivo_correccion}</p>}{v.motivo_importe_cero && <p className="text-sm">Motivo del valor cero: {v.motivo_importe_cero}</p>}</div>{prestacion.activo && !reemplazado && <div className="flex flex-wrap items-start gap-2">{permisos.permite("configurar_componentes", null, componente.sensible) && <Button size="sm" variant="ghost" onClick={() => setForm({ tipo: "valor", fila: v })}>Cambiar valor desde otra fecha</Button>}{permisos.permite("corregir_costos", null, componente.sensible) && <Button size="sm" variant="ghost" aria-label={`Corregir importe de ${importeARS(v.importe)} desde ${fechaHora(v.vigente_desde)}`} onClick={() => setForm({ tipo: "correccion", fila: v })}>Corregir importe</Button>}</div>}</li>;
            })}</ul>}
          </Card>}
        </>}
      </>}
      <AyudaFinanzas titulo="Vigencias e historia del costo"><p>La atención guarda los componentes configurados al completarse. Agregar componentes después no completa silenciosamente esas atenciones anteriores.</p><p>Un valor de $0 requiere un motivo documentado (por ejemplo, insumo donado). Los componentes sin valor vigente se listan en “Pendientes de configuración”.</p><p>Un nuevo valor se aplica según su fecha de inicio y conserva el anterior. Cambiar la configuración no modifica por sí solo las imputaciones históricas. Si publicás otra versión del flujo, revisá la configuración de sus nuevas atenciones.</p><p>“Corregir importe” reemplaza un importe mal cargado en el mismo intervalo, con motivo, y conserva el registro anterior. Las atenciones ya costeadas mantienen su importe: para cambiarlas, registrá un ajuste desde “Ver composición”.</p><p>Dar de baja una atención o un componente no borra nada: deja de aplicarse a las atenciones nuevas y queda en el historial. Se puede reactivar.</p></AyudaFinanzas>
    </div>}
  </Modal>;
}

function FormularioCosto({ tipo, objetivo, fila, institucion, permisos, prestacion, componente, atenciones, prestaciones, onClose, onGuardado }) {
  const bloqueo = useRef(false);
  const [guardando, setGuardando] = useState(false);
  const [incierto, setIncierto] = useState(false);
  const [error, setError] = useState("");
  const [datos, setDatos] = useState(() => ({ nombre: "", codigo: "", nodo: "", sensible: false, importe: String(fila?.importe ?? ""), desde: tipo === "valor" ? fechaHoraLocalActual() : "", hasta: "", fuente: "", motivo: "", motivoCero: "" }));
  const set = (key, value) => setDatos((prev) => ({ ...prev, [key]: value }));
  const importeNormal = datos.importe.trim().replace(",", ".");
  const conImporte = tipo === "valor" || tipo === "correccion";
  const esCero = conImporte && /^\d+(\.\d+)?$/.test(importeNormal) && Number(importeNormal) === 0;
  const baja = tipo === "estado" && fila.activo;
  const sujeto = tipo === "estado" && (objetivo === "prestacion" ? "la atención" : "el componente");
  const titulos = { prestacion: "1. Vincular la atención publicada", componente: "2. Agregar un componente de costo", valor: "3. Definir valor y vigencia",
    correccion: "Corregir importe registrado", estado: `${baja ? "Dar de baja" : "Reactivar"} ${sujeto} · ${fila?.nombre}` };
  async function guardar(event) {
    event.preventDefault();
    if (bloqueo.current || incierto) return;
    setError("");
    if (tipo === "valor" && (datos.hasta && datos.hasta <= datos.desde)) { setError("La fecha final debe ser posterior al inicio."); return; }
    if (tipo === "valor" && fila && new Date(datos.desde) <= new Date(fila.vigente_desde)) { setError("El nuevo valor debe empezar después del anterior. Para corregir el importe de ese mismo intervalo se usa “Corregir importe”, que requiere permiso de corrección de costos."); return; }
    if (tipo === "correccion" && Number(importeNormal) === Number(fila.importe)) { setError("El importe corregido es igual al registrado. Si el valor cambia desde otra fecha, usá “Cambiar valor desde otra fecha”."); return; }
    if (esCero && !datos.motivoCero.trim()) { setError("Un valor de $0 requiere un motivo documentado (por ejemplo, insumo donado o provisto por un programa)."); return; }
    bloqueo.current = true; setGuardando(true);
    try {
      let resultado;
      const codigo = datos.codigo.trim();
      if (tipo === "prestacion") resultado = await api.post("/prestaciones-costo/", { institucion: institucion.id, nodo: Number(datos.nodo), ...(codigo ? { codigo } : {}), nombre: datos.nombre.trim(), activo: true });
      if (tipo === "componente") resultado = await api.post("/componentes-costo/", { prestacion: prestacion.id, ...(codigo ? { codigo } : {}), nombre: datos.nombre.trim(), fuente: "atencion_directa", unidad: "atencion", base_calculo: "por_atencion", activo: true, sensible: datos.sensible, orden: 0 });
      if (tipo === "estado") resultado = await api.patch(`/${objetivo === "prestacion" ? "prestaciones-costo" : "componentes-costo"}/${fila.id}/`, { activo: !fila.activo });
      // La corrección conserva exactamente la vigencia del valor corregido:
      // se reenvían las fechas del servidor sin pasar por la hora local.
      if (tipo === "correccion") resultado = await api.post("/valores-componentes/", { componente: componente.id, importe: importeNormal, moneda: "ARS", vigente_desde: fila.vigente_desde, vigente_hasta: fila.vigente_hasta ?? null, fuente: datos.fuente.trim(), reemplaza: fila.id, motivo_correccion: datos.motivo.trim(), ...(esCero ? { motivo_importe_cero: datos.motivoCero.trim() } : {}) });
      if (tipo === "valor") resultado = await api.post("/valores-componentes/", { componente: componente.id, importe: datos.importe.replace(",", "."), moneda: "ARS", vigente_desde: new Date(datos.desde).toISOString(), vigente_hasta: datos.hasta ? new Date(datos.hasta).toISOString() : null, fuente: datos.fuente.trim(), ...(esCero ? { motivo_importe_cero: datos.motivoCero.trim() } : {}), ...(fila ? { reemplaza: fila.id, motivo_correccion: datos.motivo.trim() } : {}) });
      await onGuardado(resultado, tipo === "estado" ? objetivo : tipo);
    } catch (err) {
      const noConfirmado = !err.status || err.status >= 500;
      setIncierto(noConfirmado);
      setError(noConfirmado ? "No se pudo confirmar el guardado. Volvé a consultar la configuración antes de repetir la operación." : typeof err.data === "object" ? Object.values(err.data || {}).flat().join(" · ") : err.message);
    } finally { bloqueo.current = false; setGuardando(false); }
  }
  return <form onSubmit={guardar} className="space-y-4"><h3 className="text-lg font-semibold">{titulos[tipo]}</h3>
    <fieldset disabled={guardando || incierto} className="space-y-4">
      {tipo === "prestacion" && <Field label="Atención del flujo publicado"><Select required value={datos.nodo} onChange={(e) => { set("nodo", e.target.value); const nodo = atenciones.find((n) => String(n.id) === e.target.value); if (nodo) set("nombre", nodo.titulo); }}><option value="">Elegí la atención</option>{atenciones.filter((n) => !prestaciones.some((p) => p.activo && p.nodo === n.id)).map((n) => <option key={n.id} value={n.id}>{n.flujo_nombre} · {n.titulo} · {n.area_nombre || "Institucional"} · Versión {n.version_numero}</option>)}</Select></Field>}
      {(tipo === "prestacion" || tipo === "componente") && <><Field label="Nombre"><Input required maxLength={160} value={datos.nombre} onChange={(e) => set("nombre", e.target.value)} /></Field><details className="border-t border-division pt-3"><summary className="cursor-pointer text-sm font-medium">Opciones avanzadas</summary><div className="mt-3"><Field label="Código de referencia (opcional)" ayuda="Si lo dejás vacío, el sistema genera un código interno. Completalo sólo si usás una referencia propia."><Input maxLength={60} value={datos.codigo} onChange={(e) => set("codigo", e.target.value)} /></Field></div></details></>}
      {tipo === "componente" && <><p className="text-md">Se imputa una vez por cada atención completada de {prestacion.nombre}.</p>{permisos.permite("configurar_componentes", null, true) && <Checkbox label="Componente con información sensible" checked={datos.sensible} onChange={(e) => set("sensible", e.target.checked)} />}</>}
      {tipo === "valor" && <><p className="font-semibold">{componente.nombre} · {prestacion.nombre}</p>{fila && <p className="text-md text-texto-debil">Valor anterior: {importeARS(fila.importe)} desde {fechaHora(fila.vigente_desde)}. Se conserva en el historial.</p>}<Field label="Importe por atención en ARS"><Input required inputMode="decimal" pattern="[0-9]+([.,][0-9]{1,2})?" value={datos.importe} onChange={(e) => set("importe", e.target.value)} /></Field>{esCero && <Field label="Motivo del valor cero" ayuda="Obligatorio cuando el importe es $0. Explicá por qué no tiene costo, por ejemplo: insumo donado."><Textarea aria-required="true" maxLength={255} value={datos.motivoCero} onChange={(e) => set("motivoCero", e.target.value)} /></Field>}<Field label="Vigente desde" ayuda="Fecha y hora local. Elegí un inicio anterior a las nuevas atenciones que deben usar este valor."><Input type="datetime-local" required value={datos.desde} onChange={(e) => set("desde", e.target.value)} /></Field><Field label="Vigente hasta (opcional)" ayuda="Fin exclusivo. Vacío significa sin fin."><Input type="datetime-local" value={datos.hasta} onChange={(e) => set("hasta", e.target.value)} /></Field><Field label="Fuente o referencia del valor"><Input maxLength={255} value={datos.fuente} onChange={(e) => set("fuente", e.target.value)} /></Field>{fila && <Field label="Motivo del cambio"><Textarea required maxLength={255} value={datos.motivo} onChange={(e) => set("motivo", e.target.value)} /></Field>}<p className="text-md text-texto-debil">Se agregará {importeARS(datos.importe.replace(",", "."))} como componente directo de cada atención elegible. No genera un pago ni cambia silenciosamente costos históricos.</p></>}
      {tipo === "correccion" && <><p className="font-semibold">{componente.nombre} · {prestacion.nombre}</p><p className="text-md text-texto-debil">Importe registrado: {importeARS(fila.importe)} · Desde {fechaHora(fila.vigente_desde)} · Hasta {fila.vigente_hasta ? fechaHora(fila.vigente_hasta) : "sin fin"}. La vigencia no cambia.</p><Field label="Importe corregido en ARS"><Input required autoFocus inputMode="decimal" pattern="[0-9]+([.,][0-9]{1,2})?" value={datos.importe} onChange={(e) => set("importe", e.target.value)} /></Field>{esCero && <Field label="Motivo del valor cero" ayuda="Obligatorio cuando el importe es $0. Explicá por qué no tiene costo, por ejemplo: insumo donado."><Textarea aria-required="true" maxLength={255} value={datos.motivoCero} onChange={(e) => set("motivoCero", e.target.value)} /></Field>}<Field label="Motivo de la corrección" ayuda="Queda en el historial junto al importe anterior."><Textarea required maxLength={255} value={datos.motivo} onChange={(e) => set("motivo", e.target.value)} /></Field><Field label="Fuente o referencia del valor (opcional)"><Input maxLength={255} value={datos.fuente} onChange={(e) => set("fuente", e.target.value)} /></Field><p className="text-md text-texto-debil">El importe anterior se conserva en el historial. Las atenciones que se costeen desde ahora usan el importe corregido; las ya costeadas mantienen el suyo y se corrigen con un ajuste desde “Ver composición”.</p></>}
      {tipo === "estado" && <div className="space-y-2 text-md">{objetivo === "prestacion"
        ? <p>{baja ? "Las atenciones que se completen desde ahora dejan de sumar sus componentes." : "Las atenciones que se completen desde ahora vuelven a sumar sus componentes activos."}</p>
        : <p>{baja ? `Las atenciones nuevas de ${prestacion.nombre} dejan de incluir este componente.` : `Las atenciones nuevas de ${prestacion.nombre} vuelven a incluir este componente.`}</p>}
        <p className="text-texto-debil">No borra nada ni recalcula atenciones anteriores: conservan su importe y la configuración queda en el historial.{baja ? " Se puede reactivar." : ""}</p></div>}
    </fieldset>
    {error && <p role="alert" className="text-md text-danger">{error}</p>}
    <div className="sticky bottom-0 flex justify-end gap-2 border-t border-division bg-superficie py-3"><Button type="button" variant="ghost" disabled={guardando} onClick={onClose}>Volver a configuración</Button><Button type="submit" disabled={guardando || incierto}>{guardando ? "Guardando…" : tipo === "estado" ? (baja ? "Dar de baja" : "Reactivar") : tipo === "correccion" ? "Guardar corrección" : "Guardar este paso"}</Button></div>
  </form>;
}

function FormularioAjuste({ tipo, imputacion, fila, onVolver, onGuardado }) {
  const bloqueo = useRef(false);
  const [guardando, setGuardando] = useState(false);
  const [incierto, setIncierto] = useState(false);
  const [error, setError] = useState("");
  const [importe, setImporte] = useState("");
  const [motivo, setMotivo] = useState("");
  const esAjuste = tipo === "ajuste";
  async function guardar(event) {
    event.preventDefault();
    if (bloqueo.current || incierto) return;
    setError("");
    const normal = importe.trim().replace(",", ".");
    if (esAjuste && Number(normal) === 0) { setError("El importe del ajuste debe ser distinto de cero."); return; }
    bloqueo.current = true; setGuardando(true);
    try {
      if (esAjuste) await api.post("/ajustes-costo/", { imputacion: imputacion.id, importe: normal, motivo: motivo.trim() });
      else await api.post(`/hechos-costo/${fila.id}/corregir-snapshot/`, { motivo: motivo.trim() });
      await onGuardado();
    } catch (err) {
      const noConfirmado = !err.status || err.status >= 500;
      setIncierto(noConfirmado);
      setError(noConfirmado ? "No se pudo confirmar el guardado. Volvé al detalle y consultá de nuevo antes de repetir la operación." : typeof err.data === "object" ? Object.values(err.data || {}).flat().join(" · ") : err.message);
    } finally { bloqueo.current = false; setGuardando(false); }
  }
  return <form onSubmit={guardar} className="space-y-4">
    <h3 className="text-lg font-semibold">{esAjuste ? `Registrar ajuste · ${imputacion.componente_nombre}` : "Corregir snapshot de componentes"}</h3>
    <fieldset disabled={guardando || incierto} className="space-y-4">
      {esAjuste ? <>
        <Field label="Importe del ajuste en ARS" ayuda="Positivo suma, negativo resta. No modifica el importe original."><Input required inputMode="decimal" autoFocus pattern="-?[0-9]+([.,][0-9]{1,2})?" value={importe} onChange={(e) => setImporte(e.target.value)} /></Field>
        <Field label="Motivo del ajuste"><Textarea required maxLength={255} value={motivo} onChange={(e) => setMotivo(e.target.value)} /></Field>
        <p className="text-sm text-texto-debil">Si también podés aprobar costos, queda aprobado; si no, queda pendiente de aprobación.</p>
      </> : <>
        <p className="text-md">Vuelve a tomar los componentes configurados para esta atención, que quedó con el snapshot incompleto.</p>
        <Field label="Motivo de la corrección"><Textarea required autoFocus maxLength={255} value={motivo} onChange={(e) => setMotivo(e.target.value)} /></Field>
      </>}
    </fieldset>
    {error && <p role="alert" className="text-md text-danger">{error}</p>}
    <div className="flex flex-wrap justify-end gap-2 border-t border-division pt-3"><Button type="button" variant="ghost" disabled={guardando} onClick={onVolver}>Volver al detalle</Button><Button type="submit" disabled={guardando || incierto}>{guardando ? "Guardando…" : esAjuste ? "Registrar ajuste" : "Corregir snapshot"}</Button></div>
  </form>;
}
