import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { api } from "@/api/client";
import { errorFinanciador } from "@/api/financiadores";
import { importeARS } from "@/api/finanzas";
import { Badge, Button, Card, Spinner } from "@/components/ui";
import { fechaCalendario, fechaHora } from "@/lib/format";
import Adjuntos from "./Adjuntos";
import { Alerta, Datos, Fallo, Seccion } from "./comunes";
import { ModalConfirmar, ModalMotivo } from "./Modales";
import {
  accionesBoton, cuerpoAccion, DOCUMENTOS_PEDIBLES, hayCambiosFiscales, pasosTramite, textoEvento, tonoEstado,
} from "./reintegros";
import {
  DatosFiscales, DICTAMEN_VACIO, DocumentoAutorizacion, EvaluacionMedica, Liquidacion, LIQUIDACION_VACIA,
  LiquidacionCerrada, ResumenFiscal, RevisionPorArea,
} from "./Secciones";

const HECHO = {
  pasar_auditoria: "El trámite pasó a Auditoría administrativa.", guardar_fiscal: "Datos fiscales guardados.",
  aprobar: "Aprobado. El trámite quedó para autorizar.", derivar: "Trámite derivado.", dictaminar: "Dictamen registrado.",
  devolver: "El trámite volvió a Auditoría administrativa.", autorizar: "Reintegro autorizado.",
  cerrar_liquidacion: "Liquidación cerrada. El trámite pasó a Tesorería.", pedir_documentacion: "Pedido enviado.", rechazar: "Trámite rechazado.",
};
const SIN_GUARDAR = "Hay datos fiscales sin guardar. Guardalos antes de aprobar.";
const CON_MODAL = ["derivar", "devolver", "pedir_documentacion", "rechazar", "autorizar"];
const AVISO = { pendiente: "Pendiente", enviado: "Enviado", error: "Error de envío" };

export default function Ficha({ id, ruta, scope, buscarDe }) {
  const qc = useQueryClient();
  const clave = [...scope, "detalle", id];
  const base = `${ruta}${id}/`;
  // Cada consulta de ficha queda auditada: no se repite sola al volver a la ventana.
  const consulta = useQuery({ queryKey: clave, queryFn: () => api.get(base), gcTime: 0, retry: false, refetchOnWindowFocus: false });
  const d = consulta.data;
  const [fiscal, setFiscal] = useState(null);
  const [dictamen, setDictamen] = useState(DICTAMEN_VACIO);
  const [liquidacion, setLiquidacion] = useState(LIQUIDACION_VACIA);
  const [modal, setModal] = useState(null);
  const [fallo, setFallo] = useState(null);
  const [mensaje, setMensaje] = useState("");
  const [pendiente, setPendiente] = useState(false);
  const [ocupado, setOcupado] = useState(false);
  const enVuelo = useRef(false);
  const claves = useRef(new Map());
  const titulo = useRef(null);
  const cargada = d?.id;
  useEffect(() => { if (cargada) titulo.current?.focus(); }, [cargada]);

  function actualizar(ficha) {
    qc.setQueryData(clave, ficha);
    qc.invalidateQueries({ queryKey: [...scope, "bandeja"] });
  }

  async function ejecutar(accion, campos) {
    if (enVuelo.current) return false;
    enVuelo.current = true; setOcupado(true); setFallo(null); setMensaje("");
    try {
      const ficha = await api.post(`${base}acciones/`, cuerpoAccion(claves.current, base, accion, d.revision, campos));
      claves.current.clear();
      actualizar(ficha);
      if (accion === "guardar_fiscal") setFiscal(null);
      if (accion === "dictaminar") setDictamen(DICTAMEN_VACIO);
      if (accion === "cerrar_liquidacion") setLiquidacion(LIQUIDACION_VACIA);
      setMensaje(HECHO[accion]);
      titulo.current?.focus();
      return true;
    } catch (error) {
      if (error.status === 409) {
        await consulta.refetch();
        qc.invalidateQueries({ queryKey: [...scope, "bandeja"] });
      }
      setFallo({ accion, error });
      return false;
    } finally {
      enVuelo.current = false; setOcupado(false);
    }
  }

  const volver = <Link className="mb-2 inline-block text-sm font-semibold text-accent hover:underline" to={buscarDe({ reintegro: "" })}>← Volver a la bandeja</Link>;
  if (!d) return <section className="space-y-4">{volver}
    {consulta.isError ? <div role="alert" className="rounded-md bg-badge-error-bg p-4 text-badge-error-fg">
      <p>{errorFinanciador(consulta.error)}</p>
      <Button type="button" size="sm" variant="secondary" className="mt-3" onClick={() => consulta.refetch()}>Reintentar</Button>
    </div> : <Spinner label="Consultando el trámite…" />}
  </section>;

  const sinGuardar = Boolean(fiscal) && hayCambiosFiscales(fiscal, d.fiscal);
  const fiscalEditable = d.acciones.includes("guardar_fiscal");
  const hayFiscal = Object.values(d.fiscal).some(Boolean);
  const dictamenEscrito = Object.values(dictamen).some(Boolean);
  const liquidacionEscrita = Boolean(liquidacion.importe || liquidacion.observacion);
  const botones = accionesBoton(d.acciones);
  const derivacion = ["medica", "gerencia"].includes(d.estado) && [...d.historial].reverse().find((e) => e.accion === "derivar");

  function accionar(accion) {
    setFallo(null);
    if (accion === "aprobar" && sinGuardar) { setPendiente(true); return; }
    setPendiente(false);
    if (CON_MODAL.includes(accion)) setModal({ accion });
    else ejecutar(accion, {});
  }
  async function confirmar(accion, campos) {
    await ejecutar(accion, campos);
    setModal(null);
  }

  return <section aria-labelledby="reintegro-titulo" className="space-y-4">
    {volver}
    <header className="space-y-1">
      <div className="flex flex-wrap items-center gap-3">
        <h1 id="reintegro-titulo" ref={titulo} tabIndex={-1} className="text-cifra font-bold">{d.numero}</h1>
        <Badge tone={tonoEstado(d.estado)}>{d.estado_etiqueta}</Badge>
      </div>
      <p className="text-texto-suave">{d.afiliado} · {d.numero_afiliado}</p>
    </header>
    <Seguimiento ficha={d} />
    {mensaje && <Alerta tono="green">{mensaje}</Alerta>}
    {d.estado === "rechazado" && d.rechazo && <Alerta tono="amber">
      <p className="font-semibold">Rechazado por {d.rechazo.area_etiqueta} el {fechaHora(d.rechazo.creado)}.</p>
      <p className="whitespace-pre-wrap break-words">Motivo: {d.rechazo.motivo}</p>
    </Alerta>}
    {d.pedido && <Alerta tono="amber">
      <p className="font-semibold">{d.pedido.area_etiqueta} pidió documentación el {fechaHora(d.pedido.creado)}.</p>
      <p>Pedido: {d.pedido.documentos.map((c) => DOCUMENTOS_PEDIBLES[c] || c).join(", ")}</p>
      <p className="whitespace-pre-wrap break-words">Motivo: {d.pedido.motivo}</p>
    </Alerta>}
    {derivacion && <Alerta tono="info"><p className="whitespace-pre-wrap break-words">Derivado por {derivacion.area_etiqueta}. Motivo: {derivacion.motivo}</p></Alerta>}

    <Seccion id="reintegro-solicitud" titulo="Solicitud">
      <Datos filas={[["Prestador", d.prestador], ["Factura", d.numero_factura], ["Fecha de la factura", fechaCalendario(d.fecha_factura)],
        ["Importe", importeARS(d.importe)], ["Presentado", fechaHora(d.creado)], ["Plan", d.plan]]} />
      <p className="whitespace-pre-wrap break-words text-sm"><span className="text-texto-debil">Motivo: </span>{d.motivo}</p>
      <p className="text-sm text-texto-debil">Términos aceptados el {fechaHora(d.terminos_aceptados_en)}.</p>
    </Seccion>
    <Seccion id="reintegro-padron" titulo="Control de padrón">
      <p className="text-sm">{d.padron.vigente_hoy ? d.padron.vigente_en_factura ? "Figura en el padrón con afiliación vigente." : "La afiliación está vigente hoy, pero no lo estaba a la fecha de la factura." : "No tiene una afiliación vigente hoy en el padrón. Revisá el DNI y el número de afiliado."}</p>
      <Datos filas={[["Vigente hoy", d.padron.vigente_hoy ? "Sí" : "No"], ["Vigente a la fecha de la factura", d.padron.vigente_en_factura ? "Sí" : "No"],
        ["DNI", d.documento], ["Número de afiliado", d.numero_afiliado]]} />
    </Seccion>
    {d.posibles_duplicados.length > 0 && <Alerta tono="amber">
      <p className="font-semibold">Revisá: esta factura puede estar presentada en otro trámite.</p>
      <ul>{d.posibles_duplicados.map((r) => <li key={r.id}><Link className="underline" to={buscarDe({ reintegro: r.id })}>{r.numero}</Link> · {r.estado_etiqueta} · {importeARS(r.importe)}</li>)}</ul>
    </Alerta>}
    <Adjuntos ficha={d} ruta={base} onFicha={actualizar} />

    {fiscalEditable || sinGuardar
      ? <DatosFiscales ficha={d} borrador={fiscal} onCambio={(v) => { setFiscal(v); setPendiente(false); }} fallo={fallo} ocupado={ocupado} ejecutar={ejecutar} />
      : hayFiscal && <ResumenFiscal ficha={d} />}
    {(d.estado === "medica" || d.evaluacion || dictamenEscrito) && <EvaluacionMedica ficha={d} borrador={dictamen} onCambio={setDictamen}
      escrito={dictamenEscrito} fallo={fallo} ocupado={ocupado} ejecutar={ejecutar} />}
    {d.estado === "autorizar" && <RevisionPorArea ficha={d} />}
    {d.autorizacion && <DocumentoAutorizacion ficha={d} ruta={base} />}
    {d.estado === "tesoreria" ? <LiquidacionCerrada ficha={d} />
      : (d.estado === "liquidacion" || liquidacionEscrita) && <Liquidacion ficha={d} borrador={liquidacion} onCambio={setLiquidacion}
        fallo={fallo} ocupado={ocupado} onCerrar={(campos) => { setFallo(null); setModal({ accion: "cerrar_liquidacion", campos }); }} />}

    {botones.length > 0 && <Seccion id="reintegro-decision" titulo="Decisión">
      <div className="flex flex-wrap gap-2">
        {botones.map((b) => <Button key={b.accion} type="button" variant={b.variante} disabled={ocupado} onClick={() => accionar(b.accion)}>{b.label}</Button>)}
      </div>
      {pendiente && sinGuardar && <Alerta>{SIN_GUARDAR}</Alerta>}
      {!modal && <Fallo fallo={fallo} accion={["pasar_auditoria", "autorizar", ...(fiscalEditable ? [] : ["aprobar"])]} />}
      {d.estado === "administrativa" && <p className="text-sm text-texto-debil">La patología y la medicación las evalúa sólo un médico. Si hace falta, derivá a Auditoría médica.</p>}
      {d.estado === "autorizar" && <p className="text-sm text-texto-debil">Al autorizar se genera el documento y el trámite pasa a Liquidación sin otro paso.</p>}
    </Seccion>}

    <Seccion id="reintegro-historial" titulo="Historial">
      <ol className="space-y-3">{d.historial.map((e) => <li key={e.id} className="border-l-2 border-division pl-3 text-sm">
        <p className="font-semibold">{e.area_etiqueta || "Afiliado"} · {textoEvento(e)}</p>
        {e.motivo && <p className="whitespace-pre-wrap break-words">{e.motivo}</p>}
        <p className="text-texto-debil">{fechaHora(e.creado)} · {e.autor}</p>
      </li>)}</ol>
    </Seccion>
    <Seccion id="reintegro-avisos" titulo="Aviso al afiliado">
      {d.avisos.length ? <ul className="space-y-1 text-sm">{d.avisos.map((a) => <li key={a.id}>
        {textoEvento({ accion: a.accion })} Correo: <span className="font-semibold">{AVISO[a.estado] || a.estado}</span> · {fechaHora(a.fecha)}
      </li>)}</ul> : <p className="text-sm text-texto-debil">No se enviaron avisos por correo.</p>}
    </Seccion>

    {modal && modal.accion === "autorizar" && <ModalConfirmar titulo="Autorizar reintegro" confirmar="Autorizar reintegro" ocupado={ocupado}
      onClose={() => setModal(null)} onConfirmar={() => confirmar("autorizar", {})}>
      <p>Vas a autorizar {d.numero} de {d.afiliado} por una factura de {importeARS(d.fiscal.importe_fiscal)}. Se genera el documento de autorización y el trámite pasa a Liquidación.</p>
    </ModalConfirmar>}
    {modal && modal.accion === "cerrar_liquidacion" && <ModalConfirmar titulo="Cerrar liquidación" confirmar="Confirmar cierre" ocupado={ocupado}
      onClose={() => setModal(null)} onConfirmar={() => confirmar("cerrar_liquidacion", modal.campos)}>
      <p>El trámite pasa a Tesorería con un importe reconocido de <span className="font-semibold">{importeARS(modal.campos.importe_reconocido)}</span> y queda de sólo lectura.</p>
      <p>Cerrar la liquidación no es pagar: el sistema no registra ni ejecuta el pago.</p>
    </ModalConfirmar>}
    {modal && !["autorizar", "cerrar_liquidacion"].includes(modal.accion) && <ModalMotivo key={modal.accion} accion={modal.accion} ficha={d}
      fallo={fallo} ocupado={ocupado} ejecutar={ejecutar} onClose={() => { setModal(null); setFallo(null); }} />}
  </section>;
}

const MARCA = { completada: "✓", en_curso: "●", detenida: "!", pendiente: "○" };
const PASO = {
  completada: "border-borde bg-superficie", en_curso: "border-accent bg-accent-50",
  detenida: "border-accent bg-badge-amber-bg text-badge-amber-fg", pendiente: "border-borde bg-superficie-2",
};

// El estado de cada paso va escrito; el color sólo acompaña.
function Seguimiento({ ficha }) {
  return <Card className="p-3">
    <ol aria-label="Pasos del trámite" className="grid gap-2 sm:grid-cols-5">
      {pasosTramite(ficha).map((p) => <li key={p.clave} aria-current={["en_curso", "detenida"].includes(p.estado) ? "step" : undefined}
        className={`rounded-md border p-2 text-sm ${PASO[p.estado]}`}>
        <span className="block font-semibold"><span aria-hidden="true">{MARCA[p.estado]} </span>{p.label}</span>
        <span className="block text-xs">{p.texto}</span>
      </li>)}
    </ol>
  </Card>;
}
