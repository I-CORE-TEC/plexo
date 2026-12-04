import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { api } from "@/api/client";
import { useQuery } from "@tanstack/react-query";

import { useAccion, useDetalle, useLista } from "@/api/queries";
import { useAuth } from "@/auth/AuthContext";
import { Icon } from "@/components/icons";
import { Badge, Button, Card, Checkbox, ConfirmDialog, Field, Input, Mono, Select, Stepper, Textarea } from "@/components/ui";
import { EstadoError, Skeleton } from "@/components/ui/estados";
import { useToast } from "@/components/ui/toast";
import { antiguedad, casoId, fechaHora } from "@/lib/format";
import { cn } from "@/lib/cn";
import { claveDeOperacion } from "@/lib/claveOperacion";
import { estadoCaso, nombreNodo } from "@/lib/dominio";
import { CancelarModal, ReasignarModal } from "../Supervision";
import CoberturaCaso, { AvisoCoberturaPendiente, EstadoCoberturaCaso } from "../financiadores/CoberturaCaso";

// Solo las prioridades que merecen un aviso: «normal» no se muestra.
const PRIORIDAD_TONO = { urgente: "error", alta: "amber" };

// Orden conceptual del stepper de ejecución.
const PASOS = [
  { label: "Recibido", estados: ["recibido"] },
  { label: "En proceso", estados: ["en_evaluacion", "en_espera"] },
  { label: "Derivado", estados: ["derivado"] },
  { label: "Atendido", estados: ["atendido"] },
  { label: "Cerrado", estados: ["cerrado"] },
];
const pasoActual = (estado) => PASOS.findIndex((p) => p.estados.includes(estado));

export default function CasoDetalle() {
  const { id } = useParams();
  const navigate = useNavigate();
  const toast = useToast();
  const encabezadoRef = useRef(null);
  const [tabDetalle, setTabDetalle] = useState("trazabilidad");

  const q = useDetalle("casos", id);
  const caso = q.data;

  const hcQ = useLista(
    "historias-clinicas",
    { ciudadano: caso?.ciudadano },
    { enabled: !!caso?.ciudadano },
  );
  const hc = hcQ.filas[0] || null;
  const borradoresCaso = (hc?.entradas || []).filter((entrada) =>
    entrada.caso === caso?.id && !entrada.firmada);
  const atencionesCaso = (hc?.entradas || []).filter((entrada) => entrada.caso === caso?.id);
  const tabActivo = tabDetalle === "atenciones" && hc ? "atenciones" : "trazabilidad";

  // Todas las acciones del caso pasan por acá: una sola mutación que invalida las
  // listas (bandeja, fila, tablero) y el detalle. Antes cada acción recargaba a
  // mano y el error se mostraba en un div propio de la pantalla.
  const accion = useAccion((fn) => fn(), {
    invalida: ["lista", "detalle", "puesto", "cobertura-caso", "historial-cobertura"],
    onError: (e) => toast.deError(e),
  });
  const ejecutar = (fn, ok) => accion.mutate(fn, { onSuccess: async (resultado) => {
    if (ok) toast.ok(ok);
    if (resultado?.id === caso?.id && (resultado.estado !== caso.estado || resultado.nodo_actual !== caso.nodo_actual)) {
      await q.refetch();
      requestAnimationFrame(() => {
        encabezadoRef.current?.focus({ preventScroll: true });
        encabezadoRef.current?.scrollIntoView({
          behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
          block: "start",
        });
      });
    }
  } });

  if (q.isLoading) return <CargandoCaso />;
  if (q.error) return <div className="p-8"><EstadoError error={q.error} onReintentar={q.refetch} /></div>;

  const est = estadoCaso[caso.estado] || { label: caso.estado_display, tone: "neutral" };
  const cerrado = ["cerrado", "cancelado"].includes(caso.estado);

  return (
    <>
      <div className="px-lg pt-lg lg:px-8">
        <header className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 ref={encabezadoRef} tabIndex={-1} className="text-xl font-bold text-texto-fuerte">
              Caso {casoId(caso.id)} · {caso.ciudadano_nombre || caso.flujo_titulo}
            </h2>
            <p className="mt-1 text-sm text-texto-debil">
              {caso.flujo_titulo} · abierto el {fechaHora(caso.creado)}
              {caso.area_nombre && ` · ${caso.area_nombre}`}
            </p>
          </div>
          {hc && caso.ciudadano && <Button size="sm" variant="secondary" onClick={() => navigate(`/pacientes/${caso.ciudadano}?tab=evolucion`)}>Ver historia clínica</Button>}
        </header>
        <Card className="px-lg py-lg sm:px-8">
          <div className="flex flex-wrap items-center gap-2 text-sm text-texto-debil">
            <span>Estado</span><Badge tone={est.tone}>{est.label}</Badge>
            {PRIORIDAD_TONO[caso.prioridad] && <Badge tone={PRIORIDAD_TONO[caso.prioridad]}>{caso.prioridad_display}</Badge>}
            {caso.actualizado && <span className="ml-auto">Actualizado hace {antiguedad(caso.actualizado)}</span>}
          </div>
          <div className="mt-lg hidden overflow-x-auto border-t border-division pt-lg sm:block">
            {caso.estado === "cancelado"
              ? <p className="text-md text-texto-debil">Circuito cancelado. No se completó una etapa de atención.</p>
              : pasoActual(caso.estado) >= 0
                ? <Stepper steps={PASOS} current={pasoActual(caso.estado)} completo={caso.estado === "cerrado"} />
                : <p className="text-md text-texto-debil">Estado actual: {est.label}.</p>}
          </div>
        </Card>
      </div>

      {/*
        Dos columnas en pantalla ancha, apiladas debajo de `lg`.

        La columna ANCHA es lo que la persona hace: antecedentes (si los puede
        ver y los hay), el panel del paso y, detrás, la cobertura. La angosta es
        lo que consulta mientras lo hace: ficha, datos ya cargados, internación,
        supervisión y trazabilidad.

        El panel de trabajo va en la ancha a propósito: el formulario de atención
        —textarea, estudios, interconsulta, insumos— en 320 px cortaba los
        nombres de insumo y no le entraban los selects.

        Apiladas, la ancha va primero. Antes iba la ficha, con el argumento de
        que en tablet se consulta y no se carga; medido a 390 px, el panel del
        paso arrancaba entre 1.200 y 1.850 px abajo, detrás de una trazabilidad
        que en un caso avanzado mide 580 px. Quien entra desde el teléfono a ver
        quién hizo qué baja hasta el final; es el costo elegido.

        Los antecedentes pueden estar o no —permiso clínico Y paciente con
        antecedentes cargados—: nada de lo que sigue depende de ellos, solo
        corren el panel del paso 105 px.
      */}
      <div className="grid grid-cols-1 items-start gap-lg px-lg pb-8 pt-lg lg:grid-cols-[minmax(0,1fr)_20rem] lg:gap-xxl lg:px-8">
        <div className="flex min-w-0 flex-col gap-lg">
          {hc && (hc.alergias || hc.condiciones) && <Antecedentes hc={hc} />}

          <PanelPaso
            caso={caso}
            cerrado={cerrado}
            ocupado={accion.isPending}
            ejecutar={ejecutar}
            hc={hc}
          />
          {borradoresCaso.length > 0 && <Card className="p-lg">
            <h3 className="text-md font-bold">Atenciones sin firmar de este caso</h3>
            <p className="mt-1 text-sm text-texto-debil">Podés revisarlas, editarlas y firmarlas en la historia clínica.</p>
            <ul className="mt-2 flex flex-col gap-1">
              {borradoresCaso.map((entrada) => <li key={entrada.id}>
                <Link className="text-base font-semibold text-accent underline underline-offset-2"
                  to={`/pacientes/${caso.ciudadano}?tab=evolucion#entrada-${entrada.id}`}>
                  Abrir «{entrada.titulo}»
                </Link>
              </li>)}
            </ul>
          </Card>}

          {/* Detrás del trabajo: en Los Aromos es un panel de 680 px con
              afiliación, importes y autorizaciones que tapaba la atención entera.
              Donde el módulo no está habilitado no pinta nada; su estado vive en
              la ficha. */}
          <CoberturaCaso key={caso.id} caso={caso} ocupado={accion.isPending} />

          <Card className="overflow-hidden">
            <div role="tablist" aria-label="Detalle del caso" className="flex gap-4 overflow-x-auto border-b border-division px-lg">
              {[
                ["trazabilidad", "Trazabilidad"],
                ...(hc ? [["atenciones", `Atenciones (${atencionesCaso.length})`]] : []),
              ].map(([clave, titulo]) => <button key={clave} id={`caso-${id}-tab-${clave}`} type="button" role="tab" aria-selected={tabActivo === clave}
                onClick={() => setTabDetalle(clave)}
                className={cn("whitespace-nowrap border-b-2 py-3 text-sm font-semibold", tabActivo === clave ? "border-accent text-accent" : "border-transparent text-texto-debil hover:text-texto-fuerte")}>
                {titulo}
              </button>)}
            </div>
            {tabActivo === "atenciones" ? (
              <div role="tabpanel" aria-labelledby={`caso-${id}-tab-atenciones`} className="p-lg">
                {atencionesCaso.length ? <ul className="space-y-3">{atencionesCaso.map((entrada) => <li key={entrada.id} className="border-b border-division pb-3 last:border-0 last:pb-0">
                  <Link to={`/pacientes/${caso.ciudadano}?tab=evolucion#entrada-${entrada.id}`} className="font-semibold text-accent hover:underline">{entrada.titulo}</Link>
                  <p className="text-sm text-texto-debil">{fechaHora(entrada.fecha)} · {entrada.firmada ? "Firmada" : "Borrador"}</p>
                </li>)}</ul> : <p className="text-sm text-texto-debil">Este caso no tiene atenciones registradas en la historia.</p>}
              </div>
            ) : <div role="tabpanel" aria-labelledby={`caso-${id}-tab-trazabilidad`} className="p-lg"><Timeline eventos={caso.eventos || []} /></div>}
          </Card>
        </div>

        <div className="flex min-w-0 flex-col gap-lg">
          <Card className="p-xl">
            <h3 className="mb-3.5 text-sm font-bold">Datos del caso</h3>
            <dl className="flex flex-col gap-3">
              <Dato k="Paciente" v={caso.ciudadano_nombre || "—"} />
              {caso.documento_resumen && <Dato k="Documento" v={`DNI ${caso.documento_resumen}`} />}
              <Dato k="Área actual" v={caso.area_nombre || "—"} />
              <Dato k="Responsable" v={caso.responsables?.length ? caso.responsables.map((g) => g.nombre).join(", ") : "Abierto a todos"} />
              <Dato k="Asignado a" v={caso.asignado_nombre || "Sin asignar"} />
              <Dato k="Ingreso" v={fechaHora(caso.creado)} />
              <Dato k="Prioridad" v={caso.prioridad_display} />
              <Dato k="Cobertura" v={<EstadoCoberturaCaso caso={caso} />} />
            </dl>
          </Card>

          {/* Al lado del formulario, no debajo: en «Conducta médica» los signos
              del triage (tensión, frecuencia, saturación) son lo que decide la
              conducta, y quedaban 450 px debajo del botón de guardar. */}
          {caso.valores?.length > 0 && (
            <Card className="p-xl">
              <h3 className="text-lg font-bold">Datos cargados</h3>
              {/* Etiqueta arriba y valor abajo, no en dos columnas como la ficha:
                  en 320 px «Observaciones de enfermería» dejaba al valor una
                  columna de tres palabras y se partía renglón por renglón. */}
              <dl className="mt-3 flex flex-col gap-2.5">
                {caso.valores.map((v) => (
                  <div key={v.id}>
                    <dt className="text-sm text-texto-debil">{v.campo_label}</dt>
                    <dd className="break-words text-md font-medium text-texto-fuerte">{valorMostrado(v)}</dd>
                  </div>
                ))}
              </dl>
            </Card>
          )}

          {caso.cama && <PanelCama caso={caso} ejecutar={ejecutar} ocupado={accion.isPending} />}

          {caso.puede_supervisar && !cerrado && (
            <PanelSupervision caso={caso} ejecutar={ejecutar} ocupado={accion.isPending} />
          )}

          {(caso.origen || caso.derivados?.length > 0) && (
            <Card className="p-xl">
              <h3 className="text-lg font-bold">Derivaciones</h3>
              <div className="mt-3 flex flex-col gap-2">
                {caso.origen && (
                  <button
                    onClick={() => navigate(`/casos/${caso.origen}`)}
                    className="rounded-md border border-division p-2.5 text-left hover:bg-superficie-2"
                  >
                    <span className="block text-xs text-texto-tenue">Originado desde</span>
                    <span className="block text-md font-semibold text-accent">
                      {casoId(caso.origen)} · {caso.origen_flujo}
                    </span>
                  </button>
                )}
                {(caso.derivados || []).map((d) => {
                  const e = estadoCaso[d.estado] || { label: d.estado, tone: "neutral" };
                  return (
                    <button
                      key={d.id}
                      onClick={() => navigate(`/casos/${d.id}`)}
                      className="flex items-center justify-between gap-2 rounded-md border border-division p-2.5 text-left hover:bg-superficie-2"
                    >
                      <span className="min-w-0">
                        <span className="block text-xs text-texto-tenue">Derivado a</span>
                        <span className="block truncate text-md font-semibold text-accent">
                          {casoId(d.id)} · {d.flujo_titulo}
                        </span>
                      </span>
                      <Badge tone={e.tone}>{e.label}</Badge>
                    </button>
                  );
                })}
              </div>
            </Card>
          )}

        </div>
      </div>
    </>
  );
}

// --------------------------------------------------------------------------- //
// Piezas
// --------------------------------------------------------------------------- //
function Antecedentes({ hc }) {
  return (
    <Card className="overflow-hidden p-0">
      {/* Tono ámbar («prestá atención»), no los colores de categoría de nodo: los
          antecedentes no son un paso del flujo, y esa paleta no tiene variante
          oscura ni está pensada para llevar texto encima. */}
      <div className="flex items-center justify-between gap-2 border-b border-division bg-badge-amber-bg px-xl py-3.5">
        <span className="flex items-center gap-2 text-md font-bold text-badge-amber-fg">
          <Icon name="clipboard" size={17} /> Historia clínica · antecedentes
        </span>
        <span className="text-xs text-badge-amber-fg opacity-80">solo lectura</span>
      </div>
      <dl className="grid gap-3.5 px-xl py-lg sm:grid-cols-2">
        <Dato k="Alergias" v={<span className={hc.alergias ? "text-danger" : "text-texto-debil"}>{hc.alergias || "—"}</span>} />
        <Dato k="Condiciones" v={hc.condiciones || "—"} />
      </dl>
    </Card>
  );
}

function PanelSupervision({ caso, ejecutar, ocupado }) {
  const [modal, setModal] = useState(null);
  return (
    <Card className="p-xl">
      <h3 className="mb-3.5 text-xs font-bold tracking-wide text-texto-tenue">SUPERVISIÓN</h3>
      <div className="flex flex-col gap-3">
        <Field label="Prioridad">
          <Select
            value={caso.prioridad}
            disabled={ocupado}
            onChange={(e) => ejecutar(
              () => api.post(`/casos/${caso.id}/priorizar/`, { prioridad: e.target.value }),
              "Prioridad actualizada",
            )}
          >
            <option value="normal">Normal</option>
            <option value="alta">Alta</option>
            <option value="urgente">Urgente</option>
          </Select>
        </Field>
        <Button variant="secondary" disabled={ocupado} onClick={() => setModal("reasignar")}>Reasignar</Button>
        <Button variant="danger" disabled={ocupado} onClick={() => setModal("cancelar")}>Cancelar caso</Button>
      </div>
      {/* Los dos modales son los mismos de Supervisión: resuelven solos sus datos
          y su mutación, así que esta pantalla no repite la lógica. */}
      {modal === "reasignar" && <ReasignarModal caso={caso} onClose={() => setModal(null)} onDone={() => setModal(null)} />}
      {modal === "cancelar" && <CancelarModal caso={caso} onClose={() => setModal(null)} onDone={() => setModal(null)} />}
    </Card>
  );
}

function PanelPaso({ caso, cerrado, ocupado, ejecutar, hc }) {
  if (!caso.nodo_actual && !cerrado) {
    return (
      <Card className="p-lg sm:p-xxl">
        <h3 className="text-lg font-bold">Sin iniciar</h3>
        <p className="my-2 text-md text-texto-debil">
          El caso todavía no arrancó por el flujo. Iniciá para colocarlo en el primer paso.
        </p>
        <Button disabled={ocupado} onClick={() => ejecutar(() => api.post(`/casos/${caso.id}/iniciar/`), "Caso iniciado")}>
          {ocupado ? "Iniciando…" : "Iniciar caso"}
        </Button>
      </Card>
    );
  }

  if (cerrado) {
    return (
      <Card className="flex items-center gap-3 p-lg sm:p-xxl">
        <span className="flex size-9 items-center justify-center rounded-pill bg-badge-green-bg text-badge-green-fg">✓</span>
        <div>
          <div className="text-lg font-bold">Caso cerrado</div>
          <div className="text-md text-texto-debil">Este caso completó su recorrido.</div>
        </div>
      </Card>
    );
  }

  if (caso.esperando) {
    return (
      <Card className="p-lg sm:p-xxl">
        <CabeceraPaso tipo={caso.nodo_tipo} titulo={caso.paso_actual} />
        <p className="text-md text-texto-suave">
          El caso está <strong>esperando el resultado de un estudio</strong> derivado a otra área.
          Cuando el estudio se realice, el caso vuelve solo y vas a poder continuar la atención.
        </p>
      </Card>
    );
  }

  if (caso.responsables?.length > 0 && !caso.puede_tomar) {
    return (
      <Card className="p-lg sm:p-xxl">
        <CabeceraPaso tipo={caso.nodo_tipo} titulo={caso.paso_actual} />
        <p className="text-md text-texto-suave">
          Este paso lo realiza <strong>{caso.responsables.map((g) => g.nombre).join(", ")}</strong>.
          No integrás {caso.responsables.length === 1 ? "ese grupo" : "esos grupos"}, así que no podés ejecutarlo.
        </p>
      </Card>
    );
  }

  const tipo = caso.nodo_tipo;
  if (tipo === "atencion" && caso.nodo_con_fila && !caso.llamado && !caso.ausente) {
    return (
      <Card className="p-lg sm:p-xxl">
        <CabeceraPaso tipo="atencion" titulo={caso.paso_actual} />
        <p className="text-md text-texto-suave">
          El paciente está en la <strong>sala de espera</strong>. Será atendido cuando se lo llame
          desde un box, en la pantalla <strong>«Filas de espera»</strong>.
        </p>
      </Card>
    );
  }
  if (tipo === "cama") return <PasoCama caso={caso} ocupado={ocupado} ejecutar={ejecutar} />;
  if (tipo === "form") return <PasoFormulario caso={caso} ocupado={ocupado} ejecutar={ejecutar} />;
  if (tipo === "atencion") return <PasoAtencion caso={caso} ocupado={ocupado} ejecutar={ejecutar} hc={hc} />;
  if (tipo === "espera") {
    return <PasoSimple caso={caso} ocupado={ocupado} ejecutar={ejecutar}
      texto="El caso está en la fila. Cuando sea llamado, continúa al siguiente paso." accion="Llamar y continuar" />;
  }
  if (tipo === "tiempo") {
    return <PasoSimple caso={caso} ocupado={ocupado} ejecutar={ejecutar}
      texto="El caso está en pausa hasta cumplir el tiempo. Reactivá para continuar." accion="Reactivar" />;
  }

  return (
    <Card className="p-lg sm:p-xxl">
      <h3 className="text-lg font-bold">{caso.paso_actual}</h3>
      <p className="mt-2 text-md text-texto-debil">Este paso no requiere una acción manual.</p>
    </Card>
  );
}

/**
 * Paso «Asignar cama»: el paciente espera una cama del sector.
 *
 * Se listan las camas libres y se elige una. No se asigna sola a propósito: qué
 * cama le toca a quién depende de aislamiento, del sexo de la sala y de la
 * gravedad, y adivinarlo se paga caro.
 */
function PasoCama({ caso, ocupado, ejecutar }) {
  const q = useQuery({
    queryKey: ["camas-disponibles", caso.id],
    queryFn: () => api.get(`/casos/${caso.id}/cama/`),
  });
  const camas = q.data?.camas || [];

  return (
    <Card className="p-lg sm:p-xxl">
      <CabeceraPaso tipo="cama" titulo={caso.paso_actual} />
      <AvisoCoberturaPendiente caso={caso} className="mb-lg" />
      {q.isLoading ? (
        <Skeleton className="h-24" />
      ) : camas.length === 0 ? (
        /* Sin camas el caso no avanza, y eso es información operativa: el
           sector está lleno. Decirlo es más útil que un panel vacío. */
        <div className="flex items-start gap-2 rounded-md bg-badge-amber-bg px-3.5 py-3 text-md text-badge-amber-fg">
          <Icon name="alert" size={16} className="mt-0.5 flex-none" />
          <span>
            No hay camas libres en el sector. El paciente queda esperando; se lo
            puede internar apenas se libere una, desde acá o desde{" "}
            <strong>Internación</strong>.
          </span>
        </div>
      ) : (
        <>
          <p className="mb-3 text-md text-texto-suave">
            {camas.length === 1 ? "Hay 1 cama libre" : `Hay ${camas.length} camas libres`} en el sector.
          </p>
          <div className="grid grid-cols-[repeat(auto-fill,minmax(9rem,1fr))] gap-2">
            {camas.map((c) => (
              <button
                key={c.id}
                disabled={ocupado}
                onClick={() => ejecutar(
                  () => api.post(`/casos/${caso.id}/cama/`, { cama_id: c.id }),
                  `Internado en la cama ${c.nombre}`,
                )}
                className="flex flex-col gap-0.5 rounded-md border border-borde px-3 py-2.5 text-left transition-colors hover:border-accent-100 hover:bg-accent-50 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <span className="font-mono text-md font-bold">{c.nombre}</span>
                <span className="text-sm text-texto-tenue">{c.sector}</span>
              </button>
            ))}
          </div>
        </>
      )}
    </Card>
  );
}

/**
 * Dónde está internado y qué se puede hacer desde ahí.
 *
 * Va en la columna de información y no en el panel del paso: la cama acompaña
 * al paciente por varios pasos del flujo —evolución, conducta— y el pase o el
 * egreso pueden hacerse en cualquiera de ellos.
 */
// Los motivos son los del modelo (`EstadiaCama.Egreso`), menos «pase»: eso se
// hace con el botón de al lado y no es una salida de internación.
//
// Sin preguntarlo, TODO egreso quedaba registrado como «alta» —incluido un
// fallecimiento—. El recorrido del paciente mentía en el único lugar donde se
// mira cuando alguien reclama, no se podía contar mortalidad ni derivaciones
// por sector, y el trámite administrativo había que armarlo fuera del sistema.
const MOTIVOS_EGRESO = [
  { valor: "alta", label: "Alta" },
  { valor: "derivacion", label: "Derivación a otra institución" },
  { valor: "fallecimiento", label: "Fallecimiento" },
];

function PanelCama({ caso, ejecutar, ocupado }) {
  const [pasando, setPasando] = useState(false);
  const [egresando, setEgresando] = useState(false);
  const [motivo, setMotivo] = useState("alta");
  // `activa=true`: sin eso la lista ofrecía camas dadas de baja y el motor las
  // rechazaba después, con un error que contradice lo que la pantalla acaba de
  // mostrar. Enfermería deja de confiar en la lista de camas libres, que es el
  // activo entero del módulo.
  const q = useQuery({
    queryKey: ["camas-libres", caso.institucion],
    queryFn: () => api.get(
      `/camas/?area__institucion=${caso.institucion}&estado=libre&activa=true&page_size=200`,
    ),
    enabled: pasando,
  });
  const camas = q.data?.results || [];

  return (
    <Card className="p-xl">
      <h3 className="mb-3 text-xs font-bold tracking-wide text-texto-tenue">INTERNACIÓN</h3>
      <div className="flex items-center gap-2.5">
        <span className="flex size-9 flex-none items-center justify-center rounded-md bg-accent-50 text-accent">
          <Icon name="bed" size={17} />
        </span>
        <div className="min-w-0">
          <div className="font-mono text-md font-bold">{caso.cama.nombre}</div>
          <div className="truncate text-sm text-texto-tenue">
            {caso.cama.sector} · hace {antiguedad(caso.cama.desde)}
          </div>
        </div>
      </div>

      {pasando ? (
        <div className="mt-3 flex flex-col gap-2">
          <div className="text-sm font-semibold text-texto-suave">Pasar a otra cama</div>
          {q.isLoading ? (
            <Skeleton className="h-16" />
          ) : camas.length === 0 ? (
            <p className="text-sm text-texto-tenue">No hay camas libres en la institución.</p>
          ) : (
            <div className="flex max-h-48 flex-col gap-1 overflow-y-auto">
              {camas.map((c) => (
                <button
                  key={c.id}
                  disabled={ocupado}
                  onClick={() => ejecutar(
                    () => api.post(`/casos/${caso.id}/pase/`, { cama_id: c.id }),
                    `Pasó a la cama ${c.nombre}`,
                  )}
                  className="flex items-baseline justify-between gap-2 rounded-md border border-division px-2.5 py-1.5 text-left hover:bg-superficie-2"
                >
                  <span className="font-mono text-base font-bold">{c.nombre}</span>
                  <span className="truncate text-sm text-texto-tenue">{c.sector}</span>
                </button>
              ))}
            </div>
          )}
          <Button size="sm" variant="secondary" onClick={() => setPasando(false)}>Cancelar</Button>
        </div>
      ) : egresando ? (
        <div className="mt-3 flex flex-col gap-2.5">
          <Field label="Motivo del egreso">
            <Select value={motivo} onChange={(e) => setMotivo(e.target.value)}>
              {MOTIVOS_EGRESO.map((m) => (
                <option key={m.valor} value={m.valor}>{m.label}</option>
              ))}
            </Select>
          </Field>
          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              disabled={ocupado}
              onClick={() => {
                setEgresando(false);
                ejecutar(
                  () => api.post(`/casos/${caso.id}/egreso-cama/`, { motivo }),
                  "Egresó de internación · la cama quedó en higiene",
                );
              }}
            >
              Registrar egreso
            </Button>
            <Button size="sm" variant="secondary" onClick={() => setEgresando(false)}>Cancelar</Button>
          </div>
        </div>
      ) : (
        <div className="mt-3 flex flex-wrap gap-2">
          <Button size="sm" variant="secondary" disabled={ocupado} onClick={() => setPasando(true)}>
            Pase de sector
          </Button>
          <Button size="sm" variant="secondary" disabled={ocupado} onClick={() => setEgresando(true)}>
            Egreso
          </Button>
        </div>
      )}
    </Card>
  );
}

function CabeceraPaso({ tipo, titulo }) {
  const cat = nombreNodo(tipo);
  return (
    <div className="mb-lg flex items-center gap-2.5">
      <span
        className="flex size-8 shrink-0 items-center justify-center rounded-md border"
        style={{ background: `var(--color-nodo-${tipo}-tint)`, borderColor: `var(--color-nodo-${tipo}-bd)` }}
      >
        <span className="size-2.5 rounded-sm" style={{ background: `var(--color-nodo-${tipo}-sol)` }} />
      </span>
      <div>
        <div className="text-micro font-bold tracking-wide text-texto-tenue">{cat.toUpperCase()}</div>
        <div className="text-lg font-bold">{titulo}</div>
      </div>
    </div>
  );
}

function PasoFormulario({ caso, ocupado, ejecutar }) {
  const [valores, setValores] = useState({});
  const nodo = useDetalle("nodos", caso.nodo_actual);
  const form = useDetalle("formularios", nodo.data?.formulario, { enabled: !!nodo.data?.formulario });

  if (nodo.isLoading || (nodo.data?.formulario && form.isLoading)) {
    return <Card className="flex flex-col gap-3 p-lg sm:p-xxl">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-14" />)}</Card>;
  }
  const campos = form.data?.campos || [];
  // Un valor fuera del rango del campo lo rechaza el motor: no tiene sentido
  // mandar el pedido para que vuelva con error, y menos con el paciente delante.
  const fueraDeRango = campos.some((c) => {
    if (c.tipo !== "numero") return false;
    const v = String(valores[c.id] ?? "").trim();
    if (v === "") return false;
    const n = Number(v.replace(",", "."));
    return Number.isNaN(n)
      || (c.minimo != null && n < c.minimo)
      || (c.maximo != null && n > c.maximo);
  });
  const errores = Object.fromEntries(campos.map((c) => [c.id, errorCampo(c, valores[c.id])]));
  const hayErrores = fueraDeRango || Object.values(errores).some(Boolean);

  return (
    <Card className="p-lg sm:p-xxl">
      <CabeceraPaso tipo="form" titulo={caso.paso_actual} />
      {campos.length === 0 ? (
        <p className="text-md text-texto-debil">Este formulario no tiene campos definidos.</p>
      ) : (
        <div className="flex flex-col gap-3.5">
          {campos.map((c) => (
            <Field key={c.id} label={c.label + (c.requerido ? " *" : "")} hint={c.ayuda} error={errores[c.id]}>
              <CampoInput
                campo={c}
                value={valores[c.id] ?? ""}
                institucionId={caso.institucion}
                onChange={(v) => setValores((p) => ({ ...p, [c.id]: v }))}
              />
            </Field>
          ))}
        </div>
      )}
      <AvisoCoberturaPendiente caso={caso} className="mt-xl" />
      <Button
        className="mt-xl"
        disabled={ocupado || hayErrores}
        onClick={() => ejecutar(() => api.post(`/casos/${caso.id}/avanzar/`, { valores }), "Paso completado")}
      >
        {ocupado ? "Guardando…" : "Completar y avanzar"}
      </Button>
    </Card>
  );
}

function CampoInput({ campo, value, onChange, institucionId, id, "aria-describedby": descripcion, "aria-invalid": invalido }) {
  const props = { id, "aria-describedby": descripcion, "aria-invalid": invalido };
  if (campo.tipo === "texto_largo") return <Textarea {...props} value={value} onChange={(e) => onChange(e.target.value)} />;
  if (campo.tipo === "fecha") return <Input {...props} type="date" value={value} onChange={(e) => onChange(e.target.value)} />;
  if (campo.tipo === "hora") return <Input {...props} type="time" value={value} onChange={(e) => onChange(e.target.value)} />;
  if (campo.tipo === "email") return <Input {...props} type="email" value={value} onChange={(e) => onChange(e.target.value)} />;
  if (campo.tipo === "telefono") return <Input {...props} type="tel" value={value} onChange={(e) => onChange(e.target.value)} />;
  if (campo.tipo === "booleano") return <Select {...props} value={value === "" ? "" : String(value)}
    onChange={(e) => onChange(e.target.value === "" ? "" : e.target.value === "true")}>
    <option value="">Seleccionar…</option><option value="true">Sí</option><option value="false">No</option>
  </Select>;
  if (campo.tipo === "seleccion_multiple") {
    const seleccionados = Array.isArray(value) ? value : [];
    return <div {...props} role="group" aria-label={campo.label} className="flex flex-col gap-2 rounded-md border border-campo-borde p-3">
      {(campo.opciones || []).map((o) => <label key={o} className="flex items-center gap-2 text-base">
        <input type="checkbox" checked={seleccionados.includes(o)} onChange={(e) =>
          onChange(campo.opciones.filter((op) => e.target.checked ? (op === o || seleccionados.includes(op)) : (op !== o && seleccionados.includes(op))))} />
        {o}
      </label>)}
    </div>;
  }
  if (campo.tipo === "numero") return <CampoNumero campo={campo} value={value} onChange={onChange} inputProps={props} />;
  if (campo.tipo === "seleccion_unica") {
    return (
      <Select {...props} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">Seleccionar…</option>
        {(campo.opciones || []).map((o) => <option key={o} value={o}>{o}</option>)}
      </Select>
    );
  }
  if (campo.tipo === "archivo") return <CampoArchivo value={value} onChange={onChange} institucionId={institucionId} inputProps={props} />;
  return <Input {...props} value={value} onChange={(e) => onChange(e.target.value)} />;
}

function errorCampo(campo, valor) {
  if (valor == null || valor === "") return undefined;
  if (campo.tipo === "email" && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(valor).trim()))
    return "Ingresá un correo electrónico válido.";
  if (campo.tipo === "telefono") {
    const texto = String(valor).trim();
    const digitos = texto.replace(/\D/g, "");
    if (!/^\+?[0-9 ()-]+$/.test(texto) || digitos.length < 7 || digitos.length > 15)
      return "Usá entre 7 y 15 dígitos; se admite + inicial y separadores.";
  }
  if (campo.tipo === "hora" && !/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(String(valor)))
    return "Ingresá una hora entre 00:00 y 23:59.";
  return undefined;
}

function valorMostrado(valor) {
  if (valor.campo_tipo === "booleano") return valor.valor === "true" ? "Sí" : valor.valor === "false" ? "No" : "—";
  if (valor.campo_tipo === "seleccion_multiple") {
    try {
      const opciones = JSON.parse(valor.valor);
      return Array.isArray(opciones) && opciones.length ? opciones.join(" · ") : "—";
    } catch { return "—"; }
  }
  return valor.valor || "—";
}

/**
 * Campo numérico: peso, temperatura, tensión, dosis.
 *
 * Antes todo era texto libre y «Temperatura» podía quedar con «treinta y ocho» o
 * con «386» por un punto que no se tipeó. El motor ahora lo rechaza, pero un
 * error recién al apretar «Completar y avanzar» con el paciente delante es tarde:
 * `type="number"` con el rango del campo lo dice mientras se escribe, y la unidad
 * al lado evita el «38» que era en Fahrenheit.
 */
function CampoNumero({ campo, value, onChange, inputProps }) {
  const fuera =
    String(value).trim() !== "" &&
    ((campo.minimo != null && Number(value) < campo.minimo) ||
      (campo.maximo != null && Number(value) > campo.maximo));
  return (
    <div>
      <div className="flex items-center gap-2">
        <Input
          {...inputProps}
          type="number"
          step="any"
          min={campo.minimo ?? undefined}
          max={campo.maximo ?? undefined}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          aria-invalid={fuera || undefined}
        />
        {campo.unidad && <span className="flex-none text-md text-texto-debil">{campo.unidad}</span>}
      </div>
      {fuera && (
        <div className="mt-1 text-sm text-danger">
          {campo.minimo != null && campo.maximo != null
            ? `Tiene que estar entre ${campo.minimo} y ${campo.maximo}${campo.unidad ? ` ${campo.unidad}` : ""}.`
            : campo.minimo != null
              ? `No puede ser menor que ${campo.minimo}${campo.unidad ? ` ${campo.unidad}` : ""}.`
              : `No puede ser mayor que ${campo.maximo}${campo.unidad ? ` ${campo.unidad}` : ""}.`}
        </div>
      )}
    </div>
  );
}

function nombreArchivo(ref) {
  const s = String(ref || "");
  return s.split(/[\\/]/).filter(Boolean).pop() || s;
}

function CampoArchivo({ value, onChange, institucionId, inputProps }) {
  const toast = useToast();
  const [nombreVisible, setNombreVisible] = useState("");
  const subir = useAccion((file) => api.upload(file, { institucion: institucionId }), {
    invalida: [],
    onError: (e) => toast.deError(e, "No se pudo subir el archivo."),
  });
  return (
    <div className="flex items-center gap-2.5">
      <input
        {...inputProps}
        type="file"
        disabled={subir.isPending}
        onChange={(e) => {
          const file = e.target.files?.[0];
          if (file) {
            subir.mutate(file, {
              onSuccess: (r) => {
                setNombreVisible(r.nombre || nombreArchivo(r.ruta));
                onChange(r.ruta || r.url || r.nombre);
              },
            });
          }
        }}
        className="text-md file:mr-2 file:rounded-md file:border file:border-accent-100 file:bg-accent-50 file:px-2.5 file:py-1 file:text-base file:font-semibold file:text-accent"
      />
      {subir.isPending && <span className="text-sm text-texto-tenue">Subiendo…</span>}
      {value && !subir.isPending && <span className="text-base text-texto-suave">✓ {nombreVisible || nombreArchivo(value)}</span>}
    </div>
  );
}

function PasoAtencion({ caso, ocupado, ejecutar, hc }) {
  const toast = useToast();
  const { user } = useAuth();
  const realizandoEstudio = !!caso.estudio_tipo;
  const [titulo, setTitulo] = useState(caso.paso_actual || "");
  const [contenido, setContenido] = useState("");
  const [firmada, setFirmada] = useState(false);
  const [confirmandoFirma, setConfirmandoFirma] = useState(false);
  const [tipoEstudio, setTipoEstudio] = useState("");
  const [areaEstudio, setAreaEstudio] = useState("");
  const [detalleReceta, setDetalleReceta] = useState("");
  const [motivoIc, setMotivoIc] = useState("");
  const [areaIc, setAreaIc] = useState("");
  const [resultado, setResultado] = useState("");
  const [archivo, setArchivo] = useState("");

  const estudios = hc?.estudios || [];
  const recetas = hc?.recetas || [];
  const enviarAtencion = () => ejecutar(
    () => api.post(`/casos/${caso.id}/avanzar/`, {
      titulo, contenido, firmada,
      ...(realizandoEstudio ? { resultado, archivo } : {}),
    }),
    realizandoEstudio ? "Resultado cargado y paso cerrado" : firmada ? "Atención firmada y registrada; caso avanzado" : "Atención registrada sin firmar; caso avanzado",
  );

  // Áreas a las que se puede derivar: las que tienen flujo publicado derivable.
  const flujos = useLista("flujos", { institucion: caso.institucion, pageSize: 100 }, { enabled: !realizandoEstudio });
  const areasDestino = [];
  const vistas = new Set();
  for (const f of flujos.filas) {
    const pub = (f.versiones || []).some((v) => v.estado === "publicada");
    if (pub && f.origen_inicio !== "manual" && f.area && f.area !== caso.area_actual && !vistas.has(f.area)) {
      vistas.add(f.area);
      areasDestino.push({ id: f.area, nombre: f.area_nombre });
    }
  }

  // Rellamar no recarga el caso: es feedback liviano sobre la pantalla de la sala.
  const rellamar = useAccion(() => api.post(`/casos/${caso.id}/rellamar/`), {
    invalida: [],
    onError: (e) => toast.deError(e, "No se pudo rellamar."),
  });
  const [rellamos, setRellamos] = useState(0);

  /*
   * Dado por ausente: la única acción honesta es reencolarlo si aparece.
   * Ofrecer el formulario de atención sería invitar a asentar en la historia
   * clínica una atención que no ocurrió.
   */
  if (caso.ausente) {
    return (
      <Card className="p-lg sm:p-xxl">
        <CabeceraPaso tipo="atencion" titulo={caso.paso_actual} />
        <div className="flex flex-wrap items-center gap-3 rounded-md border border-borde bg-superficie-2 px-3.5 py-3">
          <Icon name="alert" size={18} className="shrink-0 text-texto-tenue" />
          <div className="min-w-40 flex-1 text-md text-texto-suave">
            No se presentó cuando se lo llamó. Salió de la cola y el box quedó
            libre. Si aparece, vuelve a la cola <strong>al final</strong>: ya se
            llamó a los que estaban después.
          </div>
          <Button
            size="sm"
            disabled={ocupado}
            onClick={() => ejecutar(
              () => api.post(`/casos/${caso.id}/devolver/`),
              "Volvió a la cola, al final",
            )}
          >
            Apareció · volver a la cola
          </Button>
        </div>
      </Card>
    );
  }

  return (
    <Card className="p-lg sm:p-xxl">
      <CabeceraPaso tipo="atencion" titulo={caso.paso_actual} />

      {/* El cartel preguntaba «¿No se presentó?» y la única respuesta posible era
          rellamar. Si el paciente no aparecía nunca, quedaba llamado para
          siempre: el box figuraba ocupado y el caso contaba como en atención. */}
      {caso.nodo_con_fila && caso.llamado && (
        <div className="mb-lg flex flex-wrap items-center gap-3 rounded-md border border-badge-amber-fg/25 bg-badge-amber-bg px-3.5 py-3">
          <Icon name="enter" size={18} className="shrink-0 text-badge-amber-fg" />
          <div className="min-w-40 flex-1 text-md text-badge-amber-fg">
            Paciente llamado{caso.llamado_box ? <> a <strong>{caso.llamado_box}</strong></> : ""}.
            {rellamos > 0
              ? <> Se rellamó {rellamos === 1 ? "una vez" : `${rellamos} veces`} — mirá la pantalla de la sala.</>
              : <> ¿No se presentó?</>}
          </div>
          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              variant="secondary"
              disabled={rellamar.isPending || ocupado}
              onClick={() => rellamar.mutate(undefined, { onSuccess: () => setRellamos((n) => n + 1) })}
            >
              {rellamar.isPending ? "Rellamando…" : "Rellamar"}
            </Button>
            {/* Vuelve a SU lugar en la cola: la demora no fue del paciente. */}
            <Button
              size="sm"
              variant="secondary"
              disabled={ocupado}
              onClick={() => ejecutar(
                () => api.post(`/casos/${caso.id}/devolver/`),
                "Volvió a la cola, en su lugar",
              )}
            >
              Volver a la cola
            </Button>
            <Button
              size="sm"
              variant="secondary"
              disabled={ocupado}
              onClick={() => ejecutar(
                () => api.post(`/casos/${caso.id}/ausente/`),
                "Marcado como ausente · el box quedó libre",
              )}
            >
              No se presentó
            </Button>
          </div>
        </div>
      )}

      {realizandoEstudio && (
        <p className="mb-3 text-base text-texto-debil">
          Estudio a realizar: <strong className="text-texto-medio">{caso.estudio_tipo}</strong>
        </p>
      )}

      <div className="flex flex-col gap-3.5">
        <Field label="Título de la atención">
          <Input value={titulo} onChange={(e) => setTitulo(e.target.value)} />
        </Field>
        <Field label={realizandoEstudio ? "Informe / observaciones" : "Evolución / observaciones"}>
          <Textarea value={contenido} onChange={(e) => setContenido(e.target.value)} placeholder="Lo que se asienta en la historia clínica…" />
        </Field>
        <Checkbox checked={firmada} onChange={(e) => setFirmada(e.target.checked)} label="Firmar la entrada" />
      </div>

      {realizandoEstudio ? (
        <div className="mt-xl flex flex-col gap-3.5 border-t border-division pt-lg">
          <Field label="Resultado del estudio">
            <Select value={resultado} onChange={(e) => setResultado(e.target.value)}>
              <option value="">— Sin especificar —</option>
              <option value="normal">Normal</option>
              <option value="alterado">Alterado</option>
            </Select>
          </Field>
          <Field label="Archivo del estudio (opcional)">
            <CampoArchivo value={archivo} onChange={setArchivo} institucionId={caso.institucion} />
          </Field>
        </div>
      ) : (
        <div className="mt-xl flex flex-col gap-lg border-t border-division pt-lg">
          <section>
            <h4 className="mb-2 text-base font-bold text-texto-suave">Solicitar estudio</h4>
            <div className="flex flex-wrap gap-2">
              <Input
                className="min-w-48 flex-1"
                value={tipoEstudio}
                onChange={(e) => setTipoEstudio(e.target.value)}
                placeholder="Ej.: Radiografía de tórax"
              />
              <Button
                variant="secondary"
                disabled={ocupado || !tipoEstudio.trim()}
                onClick={() => ejecutar(
                  () => api.post(`/casos/${caso.id}/estudio/`, {
                    tipo: tipoEstudio.trim(),
                    ...(areaEstudio ? { area_id: Number(areaEstudio) } : {}),
                  }),
                  "Estudio solicitado",
                )}
              >
                Solicitar
              </Button>
            </div>
            <Select className="mt-2" size="sm" aria-label="Destino del estudio" value={areaEstudio} onChange={(e) => setAreaEstudio(e.target.value)}>
              <option value="">Registrar en la HC (sin derivar)</option>
              {areasDestino.map((a) => (
                <option key={a.id} value={a.id}>Derivar a {a.nombre} (el caso espera la vuelta)</option>
              ))}
            </Select>
            {estudios.length > 0 && (
              <ul className="mt-2.5 flex flex-col gap-1.5">
                {estudios.map((e) => (
                  <li key={e.id} className="flex items-center justify-between gap-2.5 rounded-md border border-borde bg-superficie-2 px-3 py-1.5 text-md">
                    <span className="text-texto-medio">{e.tipo}{e.resultado_display ? ` · ${e.resultado_display}` : ""}</span>
                    <Badge tone={e.realizado ? "green" : "amber"}>{e.realizado ? "realizado" : "pendiente"}</Badge>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section>
            <h4 className="mb-2 text-base font-bold text-texto-suave">Interconsulta a otra área</h4>
            <Input value={motivoIc} onChange={(e) => setMotivoIc(e.target.value)} placeholder="Motivo (ej.: descartar foco neurológico)" />
            <div className="mt-2 flex flex-wrap gap-2">
              <Select className="min-w-40 flex-1" size="sm" aria-label="Área de la interconsulta" value={areaIc} onChange={(e) => setAreaIc(e.target.value)}>
                <option value="">— Elegir área —</option>
                {areasDestino.map((a) => <option key={a.id} value={a.id}>{a.nombre}</option>)}
              </Select>
              <Button
                variant="secondary"
                disabled={ocupado || !areaIc}
                onClick={() => ejecutar(
                  () => api.post(`/casos/${caso.id}/interconsulta/`, { area_id: Number(areaIc), motivo: motivoIc.trim() }),
                  "Interconsulta solicitada",
                )}
              >
                Derivar y esperar
              </Button>
            </div>
          </section>

          <TrasladoExterno caso={caso} ocupado={ocupado} ejecutar={ejecutar} />

          <Insumos caso={caso} ocupado={ocupado} toast={toast} />

          <ListaConAlta
            label="Emitir receta"
            placeholder="Medicación / indicaciones"
            value={detalleReceta}
            onChange={setDetalleReceta}
            disabled={ocupado}
            onAgregar={() => ejecutar(
              () => api.post(`/casos/${caso.id}/receta/`, { detalle: detalleReceta.trim() }),
              "Receta emitida",
            )}
            items={recetas.map((r) => ({ id: r.id, txt: r.detalle, tag: r.activa ? "activa" : "" }))}
            vacio="Sin recetas."
          />
        </div>
      )}

      <AvisoCoberturaPendiente caso={caso} className="mt-xl" />
      <Button
        className="mt-xl"
        disabled={ocupado}
        onClick={() => firmada ? setConfirmandoFirma(true) : enviarAtencion()}
      >
        {ocupado ? "Registrando…" : firmada ? "Firmar, registrar y avanzar" : realizandoEstudio ? "Registrar sin firmar y cerrar paso" : "Registrar sin firmar y avanzar"}
      </Button>
      {confirmandoFirma && <ConfirmDialog
        title="Confirmar firma de la atención"
        confirmar="Firmar y avanzar"
        cargando={ocupado}
        onClose={() => setConfirmandoFirma(false)}
        onConfirmar={() => { setConfirmandoFirma(false); enviarAtencion(); }}
      >
        <p>Paciente: <strong>{caso.ciudadano_nombre || casoId(caso.id)}</strong>.</p>
        <p className="mt-2">Firma: <strong>{user?.nombre_completo || user?.email}</strong>.</p>
        <p className="mt-2">La entrada quedará sellada y el caso avanzará. Después no podrás editarla; una corrección requerirá un nuevo registro.</p>
      </ConfirmDialog>}
    </Card>
  );
}

/**
 * Insumos usados en esta atención.
 *
 * Registrarlo acá y no en Farmacia es lo que hace que el consumo quede imputado
 * al paciente: es la diferencia entre «bajaron 3 ampollas del botiquín» y «a
 * esta persona se le dieron 3 ampollas de este lote», que es lo único que sirve
 * cuando hay que responder un retiro de ANMAT.
 *
 * El depósito no se elige: es el del área donde se está atendiendo. Preguntarlo
 * cada vez sería pedirle a quien atiende que sepa algo que el sistema ya sabe.
 */
function Insumos({ caso, ocupado, toast }) {
  const [busca, setBusca] = useState("");
  const [cantidades, setCantidades] = useState({});

  const depositos = useLista(
    "depositos",
    { institucion: caso.institucion, activo: true, pageSize: 50 },
  );
  // El botiquín del área donde se atiende; si no hay, la central.
  const deposito = useMemo(() => {
    const d = depositos.filas;
    return d.find((x) => x.area === caso.area_actual) || d.find((x) => x.central) || d[0];
  }, [depositos.filas, caso.area_actual]);

  const stock = useQuery({
    queryKey: ["stock-consumo", deposito?.id, busca],
    queryFn: () => api.get(
      `/stock/?deposito=${deposito.id}&search=${encodeURIComponent(busca)}&page_size=40`
    ),
    enabled: !!deposito && busca.trim().length >= 2,
  });

  const usados = useQuery({
    queryKey: ["consumos-caso", caso.id],
    queryFn: () => api.get(`/movimientos-stock/?caso=${caso.id}&tipo=consumo&page_size=50`),
  });

  // Se agrupa por insumo: la búsqueda devuelve un renglón por lote y quien
  // atiende elige un insumo, no un lote —de eso se ocupa el motor—.
  const opciones = useMemo(() => {
    const m = new Map();
    for (const e of stock.data?.results || []) {
      if (!m.has(e.insumo)) {
        m.set(e.insumo, { id: e.insumo, nombre: e.insumo_nombre, unidad: e.unidad, total: 0 });
      }
      m.get(e.insumo).total += e.cantidad;
    }
    return [...m.values()].filter((o) => o.total > 0);
  }, [stock.data]);

  // Clave de operación (#172): se reusa al reintentar el mismo consumo. El
  // componente sigue montado tras el éxito, por eso se limpia en onSuccess: si
  // no, registrar el mismo insumo y cantidad otra vez se tomaría por repetición.
  const claves = useRef(new Map());
  const registrar = useAccion(
    ({ insumo, cantidad }) => {
      const ruta = "/movimientos-stock/consumo/";
      const datos = { deposito: deposito.id, insumo, cantidad, caso: caso.id };
      return api.post(ruta, { ...datos, clave: claveDeOperacion(claves.current, ruta, datos) });
    },
    {
      invalida: [],
      onSuccess: (_, { nombre }) => {
        claves.current.clear();
        toast.ok(`${nombre} registrado`);
        setCantidades({});
        usados.refetch();
        stock.refetch();
      },
      onError: (e) => toast.deError(e, "No se pudo registrar el consumo."),
    },
  );

  if (!depositos.isLoading && !deposito) return null; // la institución no usa farmacia

  return (
    <section className="rounded-md border border-borde p-3.5">
      <h4 className="mb-2 text-base font-bold text-texto-suave">
        Insumos usados
        {deposito && <span className="font-normal text-texto-tenue"> · {deposito.nombre}</span>}
      </h4>

      {(usados.data?.results || []).length > 0 && (
        <ul className="mb-2.5 flex flex-col gap-1">
          {usados.data.results.map((m) => (
            <li key={m.id} className="flex items-baseline justify-between gap-2 text-base">
              <span className="min-w-0 truncate">{m.cantidad} × {m.insumo_nombre}</span>
              {m.lote_numero && (
                <span className="whitespace-nowrap font-mono text-sm text-texto-tenue">
                  lote {m.lote_numero}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}

      <Input
        value={busca}
        onChange={(e) => setBusca(e.target.value)}
        placeholder="Buscar un insumo del botiquín…"
        aria-label="Buscar insumo"
        disabled={ocupado || !deposito}
      />

      {busca.trim().length >= 2 && (
        stock.isLoading ? (
          <Skeleton className="mt-2 h-14" />
        ) : opciones.length === 0 ? (
          /* Que no haya es información: hay que pedir reposición, no seguir
             buscando con otras palabras. */
          <p className="mt-2 text-sm text-texto-tenue">
            No hay stock de eso en {deposito?.nombre}.
          </p>
        ) : (
          <div className="mt-2 flex flex-col gap-1.5">
            {opciones.map((o) => (
              <div key={o.id} className="flex flex-wrap items-center gap-2">
                <span className="min-w-0 flex-1 truncate text-base">
                  {o.nombre}
                  <span className="text-texto-tenue"> · hay {o.total} {o.unidad}</span>
                </span>
                <Input
                  type="number"
                  min="1"
                  max={o.total}
                  value={cantidades[o.id] ?? 1}
                  onChange={(e) => setCantidades({ ...cantidades, [o.id]: e.target.value })}
                  aria-label={`Cantidad de ${o.nombre}`}
                  className="w-20"
                />
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={ocupado || registrar.isPending}
                  onClick={() => registrar.mutate({
                    insumo: o.id, cantidad: Number(cantidades[o.id] ?? 1), nombre: o.nombre,
                  })}
                >
                  Registrar
                </Button>
              </div>
            ))}
          </div>
        )
      )}
    </section>
  );
}

/**
 * Derivar a OTRO establecimiento.
 *
 * Va separado de la interconsulta a propósito, aunque las dos «derivan»: una
 * manda el caso a otra área de esta casa y vuelve; la otra manda al paciente a
 * otro hospital, que puede decir que no. Mezclarlas en el mismo selector haría
 * que se elija por error el destino equivocado.
 *
 * Sólo aparece si el establecimiento pertenece a una red: donde no la hay, es
 * una opción que nunca va a funcionar.
 */
function TrasladoExterno({ caso, ocupado, ejecutar }) {
  const [destino, setDestino] = useState("");
  const [motivo, setMotivo] = useState("complejidad");
  const [detalle, setDetalle] = useState("");

  const q = useQuery({
    queryKey: ["destinos-traslado", caso.institucion],
    queryFn: () => api.get(`/traslados/destinos/?institucion=${caso.institucion}`),
  });
  const destinos = q.data?.destinos || [];
  if (q.isLoading || destinos.length === 0) return null;

  return (
    <section>
      <h4 className="mb-2 text-base font-bold text-texto-suave">Derivar a otro establecimiento</h4>
      <div className="flex flex-col gap-2">
        {/* Con camas y distancia en la misma línea: elegir sólo por nombre es
            elegir a ciegas entre dos opciones que pueden diferir en media hora
            de ambulancia y en si hay lugar. Los saturados van al final. */}
        <Select aria-label="Establecimiento de destino" value={destino}
                onChange={(e) => setDestino(e.target.value)}>
          <option value="">— Elegir establecimiento —</option>
          {destinos.map((d) => (
            <option key={d.id} value={d.id}>
              {d.nombre}
              {d.km != null && ` · ${d.km} km`}
              {d.camas_operativas > 0 && ` · ${d.camas_libres} camas libres`}
              {d.saturado && " · SATURADO"}
            </option>
          ))}
        </Select>
        <Select aria-label="Motivo del traslado" value={motivo}
                onChange={(e) => setMotivo(e.target.value)}>
          <option value="complejidad">Mayor complejidad</option>
          <option value="especialidad">Especialidad no disponible</option>
          <option value="cama">Falta de cama</option>
          <option value="estudio">Estudio no disponible</option>
          <option value="cercania">Cercanía al domicilio</option>
          <option value="otro">Otro</option>
        </Select>
        {/* El resumen es lo ÚNICO clínico que cruza al otro hospital: su
            historia clínica no viaja. Quien recibe decide con esto. */}
        <Textarea value={detalle} onChange={(e) => setDetalle(e.target.value)}
                  placeholder="Resumen para quien recibe: es lo único que va a ver del cuadro." />
        <Button
          variant="secondary"
          disabled={ocupado || !destino}
          onClick={() => ejecutar(
            () => api.post("/traslados/solicitar/", {
              caso: caso.id, destino: Number(destino), motivo, detalle: detalle.trim(),
            }),
            "Traslado solicitado · el paciente sigue a cargo hasta que lo reciban",
          )}
        >
          Solicitar traslado
        </Button>
      </div>
    </section>
  );
}

/** Campo + botón «Agregar» y la lista de lo ya cargado. */
function ListaConAlta({ label, placeholder, value, onChange, onAgregar, disabled, items, vacio }) {
  return (
    <section>
      <h4 className="mb-2 text-base font-bold text-texto-suave">{label}</h4>
      <div className="flex flex-wrap gap-2">
        <Input
          className="min-w-48 flex-1"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          onKeyDown={(e) => { if (e.key === "Enter" && value.trim()) onAgregar(); }}
        />
        <Button variant="secondary" disabled={disabled || !value.trim()} onClick={onAgregar}>Agregar</Button>
      </div>
      {items.length === 0 ? (
        <p className="mt-2 text-sm text-texto-tenue">{vacio}</p>
      ) : (
        <ul className="mt-2.5 flex flex-col gap-1.5">
          {items.map((it) => (
            <li key={it.id} className="flex items-center justify-between gap-2.5 rounded-md border border-borde bg-superficie-2 px-3 py-1.5 text-md">
              <span className="text-texto-medio">{it.txt}</span>
              {it.tag && <Badge tone="neutral">{it.tag}</Badge>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function PasoSimple({ caso, ocupado, ejecutar, texto, accion }) {
  return (
    <Card className="p-lg sm:p-xxl">
      <CabeceraPaso tipo={caso.nodo_tipo} titulo={caso.paso_actual} />
      <AvisoCoberturaPendiente caso={caso} className="mb-lg" />
      <p className="mb-lg text-md text-texto-debil">{texto}</p>
      <Button disabled={ocupado} onClick={() => ejecutar(() => api.post(`/casos/${caso.id}/avanzar/`, {}), "Caso avanzado")}>
        {ocupado ? "Procesando…" : accion}
      </Button>
    </Card>
  );
}

function Dato({ k, v }) {
  return (
    // `min-w-0` en el valor: en un flex el contenido no se achica por debajo de
    // su ancho natural, así que un antecedente largo («Hipertensión arterial ·
    // Diabetes tipo 2») se salía de la tarjeta en vez de cortar línea. La
    // etiqueta no se achica: es corta y es lo que da sentido al valor.
    <div className="flex items-baseline justify-between gap-3 text-md">
      <dt className="flex-none text-texto-debil">{k}</dt>
      <dd className="min-w-0 text-right font-medium text-texto-fuerte">{v}</dd>
    </div>
  );
}

function Timeline({ eventos }) {
  if (eventos.length === 0) return <p className="mt-3 text-md text-texto-tenue">Sin eventos todavía.</p>;
  return (
    <ol className="mt-3.5 flex flex-col">
      {eventos.map((e, i) => (
        <li key={e.id} className="flex gap-2.5">
          <div className="flex flex-col items-center">
            <span className="mt-1 size-2.5 shrink-0 rounded-pill bg-accent ring-2 ring-superficie" />
            {i < eventos.length - 1 && <span className="my-0.5 w-0.5 flex-1 bg-division" />}
          </div>
          <div className="pb-lg">
            <div className="text-md font-semibold text-texto-medio">{e.titulo}</div>
            {e.detalle && <div className="text-sm text-texto-debil">{e.detalle}</div>}
            <div className="mt-0.5 text-xs text-texto-tenue">{e.autor_nombre} · {fechaHora(e.fecha)}</div>
          </div>
        </li>
      ))}
    </ol>
  );
}

function CargandoCaso() {
  return (
    <div role="status" aria-label="Cargando caso…">
      <div className="px-lg pt-lg lg:px-8">
        <Skeleton className="h-32" />
      </div>
      <div className="grid items-start gap-lg px-lg pb-8 pt-lg lg:grid-cols-[1fr_20rem] lg:gap-xxl lg:px-8">
        <div className="flex flex-col gap-lg">
          <Skeleton className="h-64" />
        </div>
        <div className="flex flex-col gap-lg">
          <Skeleton className="h-48" />
          <Skeleton className="h-48" />
        </div>
      </div>
    </div>
  );
}
