import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";

import { api } from "@/api/client";
import { query, useAccion, useLista } from "@/api/queries";
import { useAuth } from "@/auth/AuthContext";
import { useInstitucion } from "@/auth/InstitutionContext";
import { isoHoy } from "@/components/tablero";
import { Badge, Button, Field, Input, Modal, Select, Spinner, Textarea } from "@/components/ui";
import { EstadoError } from "@/components/ui/estados";
import { MenuAcciones } from "@/components/ui/menuAcciones";
import SelectorBuscable from "@/components/ui/SelectorBuscable";
import { useToast } from "@/components/ui/toast";
import { cn } from "@/lib/cn";
import { fechaHora } from "@/lib/format";
import { decimal, desvioDe, leerDecimal, muestraDe, rangoDe, unidadDe, valorDe } from "@/lib/laboratorio";

const GraficoEvolucion = lazy(() => import("./GraficoEvolucion"));

const soloFecha = (iso) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}`;

/** Todos los resultados de una persona, agrupados por estudio. */
export function useResultados(ciudadanoId) {
  const q = useInfiniteQuery({
    queryKey: ["lista", "resultados-laboratorio", { ciudadano: ciudadanoId }],
    queryFn: ({ pageParam }) => api.get(`/resultados-laboratorio/${query({ ciudadano: ciudadanoId, page: pageParam, page_size: 200 })}`),
    initialPageParam: 1,
    getNextPageParam: (ultima, todas) => (ultima.next ? todas.length + 1 : undefined),
  });
  const porEstudio = new Map();
  for (const r of q.data?.pages.flatMap((p) => p.results) || []) {
    if (!porEstudio.has(r.estudio)) porEstudio.set(r.estudio, []);
    porEstudio.get(r.estudio).push(r);
  }
  // Vienen por fecha de estudio: con más páginas, el último puede estar cortado.
  const incompleto = q.hasNextPage ? [...porEstudio.keys()].at(-1) : null;
  return { ...q, porEstudio, incompleto };
}

export function usePermisosLaboratorio() {
  const { user } = useAuth();
  const { puedeVer, roles } = useInstitucion();
  return {
    cargar: puedeVer("solicitud_estudios"),
    // Igual que en el servidor, administrar la institución no alcanza para firmar.
    // La matrícula también la exige el servidor, que explica si falta.
    confirmar: Boolean(user?.is_superuser) || (roles || []).includes("medico"),
  };
}

function Desvio({ r }) {
  const d = desvioDe(r);
  return d ? <strong className="whitespace-nowrap text-danger">{d.marca} {d.texto}</strong> : null;
}

function EstadoResultado({ r }) {
  if (!r.vigente && r.estado !== "anulado") return <Badge tone="gray">Reemplazado por una corrección</Badge>;
  if (r.estado === "anulado") return <Badge tone="gray">Anulado</Badge>;
  if (r.estado === "confirmado") return <Badge tone="green">Confirmado</Badge>;
  return <Badge tone="amber">Sin confirmar</Badge>;
}

export const vigentesDe = (resultados = []) => resultados.filter((r) => r.vigente && r.estado !== "anulado");
const sinConfirmar = (resultados) => resultados.filter((r) => r.estado === "preliminar");

/** El estado de un estudio de laboratorio en su encabezado. */
export function EstadoResultados({ resultados, incompleto }) {
  const faltan = sinConfirmar(vigentesDe(resultados)).length;
  // No se puede decir «Confirmado» sin haber traído todos.
  if (incompleto) return <Badge tone="gray">Faltan cargar resultados</Badge>;
  return faltan ? <Badge tone="amber">{faltan} sin confirmar</Badge> : <Badge tone="green">Confirmado</Badge>;
}

const procedenciaDe = (r) => ({
  muestra: r.fecha_muestra && `Muestra: ${fechaHora(r.fecha_muestra)}`,
  origen: r.procedencia ? `Enviado por ${r.procedencia.prestador}` : r.autor_nombre && `Cargado por ${r.autor_nombre}`,
  confirmacion: r.confirmado_por_nombre && `Confirmado por ${r.confirmado_por_nombre}`,
});

/** Los análisis de un estudio. Lo reemplazado queda a la vista, plegado. */
export function ResultadosDeEstudio({ estudio, resultados }) {
  const permisos = usePermisosLaboratorio();
  const toast = useToast();
  const [dialogo, setDialogo] = useState(null);
  const confirmar = useAccion((r) => api.post(`/resultados-laboratorio/${r.id}/confirmar/`), {
    onSuccess: () => toast.ok("Resultado confirmado."),
    onError: (e) => toast.deError(e, "No se pudo confirmar el resultado."),
  });
  if (!resultados?.length) return null;
  const vigentes = vigentesDe(resultados);
  const anteriores = resultados.filter((r) => !vigentes.includes(r));
  const pendientes = sinConfirmar(vigentes);
  const mezcla = pendientes.length > 0 && pendientes.length < vigentes.length;
  // Lo que es igual en todos se dice una vez: en un hemograma son veinte filas.
  const procedencias = vigentes.map(procedenciaDe);
  const comunes = ["muestra", "origen", "confirmacion"].filter((k) => vigentes.length && procedencias.every((p) => p[k] === procedencias[0][k]));
  const notaInforme = resultados.find((r) => r.procedencia?.nota_informe)?.procedencia.nota_informe;

  return (
    <div className="mt-3 w-full border-t border-division pt-2.5">
      <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0 flex-1 basis-56 text-sm text-texto-debil">
          {comunes.map((k) => procedencias[0][k]).filter(Boolean).join(" · ")}
          {notaInforme && <div className="break-words text-texto">Comentario del laboratorio: {notaInforme}</div>}
        </div>
        {permisos.confirmar && pendientes.length > 0 && (
          <Button size="sm" variant="secondary" disabled={confirmar.isPending}
            aria-label={pendientes.length > 1 ? `Confirmar los ${pendientes.length} resultados de ${estudio.tipo}` : `Confirmar ${pendientes[0].analisis}`}
            onClick={() => (pendientes.length > 1 ? setDialogo({ tipo: "confirmar" }) : confirmar.mutate(pendientes[0]))}>
            {pendientes.length > 1 ? `Confirmar los ${pendientes.length}` : "Confirmar"}
          </Button>
        )}
      </div>
      <ul aria-label={`Resultados de ${estudio.tipo}`}>
        {vigentes.map((r, i) => {
          const propias = Object.keys(procedencias[i]).filter((k) => !comunes.includes(k)).map((k) => procedencias[i][k]).filter(Boolean);
          const acciones = [
            pendientes.length > 1 && r.estado === "preliminar" && permisos.confirmar && { etiqueta: "Confirmar solo este", onClick: () => confirmar.mutate(r) },
            permisos.cargar && { etiqueta: "Corregir", onClick: () => setDialogo({ tipo: "corregir", r }) },
            permisos.cargar && r.estado === "preliminar" && { etiqueta: "Anular", peligroso: true, onClick: () => setDialogo({ tipo: "anular", r }) },
          ].filter(Boolean);
          return (
            <li key={r.id} className="flex items-start justify-between gap-x-3 border-b border-division py-2 last:border-b-0">
              <div className="min-w-0 flex-1 text-md">
                <div className="grid gap-x-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)_minmax(0,0.8fr)] sm:items-baseline">
                  <span className="break-words font-medium">{r.analisis}</span>
                  <span className="min-w-0 break-words">
                    <span className={cn("whitespace-pre-line", desvioDe(r) && "font-bold")}>{valorDe(r)} {unidadDe(r.unidad)}</span> <Desvio r={r} />
                  </span>
                  <span className="text-sm text-texto-debil">{rangoDe(r) && `Referencia: ${rangoDe(r)}`}</span>
                </div>
                {(mezcla || propias.length > 0) && (
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-sm text-texto-debil">{mezcla && <EstadoResultado r={r} />}{propias.join(" · ")}</div>
                )}
                {r.corrige && r.motivo && <div className="text-sm text-texto-debil">Corrección. Motivo: {r.motivo}</div>}
                {r.nota && <div className="whitespace-pre-line break-words text-sm">Nota: {r.nota}</div>}
              </div>
              <div className="flex shrink-0 items-center justify-end gap-1.5 sm:w-32">
                {r.loinc && r.valor_numerico !== null && (
                  <Button size="sm" variant="ghost" aria-label={`Ver evolución de ${r.analisis}`} onClick={() => setDialogo({ tipo: "evolucion", r })}>Evolución</Button>
                )}
                <MenuAcciones etiquetaMenu={`Acciones de ${r.analisis}`} items={acciones} />
              </div>
            </li>
          );
        })}
      </ul>
      {anteriores.length > 0 && (
        <details className="mt-1 text-sm text-texto-debil">
          <summary className="cursor-pointer py-1 font-semibold">Valores anteriores y anulados ({anteriores.length})</summary>
          <ul>
            {anteriores.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-2 py-1.5">
                <span>{r.analisis}: <s>{valorDe(r)} {unidadDe(r.unidad)}</s></span><EstadoResultado r={r} />
                {r.estado === "anulado" && r.motivo && <span>Motivo: {r.motivo}</span>}
              </li>
            ))}
          </ul>
        </details>
      )}
      {dialogo?.tipo === "confirmar" && <ConfirmarModal estudio={estudio} resultados={pendientes} onClose={() => setDialogo(null)} />}
      {dialogo?.tipo === "evolucion" && <EvolucionModal resultado={dialogo.r} onClose={() => setDialogo(null)} />}
      {dialogo?.tipo === "corregir" && <ResultadoModal corrige={dialogo.r} onClose={() => setDialogo(null)} />}
      {dialogo?.tipo === "anular" && <AnularModal resultado={dialogo.r} onClose={() => setDialogo(null)} />}
    </div>
  );
}

/** Confirmar no se deshace: antes se muestra lo que está fuera de rango. */
function ConfirmarModal({ estudio, resultados, onClose }) {
  const toast = useToast();
  // Se confirma lo que la persona vio al abrir, aunque después llegue algo más.
  const [vistos] = useState(resultados);
  const confirmar = useAccion(() => api.post("/resultados-laboratorio/confirmar-varios/", { ids: vistos.map((r) => r.id) }), {
    onSuccess: () => { toast.ok(`${vistos.length} resultados confirmados.`); onClose(); },
    onError: (e) => toast.deError(e, "No se confirmó ningún resultado."),
  });
  const desviados = vistos.filter(desvioDe);
  return (
    <Modal title={`Confirmar ${vistos.length} resultados · ${estudio.tipo}`} onClose={onClose} footer={<>
      <Button variant="secondary" onClick={onClose}>Cancelar</Button>
      <Button disabled={confirmar.isPending} onClick={() => confirmar.mutate()}>Confirmar los {vistos.length}</Button>
    </>}>
      <p className="text-md">Quedan confirmados con tu nombre y matrícula. Después no se anulan: solo se corrigen.</p>
      {desviados.length > 0 && <>
        <h3 className="mt-3 text-md font-bold">Fuera de rango o alterados ({desviados.length})</h3>
        <ul className="mt-1 divide-y divide-division text-md">
          {desviados.map((r) => (
            <li key={r.id} className="flex flex-wrap justify-between gap-x-4 py-1.5"><span>{r.analisis}</span><span>{valorDe(r)} {unidadDe(r.unidad)} <Desvio r={r} /></span></li>
          ))}
        </ul>
      </>}
    </Modal>
  );
}

function EvolucionModal({ resultado, onClose }) {
  const q = useQuery({
    queryKey: ["lista", "resultados-laboratorio", "evolucion", resultado.id],
    queryFn: () => api.get(`/resultados-laboratorio/${resultado.id}/evolucion/`),
  });
  const serie = q.data || [];
  const nombre = resultado.loinc_detalle.nombre_usual || resultado.loinc_detalle.nombre_es || resultado.loinc_detalle.nombre;
  return (
    <Modal title={`Evolución · ${resultado.analisis}`} width={720} onClose={onClose}
      footer={<Button variant="secondary" onClick={onClose}>Cerrar</Button>}>
      <p className="mb-3 text-sm text-texto-debil">
        {nombre} · LOINC {resultado.loinc_detalle.codigo} · {unidadDe(resultado.unidad) || "sin unidad"}. No incluye resultados
        con otro código, otra unidad o sin código.
      </p>
      {q.isLoading ? <Spinner /> : q.error ? <EstadoError error={q.error} onReintentar={q.refetch} /> : <>
        {serie.length > 1 ? (
          <Suspense fallback={<Spinner />}><GraficoEvolucion serie={serie} unidad={unidadDe(resultado.unidad)} nombre={nombre} /></Suspense>
        ) : <p className="mb-3 text-md">Hay un solo valor. El gráfico aparece a partir del segundo.</p>}
        <div className="mt-4 overflow-x-auto">
          <table className="w-full border-collapse text-left text-md">
            <caption className="sr-only">Valores de {nombre}</caption>
            <thead className="bg-superficie-2 text-sm text-texto-debil">
              <tr>{["Fecha", "Valor", "Referencia", "Estado"].map((h) => <th key={h} scope="col" className="px-3 py-2 font-semibold">{h}</th>)}</tr>
            </thead>
            <tbody>
              {[...serie].reverse().map((r) => (
                <tr key={r.id} className="border-t border-division">
                  <td className="whitespace-nowrap px-3 py-2">{soloFecha(r.fecha)}</td>
                  <td className="whitespace-nowrap px-3 py-2">{valorDe(r)} {unidadDe(r.unidad)} <Desvio r={r} /></td>
                  <td className="px-3 py-2">{rangoDe(r) || "—"}</td>
                  <td className="px-3 py-2"><EstadoResultado r={r} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </>}
    </Modal>
  );
}

function AnularModal({ resultado, onClose }) {
  const toast = useToast();
  const [motivo, setMotivo] = useState("");
  const anular = useAccion(() => api.post(`/resultados-laboratorio/${resultado.id}/anular/`, { motivo }), {
    onSuccess: () => { toast.ok("Resultado anulado."); onClose(); },
    onError: (e) => toast.deError(e, "No se pudo anular el resultado."),
  });
  return (
    <Modal title="Anular resultado" onClose={onClose} footer={<>
      <Button variant="secondary" onClick={onClose}>Cancelar</Button>
      <Button variant="danger" disabled={motivo.trim().length < 5 || anular.isPending} onClick={() => anular.mutate()}>Anular resultado</Button>
    </>}>
      <p className="mb-3 text-md">{resultado.analisis}: {valorDe(resultado)} {unidadDe(resultado.unidad)}. Queda registrado como anulado, no se borra.</p>
      <Field label="Motivo" hint="Al menos cinco letras."><Textarea value={motivo} maxLength={250} onChange={(e) => setMotivo(e.target.value)} /></Field>
    </Modal>
  );
}

const nombreLoinc = (c) => c.nombre_usual || c.nombre_es || c.nombre;
const etiquetaLoinc = (c) => [nombreLoinc(c), muestraDe(c), unidadDe(c.unidad_sugerida)].filter(Boolean).join(" · ");
// El nombre oficial va siempre: un código mal elegido es peor que ninguno.
const opcionLoinc = (c) => `${etiquetaLoinc(c)} — ${c.nombre} (${c.codigo})`;
// <input type="datetime-local"> necesita hora local sin zona.
const paraInput = (iso) => {
  if (!iso) return "";
  const d = new Date(iso);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
};

/** Carga un resultado (en un estudio existente o uno nuevo) o corrige otro. */
export function ResultadoModal({ corrige, estudios = [], ciudadanoId, historiaId, estudioInicial, onClose }) {
  const toast = useToast();
  const [estudio, setEstudio] = useState(String(estudioInicial || "nuevo"));
  const [nuevo, setNuevo] = useState({ tipo: "", fecha: isoHoy() });
  const [loinc, setLoinc] = useState(corrige?.loinc_detalle ? { id: corrige.loinc, label: etiquetaLoinc(corrige.loinc_detalle), codigo: corrige.loinc_detalle } : null);
  const [busqueda, setBusqueda] = useState("");
  const [termino, setTermino] = useState("");
  const [pagina, setPagina] = useState(1);
  const [f, setF] = useState(() => ({
    analisis: corrige?.analisis || "",
    clase: corrige && corrige.valor_numerico === null ? "texto" : "numero",
    comparador: corrige?.comparador || "",
    numero: decimal(corrige?.valor_numerico), texto: corrige?.valor_texto || "",
    unidad: corrige?.unidad || "", minimo: decimal(corrige?.rango_minimo), maximo: decimal(corrige?.rango_maximo),
    muestra: paraInput(corrige?.fecha_muestra), nota: corrige?.nota || "", motivo: "",
  }));
  const [errores, setErrores] = useState({});
  // Lo último que se guardó sin cerrar el diálogo, y lo que completó el código.
  const [cargados, setCargados] = useState([]);
  const automatico = useRef({ analisis: "", unidad: "" });
  const formulario = useRef(null);
  const cambiar = (campo) => (e) => {
    const valor = e.target.value;
    setF((x) => ({ ...x, [campo]: valor }));
    setErrores((x) => ({ ...x, [campo]: undefined }));
  };

  useEffect(() => {
    const t = setTimeout(() => setTermino(busqueda.trim()), 300);
    return () => clearTimeout(t);
  }, [busqueda]);
  const catalogo = useLista("codigos-loinc", { search: termino, page: pagina, pageSize: 20 });

  const guardar = useAccion(async ({ cuerpo }) => {
    if (corrige) return api.post(`/resultados-laboratorio/${corrige.id}/corregir/`, { ...cuerpo, motivo: f.motivo.trim() });
    let id = estudio;
    if (id === "nuevo") {
      const historia = historiaId || (await api.post("/historias-clinicas/", { ciudadano: ciudadanoId })).id;
      id = (await api.post("/estudios/", { historia, tipo: nuevo.tipo.trim(), fecha: nuevo.fecha })).id;
      // Si falla el paso siguiente, el reintento usa este estudio y no crea otro.
      setEstudio(String(id));
    }
    return api.post("/resultados-laboratorio/", { ...cuerpo, estudio: id });
  }, {
    onSuccess: (r, { otro }) => {
      if (!otro) { toast.ok(corrige ? "Corrección guardada. El valor anterior queda registrado." : "Resultado cargado, sin confirmar."); onClose(); return; }
      setCargados((x) => [...x, r]);
      setLoinc(null);
      automatico.current = { analisis: "", unidad: "" };
      // El estudio y la fecha de la muestra son los mismos en todo el informe.
      setF((x) => ({ ...x, analisis: "", clase: "numero", comparador: "", numero: "", texto: "", unidad: "", minimo: "", maximo: "", nota: "" }));
      formulario.current?.querySelector('[data-campo="analisis"] [role="combobox"]')?.focus();
    },
    onError: (e) => toast.deError(e, "No se pudo guardar el resultado."),
  });

  function enviar(e) {
    e.preventDefault();
    const fallas = {};
    const leer = (campo) => { const x = leerDecimal(f[campo]); if (x.error) fallas[campo] = x.error; return x.valor; };
    const esNumero = f.clase === "numero";
    const [numero, minimo, maximo] = [esNumero ? leer("numero") : null, leer("minimo"), leer("maximo")];
    if (esNumero && !f.numero.trim()) fallas.numero = "Falta el valor.";
    if (!esNumero && !f.texto.trim()) fallas.texto = "Falta el valor.";
    if (!loinc && !f.analisis.trim()) fallas.analisis = "Elegí un código o escribí el nombre del análisis.";
    if (corrige && f.motivo.trim().length < 5) fallas.motivo = "Contá por qué se corrige (al menos cinco letras).";
    if (minimo && maximo && !fallas.minimo && !fallas.maximo && Number(minimo) > Number(maximo)) fallas.maximo = "El máximo no puede ser menor que el mínimo.";
    if (f.muestra && new Date(f.muestra) > new Date()) fallas.muestra = "La fecha de la muestra no puede ser futura.";
    if (!corrige && estudio === "nuevo") {
      if (!nuevo.tipo.trim()) fallas.tipo = "Falta el nombre del estudio.";
      if (!nuevo.fecha) fallas.fecha = "Falta la fecha.";
      else if (nuevo.fecha > isoHoy()) fallas.fecha = "La fecha no puede ser futura.";
    }
    setErrores(fallas);
    if (Object.keys(fallas).length) {
      // El primer campo con error puede haber quedado fuera de la vista.
      requestAnimationFrame(() => formulario.current?.querySelector('[aria-invalid="true"]')?.focus());
      return;
    }
    // El rango escrito por el laboratorio se conserva si nadie tocó los límites.
    const mismoRango = corrige && f.minimo === decimal(corrige.rango_minimo) && f.maximo === decimal(corrige.rango_maximo);
    guardar.mutate({ otro: e.nativeEvent.submitter?.value === "otro", cuerpo: {
      analisis: f.analisis.trim(), loinc: loinc?.id ?? null, valor_numerico: numero,
      comparador: esNumero ? f.comparador : "", valor_texto: esNumero ? "" : f.texto.trim(), unidad: f.unidad.trim(),
      rango_minimo: minimo, rango_maximo: maximo, rango_texto: mismoRango ? corrige.rango_texto : "",
      fecha_muestra: f.muestra ? new Date(f.muestra).toISOString() : null, nota: f.nota.trim(),
    } });
  }

  function elegirCodigo(opcion) {
    setLoinc(opcion);
    if (!opcion) return;
    setErrores((x) => ({ ...x, analisis: undefined }));
    const antes = automatico.current;
    const ahora = { analisis: nombreLoinc(opcion.codigo).slice(0, 200), unidad: opcion.codigo.unidad_sugerida };
    automatico.current = ahora;
    // Lo que puso el código anterior se reemplaza; lo que escribió la persona, no.
    const elegir = (campo, valor) => (!valor.trim() || valor === antes[campo] ? ahora[campo] : valor);
    setF((x) => ({ ...x, analisis: elegir("analisis", x.analisis), unidad: elegir("unidad", x.unidad) }));
  }

  return (
    <Modal title={corrige ? "Corregir resultado" : "Cargar resultado de laboratorio"} width={640} onClose={onClose} footer={<>
      <Button variant="secondary" onClick={onClose}>{cargados.length ? "Terminar" : "Cancelar"}</Button>
      {!corrige && <Button type="submit" form="form-resultado" value="otro" variant="secondary" disabled={guardar.isPending}>Cargar y seguir con otro</Button>}
      <Button type="submit" form="form-resultado" value="cerrar" disabled={guardar.isPending}>{guardar.isPending ? "Guardando…" : corrige ? "Guardar corrección" : "Cargar y cerrar"}</Button>
    </>}>
      <form id="form-resultado" ref={formulario} noValidate onSubmit={enviar} className="flex flex-col gap-3.5">
        {corrige ? (
          <p className="text-md">Valor actual: <strong>{valorDe(corrige)} {unidadDe(corrige.unidad)}</strong>. No se borra: queda a la vista como reemplazado.</p>
        ) : <>
          <div role="status" className="empty:hidden text-md">
            {cargados.length > 0 && <>Ya cargaste: <strong>{cargados.map((r) => `${r.analisis} ${valorDe(r)} ${unidadDe(r.unidad)}`.trim()).join(", ")}</strong>.</>}
          </div>
          <Field label="Estudio">
            <Select value={estudio} onChange={(e) => setEstudio(e.target.value)}>
              <option value="nuevo">Estudio nuevo</option>
              {estudios.map((x) => <option key={x.id} value={String(x.id)}>{x.tipo} · {soloFecha(x.fecha)}</option>)}
            </Select>
          </Field>
          {estudio === "nuevo" && (
            <div className="grid gap-3.5 sm:grid-cols-2">
              <Field estable label="Nombre del estudio" error={errores.tipo}><Input value={nuevo.tipo} maxLength={150} placeholder="Laboratorio de control"
                onChange={(e) => { setNuevo((x) => ({ ...x, tipo: e.target.value })); setErrores((x) => ({ ...x, tipo: undefined })); }} /></Field>
              <Field estable label="Fecha del estudio" error={errores.fecha}><Input type="date" max={isoHoy()} value={nuevo.fecha} onChange={(e) => { setNuevo((x) => ({ ...x, fecha: e.target.value })); setErrores((x) => ({ ...x, fecha: undefined })); }} /></Field>
            </div>
          )}
        </>}
        <div data-campo="analisis">
          <SelectorBuscable label="Análisis en el catálogo LOINC" value={loinc} onChange={elegirCodigo} search={busqueda}
            onSearchChange={(t) => { setBusqueda(t); setPagina(1); }} placeholder="Buscar por nombre o código: glucemia, hemograma, 2345-7…"
            options={catalogo.filas.map((c) => ({ id: c.id, label: opcionLoinc(c), codigo: c }))}
            loading={catalogo.isLoading || busqueda.trim() !== termino} error={catalogo.error ? "No se pudo buscar en el catálogo." : null}
            onRetry={catalogo.refetch} page={pagina} hasNext={Boolean(catalogo.data?.next)} onPageChange={setPagina}
            emptyMessage="Ningún código coincide. Podés cargar el análisis sólo con su nombre." />
          <p className="mt-1 text-sm text-texto-debil">
            {loinc ? `LOINC ${loinc.codigo.codigo}: ${loinc.codigo.nombre} · Muestra: ${muestraDe(loinc.codigo) || "sin especificar"}`
              : "Si no está, dejalo vacío y escribí el nombre. Sin código no hay gráfico de evolución."}
          </p>
        </div>
        <Field estable label="Nombre del análisis" error={errores.analisis}><Input value={f.analisis} maxLength={200} onChange={cambiar("analisis")} /></Field>
        <Field label="El resultado es">
          <Select value={f.clase} onChange={cambiar("clase")}><option value="numero">Un número</option><option value="texto">Un texto (por ejemplo, «Negativo»)</option></Select>
        </Field>
        {f.clase === "numero" ? <>
          <div className="grid gap-3.5 sm:grid-cols-3">
            <Field label="Comparador"><Select value={f.comparador} onChange={cambiar("comparador")}>
              <option value="">Valor exacto</option>
              <option value="<">Menor que (&lt;)</option><option value="<=">Menor o igual (&lt;=)</option>
              <option value=">">Mayor que (&gt;)</option><option value=">=">Mayor o igual (&gt;=)</option>
            </Select></Field>
            <Field estable label="Valor" error={errores.numero}><Input inputMode="decimal" value={f.numero} onChange={cambiar("numero")} /></Field>
            <Field label="Unidad"><Input value={f.unidad} maxLength={80} placeholder="mg/dL" onChange={cambiar("unidad")} /></Field>
          </div>
          <div className="grid gap-3.5 sm:grid-cols-2">
            <Field estable label="Referencia: mínimo" error={errores.minimo}><Input inputMode="decimal" value={f.minimo} onChange={cambiar("minimo")} /></Field>
            <Field estable label="Referencia: máximo" error={errores.maximo}><Input inputMode="decimal" value={f.maximo} onChange={cambiar("maximo")} /></Field>
          </div>
          <p className="-mt-1.5 text-sm text-texto-debil">Copiá el rango del informe del laboratorio. Sin rango no se marca si el valor es alto o bajo.</p>
        </> : <Field estable label="Valor" error={errores.texto}><Textarea value={f.texto} maxLength={2000} onChange={cambiar("texto")} /></Field>}
        <Field estable label="Fecha y hora de la muestra (opcional)" error={errores.muestra}><Input type="datetime-local" max={`${isoHoy()}T23:59`} value={f.muestra} onChange={cambiar("muestra")} /></Field>
        <Field label="Nota (opcional)"><Textarea value={f.nota} onChange={cambiar("nota")} /></Field>
        {corrige && <Field estable label="Motivo de la corrección" error={errores.motivo}><Textarea value={f.motivo} maxLength={300} onChange={cambiar("motivo")} /></Field>}
      </form>
    </Modal>
  );
}
