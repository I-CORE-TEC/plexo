// Menú lateral del financiador. Lo comparten el portal y las pantallas hijas
// (ficha del afiliado) para que el sidebar no cambie al entrar a un detalle.
// «Mi cuenta» usa su propio ícono (persona), distinto del de «Usuarios».
export const ICONO_MI_CUENTA = "user";
export const ROLES = { admin: "Administración", operador: "Operación", auditor: "Sólo lectura" };
export const SECCIONES = [
  { key: "inicio", label: "Inicio", icon: "home" },
  { key: "tickets", label: "Mesa de entradas", icon: "inbox" },
  { key: "planes", label: "Planes", icon: "layers" },
  { key: "derechos", label: "Derechos", icon: "idCard", menu: false },
  { key: "reglas", label: "Reglas de cobertura", icon: "shieldCheck" },
  { key: "aranceles", label: "Aranceles", icon: "list" },
  { key: "padron", label: "Padrón de afiliados", icon: "idCard" },
  { key: "consumos", label: "Consumos externos", icon: "fileText" },
  { key: "autorizaciones", label: "Autorizaciones", icon: "clipboard" },
  { key: "autorizaciones-emitidas", label: "Autorizaciones emitidas", icon: "form" },
  { key: "compras", label: "Bandeja de Compras", icon: "handshake" },
  { key: "reintegros", label: "Reintegros", icon: "wallet" },
  { key: "requisitos-surge", label: "Requisitos SURGE", icon: "filter" },
  { key: "apelaciones-surge", label: "Circuito de apelaciones", icon: "settings" },
  { key: "auditoria-surge", label: "Auditoría SURGE", icon: "stethoscope" },
  { key: "recuperos-surge", label: "Recuperos SURGE", icon: "refresh" },
  { key: "proveedores", label: "Proveedores", icon: "mapPin" },
  { key: "facturas", label: "Facturas", icon: "wallet" },
  { key: "actividad", label: "Actividad en hospitales", icon: "activity" },
  { key: "fin-cobertura", label: "Fin de cobertura", icon: "power" },
  { key: "convenios", label: "Convenios", icon: "building" },
  { key: "parametros-auditoria", label: "Parámetros de auditoría", icon: "workflow" },
  { key: "usuarios", label: "Usuarios", icon: "users" },
  { key: "catalogo", label: "Catálogo común", icon: "cube" },
];

export function accesoFinanciador(usuario, organizacion) {
  // /usuarios/me representa la identidad efectiva; nunca sumar el actor real de «Ver como».
  const plataforma = Boolean(usuario?.is_superuser || Object.values(usuario?.capacidades_por_institucion || {}).some((caps) => caps.includes("gobierno_plataforma")));
  const admin = Boolean(usuario?.is_superuser || organizacion?.rol === "admin");
  return { plataforma, admin, operador: admin || organizacion?.rol === "operador" };
}

export function puedeAccederSeccionOculta(organizacion) {
  return !organizacion?.perfil_surge && Object.hasOwn(ROLES, organizacion?.rol);
}

export function itemsFinanciador({ organizacion, plataforma, sufijo }) {
  if (organizacion?.perfil_surge) {
    const externo = organizacion.perfil_surge === "externo";
    const secciones = externo ? [
      ["auditoria-surge", "Apelaciones pendientes", "inbox", "apelacion"],
      ["surge-resueltas", "Mis resoluciones", "shieldCheck", "mis_resoluciones"],
    ] : [
      ["auditoria-surge", "Inicio", "home", ""],
      ["surge-pendientes", "Pendientes", "inbox", "pendiente"],
      ["surge-observadas", "Observadas", "alert", "observado"],
      ["surge-confirmacion", "Esperando confirmación", "reloj", "confirmacion"],
      ["surge-apelaciones", "Apelaciones", "clipboard", "apelacion"],
      ["surge-resueltas", "Resueltas", "shieldCheck", "resueltas"],
    ];
    return secciones.map(([key, label, icon, filtro]) => ({ key, label, icon, filtro, to: "/financiadores/" + key + sufijo }));
  }
  // El servidor devuelve el rol real, o admin para el superusuario efectivo.
  const miembro = Object.hasOwn(ROLES, organizacion?.rol);
  return SECCIONES.filter((item) => item.menu !== false && (item.key === "catalogo" ? plataforma :
    ["apelaciones-surge", "requisitos-surge"].includes(item.key) ? organizacion?.configura_apelaciones_surge === true :
    item.key === "reintegros" ? Array.isArray(organizacion?.areas_reintegros) && organizacion.areas_reintegros.length > 0 :
    item.key === "auditoria-surge" ? organizacion?.audita_surge === true :
    item.key === "parametros-auditoria" ? organizacion?.rol === "admin" :
    item.key === "usuarios" ? organizacion?.rol === "admin" || plataforma && organizacion?.puede_designar_admin_inicial === true : miembro))
    .map((item) => ({ ...item, to: `/financiadores/${item.key}${item.key === "catalogo" ? "" : sufijo}` }));
}
