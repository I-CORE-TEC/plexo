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
