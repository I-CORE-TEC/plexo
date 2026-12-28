import { canalDe, visible } from "./condiciones";

// Texto largo comparte la validación y las condiciones de las preguntas de texto.
export function tipoDeCampo(campo) {
  return campo.tipo === "texto" && campo.presentacion === "multilinea" ? "texto_largo" : campo.tipo;
}

export function cambiarTipoCampo(tipo) {
  return tipo === "texto_largo"
    ? { tipo: "texto", presentacion: "multilinea" }
    : { tipo, presentacion: undefined };
}

export const bloques = ["campos", "items", "documentos"];
const titulos = { campos: "Datos de la solicitud", items: "Ítems solicitados", documentos: "Documentación" };

const identificador = texto => texto.normalize("NFD").replace(/[\u0300-\u036f]/g, "")
  .toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "").slice(0, 110);

export function claveDisponible(texto, usadas, alternativa = "pregunta") {
  const base = identificador(texto) || alternativa;
  let clave = base;
  let n = 2;
  while (["pedido", "autorizado"].includes(clave) || usadas.includes(clave)) {
    clave = base + "_" + n++;
  }
  return clave;
}

export function claveRespuesta(fila) {
  const tipo = fila.documento ? "documento" : fila.item ? "item" : fila.profesional ? "profesional" : "campo";
  return (fila.filaId == null ? "" : `fila_${fila.filaId}_`) + `${tipo}_${fila.clave}`;
}

// Las versiones anteriores y los requisitos adicionales pueden venir sin sección.
export function organizar(esquema) {
  const pasos = [...(esquema.secciones ?? esquema.reglas?.secciones ?? [])];
  const resultado = { pasos };
  let automatico;
  for (const bloque of bloques) {
    resultado[bloque] = (esquema[bloque] || []).map(fila => {
      if (fila.responsable === "auditor" || fila.seccion) return fila;
      const titulo = fila.grupo?.trim() || titulos[bloque];
      if (automatico?.titulo !== titulo) {
        let nombre = titulo;
        let n = 2;
        while (pasos.some(p => p.titulo.toLowerCase() === nombre.toLowerCase())) nombre = `${titulo} (${n++})`;
        let id = `auto-${pasos.length + 1}`;
        while (pasos.some(p => p.id === id)) id += "-";
        automatico = { id, titulo };
        pasos.push({ id, titulo: nombre });
      }
      return { ...fila, seccion: automatico.id };
    });
  }
  return resultado;
}

// Cada bloque conserva su propio orden. Las posiciones permiten intercalar tipos
// sin depender de claves editables ni perder requisitos agregados por el financiador.
export function contenido(paso, estructura) {
  const pendientes = new Map(bloques.map(b => [b, estructura[b].filter(f =>
    f.responsable !== "auditor" && f.seccion === paso.id).map(fila => ({ bloque: b, fila }))]));
  const filas = [];
  for (const bloque of paso.orden || []) {
    const entrada = pendientes.get(bloque)?.shift();
    if (entrada) filas.push(entrada);
  }
  return filas.concat(...pendientes.values());
}

export function evaluarFormulario(esquema, respuestas, archivos = {}, grupos = {}) {
  const estructura = organizar(esquema);
  const activas = new Map();
  const secciones = [];
  for (const paso of estructura.pasos) {
    // Las versiones anteriores pueden incluir campos ajenos al portal del afiliado.
    if (canalDe(paso) === "app" || !visible(paso.visible_si, activas)) continue;
    const entradas = contenido(paso, estructura).filter(({ fila }) => canalDe(fila, paso) !== "app");
    if (!entradas.length) continue;
    const filas = [];
    const ids = paso.repetible ? grupos[paso.id] ?? [0] : [null];
    const columnas = new Map();
    for (const [indice, filaId] of ids.entries()) {
      const contexto = paso.repetible ? new Map(activas) : activas;
      if (paso.repetible) filas.push({ marca: true, filaId, indice, clave: paso.id });
      for (const { bloque, fila } of entradas) {
        if (!visible(fila.visible_si, contexto)) continue;
        if (bloque === "items") {
          const { clave, nombre, disciplina, pide_profesional } = fila;
          filas.push({ clave, etiqueta: nombre, ayuda: disciplina, tipo: "numero", minimo: 0.0001, item: true });
          if (pide_profesional && respuestas[`item_${clave}`]) {
            filas.push({ clave, etiqueta: `Profesional o matrícula de ${nombre || clave}`, tipo: "texto", profesional: true });
          }
        } else if (bloque === "documentos") filas.push({ ...fila, documento: true });
        else {
          const celda = { ...fila, filaId, indice };
          filas.push(celda);
          const clave = claveRespuesta(celda);
          contexto.set(fila.clave, fila.tipo === "archivo" ? archivos[clave]?.name : respuestas[clave]);
        }
      }
      if (paso.repetible) {
        for (const { fila } of entradas) {
          if (!columnas.has(fila.clave)) columnas.set(fila.clave, []);
          columnas.get(fila.clave).push(contexto.get(fila.clave));
        }
      }
    }
    if (paso.repetible) {
      activas.set("@filas:" + paso.id, ids.length);
      columnas.forEach((valores, clave) => activas.set(clave, valores));
    }
    if (filas.length || paso.repetible) secciones.push({ ...paso, filas, ids });
  }
  return { secciones, activas };
}
