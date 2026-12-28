// Reglas de fin de cobertura (#321): helpers puros, sin dependencias del bundle.
export const CALCULOS = {
  mismo_dia: "El mismo día",
  fin_de_mes: "Fin de mes",
  fin_de_mes_mas_n: "Fin de mes + N meses",
  segun_motivo_notificado: "Según el motivo notificado",
};

export const AVISO_SIN_REGLA = "motivo sin regla configurada";
export const AVISO_TITULAR = "Heredado del titular";

export function etiquetaCalculo(regla) {
  if (regla?.calculo === "fin_de_mes_mas_n") {
    const meses = Number(regla.meses) || 0;
    return `Fin de mes + ${meses} ${meses === 1 ? "mes" : "meses"}`;
  }
  return CALCULOS[regla?.calculo] || regla?.calculo_etiqueta || regla?.calculo || "—";
}

export function etiquetaMotivo(codigo, motivos = []) {
  if (!codigo) return "Cualquier motivo";
  const motivo = motivos.find((item) => item.codigo === codigo);
  return motivo?.descripcion ? `${codigo} · ${motivo.descripcion}` : codigo;
}

export const REGIMENES = { dependencia: "Relación de dependencia", monotributo: "Monotributo", pasivo: "Pasivo", desempleo: "Desempleo", adherente: "Adherente" };

export function etiquetaRegimen(valor, regimenes = []) {
  if (!valor) return "Cualquier régimen";
  return REGIMENES[valor] || regimenes.find((item) => item.valor === valor)?.etiqueta || valor;
}

export function separarReglas(reglas) {
  const todas = Array.isArray(reglas) ? reglas : [];
  const nuevoPrimero = (a, b) => String(b.creado || "").localeCompare(String(a.creado || "")) || (b.id ?? 0) - (a.id ?? 0);
  return {
    // Sin motivo («cualquiera») al final: primero lo específico, como la precedencia.
    vigentes: todas.filter((regla) => regla.vigente_hasta == null).sort((a, b) =>
      (a.motivo ? 0 : 1) - (b.motivo ? 0 : 1) || String(a.motivo).localeCompare(String(b.motivo)) || String(a.regimen).localeCompare(String(b.regimen))),
    historial: [...todas].sort(nuevoPrimero),
  };
}

export function validarRegla(form) {
  const errores = {};
  const motivoCambio = String(form.motivo_cambio ?? "").trim();
  if (!motivoCambio) errores.motivo_cambio = "Indicá el motivo del cambio.";
  else if (motivoCambio.length > 255) errores.motivo_cambio = "El motivo del cambio admite hasta 255 caracteres.";
  if (!form.calculo || !CALCULOS[form.calculo]) errores.calculo = "Elegí el cálculo.";
  if (form.calculo === "fin_de_mes_mas_n") {
    const meses = form.meses === "" || form.meses == null ? NaN : Number(form.meses);
    if (!Number.isInteger(meses) || meses < 1 || meses > 120) errores.meses = "Indicá una cantidad de meses entre 1 y 120.";
  }
  return errores;
}

export function cuerpoRegla(form, regla) {
  const cuerpo = {
    ...(regla != null ? { regla } : {}),
    motivo: form.motivo || "",
    regimen: form.regimen || "",
    calculo: form.calculo,
    meses: form.calculo === "fin_de_mes_mas_n" ? Number(form.meses) : 0,
    ...(form.vigente_desde ? { vigente_desde: form.vigente_desde } : {}),
    motivo_cambio: String(form.motivo_cambio ?? "").trim(),
  };
  return cuerpo;
}

const fechaLocal = (valor) => String(valor).slice(0, 10).split("-").reverse().join("/");

export function resumenFinPrestacional(afiliado) {
  if (!afiliado?.fin_prestacional) return null;
  const origen = afiliado.fin_prestacional_origen;
  const regla = afiliado.fin_prestacional_regla;
  let texto;
  if (regla) {
    const motivo = regla.motivo ? ` (${regla.motivo_descripcion ? `${regla.motivo} · ${regla.motivo_descripcion}` : regla.motivo})` : "";
    texto = `${etiquetaCalculo(regla)}${motivo}`;
  } else texto = "Fin de mes (por defecto)";
  return {
    fecha: fechaLocal(afiliado.fin_prestacional),
    regla: texto,
    aviso: origen === "defecto" ? AVISO_SIN_REGLA : origen === "titular" ? AVISO_TITULAR : null,
  };
}

// Fin de cobertura calculado (#216): `fin_cobertura` llega en el padrón, el detalle y la ficha.
export const MOTIVO_NOTIFICADO = "20";

function textoMotivo(codigo, descripcion, notificado) {
  if (!codigo) return "";
  if (codigo === MOTIVO_NOTIFICADO && notificado) return `Motivo ${codigo} · motivo notificado ${notificado}`;
  return descripcion ? `Motivo ${codigo} · ${descripcion}` : `Motivo ${codigo}`;
}

export function resumenFinCobertura(persona) {
  const fin = persona?.fin_cobertura;
  if (!fin?.fecha) return null;
  const heredado = fin.origen === "grupo_familiar" || fin.origen === "titular";
  const fecha = fechaLocal(fin.fecha);
  return {
    fecha,
    titulo: `Cobertura hasta ${fecha}`,
    motivo: textoMotivo(fin.motivo_baja_codigo, fin.motivo_descripcion, fin.motivo_notificado),
    heredado,
    origen: heredado ? `hereda el fin del titular${fin.titular?.nombre ? ` ${fin.titular.nombre}` : ""}` : "",
    cubiertoHoy: fin.cubierto_hoy === true,
  };
}

export function lineasHistorialAfiliacion(entrada) {
  if (entrada?.tipo !== "finalizacion") return [`Afiliación desde ${fechaLocal(entrada?.desde)}`];
  return [
    `Baja del ${fechaLocal(entrada.desde)}`,
    textoMotivo(entrada.motivo_baja_codigo, "", entrada.motivo_notificado),
    entrada.fin_prestacional ? `Cobertura hasta ${fechaLocal(entrada.fin_prestacional)}` : "",
  ].filter(Boolean);
}

export function opcionesMotivosBaja(motivos) {
  return (Array.isArray(motivos) ? motivos : []).map((m) => ({ id: m.codigo, nombre: m.descripcion ? `${m.codigo} · ${m.descripcion}` : m.codigo }));
}

export function cuerpoFinalizacion(form) {
  const texto = (valor) => String(valor ?? "").trim();
  const codigo = texto(form.motivo_baja_codigo);
  const notificado = texto(form.motivo_notificado);
  return {
    afiliado: form.afiliado,
    motivo: texto(form.motivo),
    ...(texto(form.fecha) ? { fecha: texto(form.fecha) } : {}),
    ...(codigo ? { motivo_baja_codigo: codigo } : {}),
    ...(codigo === MOTIVO_NOTIFICADO && notificado ? { motivo_notificado: notificado } : {}),
  };
}

export function textoSinReglas(cantidadReglas) {
  return cantidadReglas > 0
    ? "Una baja con un motivo que no tiene regla termina la cobertura el último día del mes de la baja, con aviso «motivo sin regla configurada»."
    : "Todavía no hay reglas: una baja termina la cobertura de inmediato. Cargá reglas para extenderla según el motivo.";
}
