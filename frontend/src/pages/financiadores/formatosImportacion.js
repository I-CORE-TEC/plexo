// Registro extensible: las opciones se filtran por tipo de carga y los flujos
// se eligen por capacidad, nunca por nombre de obra social.
export const FORMATOS_IMPORTACION = Object.freeze([
  Object.freeze({
    id: "sistema", nombre: "Plantilla del sistema (predeterminada)",
    tipos: ["padron", "consumos"], modo: "importacion",
    recursoRevision: "importaciones", recursoConfirmacion: "confirmar-importacion",
    recursoRechazos: "rechazos",
    parametrosPlantilla: (tipo) => ({ tipo, ...(tipo === "padron" ? { version: "2" } : {}) }),
    nombrePlantilla: (tipo) => `plantilla-${tipo}.xlsx`,
  }),
  Object.freeze({
    id: "ostel", nombre: "OSTEL",
    tipos: ["padron"], modo: "administrativa",
    descripcion: "Hojas Hoja1 y afimotook, con las 39 columnas OSTEL (hasta ESTADO); CUILTIT y MOROSO son opcionales a continuación. CUIL y NUMERO identifican individualmente; NROAFI puede compartirse. TIPO distingue activo/pasivo, no vigencia de cobertura. CUILTIT y MOROSO (dato informado, no deuda calculada) se conservan como evidencia. La vista previa agrupa el padrón del mes en altas, modificaciones, bajas, reingresos y conflictos. La baja sale sólo de FECBAJ o del archivo de bajas; ESTADO=B es una eliminación lógica de ERIC y sin FECBAJ queda en conflictos. FECVTO nunca es baja.",
    aviso: "La habilitación para personas nuevas se elige al cargar. En personas existentes se conserva la habilitación actual y las diferencias requieren revisión. Las reglas de prestaciones siguen pendientes de OSTEL.",
    recursoRevision: "previsualizar-ostel",
    parametrosPlantilla: (tipo) => ({ tipo, formato: "ostel" }),
    nombrePlantilla: () => "plantilla-ostel.xlsx",
    maxBytes: 5 * 1024 * 1024,
  }),
]);

export const formatosPara = (tipo, registro = FORMATOS_IMPORTACION) => registro.filter((formato) => formato.tipos.includes(tipo));
const clavePreferencia = (usuarioId, tipo) => `salud.formato-importacion.v1:${usuarioId}:${tipo}`;

export function leerFormatoPreferido(usuarioId, tipo, opciones, almacenamiento) {
  const predeterminado = opciones[0].id;
  if (usuarioId == null) return { id: predeterminado, persistencia: false };
  try {
    const id = (almacenamiento ?? globalThis.localStorage).getItem(clavePreferencia(usuarioId, tipo));
    return { id: opciones.some((formato) => formato.id === id) ? id : predeterminado, persistencia: true };
  } catch {
    return { id: predeterminado, persistencia: false };
  }
}

export function guardarFormatoPreferido(usuarioId, tipo, id, almacenamiento) {
  if (usuarioId == null) return false;
  try {
    (almacenamiento ?? globalThis.localStorage).setItem(clavePreferencia(usuarioId, tipo), id);
    return true;
  } catch {
    return false;
  }
}

// Columnas OSTEL y su uso en el sistema; lo que no figura se conserva como
// evidencia. Mismo orden que ostel_prevalidacion.COLUMNAS.
export const COLUMNAS_OSTEL = Object.freeze([
  ["TIPO"], ["NROAFI", "Número de afiliación"], ["CODEMP"], ["CODPAR"], ["APENOM", "Nombre completo"],
  ["TIPODOC"], ["NRODOC", "Documento"], ["CUIL", "CUIL"], ["SEXO", "Sexo"], ["COD_PLAN"],
  ["FEC_NAC", "Fecha de nacimiento"], ["FECING"], ["FECBAJ", "Fecha de baja: fin de la afiliación"], ["FECVTO"], ["MOTIVO"],
  ["NROBENE"], ["NROPENS"], ["CARNET"], ["NIV"], ["INCAPA"],
  ["FACTURA"], ["TABVAL"], ["NUMERO", "Número interno"], ["NROREF"], ["A_CALLE", "Calle"],
  ["A_NRO", "Altura"], ["A_PISO", "Piso"], ["A_DPTO", "Departamento"], ["A_TEL1", "Teléfono"], ["CELU1", "Celular"],
  ["EMAIL1", "Email"], ["CODPOS", "Código postal"], ["DESLOCA", "Localidad"], ["CODPROV", "Provincia"], ["CODZON"],
  ["CODLOCA"], ["CODEST"], ["CODNAC"], ["ESTADO", "«B» es eliminación lógica, no baja"], ["CUILTIT", "Opcional"], ["MOROSO", "Opcional; dato informado"],
]);

// Mismos nombres que ostel_importacion.PROVINCIAS (Georef); el backend los valida.
export const PROVINCIAS = Object.freeze([
  "Buenos Aires", "Catamarca", "Chaco", "Chubut", "Ciudad Autónoma de Buenos Aires", "Córdoba", "Corrientes",
  "Entre Ríos", "Formosa", "Jujuy", "La Pampa", "La Rioja", "Mendoza", "Misiones", "Neuquén", "Río Negro",
  "Salta", "San Juan", "San Luis", "Santa Cruz", "Santa Fe", "Santiago del Estero",
  "Tierra del Fuego, Antártida e Islas del Atlántico Sur", "Tucumán",
]);
