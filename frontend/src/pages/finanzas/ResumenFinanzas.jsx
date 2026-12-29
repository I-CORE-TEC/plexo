import { Component, lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, mensajeError } from "@/api/client";
import { query } from "@/api/queries";
import { cantidadDonaciones, importeARS, importeDonaciones } from "@/api/finanzas";
import { Badge, Button, Card, Checkbox, Input, Select, Spinner } from "@/components/ui";
import { EstadoError, EstadoVacio } from "@/components/ui/estados";
import { useToast } from "@/components/ui/toast";
import { fechaHora } from "@/lib/format";
import TablaAgregadaFinanzas from "./TablaAgregadaFinanzas";
import { AyudaFinanzas, PanelFlotante } from "./ControlesFinanzas";
import { coincideEstadoMes, tieneReferencia } from "./evolucion";
import { filtroAreaDinero, rangoMes } from "./dinero";

const GraficoFinanzas = lazy(() => import("./GraficoFinanzas"));
const GraficoEvolucion = lazy(() => import("./GraficoFinanzas").then((modulo) => ({ default: modulo.GraficoEvolucion })));
const BarrasPanorama = lazy(() => import("./GraficoPanorama"));

export class RespaldoGrafico extends Component {
  state = { fallo: false };
  static getDerivedStateFromError() { return { fallo: true }; }
  render() {
    return this.state.fallo ? <p role="alert" className="p-4">{this.props.mensaje || "No se pudo mostrar el gráfico. Elegí Listado para consultar todos los importes."}</p> : this.props.children;
  }
}

const parametros = (institucion, mes, area) => ({ institucion: institucion.id, periodo_economico: `${mes}-01`,
  ...(area === "null" ? { area_sin_asignar: true } : { area: area || undefined }) });

const estadosMes = { sin_control: "Sin configuración mensual vigente", sin_carga: "Carga sin completar", incompleto: "Carga o aprobación incompleta", mes_abierto: "Mes abierto · provisional", completo: "Carga y aprobación completas" };

function EvolucionMensual({ institucion, usuarioId, mes, area, onGastos }) {
  const [meses, setMeses] = useState(12);
  // null significa todos, incluso los que aparecen al ampliar el período.
  const [seleccion, setSeleccion] = useState(null);
  const [busqueda, setBusqueda] = useState("");
  const [referencia, setReferencia] = useState(false);
  const [estado, setEstado] = useState("ambos");
  const [verImportes, setVerImportes] = useState(false);
  const filtros = { ...parametros(institucion, mes, area), meses };
  const consulta = useQuery({ queryKey: ["finanzas", usuarioId, institucion.id, "evolucion", filtros], queryFn: () => api.get(`/reportes-finanzas/evolucion/${query(filtros)}`), gcTime: 0 });
  const datos = consulta.data;
  const opciones = datos?.conceptos || [];
  const elegidos = seleccion ?? opciones;
  const ids = new Set(elegidos.map((c) => c.id));
  const series = useMemo(() => (datos?.series || []).filter((s) => seleccion === null || seleccion.some((c) => c.id === s.id)), [datos?.series, seleccion]);
  const ausentes = elegidos.filter((c) => !opciones.some((o) => o.id === c.id));
  const hayReferencias = series.some(tieneReferencia);
  const referenciaVisible = referencia && hayReferencias;
  const hayImportes = series.some((s) => s.meses.some((fila) => coincideEstadoMes(fila, estado) && fila.importe_aprobado != null && !["sin_control", "sin_carga"].includes(fila.estado)));
  const ajustesPendientes = series.reduce((total, serie) => total + serie.meses.reduce((suma, fila) => suma + (fila.ajustes_pendientes || 0), 0), 0);
  const errorConsulta = Array.isArray(consulta.error?.data) ? { status: consulta.error.status, message: consulta.error.data.join(" ") } : consulta.error;
  const abrir = (fila, concepto) => onGastos({ concepto }, "aprobado", fila.periodo_economico);
  const quitar = (id) => setSeleccion(elegidos.filter((c) => c.id !== id));
  return <section className="flex min-h-0 min-w-0 flex-1 flex-col px-4 py-3" aria-label="Evolución de gastos mensuales">
    <h3 className="sr-only">Evolución mensual</h3>
    <div className="mb-1 flex max-w-full flex-wrap items-center gap-2">
      {!consulta.error && datos && <PanelFlotante titulo="Elegir conceptos de evolución" etiqueta={`Conceptos (${series.length}/${opciones.length})`} activo={seleccion !== null}>
        <Input aria-label="Buscar conceptos de evolución" placeholder="Buscar concepto…" value={busqueda} onChange={(e) => setBusqueda(e.target.value)} />
        <div className="my-2 flex flex-wrap gap-2"><Button size="sm" variant="ghost" onClick={() => setSeleccion(null)}>Mostrar todos</Button><Button size="sm" variant="ghost" onClick={() => setSeleccion([])}>Quitar todos</Button></div>
        <div className="space-y-1">{opciones.filter((c) => c.nombre.toLocaleLowerCase("es").includes(busqueda.toLocaleLowerCase("es"))).map((c) => <label key={c.id} className="flex cursor-pointer items-center gap-2 rounded p-2 hover:bg-superficie-2"><input type="checkbox" className="shrink-0 accent-accent" checked={ids.has(c.id)} onChange={(e) => e.target.checked ? setSeleccion([...elegidos, c]) : quitar(c.id)} /><span className="min-w-0 break-words">{c.nombre}</span></label>)}</div>
        {busqueda && !opciones.some((c) => c.nombre.toLocaleLowerCase("es").includes(busqueda.toLocaleLowerCase("es"))) && <p className="mt-3 text-sm text-texto-debil">No hay conceptos con ese nombre.</p>}
      </PanelFlotante>}
      <Select className="w-[130px]" aria-label="Período de evolución" value={meses} onChange={(e) => setMeses(Number(e.target.value))}><option value="6">6 meses</option><option value="12">12 meses</option></Select>
      {!consulta.error && series.length > 0 && <>
        <Select className="w-[230px] max-w-full" aria-label="Estado de los meses" value={estado} onChange={(e) => setEstado(e.target.value)}><option value="ambos">Completos y provisionales</option><option value="completo">Carga y aprobación completas</option><option value="provisional">Mes incompleto o abierto</option></Select>
        <Button size="sm" variant="ghost" disabled={!hayReferencias} title={!hayReferencias ? "Los conceptos seleccionados no tienen referencias en este período" : undefined} aria-pressed={referenciaVisible} onClick={() => setReferencia((valor) => !valor)}>{referenciaVisible ? "Ocultar referencias" : "Comparar con referencias"}</Button>
        <Button size="sm" variant="ghost" aria-expanded={verImportes} onClick={() => setVerImportes((valor) => !valor)}>{verImportes ? "Ocultar importes mensuales" : "Ver importes mensuales"}</Button>
      </>}
      <AyudaFinanzas titulo="Cómo leer la evolución mensual"><p>Se muestran todos los conceptos visibles de Gastos mensuales. Elegí cuáles comparar o destacá uno desde su nombre. Cada concepto conserva su color; el color no indica aprobación ni ahorro.</p><p>Incluye sólo áreas con configuración mensual vigente en cada mes. Si cambia la cantidad de áreas configuradas, cambia la cobertura del total comparado. Los importes son gastos aprobados, incluidos sus ajustes, no el costo total del hospital.</p><p>La línea une meses con carga y aprobación completas. Los puntos huecos muestran importes provisionales: faltan cargas o aprobaciones, o el mes sigue abierto. Una baja aparente no prueba un ahorro. Sin configuración o sin carga no equivale a cero.</p><p>El filtro de estado se aplica por concepto y mes a los gastos, al detalle y al listado. Las referencias conservan todo el período, aunque ocultes gastos por su estado. Se muestran las de todos los conceptos seleccionados con alguna referencia; cero es válido y los meses sin referencia quedan vacíos. Son orientativas, no dinero gastado ni presupuesto aprobado; cada referencia mensual requiere que todas sus configuraciones tengan referencia. Son pesos de cada mes, sin ajuste por inflación.</p></AyudaFinanzas>
    </div>
    {consulta.error ? <EstadoError error={errorConsulta} onReintentar={consulta.refetch} titulo="No se pudo consultar la evolución mensual" /> : !datos ? <Spinner label="Consultando evolución mensual…" /> : <>
      {ajustesPendientes > 0 && <p role="status" className="mb-2 text-sm text-texto-debil">En los conceptos y meses consultados hay {ajustesPendientes} {ajustesPendientes === 1 ? "ajuste por aprobar" : "ajustes por aprobar"}. No modifican los importes aprobados; esos meses siguen provisionales hasta su revisión.</p>}
      {ausentes.length > 0 && <p role="status" className="mb-2 text-sm text-texto-debil">Hay {ausentes.length} conceptos seleccionados sin configuración mensual visible en este período. Se conservan para cuando vuelvas a ampliarlo.</p>}
      {ausentes.length > 0 && <div className="mb-2 flex flex-wrap gap-2">{ausentes.map((c) => <Button key={c.id} size="sm" variant="ghost" aria-label={`Quitar concepto no disponible ${c.nombre}`} onClick={() => quitar(c.id)}>{c.nombre} · no disponible ×</Button>)}</div>}
      {!opciones.length ? <p className="mt-4 text-sm text-texto-debil">No hay gastos mensuales configurados en este período. Configurá un gasto mensual o revisá mes y área.</p> : !series.length ? <div className="py-6 text-center"><p>No hay conceptos seleccionados disponibles para comparar.</p><Button className="mt-3" variant="secondary" onClick={() => setSeleccion(null)}>Mostrar todos los conceptos</Button></div> : <>
        {!hayImportes && <p role="status" className="my-2 text-sm text-texto-debil">No hay importes aprobados para graficar con este filtro.{referenciaVisible ? " Se mantienen las referencias de todo el período." : ""}</p>}
        <RespaldoGrafico mensaje="No se pudo mostrar la evolución. Abrí Ver importes mensuales para consultar los datos."><Suspense fallback={<p role="status">Preparando gráfico… Los importes están disponibles debajo.</p>}><GraficoEvolucion series={series} estado={estado} referencia={referenciaVisible} onMes={abrir} onQuitar={quitar} /></Suspense></RespaldoGrafico>
        {verImportes && <ul aria-label="Importes mensuales" className="mt-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">{series[0].meses.map((mesFila, indice) => <li key={mesFila.periodo_economico} className="min-w-0 rounded-md border border-division p-3 text-sm"><strong>{mesFila.periodo_economico.slice(0, 7)}</strong>{series.map((serie) => {
          const fila = serie.meses[indice];
          const visible = coincideEstadoMes(fila, estado);
          const mostrarReferencia = referenciaVisible && tieneReferencia(serie);
          if (!visible && !mostrarReferencia) return null;
          return <div key={serie.id} className="mt-3 border-t border-division pt-2"><strong className="break-words">{serie.nombre}</strong><p className="mt-1 text-texto-debil">{visible ? `${fila.controles} configuraciones incluidas · ${estadosMes[fila.estado]}` : "Gasto oculto por el filtro de estado"}</p>{visible && fila.ajustes_pendientes > 0 && <p className="mt-1 text-texto-debil">Ajustes por aprobar: {fila.ajustes_pendientes}</p>}{!visible ? null : fila.importe_aprobado == null || fila.estado === "sin_carga" ? <p className="mt-2">{fila.importe_aprobado == null ? "Sin importe" : `Aprobado registrado: ${importeARS(fila.importe_aprobado)} · carga pendiente`}</p> : <button className="mt-2 break-all text-accent underline underline-offset-2 tabular-nums" onClick={() => abrir(fila, serie.id)} aria-label={`Ver gastos aprobados de ${fila.periodo_economico.slice(0, 7)} · ${serie.nombre}`}>{importeARS(fila.importe_aprobado)}</button>}{mostrarReferencia && <p className="mt-1 break-all">Referencia: {fila.monto_referencia == null ? "No disponible para todo el mes" : importeARS(fila.monto_referencia)}</p>}</div>;
        })}{!series.some((s) => coincideEstadoMes(s.meses[indice], estado) || (referenciaVisible && tieneReferencia(s))) && <p className="mt-2 text-texto-debil">Sin registros con este estado.</p>}</li>)}</ul>}
      </>}
    </>}
  </section>;
}

export function ProcesamientoFinanzas({ institucion, usuarioId, mes, area }) {
  const qc = useQueryClient();
  const anterior = useRef(null);
  const filtros = parametros(institucion, mes, area);
  const estado = useQuery({ queryKey: ["finanzas", usuarioId, institucion.id, "procesamiento", filtros],
    queryFn: () => api.get(`/procesamiento-finanzas/${query(filtros)}`), gcTime: 0,
    refetchInterval: 3000, refetchIntervalInBackground: false });
  const firma = estado.data ? `${estado.data.estado}:${estado.data.ultimo_exito}` : null;
  useEffect(() => {
    if (anterior.current && firma && anterior.current !== firma) {
      qc.invalidateQueries({ queryKey: ["finanzas", usuarioId, institucion.id],
        predicate: (q) => q.queryKey[3] !== "procesamiento" });
    }
    anterior.current = firma;
  }, [firma, qc, usuarioId, institucion.id]);
  if (estado.error) return <EstadoError error={estado.error} titulo="No se pudo comprobar la actualización de repartos" onReintentar={estado.refetch} />;
  if (!estado.data) return <p role="status" className="text-sm text-texto-debil">Comprobando actualización de repartos…</p>;
  const d = estado.data;
  const pendiente = d.estado !== "actualizado";
  const sinActividad = !pendiente && !d.ultimo_exito;
  return <div role="status" className="flex flex-wrap items-center gap-3 text-sm">
    <Badge tone={d.estado === "error" ? "error" : pendiente ? "amber" : sinActividad ? "info" : "green"}>{d.estado === "error" ? "No se pudo actualizar" : pendiente ? (d.worker_activo ? "Actualizando repartos" : "Actualización pendiente") : sinActividad ? "Sin repartos procesados" : "Repartos actualizados"}</Badge>
    {(pendiente || sinActividad || !d.worker_activo) && <span className="text-texto-debil">{sinActividad ? "No se registró una ejecución correcta en este filtro." : d.mensaje}</span>}
    {!pendiente && d.ultimo_exito && <span className="text-texto-debil">Última ejecución correcta: {fechaHora(d.ultimo_exito)}</span>}
    <AyudaFinanzas titulo="Cuándo se actualizan los repartos"><p>{d.mensaje}</p>{d.ultimo_exito && <p>Última ejecución correcta: {fechaHora(d.ultimo_exito)}</p>}<p>Los cambios de gastos, aprobaciones, ajustes, reglas y actividad disparan el cálculo en segundo plano. Guardar confirma la carga, no que el reparto ya haya terminado.</p><p>No necesitás dejar abierta esta pantalla. Si el proceso se detiene, los cambios quedan pendientes para recuperarse; mientras tanto no se presentan como un resultado actualizado.</p></AyudaFinanzas>
  </div>;
}

// Tarjeta de cifra con su enlace al detalle; el resumen no recalcula importes.
function Medida({ titulo, valor, ayuda, accion, enlace }) {
  return <Card className="min-w-0 p-4"><h3 className="text-sm text-texto-debil">{titulo}</h3>
    <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
      <p className="break-all text-lg font-semibold tabular-nums">{valor}</p>
      {accion && <Button size="sm" variant="ghost" aria-label={enlace} title={enlace} onClick={accion}>Ver →</Button>}
    </div>
    {ayuda && <p className="mt-1 text-sm text-texto-debil">{ayuda}</p>}
  </Card>;
}

function Panel({ titulo, contexto, ayuda, controles, children }) {
  return <Card className="flex min-w-0 flex-col overflow-hidden">
    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-division px-4 py-3">
      <div className="min-w-0"><h3 className="font-semibold">{titulo}</h3>{contexto && <p className="mt-1 text-sm text-texto-debil">{contexto}</p>}</div>
      <div className="flex flex-wrap items-center gap-3">{controles}{ayuda}</div>
    </div>
    <div className="min-w-0 p-4">{children}</div>
  </Card>;
}

function Grafico({ children }) {
  return <RespaldoGrafico mensaje="No se pudo mostrar el gráfico. Los importes siguen disponibles en su pestaña.">
    <Suspense fallback={<p role="status">Preparando gráfico…</p>}>{children}</Suspense>
  </RespaldoGrafico>;
}

const MEDIDAS_DINERO = [["cobros_netos", "Cobros netos"], ["pagos_netos", "Pagos netos"]];
const NOMBRES_DIMENSION = { area: "área", prestacion: "prestación", flujo: "flujo", profesional: "profesional" };
const horas = (valor) => `${Number(valor).toLocaleString("es-AR", { maximumFractionDigits: 2 })} h`;
const MEDIDAS_COSTOS = [["directo_conocido", "Costo directo conocido"], ["compartido_conocido", "Gasto compartido atribuido"]];

function BloqueDinero({ institucion, usuarioId, mes, area, onTab }) {
  const filtros = { institucion: institucion.id, ...filtroAreaDinero(area), ...rangoMes(mes) };
  const consulta = useQuery({ queryKey: ["finanzas", usuarioId, institucion.id, "resumen-dinero", filtros],
    queryFn: () => api.get(`/reportes-dinero/${query(filtros)}`), gcTime: 0 });
  const ayuda = <AyudaFinanzas titulo="Qué incluyen pagos y cobros"><p>Cobros y pagos aprobados, netos de devoluciones, según la fecha efectiva de cada movimiento. El intervalo es el mes calendario seleccionado; las cuentas pueden pertenecer a otro mes económico.</p><p>La diferencia es cobros menos pagos: no es saldo disponible, rentabilidad ni costo. Los movimientos por aprobar se informan aparte y no están incluidos en los netos.</p><p>Estos importes no se suman a los gastos ni a los costos por atención: son magnitudes distintas del mismo período.</p></AyudaFinanzas>;
  if (consulta.error) return <EstadoError error={consulta.error} onReintentar={consulta.refetch} titulo="No se pudo consultar pagos y cobros" />;
  if (!consulta.data) return <Spinner label="Consultando pagos y cobros…" />;
  const d = consulta.data;
  const grupos = (d.agrupaciones || []).map((g) => ({ ...g, nombre: g.area_nombre, detalle: `${g.cantidad_movimientos} ${g.cantidad_movimientos === 1 ? "movimiento aprobado" : "movimientos aprobados"}` }));
  const abrir = () => onTab("dinero");
  return <section aria-label="Resumen de pagos y cobros" className="flex min-w-0 flex-col gap-3">
    <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="text-lg font-semibold">Pagos y cobros</h2><p className="text-sm text-texto-debil">Fecha efectiva · {d.fecha_desde} al {d.fecha_hasta}</p></div>
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      {MEDIDAS_DINERO.map(([campo, titulo]) => <Medida key={campo} titulo={titulo} valor={importeARS(d[campo])} accion={abrir} enlace={`Ver ${titulo.toLowerCase()}`} />)}
      <Medida titulo="Diferencia del período" valor={importeARS(d.diferencia)} ayuda="Cobros menos pagos. No es dinero disponible." accion={abrir} enlace="Ver pagos y cobros" />
      <Medida titulo="Movimientos por aprobar" valor={`${d.por_aprobar?.cantidad ?? 0}`} ayuda="Excluidos de los netos." accion={abrir} enlace="Revisar movimientos por aprobar" />
    </div>
    <Panel titulo="Cobros y pagos por área · ARS" ayuda={ayuda}>
      {!grupos.length ? <EstadoVacio titulo="Sin movimientos con fecha de este mes" detalle="Revisá el mes y el área. No equivale a una actividad económica nula ni a cuentas saldadas." />
        : <Grafico><BarrasPanorama filas={grupos} medidas={MEDIDAS_DINERO} etiqueta="Gráfico de cobros y pagos netos por área" onAbrir={(fila) => onTab("dinero", fila.area)} /></Grafico>}
    </Panel>
  </section>;
}

const unidades = (valor) => Number(valor).toLocaleString("es-AR", { maximumFractionDigits: 0 });

// Costo conocido por fuente (#11): atenciones, farmacia, estudios y traslados.
// Farmacia muestra el costo unitario efectivamente aplicado (precio promedio
// ponderado). «Sin valor» no es $0: falta precio o catálogo.
function DetalleFuentes({ d }) {
  const fuentes = d.por_fuente || [];
  const insumos = d.farmacia_por_insumo || [];
  if (!fuentes.length) return null;
  const ayuda = <AyudaFinanzas titulo="Cómo se valúa cada fuente"><p>Atenciones, estudios y traslados se valúan con el catálogo de componentes vigente al momento del hecho. El consumo de farmacia se valúa al precio promedio ponderado del insumo vigente al consumir; ese costo unitario queda congelado en cada consumo.</p><p>«Sin valor» indica un hecho que todavía no tiene precio o catálogo: no equivale a costo cero. Estos costos operativos se muestran aparte y no se suman al directo conocido de las atenciones.</p></AyudaFinanzas>;
  return <Panel titulo="Costo conocido por fuente · ARS" ayuda={ayuda}
    contexto={`Costo operativo conocido (farmacia, estudios y traslados): ${importeARS(d.costo_operativo_conocido)}`}>
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm" aria-label="Costo conocido por fuente">
        <thead><tr className="text-texto-debil"><th scope="col" className="py-1 pr-3 font-medium">Fuente</th><th scope="col" className="py-1 pr-3 text-right font-medium">Hechos</th><th scope="col" className="py-1 pr-3 text-right font-medium">Sin valor</th><th scope="col" className="py-1 text-right font-medium">Costo conocido</th></tr></thead>
        <tbody>{fuentes.map((f) => <tr key={f.fuente} className="border-t border-division"><th scope="row" className="py-1 pr-3 font-normal">{f.nombre}</th><td className="py-1 pr-3 text-right tabular-nums">{f.hechos}</td><td className="py-1 pr-3 text-right tabular-nums">{f.sin_valor}</td><td className="py-1 text-right tabular-nums">{importeARS(f.costo_conocido)}</td></tr>)}</tbody>
      </table>
    </div>
    {insumos.length > 0 && <div className="mt-4 overflow-x-auto">
      <h4 className="mb-1 text-sm font-semibold">Farmacia por insumo · precio promedio ponderado</h4>
      <table className="w-full text-left text-sm" aria-label="Consumo de farmacia por insumo">
        <thead><tr className="text-texto-debil"><th scope="col" className="py-1 pr-3 font-medium">Insumo</th><th scope="col" className="py-1 pr-3 text-right font-medium">Unidades</th><th scope="col" className="py-1 pr-3 text-right font-medium">Sin valor</th><th scope="col" className="py-1 pr-3 text-right font-medium">Costo unitario aplicado</th><th scope="col" className="py-1 text-right font-medium">Costo conocido</th></tr></thead>
        <tbody>{insumos.map((i) => <tr key={`${i.insumo}:${i.nombre}`} className="border-t border-division"><th scope="row" className="py-1 pr-3 font-normal">{i.nombre}</th><td className="py-1 pr-3 text-right tabular-nums">{unidades(i.unidades)}</td><td className="py-1 pr-3 text-right tabular-nums">{unidades(i.unidades_sin_valor)}</td><td className="py-1 pr-3 text-right tabular-nums">{i.costo_unitario_aplicado == null ? "Sin valor" : importeARS(i.costo_unitario_aplicado)}</td><td className="py-1 text-right tabular-nums">{importeARS(i.costo_conocido)}</td></tr>)}</tbody>
      </table>
    </div>}
  </Panel>;
}

function BloqueCostos({ institucion, usuarioId, mes, area, onTab }) {
  const [dimension, setDimension] = useState("area");
  const filtros = parametros(institucion, mes, area);
  const consulta = useQuery({ queryKey: ["finanzas", usuarioId, institucion.id, "resumen-costos", filtros],
    queryFn: () => api.get(`/reportes-costos/${query(filtros)}`), gcTime: 0 });
  const ayuda = <AyudaFinanzas titulo="Qué costo muestra cada atención"><p>El directo conocido incluye sólo los componentes configurados de la atención y sus ajustes aprobados. El compartido es la parte de gastos aprobados ya atribuida a esas atenciones.</p><p>Las dos series se comparan lado a lado y no se suman: el compartido explica un gasto que ya está contado en el bloque de gastos, no es un costo adicional. Tampoco es el costo total del paciente ni del hospital.</p><p>Agrupar por prestación usa el catálogo congelado al completarse cada atención. Las atenciones sin prestación configurada se muestran aparte; no equivalen a costo cero.</p></AyudaFinanzas>;
  if (consulta.error) return <EstadoError error={consulta.error} onReintentar={consulta.refetch} titulo="No se pudo consultar los costos por atención" />;
  if (!consulta.data) return <Spinner label="Consultando costos por atención…" />;
  const d = consulta.data;
  const grupos = (d.agrupaciones?.[dimension] || []).map((g) => ({ ...g,
    detalle: `${g.atenciones} ${g.atenciones === 1 ? "atención" : "atenciones"}${g.incompletas ? ` · ${g.incompletas} con directos pendientes` : ""}` }));
  const pendientesCarga = d.datos_pendientes?.gastos_esperados_sin_cargar;
  const abrir = () => onTab("costos");
  return <section aria-label="Resumen de costos por atención" className="flex min-w-0 flex-col gap-3">
    <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="text-lg font-semibold">Costos por atención</h2><p className="text-sm text-texto-debil">Atenciones completadas · Mes económico {mes}</p></div>
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <Medida titulo="Atenciones del mes" valor={`${d.atenciones}`} accion={abrir} enlace="Ver atenciones costeadas" />
      <Medida titulo="Costo directo conocido" valor={importeARS(d.directo_conocido)} accion={abrir} enlace="Ver costo directo" />
      <Medida titulo="Gasto compartido atribuido" valor={d.reparto_actualizando ? "Actualizando reparto" : importeARS(d.compartido_conocido)} ayuda="Explica gasto aprobado; no es costo adicional." accion={abrir} enlace="Ver gasto compartido atribuido" />
      <Medida titulo="Atenciones con directos pendientes" valor={`${d.atenciones_incompletas}`} ayuda="Falta configuración o imputación." accion={abrir} enlace="Revisar atenciones con directos pendientes" />
      {d.horas_internacion && <Medida titulo="Horas de internación" valor={horas(d.horas_internacion.total_horas)}
        ayuda={`Base temporal, no es un costo.${d.horas_internacion.por_area.length ? ` ${d.horas_internacion.por_area.map((f) => `${f.nombre}: ${horas(f.horas)}`).join(" · ")}.` : ""}${d.horas_internacion.estadias_abiertas ? ` ${d.horas_internacion.estadias_abiertas} ${d.horas_internacion.estadias_abiertas === 1 ? "estadía abierta" : "estadías abiertas"}, contadas hasta hoy.` : ""}`} />}
    </div>
    {d.ajustes_pendientes > 0 && <p role="status" className="text-sm text-texto-debil">{d.ajustes_pendientes} {d.ajustes_pendientes === 1 ? "ajuste de costo por aprobar" : "ajustes de costo por aprobar"}. No modifican el directo conocido; se revisan en la composición de cada atención.</p>}
    {pendientesCarga && <p role="status" className="text-sm text-texto-debil" data-testid="datos-pendientes-costos">{pendientesCarga.visible
      ? (pendientesCarga.cantidad > 0 ? <>Datos pendientes: {pendientesCarga.cantidad} {pendientesCarga.cantidad === 1 ? "gasto esperado sin cargar" : "gastos esperados sin cargar"} este mes ({pendientesCarga.detalle.map((f) => f.concepto_nombre).join(", ")}{pendientesCarga.cantidad > pendientesCarga.detalle.length ? "…" : ""}). El resultado puede estar incompleto.</> : "Sin gastos esperados pendientes de carga este mes.")
      : "Los gastos esperados sin cargar no se muestran: tu acceso no incluye la lectura de gastos."}</p>}
    <Panel titulo="Costo conocido por atención · ARS" ayuda={ayuda}
      controles={<div className="w-[210px] max-w-full"><Select aria-label="Agrupar costos" value={dimension} onChange={(e) => setDimension(e.target.value)}><option value="area">Por área</option><option value="prestacion">Por prestación</option><option value="flujo">Por flujo</option><option value="profesional">Por profesional</option></Select></div>}>
      {!grupos.length ? <EstadoVacio titulo="Sin atenciones costeables en este mes" detalle="Las atenciones aparecen al completarse en el flujo clínico. Revisá el mes, el área y tus permisos." />
        : <Grafico><BarrasPanorama filas={grupos} medidas={MEDIDAS_COSTOS} etiqueta={`Gráfico de costo conocido por ${NOMBRES_DIMENSION[dimension]}`} onAbrir={(fila) => onTab("costos", dimension === "area" ? fila.area : undefined)} /></Grafico>}
    </Panel>
    <DetalleFuentes d={d} />
  </section>;
}

function FormularioDonacion({ institucion, mes, area, onListo }) {
  const vacio = { valor_referencia: "", sin_valor: false, donante: "", descripcion: "" };
  const [datos, setDatos] = useState(vacio);
  const [error, setError] = useState("");
  const [guardando, setGuardando] = useState(false);
  const toast = useToast();
  const cambiar = (campo) => (e) => setDatos((previo) => ({ ...previo, [campo]: e.target.value }));
  const enviar = async (e) => {
    e.preventDefault();
    setGuardando(true); setError("");
    const { sin_valor: sinValor, ...registro } = datos;
    try {
      await api.post("/reportes-finanzas/donaciones/", { ...registro, valor_referencia: sinValor ? null : registro.valor_referencia, institucion: institucion.id, periodo_economico: `${mes}-01`, area: area && area !== "null" ? Number(area) : null });
      toast.ok(`Donación de ${registro.donante.trim()} registrada${sinValor ? " sin valor conocido" : ""}.`);
      setDatos(vacio); onListo();
    } catch (fallo) {
      setError(mensajeError(fallo, "No se pudo registrar la donación. Revisá los datos e intentá de nuevo."));
    } finally { setGuardando(false); }
  };
  return <form onSubmit={enviar} aria-label="Registrar donación" className="mt-3 grid gap-2 sm:grid-cols-4">
    <label className="flex flex-col gap-1 text-sm">Valor de referencia (ARS)<Input type="number" inputMode="decimal" min="0.01" step="0.01" required={!datos.sin_valor} disabled={datos.sin_valor} value={datos.valor_referencia} onChange={cambiar("valor_referencia")} /></label>
    <label className="flex flex-col gap-1 text-sm">Donante<Input required maxLength={160} value={datos.donante} onChange={cambiar("donante")} /></label>
    <label className="flex flex-col gap-1 text-sm">Descripción<Input maxLength={255} value={datos.descripcion} onChange={cambiar("descripcion")} /></label>
    <div className="flex items-end"><Button type="submit" size="sm" disabled={guardando}>Registrar donación</Button></div>
    <Checkbox className="sm:col-span-4" label="No se conoce el valor" checked={datos.sin_valor} onChange={(e) => setDatos((previo) => ({ ...previo, sin_valor: e.target.checked, valor_referencia: "" }))} />
    {error && <p role="alert" className="text-sm text-danger sm:col-span-4">{error}</p>}
    <p className="text-sm text-texto-debil sm:col-span-4">Se registra en el mes {mes}{area && area !== "null" ? " y el área elegida" : " sin área"}. Es un valor de referencia: no se aprueba, no es gasto y no se reparte.</p>
  </form>;
}

// A pedido: el total no dice de quién es cada donación ni cuál no tiene valor.
function DetalleDonaciones({ institucion, usuarioId, mes, area }) {
  const filtros = parametros(institucion, mes, area);
  const consulta = useQuery({ queryKey: ["finanzas", usuarioId, institucion.id, "donaciones", filtros],
    queryFn: () => api.get(`/reportes-finanzas/donaciones/${query(filtros)}`), gcTime: 0 });
  if (consulta.error) return <EstadoError error={consulta.error} titulo="No se pudo consultar el detalle de donaciones" onReintentar={consulta.refetch} />;
  if (!consulta.data) return <Spinner label="Consultando donaciones…" />;
  return <ul aria-label={`Donaciones de ${mes}`} className="mt-3 border-t border-division">
    {consulta.data.resultados.map((d) => <li key={d.id} className="flex flex-wrap justify-between gap-x-4 gap-y-1 border-b border-division py-2 text-sm">
      <div className="min-w-0 break-words"><strong>{d.donante}</strong>{d.descripcion && <span> · {d.descripcion}</span>}<p className="text-texto-debil">{d.area_nombre || "Sin área asignada"}</p></div>
      <span className="tabular-nums">{d.valor_referencia == null ? "Sin valor conocido" : importeARS(d.valor_referencia)}</span>
    </li>)}
  </ul>;
}

function BloqueGastos({ institucion, usuarioId, mes, area, permisos, onGastos, onRepartos, onMensuales }) {
  const clienteConsultas = useQueryClient();
  const [registrando, setRegistrando] = useState(false);
  const [verDonaciones, setVerDonaciones] = useState(false);
  const [representacion, setRepresentacion] = useState("listado");
  const [vista, setVista] = useState("gastos");
  const filtros = parametros(institucion, mes, area);
  const consulta = useQuery({ queryKey: ["finanzas", usuarioId, institucion.id, "reporte", filtros],
    queryFn: () => api.get(`/reportes-finanzas/${query(filtros)}`), gcTime: 0 });
  const mensuales = useQuery({ queryKey: ["finanzas", usuarioId, institucion.id, "mensuales-pendientes", filtros],
    queryFn: () => api.get(`/expectativas-gasto/calendario/${query({ ...filtros, estado_carga: "falta_cargar", pageSize: 1 })}`), gcTime: 0 });
  if (consulta.error) return <EstadoError error={consulta.error} titulo="No se pudo consultar el resumen financiero" onReintentar={consulta.refetch} />;
  if (!consulta.data) return <Spinner label="Preparando resumen de gastos…" />;
  const d = consulta.data;
  const importe = (valor) => valor == null ? "Actualización pendiente" : importeARS(valor);
  return <section aria-label="Resumen de gastos" className="flex min-w-0 flex-col gap-3">
    <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="text-lg font-semibold">Gastos</h2><p className="text-sm text-texto-debil">Gastos vigentes · Mes económico {mes}</p></div>
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
      {[
        ["Gastos aprobados", d.aprobados, () => onGastos(null, "aprobado"), "Ver gastos aprobados"],
        ["Por aprobar", d.pendientes_aprobacion, () => onGastos(null, "pendiente_aprobacion"), "Revisar pendientes"],
        ["Distribuido entre atenciones", d.distribuido, () => onRepartos("distribuido"), "Ver distribución"],
        ["Disponibilidad (sin actividad)", d.disponibilidad, () => onRepartos("sin_actividad"), "Ver gastos sin actividad en el mes"],
        ["Sin distribuir", d.sin_distribuir, () => onRepartos("sin_distribuir"), "Revisar repartos"],
      ].map(([label, valor, accion, enlace]) => <Card key={label} className="min-w-0 p-4"><h3 className="text-sm text-texto-debil">{label}</h3><div className="mt-2 flex flex-wrap items-center justify-between gap-2"><p className="break-all text-lg font-semibold tabular-nums">{importe(valor)}</p><Button size="sm" variant="ghost" aria-label={enlace} title={enlace} onClick={accion}>Ver →</Button></div></Card>)}
    </div>
    {d.donaciones && <Card className="min-w-0 p-4" data-testid="donaciones-resumen">
      <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="text-sm text-texto-debil">Donaciones (valor de referencia)</h3>
        {permisos?.permite?.("registrar_gastos", area && area !== "null" ? area : null) && <Button size="sm" variant="ghost" aria-expanded={registrando} onClick={() => setRegistrando((v) => !v)}>{registrando ? "Cerrar" : "Registrar donación"}</Button>}</div>
      <p className="mt-2 break-words text-lg font-semibold tabular-nums">{importeDonaciones(d.donaciones)} <span className="text-sm font-normal text-texto-debil">· {cantidadDonaciones(d.donaciones)}</span></p>
      <p className="text-sm text-texto-debil">No es gasto: no integra Gastos aprobados, Por aprobar, repartos ni costos.</p>
      {d.donaciones.cantidad > 0 && <Button size="sm" variant="ghost" className="mt-1 -ml-3" aria-expanded={verDonaciones} onClick={() => setVerDonaciones((v) => !v)}>{verDonaciones ? "Ocultar detalle de donaciones" : "Ver detalle de donaciones"}</Button>}
      {verDonaciones && d.donaciones.cantidad > 0 && <DetalleDonaciones institucion={institucion} usuarioId={usuarioId} mes={mes} area={area} />}
      {registrando && <FormularioDonacion institucion={institucion} mes={mes} area={area} onListo={() => { setRegistrando(false); clienteConsultas.invalidateQueries({ queryKey: ["finanzas", usuarioId, institucion.id] }); }} />}
    </Card>}
    <p className="text-sm text-texto-debil">Aprobado = distribuido + disponibilidad + sin distribuir. Disponibilidad es gasto aprobado cuya área no tuvo atenciones en el mes: no es un dato faltante ni un reparto pendiente.</p>
    {(mensuales.data?.count ?? 0) > 0 && <div role="status" className="flex flex-wrap items-center gap-2 text-sm text-texto-debil"><span>{mensuales.data.count} gastos mensuales pendientes de carga.</span><Button size="sm" variant="ghost" onClick={onMensuales}>Revisar gastos mensuales →</Button></div>}
    {d.ajustes_pendientes > 0 && <div role="status" className="flex flex-wrap items-center gap-2 text-sm"><p>{d.ajustes_pendientes} {d.ajustes_pendientes === 1 ? "ajuste por aprobar" : "ajustes por aprobar"}. <span className="text-texto-debil">No modifican los importes aprobados. Revisalos en el historial de cada gasto.</span></p><Button size="sm" variant="ghost" aria-label="Revisar gastos con ajustes" onClick={() => onGastos(null, "aprobado")}>Revisar gastos →</Button></div>}
    {d.actualizando && <p role="status" className="text-md text-texto-debil">Hay cambios en procesamiento. Los gastos guardados ya figuran; su distribución se mostrará al terminar.</p>}
    <Card className={`flex min-w-0 flex-col overflow-hidden ${representacion === "listado" ? "min-h-0" : "min-h-[440px]"}`}>
      <div role="group" aria-label="Controles del resumen" className="flex flex-wrap items-center justify-between gap-3 border-b border-division px-4 py-3">
        <h3 className="font-semibold">Gastos por área y concepto · ARS</h3>
        <div className="flex flex-wrap items-center gap-3">
          <div role="group" aria-label="Representación del resumen" className="flex flex-wrap gap-1">{[["barras", "Barras"], ["dona", "Dos niveles"], ["evolucion", "Evolución mensual"], ["listado", "Listado"]].map(([opcion, nombre]) => <Button key={opcion} size="sm" variant={representacion === opcion ? "secondary" : "ghost"} aria-pressed={representacion === opcion} onClick={() => setRepresentacion(opcion)}>{nombre}</Button>)}</div>
          <div className="w-[230px] max-w-full">
          {["barras", "dona"].includes(representacion) ? <Select aria-label="Comparar" value={vista} onChange={(e) => setVista(e.target.value)}><option value="gastos">Gastos</option><option value="distribucion">Distribución del aprobado</option></Select>
            : <p className="flex h-10 items-center px-3 text-sm text-texto-debil">{representacion === "evolucion" ? "Gastos mensuales" : "Todas las medidas"}</p>}
          </div>
        </div>
      </div>
      {representacion === "evolucion" ? <EvolucionMensual key={`${institucion.id}:${area}:${mes}`} institucion={institucion} usuarioId={usuarioId} mes={mes} area={area} onGastos={onGastos} />
        : !d.agrupaciones.length ? <EstadoVacio titulo="Todavía no hay gastos para estos filtros" detalle="Registrá un gasto o revisá el mes y el área. Esto no significa que el hospital no tenga gastos." />
        : representacion !== "listado" ? <RespaldoGrafico><Suspense fallback={<p role="status" className="p-4">Preparando gráfico… El listado ya está disponible.</p>}><GraficoFinanzas grupos={d.agrupaciones} representacion={representacion} vista={vista} onGastos={onGastos} onRepartos={onRepartos} /></Suspense></RespaldoGrafico> : <TablaAgregadaFinanzas clave="resumen_grupos" titulo="Gastos por área y concepto · ARS"
          contexto={`Gastos vigentes · Mes económico ${mes}`}
          filas={d.agrupaciones.map((g) => ({ ...g, id: `${g.area}:${g.concepto}` }))}
          columnas={[
            { key: "area_concepto", label: "Área / concepto", valor: (g) => `${g.area_nombre || "Institucional"} ${g.concepto_nombre}`,
              render: (g) => <><strong>{g.area_nombre || "Institucional — sin área asignada"}</strong><p className="text-texto-debil">{g.concepto_nombre}</p>{g.ajustes_pendientes > 0 && <button className="mt-1 text-sm text-accent underline underline-offset-2" onClick={() => onGastos(g, "aprobado")}>{g.ajustes_pendientes} {g.ajustes_pendientes === 1 ? "ajuste por aprobar" : "ajustes por aprobar"}</button>}</> },
            ...[["aprobados", "Aprobado", "aprobado"], ["pendientes_aprobacion", "Por aprobar", "pendiente_aprobacion"], ["distribuido", "Distribuido"], ["disponibilidad", "Disponibilidad (sin actividad)"], ["sin_distribuir", "Sin distribuir"]].map(([campo, label, estado]) => ({ key: campo, label, numerica: true,
              render: (g) => g[campo] == null ? importe(g[campo]) : <button className="tabular-nums text-accent underline underline-offset-2" onClick={() => estado ? onGastos(g, estado) : onRepartos(campo === "disponibilidad" ? "sin_actividad" : campo, g)}>{importe(g[campo])}</button> })),
          ]} />}</Card>
  </section>;
}

// Panorama del mes: cada bloque consulta su propia fuente y falla por separado.
// Nunca se suman gastos, dinero y costos: son magnitudes distintas del período.
export default function ResumenFinanzas({ institucion, permisos, mes, area, onGastos, onRepartos, onMensuales, onTab }) {
  const usuarioId = permisos.usuarioId;
  const bloques = [
    [permisos.tiene("ver_gastos"), "Los gastos no están incluidos en tu acceso. No se representan como cero.",
      <BloqueGastos key="gastos" institucion={institucion} usuarioId={usuarioId} mes={mes} area={area} permisos={permisos} onGastos={onGastos} onRepartos={onRepartos} onMensuales={onMensuales} />],
    [permisos.tiene("ver_dinero"), "Los pagos y cobros no están incluidos en tu acceso. No se representan como cero.",
      <BloqueDinero key="dinero" institucion={institucion} usuarioId={usuarioId} mes={mes} area={area} onTab={onTab} />],
    [permisos.tiene("ver_costos"), "Los costos por atención no están incluidos en tu acceso. No se representan como cero.",
      <BloqueCostos key="costos" institucion={institucion} usuarioId={usuarioId} mes={mes} area={area} onTab={onTab} />],
  ];
  return <div aria-label="Resumen de finanzas y costos" className="flex min-w-0 flex-col gap-6">
    {bloques.map(([permitido, restriccion, bloque]) => permitido ? bloque
      : <p key={restriccion} className="finance-report-scope">{restriccion}</p>)}
  </div>;
}
