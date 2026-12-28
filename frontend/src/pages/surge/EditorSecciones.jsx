import { canalDe, reglasDe, sinValor, visible } from "./condiciones";
import Preguntas from "./Preguntas";
import { useState } from "react";
import { Button, Card, Input, Select, Modal, Field, Textarea } from "@/components/ui";
import { Icon } from "@/components/icons";
import { claveDisponible, contenido, organizar, tipoDeCampo } from "./secciones";

import FormularioPorPasos from "./FormularioPorPasos";

export const tiposItem = { sesion: "Sesión", medicamento: "Medicamento", dispositivo: "Dispositivo" };
const importe = new Intl.NumberFormat("es-AR", { style: "currency", currency: "ARS" });
const nombreBloque = { campos: "Campo", items: "Ítem de cobertura", documentos: "Documento" };

export function SelectorSeccion({ pasos, valor, cambiar, label = "Sección del formulario", item }) {
  return <Select aria-label={label} value={valor || ""} onChange={e => cambiar(e.target.value)}>
    {!valor && <option value="">Automática</option>}
    {pasos.map((paso, i) => <option key={paso.id} value={paso.id} disabled={item && Boolean(paso.visible_si || paso.repetible || paso.canal === "app")}>
      {i + 1}. {paso.titulo || "Sin nombre"}
    </option>)}
  </Select>;
}

const nuevos = {
  campos: { etiqueta: "", responsable: "afiliado", tipo: "texto" },
  documentos: { etiqueta: "", formatos: ["application/pdf"], limite_mb: 20 },
  items: { nombre: "", tipo: "sesion" },
};
const nombre = ({ fila, bloque }) => fila.etiqueta || fila.nombre || fila.clave || nombreBloque[bloque];

function actualizarReferencias(pasos, auditor, anterior, nueva) {
  const reemplazar = regla => regla.campo === anterior ? { ...regla, campo: nueva } : regla;
  function actualizar(fila) {
    const condicion = fila.visible_si;
    if (!condicion) return fila;
    const visible_si = condicion.reglas
      ? { ...condicion, reglas: condicion.reglas.map(reemplazar) }
      : reemplazar(condicion);
    return { ...fila, visible_si };
  }
  for (const paso of pasos) {
    if (paso.visible_si) paso.visible_si = actualizar(paso).visible_si;
    for (const entrada of paso.filas) entrada.fila = actualizar(entrada.fila);
  }
  for (const entrada of auditor) entrada.fila = actualizar(entrada.fila);
}

function Accion({ titulo, icono, ...props }) {
  return <button type="button" className="rounded p-1.5 text-texto-suave hover:bg-accent-50 hover:text-accent disabled:opacity-30"
    title={titulo} aria-label={titulo} {...props}><Icon name={icono} size={16} /></button>;
}

function VistaAuditor({ auditor, activas, respuestas, items }) {
  const visibles = auditor.filter(({ fila }) => visible(fila.visible_si, activas));
  const pedidos = items.filter(item => respuestas["item_" + item.clave]);
  const pedido = activas.get("pedido");
  return <div className="space-y-4">
    <div className="space-y-3 rounded-lg border border-borde bg-fondo p-4">
      <h4 className="text-sm font-semibold">Datos de la autorización</h4>
      {pedidos.length ? pedidos.map(item => <Field key={item.clave} label={"Cantidad autorizada de " + (item.nombre || item.clave)}>
        <Input type="number" min={0} max={respuestas["item_" + item.clave]} className="w-full" />
      </Field>) : activas.has("pedido") && <Field label="Cantidad autorizada">
        <Input aria-label="Cantidad autorizada" type="number" className="w-full"
          min="0.0001" step="0.0001" max={pedido || undefined} placeholder={pedido ? "Hasta " + pedido : "Según lo solicitado"} />
      </Field>}
      <Field label="Motivo"><Input className="w-full" placeholder="Motivo de la decisión" /></Field>
      <p className="text-xs text-texto-suave">Auditoría incluye el motivo y, cuando corresponde, la cantidad autorizada por prestación o por ítem.</p>
    </div>
    <h4 className="text-sm font-semibold">Preguntas específicas de esta prestación</h4>
    {visibles.map(({ fila }) => {
      const label = fila.etiqueta || fila.clave;
      const props = { "aria-label": label, required: !!fila.obligatorio, className: "w-full" };
      return <Field key={fila.clave} label={label + (fila.obligatorio ? " *" : "")} hint={fila.ayuda}>
        {tipoDeCampo(fila) === "texto_largo" ? <Textarea {...props} rows={4} maxLength={2000} /> :
          fila.tipo === "seleccion" ? <Select {...props} defaultValue="">
          <option value="">Seleccioná</option>
          {fila.opciones.map(opcion => <option key={opcion}>{opcion}</option>)}
        </Select> : <Input {...props} type={{ numero: "number", fecha: "date", archivo: "file" }[fila.tipo] || "text"}
          min={fila.minimo ?? undefined} max={fila.maximo ?? undefined} />}
      </Field>;
    })}
    {!auditor.length && <p className="text-sm text-texto-suave">Esta prestación no tiene preguntas adicionales.</p>}
    {visibles.length < auditor.length && <p className="text-sm text-texto-suave">
      Hay preguntas ocultas por sus condiciones. Probá cambiar las respuestas del afiliado en el portal.
    </p>}
  </div>;
}

export default function EditorSecciones({ version, actualizar, bloqueado, Visibilidad, EditarContenido, tipos, estado, guardando, ampliada }) {
  const [esAuditor, setEsAuditor] = useState(false);
  const [catalogo, setCatalogo] = useState(null);
  const [arrastre, setArrastre] = useState(null);
  const [destino, setDestino] = useState(null);
  const [modal, setModal] = useState(null);
  const [error, setError] = useState("");
  const estructura = organizar(version);
  const pasos = estructura.pasos.map(p => ({ ...p, filas: contenido(p, estructura) }));
  // Las versiones anteriores podían incluir este dato automático como pregunta.
  const autorizacionAnterior = estructura.campos.find(f => f.responsable === "auditor" && f.clave === "autorizado");
  const auditor = estructura.campos.filter(f => f.responsable === "auditor" && f !== autorizacionAnterior)
    .map(fila => ({ bloque: "campos", fila }));
  const filasDe = i => i === "auditor" ? auditor : pasos[i].filas;
  const cerrar = () => { setModal(null); setError(""); };
  const fallar = mensaje => setError(mensaje);

  function aplicar(orden) {
    const datos = { campos: [], documentos: [], items: [] };
    const anteriores = new Map();
    const falta = (fila, paso, destino) => reglasDe(fila.visible_si).find(r => {
      const origen = anteriores.get(r.campo);
      return !origen || !["ambos", destino].includes(origen.canal) ||
        Boolean(r.filas) !== Boolean(origen.repetible && origen.id !== paso?.id);
    });
    for (const paso of orden) {
      if (falta(paso, null, canalDe(paso))) {
        return fallar(`«${paso.titulo}» necesita una respuesta de una sección anterior.`);
      }
      for (const entrada of paso.filas) {
        const { bloque, fila } = entrada;
        const destino = canalDe(fila, paso);
        if (canalDe(paso) !== "ambos" && !["ambos", canalDe(paso)].includes(canalDe(fila))) {
          return fallar("El canal de la pregunta debe coincidir con el de la sección.");
        }
        if (bloque === "items" && paso.visible_si) return fallar("Los ítems necesitan una sección siempre visible.");
        if ((bloque === "items" || fila.clave === "pedido") && (paso.repetible || destino === "app")) {
          return fallar("Las cantidades necesitan una sección única disponible en el portal.");
        }
        if (bloque === "documentos" && paso.repetible) return fallar("Usá una pregunta de archivo para adjuntos por fila.");
        const invalida = falta(fila, paso, destino);
        if (invalida) return fallar(`Revisá la condición de «${nombre(entrada)}». La pregunta de origen debe estar antes y en el mismo canal.`);
        datos[bloque].push({ ...fila, seccion: paso.id });
        if (bloque === "campos" && fila.tipo !== "informacion") anteriores.set(fila.clave, { ...paso, canal: destino });
      }
      if (paso.repetible) anteriores.set("@filas:" + paso.id, { canal: canalDe(paso) });
    }
    for (const { fila } of auditor) {
      if (falta(fila, null, "portal")) return fallar(`Revisá la condición del campo del auditor «${fila.etiqueta || fila.clave}».`);
      datos.campos.push({ ...fila, seccion: undefined });
    }
    if (autorizacionAnterior) datos.campos.push(autorizacionAnterior);
    const secciones = orden.map(({ filas, ...p }) => ({ ...p, orden: filas.map(f => f.bloque) }));
    actualizar({ ...datos, reglas: { ...version.reglas, secciones } });
    cerrar();
  }

  function mover(origen, i, j) {
    if (!origen || bloqueado || guardando) return;
    if ((origen.i === "auditor") !== (i === "auditor")) return;
    if (origen.j == null) {
      pasos.splice(i, 0, ...pasos.splice(origen.i, 1));
    } else {
      const [entrada] = filasDe(origen.i).splice(origen.j, 1);
      filasDe(i).splice(origen.i === i && origen.j < j ? j - 1 : j, 0, entrada);
    }
    aplicar(pasos);
  }

  function terminar() { setArrastre(null); setDestino(null); }
  function manija(titulo, i, j) {
    return !bloqueado && <span draggable title={titulo} className="cursor-grab rounded p-1 text-texto-suave hover:text-accent active:cursor-grabbing"
      onDragStart={e => {
        e.dataTransfer.effectAllowed = "move";
        e.dataTransfer.setData("text/plain", titulo);
        e.dataTransfer.setDragImage(e.currentTarget.parentElement, 20, 15);
        setArrastre({ i, j });
      }} onDragEnd={terminar}><Icon name="grip" size={18} /></span>;
  }

  function zona(i, j) {
    function posicion(e) {
      const rect = e.currentTarget.getBoundingClientRect();
      return j == null ? pasos[i].filas.length : j + Number(e.clientY >= rect.top + rect.height / 2);
    }
    return {
      onDragOver(e) {
        if (!arrastre || (arrastre.i === "auditor") !== (i === "auditor")) return;
        e.preventDefault();
        e.stopPropagation();
        setDestino({ i, j: posicion(e) });
      },
      onDrop(e) {
        if (!arrastre || (arrastre.i === "auditor") !== (i === "auditor")) return;
        e.preventDefault();
        e.stopPropagation();
        mover(arrastre, i, posicion(e));
        terminar();
      },
    };
  }

  function agregar(i, bloque, plantilla) {
    setError("");
    const asignacion = i === "auditor" ? { responsable: "auditor" } : { seccion: pasos[i].id };
    setModal({ i, bloque, fila: { ...nuevos[bloque], clave: "", ...plantilla, ...asignacion }, automatica: !plantilla?.clave });
  }

  function guardar() {
    const { i, j, bloque, quitar } = modal;
    const fila = { ...modal.fila };
    if (!quitar && reglasDe(fila.visible_si).some(r => r.op === "edad_entre" && +r.valor[0] > +r.valor[1])) {
      return fallar("La edad mínima debe ser menor o igual a la máxima.");
    }
    if (!quitar && reglasDe(fila.visible_si).some(r => !fuentes.some(f => f.clave === r.campo) ||
      (!sinValor.includes(r.op) && (Array.isArray(r.valor) ? !r.valor.length || r.valor.some(v => !v) : !r.valor?.trim())))) {
      return fallar("Elegí una pregunta anterior y completá la respuesta esperada.");
    }
    if (quitar) {
      if (bloque) filasDe(i).splice(j, 1);
      else pasos.splice(i, 1);
    } else if (!bloque) {
      if (!fila.titulo.trim() || pasos.some((p, k) => k !== i && p.titulo.trim().toLowerCase() === fila.titulo.trim().toLowerCase())) {
        return fallar("Escribí un nombre de sección distinto.");
      }
      pasos[i] = { ...fila, titulo: fila.titulo.trim() };
    } else {
      if (!fila.clave.trim() || !((fila.etiqueta || fila.nombre || "").trim())) {
        if (bloque === "documentos") return fallar("Completá la etiqueta del documento.");
        return fallar(bloque === "campos" ? "Completá el texto de la pregunta." : "Completá el nombre del ítem.");
      }
      if (bloque === "campos" && fila.clave === "autorizado" && i !== "auditor") return fallar("La cantidad autorizada corresponde al auditor.");
      if (bloque === "campos" && fila.clave === "pedido" && i === "auditor") return fallar("La cantidad solicitada corresponde al afiliado.");
      if (bloque === "campos" && fila.tipo === "numero" && fila.minimo != null && fila.maximo != null && fila.minimo > fila.maximo) return fallar("El mínimo no puede superar al máximo.");
      if (["seleccion", "multiple"].includes(fila.tipo)) {
        const opciones = fila.opciones?.map(v => v.trim());
        if (!opciones?.length || opciones.includes("") || new Set(opciones).size !== opciones.length) return fallar("Ingresá opciones distintas separadas por comas.");
        fila.opciones = opciones;
      }
      const original = filasDe(i)[j]?.fila;
      if (bloque === "items") {
        const monto = fila.monto_maximo;
        if (monto != null && monto !== "" && !/^\d+(?:\.\d{1,2})?$/.test(String(monto))) {
          return fallar("Ingresá un monto de reintegro positivo o cero, con hasta dos decimales.");
        }
        if (monto === "") delete fila.monto_maximo;
        // Al cambiar de tipo, descartamos sólo los datos que dejaron de corresponder.
        if (original?.tipo !== fila.tipo) {
          if (fila.tipo !== "sesion") {
            delete fila.disciplina;
            delete fila.pide_profesional;
          }
          if (fila.tipo !== "medicamento") {
            delete fila.gtin;
            delete fila.nombre_generico;
          }
        }
      }
      if (estructura[bloque].some(f => f !== original && f.clave === fila.clave)) {
        if (bloque === "documentos") return fallar("Este documento ya está incluido en el cuestionario.");
        return fallar(bloque === "campos" ? "Esta pregunta ya está incluida en el cuestionario." : "Este ítem ya está incluido en el cuestionario.");
      }
      if (bloque === "campos" && original && original.clave !== fila.clave) {
        actualizarReferencias(pasos, auditor, original.clave, fila.clave);
      }
      if (j != null) filasDe(i).splice(j, 1);
      const destino = i === "auditor" ? i : pasos.findIndex(p => p.id === fila.seccion);
      filasDe(destino).splice(destino === i && j != null ? j : filasDe(destino).length, 0, { bloque, fila });
    }
    aplicar(pasos);
  }

  function editar(cambio) {
    const fila = { ...modal.fila, ...cambio };
    const esCampo = modal.bloque === "campos";
    let claveAnterior = modal.claveAnterior;
    if (esCampo && cambio.tipo === "pedido") {
      claveAnterior = modal.fila.clave;
      fila.tipo = "numero";
      fila.clave = cambio.tipo;
    } else if (esCampo && cambio.tipo && fila.clave === "pedido") {
      fila.clave = (!modal.automatica && claveAnterior) ||
        claveDisponible(fila.etiqueta, estructura.campos.map(f => f.clave));
    } else if (modal.automatica && fila.clave !== "pedido") {
      const alternativa = fila.tipo === "informacion" ? "texto" : { campos: "pregunta", documentos: "documento", items: "item" }[modal.bloque];
      fila.clave = claveDisponible(fila.etiqueta || fila.nombre || "", estructura[modal.bloque].map(f => f.clave), alternativa);
    }
    setModal({ ...modal, fila, claveAnterior });
    setError("");
  }

  const seleccion = modal?.i === "auditor" ? pasos.length : modal?.bloque ? pasos.findIndex(p => p.id === modal.fila.seccion) : modal?.i;
  const fuentes = modal && pasos.flatMap((paso, i) => {
    if (i > seleccion || (i === seleccion && !modal.bloque)) return [];
    const filas = i === seleccion && i === modal.i && modal.j != null ? paso.filas.slice(0, modal.j) : paso.filas;
    const repetida = paso.repetible && i < seleccion;
    const destino = modal.i === "auditor" ? "portal" : canalDe(modal.fila, modal.bloque ? pasos[seleccion] : null);
    const opciones = filas.filter(({ bloque, fila }) => bloque === "campos" && fila.tipo !== "informacion" &&
      fila.clave && ["ambos", destino].includes(canalDe(fila, paso))).map(({ fila }) => ({ ...fila, repetida }));
    if (repetida && ["ambos", destino].includes(canalDe(paso))) opciones.push({
      tipo: "numero", clave: "@filas:" + paso.id, etiqueta: paso.titulo + " · Cantidad de filas",
    });
    return opciones;
  });
  function listar(i) {
    const marca = j => destino?.i === i && destino.j === j && arrastre?.j != null;
    return filasDe(i).map((entrada, j) => {
      const { fila, bloque } = entrada;
      const etiqueta = nombre(entrada);
      const tipo = fila.clave === "pedido" ? "Cantidad solicitada" : tipos[tipoDeCampo(fila)];
      return <div key={bloque + j} {...zona(i,j)}
        className={`flex items-center gap-2 border-b border-borde px-2 py-2 ${marca(j) ? "shadow-[inset_0_2px_var(--color-accent)] bg-accent-50" : marca(j+1) && j+1 === filasDe(i).length ? "shadow-[inset_0_-2px_var(--color-accent)] bg-accent-50" : ""}`}>
        {manija("Arrastrar " + etiqueta, i, j)}
        <div className="min-w-0 flex-1 break-words text-sm font-medium">{etiqueta}
          <div className="text-xs font-normal text-texto-suave">{bloque === "campos" ? tipo : nombreBloque[bloque]}
            {bloque === "items" && <>
              {tiposItem[fila.tipo] && " · " + tiposItem[fila.tipo]}
              {fila.monto_maximo != null && fila.monto_maximo !== "" && " · Reintegro máximo " + importe.format(fila.monto_maximo)}
            </>}
            {fila.canal === "app" && " · Fuera del portal"}{fila.obligatorio && " · Obligatorio"}{fila.visible_si && " · Condicional"}</div>
        </div>
        {!bloqueado && <>
          {bloque !== "items" && (i === "auditor" || i > 0 || j > 0) && <Accion titulo={"Condición de " + etiqueta} icono="workflow"
            onClick={() => { cerrar(); setModal({ i, j, ...entrada, condicion: true }); }} />}
          <Accion titulo={"Editar " + etiqueta} icono="edit" onClick={() => { cerrar(); setModal({ i, j, ...entrada }); }} />
          <Accion titulo={"Quitar " + etiqueta} icono="trash" onClick={() => { cerrar(); setModal({ i, j, ...entrada, quitar: true }); }} />
        </>}
      </div>;
    });
  }

  const alerta = error && <p role="alert" className="rounded-md bg-superficie px-3 py-2 text-sm font-medium text-danger-fuerte">{error}</p>;

  return <>
    <div role="group" aria-label="Quién responde" className="inline-flex gap-1 rounded-lg border border-borde bg-fondo p-1">
      {["Preguntas para el afiliado", "Preguntas para el auditor"].map((texto, i) =>
        <button type="button" key={texto} aria-pressed={esAuditor === Boolean(i)}
          onClick={() => { setEsAuditor(Boolean(i)); setError(""); terminar(); }}
          className="flex items-center gap-2 rounded-md px-4 py-2 text-sm font-semibold text-texto-suave aria-pressed:bg-superficie aria-pressed:text-accent">
          <Icon name={i ? "stethoscope" : "user"} size={16} />{texto}
        </button>)}
    </div>
    <div className={ampliada ? "mx-auto max-w-3xl" : "grid items-start gap-5 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]"}>
    {!ampliada && <Card className="min-w-0" aria-busy={guardando} inert={guardando ? "" : undefined}>
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-borde p-4">
        <div className="min-w-0 flex-1"><h3 className="font-bold">{esAuditor ? "Auditoría médica" : "Diseño"}</h3>
          <p className="text-xs text-texto-suave">{esAuditor ? "Agregá solo lo que el auditor necesita responder al autorizar esta prestación." : "Arrastrá desde los puntos para ordenar o cambiar de sección."}</p>
          <p role="status" className="text-xs font-medium text-accent">{estado || (!version.publicada_en && "Los cambios del cuestionario se guardan en el borrador.")}</p></div>
        {!bloqueado && esAuditor && <Button size="sm" onClick={() => agregar("auditor", "campos")}>
          <Icon name="plus" size={15} />Agregar pregunta
        </Button>}
        {!bloqueado && !esAuditor && <Button size="sm" onClick={() => {
          setError("");
          setModal({ i: pasos.length, fila: { id: crypto.randomUUID(), titulo: "", filas: [] } });
        }}><Icon name="plus" size={15} />Agregar sección</Button>}
      </div>
      <div className="space-y-4 rounded-b-lg bg-fondo p-3">
        {!modal && alerta}
        {esAuditor ? <section aria-label="Preguntas del auditor">
          {auditor.length ? <Card className="overflow-hidden">{listar("auditor")}</Card> :
            <p className="rounded-lg border border-dashed border-borde p-6 text-center text-sm text-texto-suave">Todavía no hay preguntas para el auditor en esta prestación.</p>}
        </section> : <>
        {!pasos.length && <p className="rounded-lg border border-dashed border-borde p-6 text-center text-sm text-texto-suave">Agregá la primera sección para empezar el cuestionario.</p>}
        {pasos.map((paso, i) => {
          const encima = destino?.i === i;
          const seccionActiva = encima && arrastre?.j == null;
          const marca = j => encima && arrastre?.j != null && destino.j === j;
          return <Card key={paso.id} {...zona(i)} className={`overflow-hidden ${seccionActiva ? "ring-2 ring-accent" : ""}`}>
            <div className="flex items-center gap-1 border-b border-borde bg-superficie-2 px-2 py-2">
              {manija("Arrastrar sección " + paso.titulo, i)}
              <span className="mr-1 flex size-6 shrink-0 items-center justify-center rounded-full bg-accent-100 text-xs font-bold text-accent">{i+1}</span>
              <div className="min-w-0 flex-1 break-words text-sm font-bold">{paso.titulo}
                {paso.repetible && <div className="text-xs font-normal text-accent">Repetible</div>}
                {paso.visible_si && <div className="text-xs font-normal text-accent">Condicional</div>}
              </div>
              {!bloqueado && <>
                <Accion titulo="Subir sección" icono="arrowUp" disabled={!i} onClick={() => mover({i}, i-1)} />
                <Accion titulo="Bajar sección" icono="arrowDown" disabled={i === pasos.length-1} onClick={() => mover({i}, i+1)} />
                {i > 0 && !paso.filas.some(f => f.bloque === "items") && <Accion titulo={"Condición de " + paso.titulo} icono="workflow"
                  onClick={() => { cerrar(); setModal({ i, fila: paso, condicion: true }); }} />}
                <Accion titulo={"Editar sección " + paso.titulo} icono="edit" onClick={() => { cerrar(); setModal({ i, fila: paso }); }} />
                <Accion titulo={paso.filas.length ? "Mové el contenido para quitar la sección" : "Quitar sección"} icono="trash"
                  disabled={!!paso.filas.length} onClick={() => setModal({ i, fila: paso, quitar: true })} />
              </>}
            </div>
            {!paso.filas.length && <div className={`m-3 rounded-md border border-dashed p-4 text-center text-sm text-texto-suave ${marca(0) ? "border-accent bg-accent-50" : "border-borde"}`}>
              Arrastrá elementos acá o agregalos con los botones de abajo.
            </div>}
            {listar(i)}
            {!bloqueado && <div className="flex flex-wrap gap-1 px-2 py-1">
              {["campos", "documentos", "items"].map(b => <Button key={b} size="sm" variant="ghost"
                title={b === "items" ? "Agregar ítem de cobertura" : undefined}
                disabled={(b === "items" && (!!paso.visible_si || paso.canal === "app")) || (b !== "campos" && paso.repetible)}
                onClick={() => agregar(i, b)}><Icon name="plus" size={14} />{b === "campos" ? "Pregunta" : nombreBloque[b]}</Button>)}
              <Button size="sm" variant="ghost" onClick={() => agregar(i, "campos", { tipo: "informacion" })}>Texto</Button>
              <Button size="sm" variant="secondary" onClick={() => setCatalogo(i)}>Catálogo</Button>
            </div>}
          </Card>;
        })}
        </>}
      </div>
    </Card>}
    <Card className="min-w-0 lg:sticky lg:top-4">
      <div className="border-b border-borde p-4">
        <h3 className="font-bold">{esAuditor ? "Vista previa del auditor" : "Vista previa del afiliado"}</h3>
        <p className="text-xs text-texto-suave">{esAuditor ? "Las respuestas de prueba no registran una decisión." :
          "Elegí un paso o probá las condiciones. Las respuestas no se guardan."}</p>
      </div>
      <div className="max-h-[75vh] overflow-auto p-4">
        {esAuditor || pasos.some(p => p.filas.length) ? <FormularioPorPasos esquema={version} navegarLibre={!ampliada}
          vistaAuditor={esAuditor ? (activas, respuestas) => <VistaAuditor auditor={auditor} activas={activas} respuestas={respuestas} items={estructura.items} /> : undefined} /> :
          <p className="py-6 text-center text-sm text-texto-suave">Las secciones aparecen cuando tienen preguntas.</p>}
      </div>
    </Card>
    </div>
    {catalogo != null && <Modal width={720} title="Catálogo de preguntas" onClose={() => setCatalogo(null)}>
      <Preguntas tipos={tipos} EditarContenido={EditarContenido} usadas={estructura.campos.map(c => c.clave)}
        elegir={campo => { agregar(catalogo, "campos", campo); setCatalogo(null); }} />
    </Modal>}
    {modal && <Modal width={modal.quitar ? 490 : 680}
      title={modal.condicion ? "Visibilidad de " + (modal.fila.titulo || nombre(modal)) : (modal.quitar ? "Quitar " : modal.bloque ? modal.j == null ? "Agregar " : "Editar " : modal.i === pasos.length ? "Agregar " : "Editar ") +
        ({ campos: modal.i === "auditor" ? "pregunta del auditor" : modal.fila.tipo === "informacion" ? "texto informativo" : "pregunta", documentos: "documento", items: "ítem de cobertura" }[modal.bloque] || "sección")}
      onClose={cerrar} footer={<><Button variant="secondary" onClick={cerrar}>Cancelar</Button>
        <Button onClick={guardar}>{modal.quitar ? "Quitar" : "Aplicar"}</Button></>}>
      {modal.quitar ? <p>¿Querés quitar «{modal.fila.titulo || nombre(modal)}» del cuestionario?</p> :
        modal.condicion ? <div className="space-y-3">
          {fuentes.length || modal.fila.visible_si ? <Visibilidad fila={modal.fila} anteriores={fuentes} actualizar={editar} /> :
            <p className="text-sm">Primero agregá una pregunta anterior que pueda determinar la visibilidad.</p>}
        </div> :
        modal.bloque ? <EditarContenido permiteCantidad={modal.i !== "auditor" && !estructura.campos.some(c =>
          c.clave === "pedido" && c !== filasDe(modal.i)[modal.j]?.fila)} bloque={modal.bloque} fila={modal.fila} actualizar={editar}
          fuentes={fuentes} version={{ ...version, reglas: { ...version.reglas, secciones: pasos } }} /> :
          <div className="space-y-4">
            <label className="block text-sm">Nombre de la sección
              <Input className="mt-1 w-full" maxLength={100} value={modal.fila.titulo} onChange={e => editar({ titulo: e.target.value })} />
            </label>
            <label className="block text-sm">Ayuda de la sección<Input className="mt-1 w-full" maxLength={240}
              value={modal.fila.subtitulo || ""} onChange={e => editar({ subtitulo: e.target.value })} /></label>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!modal.fila.repetible}
              onChange={e => editar({ repetible: e.target.checked })} />Repetible</label>
            {modal.fila.repetible && <div className="grid grid-cols-2 gap-3">
              <label className="text-sm">Nombre de cada fila<Input maxLength={60} placeholder="Fila" value={modal.fila.etiqueta_fila || ""}
                onChange={e => editar({ etiqueta_fila: e.target.value })} /></label>
              <label className="text-sm">Texto del botón<Input maxLength={60} placeholder="Agregar fila" value={modal.fila.texto_boton || ""}
                onChange={e => editar({ texto_boton: e.target.value })} /></label>
            </div>}
            {modal.fila.filas.some(f => f.bloque === "items") ?
              <p className="text-sm text-texto-suave">Las secciones con ítems se muestran siempre.</p> :
              (fuentes.length > 0 || modal.fila.visible_si) && <Visibilidad fila={modal.fila} anteriores={fuentes} actualizar={editar} />}
          </div>}
      {alerta}
    </Modal>}
  </>;
}
