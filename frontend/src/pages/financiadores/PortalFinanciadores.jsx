import RequisitosSurge from "@/pages/surge/Requisitos";
import CircuitoApelaciones from "@/pages/surge/CircuitoApelaciones";
import AuditoriaSurge from "@/pages/surge/Auditoria";
import { useEffect, useRef, useState } from "react";
import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, Navigate, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "@/api/client";
import { errorFinanciador, filasDe, opcionesFinanciador, rutaFinanciador } from "@/api/financiadores";
import { useAuth } from "@/auth/AuthContext";
import { useInstitucion } from "@/auth/InstitutionContext";
import { Ayuda, Badge, Button, Card, Checkbox, Field, Input, Modal, Select, Spinner } from "@/components/ui";
import { importeARS } from "@/api/finanzas";
import { EstadoVacio } from "@/components/ui/estados";
import { Shell } from "@/components/Shell";
import { fechaHora, plural } from "@/lib/format";
import ImportacionFinanciador from "./ImportacionFinanciador";
import EditarFichaPadron from "@/components/financiadores/EditarFichaPadron";
import PadronTabla from "@/components/financiadores/PadronTabla";
import { parametrosConsultaPadron, obtenerColumnasPadron, estadoDerechoPadron } from "@/components/financiadores/padronTablaEstado";
import { ROLES, SECCIONES, accesoFinanciador, itemsFinanciador, puedeAccederSeccionOculta } from "./menuFinanciador";
import ExportarPadron from "@/components/financiadores/ExportarPadron";
import { ADMINISTRATIVOS, TIPOS_PLAN } from "@/components/financiadores/padronCampos";
import { resumenFinCobertura } from "@/lib/finCobertura";
import { parametrosFicha } from "@/lib/padronNavigation";
import { aplicarVistaPadron, crearVistaPadron, tieneCriteriosExplicitos } from "@/lib/padronVista";
import { redirectRetiredNoveltyUrl } from "@/lib/derechosNavigation";
import Ticketera from "../ticketera/Ticketera";
import Proveedores from "./Proveedores";
import Compras from "./Compras";
import Reintegros from "./reintegros/Reintegros";
import SeguimientoSurge from "./SeguimientoSurge";
import { TIPOS_COMPRA } from "./DatosPedidoCompra";
import ActividadFinanciador from "./ActividadFinanciador";
import FinalizarAfiliacion from "./FinalizarAfiliacion";
import FinCoberturaFinanciador from "./FinCoberturaFinanciador";
import ParametrosAuditoria from "./ParametrosAuditoria.jsx";
import { AREAS_DICTAMEN, etiquetaDictamen } from "./parametrosAuditoria.js";
import AutorizacionesFinanciador from "./AutorizacionesFinanciador";
import AutorizacionesEmitidas from "./AutorizacionesEmitidas.jsx";
import FacturasFinanciador from "./FacturasFinanciador";
import DerechosFinanciador from "./DerechosFinanciador";
import { POR_PAGINA } from "@/api/queries";
import { NOMBRE_SISTEMA } from "@/lib/marca";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { intervaloMes } from "./ActividadFinanciador";

const HOY = () => new Date().toLocaleDateString("en-CA");
const fecha = (valor) => valor ? String(valor).slice(0, 10).split("-").reverse().join("/") : "—";
const documentoParcial = (valor) => valor ? `•••${String(valor).slice(-3)}` : "Sin DNI";
export const ESTADOS_CONVENIO = { activo: "Activo", propuesto: "Pendiente de aceptación", rechazado: "Rechazado", finalizado: "Finalizado" };

export function ErrorPortal({ error, reintentar }) {
  return <div role="alert" className="rounded-md border border-borde bg-badge-error-bg p-4 text-badge-error-fg"><p>{errorFinanciador(error)}</p>{reintentar && <Button className="mt-3" size="sm" variant="secondary" onClick={reintentar}>Reintentar</Button>}</div>;
}

export default function PortalFinanciadores() {
  const { user } = useAuth();
  const { institucion, setInstitucion } = useInstitucion();
  const { seccion: parametro, ticket } = useParams();
  const seccion = ticket ? "tickets" : parametro;
  const [activacionInicial, setActivacionInicial] = useState(null);
  const qc = useQueryClient();
  const [parametros, setParametros] = useSearchParams();
  const seleccion = parametros.get("financiador") || "";
  const organizaciones = useQuery({ queryKey: ["financiadores", user.id, "organizaciones"], queryFn: async () => {
    const filas = [];
    for (let page = 1; ; page += 1) {
      const data = await api.get(`/financiadores/?page=${page}`);
      filas.push(...filasDe(data));
      if (!data.next) return filas;
    }
  }, gcTime: 0 });
  const lista = organizaciones.data || [];
  const { plataforma } = accesoFinanciador(user);
  const organizacion = seleccion ? lista.find((item) => String(item.id) === seleccion) : plataforma ? null : lista[0];
  const sufijo = seleccion ? `?financiador=${encodeURIComponent(seleccion)}` : "";
  // La redirección a Inicio conserva la query completa; los ítems del menú, sólo el financiador.
  const query = parametros.toString() ? `?${parametros}` : "";
  const items = itemsFinanciador({ organizacion, plataforma, sufijo });
  const actual = items.find((item) => item.key === seccion) || (seccion === "derechos" && puedeAccederSeccionOculta(organizacion) ? SECCIONES.find((item) => item.key === seccion) : null);
  const irAlDirectorio = plataforma && !seleccion && seccion !== "catalogo" && !organizaciones.isLoading && !organizaciones.error;
  useEffect(() => { if (irAlDirectorio && institucion) setInstitucion(null); }, [irAlDirectorio, institucion, setInstitucion]);
  // Novedades manual fue retirada (#219): sus enlaces viejos no deben romper.
  if (seccion === "novedades") return <Navigate to={redirectRetiredNoveltyUrl(parametros)} replace />;
  if (irAlDirectorio) return institucion ? null : <Navigate to="/directorio?vista=financiadores" replace />;
  if (!seccion && (!plataforma || seleccion)) return <Navigate to={organizacion && items[0]?.key !== "inicio" ? items[0]?.to || "/directorio?vista=financiadores" : `/financiadores/inicio${query}`} replace />;
  if (organizacion && !actual) return <Navigate to={items[0]?.to || "/directorio?vista=financiadores"} replace />;
  const auditoria = organizacion?.perfil_surge && !organizacion.audita_surge
    ? <Card><EstadoVacio titulo="Auditoría SURGE sin habilitar" detalle="Pedile a la administración del financiador que revise tu designación en el circuito de apelaciones." /></Card>
    : <AuditoriaSurge key={[user.id, organizacion?.id, seccion].join(":")} organizacion={organizacion} usuarioId={user.id}
        filtro={actual?.filtro} titulo={actual?.label} />;
  const cuerpo = <div className="space-y-6 p-lg sm:p-[30px] xl:p-[40px]">
    {plataforma && <>
      <div><Link to="/directorio?vista=financiadores" className="text-xs font-semibold text-accent hover:underline">← Volver a financiadores</Link>
        <h2 className="mt-2 text-xl font-bold">{organizacion?.nombre || "Catálogo común"}</h2>
        <p className="mt-1 text-sm text-texto-suave">{actual?.label || "Financiadores"} · Administración de plataforma</p></div>
      <nav aria-label="Secciones del financiador" className="flex flex-wrap gap-2 border-b border-division pb-2">
        {items.map((item) => <Link key={item.key} to={item.to} aria-current={item.key === seccion ? "page" : undefined}
          className={`whitespace-nowrap rounded-md px-3 py-2 text-xs font-semibold ${item.key === seccion ? "bg-accent-50 text-accent" : "text-texto-suave hover:bg-superficie-2"}`}>{item.label}</Link>)}
      </nav>
    </>}
    {activacionInicial && <EnlaceActivacion ruta={activacionInicial} onClose={() => setActivacionInicial(null)} />}
    {organizaciones.isLoading ? <Spinner label="Consultando financiadores…" /> : organizaciones.error ? <ErrorPortal error={organizaciones.error} reintentar={organizaciones.refetch} /> : plataforma && seccion === "catalogo" ? <CatalogoGlobal usuarioId={user.id} /> : organizacion ? seccion === "derechos" ? <DerechosFinanciador key={`${user.id}:${organizacion.id}`} organizacion={organizacion} usuarioId={user.id} /> : seccion === "usuarios" && organizacion.rol !== "admin" && organizacion.puede_designar_admin_inicial === true && plataforma ? <AdminInicial key={organizacion.id} organizacion={organizacion} onGuardado={async (resultado) => {
      setActivacionInicial(resultado.activacion || null);
      await qc.invalidateQueries({ queryKey: ["financiadores", user.id, "organizaciones"] });
    }} /> : seccion === "fin-cobertura" ? <><div className="mb-6"><div className="flex items-center gap-2"><h1 className="text-cifra font-bold">Fin de cobertura</h1><Ayuda etiqueta="Ayuda sobre Fin de cobertura">{DESCRIPCIONES["fin-cobertura"]}</Ayuda></div><p className="mt-1 text-sm text-texto-suave">{RESUMENES_SECCION["fin-cobertura"]}</p></div><FinCoberturaFinanciador key={`${user.id}:${organizacion.id}`} organizacion={organizacion} scope={["financiadores", user.id, organizacion.id]} /></> : seccion === "parametros-auditoria" ? <><div className="mb-6"><div className="flex items-center gap-2"><h1 className="text-cifra font-bold">Parámetros de auditoría</h1><Ayuda etiqueta="Ayuda sobre Parámetros de auditoría">{DESCRIPCIONES["parametros-auditoria"]}</Ayuda></div><p className="mt-1 text-sm text-texto-suave">{RESUMENES_SECCION["parametros-auditoria"]}</p></div><ParametrosAuditoria key={`${user.id}:${organizacion.id}`} organizacion={organizacion} scope={["financiadores", user.id, organizacion.id]} /></> : seccion === "tickets" ? <Ticketera key={`${user.id}:${organizacion.id}`} organizacion={{ tipo: "financiador", id: organizacion.id }} usuarioId={user.id} ticketId={ticket} base="/financiadores/tickets" /> : seccion === "requisitos-surge" ? <RequisitosSurge key={`${user.id}:${organizacion.id}`} organizacion={organizacion} usuarioId={user.id} /> : seccion === "apelaciones-surge" ? <CircuitoApelaciones key={`${user.id}:${organizacion.id}`} organizacion={organizacion} usuarioId={user.id} /> : organizacion.perfil_surge || seccion === "auditoria-surge" ? auditoria : seccion === "recuperos-surge" ? <SeguimientoSurge key={`${user.id}:${organizacion.id}`} organizacion={organizacion} usuarioId={user.id} /> : seccion === "compras" ? <Compras key={`${user.id}:${organizacion.id}`} organizacion={organizacion} usuarioId={user.id} /> : seccion === "reintegros" ? <Reintegros key={`${user.id}:${organizacion.id}`} organizacion={organizacion} usuarioId={user.id} /> : seccion === "proveedores" ? <Proveedores key={`${user.id}:${organizacion.id}`} organizacion={organizacion} usuarioId={user.id} /> : seccion === "facturas" ? <FacturasFinanciador key={`${user.id}:${organizacion.id}`} organizacion={organizacion} usuarioId={user.id} /> : <EspacioFinanciador key={`${user.id}:${organizacion.id}:${seccion}`} organizacion={organizacion} usuarioId={user.id} plataforma={plataforma} tab={seccion} /> : <Card><EstadoVacio titulo={seleccion ? "No tenés acceso al financiador seleccionado" : "Todavía no tenés un financiador asignado"} detalle={seleccion && lista.length ? "Elegí un financiador disponible en el directorio." : "El administrador de tu organización puede habilitar tu acceso."} /></Card>}
  </div>;
  if (plataforma) return <Shell plataforma>{cuerpo}</Shell>;
  return <Shell financiador={{
    nombre: organizacion?.nombre || NOMBRE_SISTEMA,
    grupoMenu: perfilesSurge[organizacion?.perfil_surge]?.toUpperCase(),
    rol: perfilesSurge[organizacion?.perfil_surge] || ROLES[organizacion?.rol] || "Sin organización asignada",
    titulo: actual?.label || "Financiadores",
    items,
    selector: lista.length > 0 && <div className="rounded-md border border-borde bg-superficie-2 px-2.5 py-2 text-xs"><label className="sr-only" htmlFor="selector-financiador">Financiador</label><Select id="selector-financiador" size="sm" className="font-semibold" value={organizacion?.id || ""} onChange={(e) => setParametros({ financiador: e.target.value })}>{!organizacion && <option value="" disabled>Seleccioná un financiador</option>}{lista.map((item) => <option key={item.id} value={item.id}>{item.nombre}</option>)}</Select><p className="mt-1 text-texto-suave">Financiador · {({ obra_social: "Obra social", mutual: "Mutual", otro: "Organización" })[organizacion?.tipo] || "Organización"}</p></div>,
    volver: institucion ? { to: "/inicio", label: "Volver al hospital" } : null,
  }}>{cuerpo}</Shell>;
}

function AdminInicial({ organizacion, onGuardado }) {
  const [crear, setCrear] = useState(false);
  return <Card className="space-y-4 p-4">
    <h1 className="text-xl font-bold">Primer administrador</h1>
    <p>Designá al primer administrador de {organizacion.nombre} para que gestione los accesos de su organización.</p>
    <Button onClick={() => setCrear(true)}>Designar primer administrador</Button>
    {crear && <FormularioPortal titulo="Designar primer administrador" descripcion="El acceso se crea activo con rol de administrador, sin designaciones sensibles."
      campos={[{ name: "email", label: "Correo electrónico", type: "email", required: true }, { name: "nombre", label: "Nombre y apellido", required: true }]}
      guardar={(body) => api.post(rutaFinanciador(organizacion.id, "usuarios"), { email: body.email, nombre: body.nombre, rol: "admin", activo: true })}
      onClose={() => setCrear(false)} onGuardado={async (resultado) => { setCrear(false); await onGuardado(resultado); }} />}
  </Card>;
}

function CatalogoGlobal({ usuarioId }) {
  const [pagina, setPagina] = useState(1);
  const [crear, setCrear] = useState(false);
  const [clasificar, setClasificar] = useState(null);
  const opcionesTipo = Object.entries(TIPOS_COMPRA).map(([id, nombre]) => ({ id, nombre }));
  const campoTipo = (valor = "") => ({ name: "tipo_producto_compra", label: "Producto de compra",
    default: valor, options: opcionesTipo, empty: "Sin clasificar" });
  const consulta = useQuery({
    queryKey: ["catalogo-comun", usuarioId, pagina],
    queryFn: () => api.get(`/financiadores/catalogo-comun/?page=${pagina}`),
    gcTime: 0,
  });
  const filas = filasDe(consulta.data);
  const total = consulta.data?.count || 0;
  useEffect(() => {
    if (pagina > 1 && (consulta.error?.status === 404 || consulta.isSuccess && total === 0)) setPagina(1);
  }, [consulta.error, consulta.isSuccess, pagina, total]);
  return <Card className="overflow-hidden">
    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-division p-4"><p className="text-sm text-texto-debil">Prestaciones compartidas por hospitales y financiadores.</p><Button onClick={() => setCrear(true)}>Nueva prestación común</Button></div>
    {consulta.isLoading ? <Spinner label="Cargando catálogo…" /> : consulta.error ? <div className="p-4"><ErrorPortal error={consulta.error} reintentar={consulta.refetch} /></div> : filas.length === 0 ? <EstadoVacio titulo="El catálogo común todavía está vacío" detalle="Agregá una prestación para que los hospitales puedan vincularla." /> : <div className="overflow-x-auto"><table className="w-full text-left text-sm"><thead className="bg-superficie-2 text-texto-debil"><tr><th className="px-4 py-3" scope="col">Código</th><th className="px-4 py-3" scope="col">Prestación</th><th className="px-4 py-3" scope="col">Categoría</th><th className="px-4 py-3" scope="col">Producto de compra</th></tr></thead><tbody>{filas.map((item) => <tr key={item.id} className="border-t border-division"><td className="px-4 py-3 font-mono">{item.codigo}</td><td className="px-4 py-3">{item.nombre}</td><td className="px-4 py-3">{item.categoria}</td><td className="px-4 py-3">
      {TIPOS_COMPRA[item.tipo_producto_compra] || "Sin clasificar"} <Button size="sm" variant="ghost"
        aria-label={`Clasificar ${item.nombre}`} onClick={() => setClasificar(item)}>Editar</Button></td></tr>)}</tbody></table></div>}
    {!consulta.error && !consulta.isLoading && <div className="flex items-center justify-between border-t border-division p-3 text-sm"><span>{plural(total, "prestación", "prestaciones")} · {total ? `Página ${pagina}` : "Sin páginas"}</span><div className="flex gap-2"><Button size="sm" variant="ghost" disabled={pagina === 1 || consulta.isFetching} onClick={() => setPagina(pagina - 1)}>Anterior</Button><Button size="sm" variant="ghost" disabled={!consulta.data?.next || consulta.isFetching} onClick={() => setPagina(pagina + 1)}>Siguiente</Button></div></div>}
    {crear && <FormularioPortal titulo="Nueva prestación común" campos={[{ name: "codigo", label: "Código", maxLength: 60, required: true }, { name: "nombre", label: "Prestación", maxLength: 160, required: true }, { name: "categoria", label: "Categoría", maxLength: 80, required: true }, campoTipo()]} guardar={(body) => api.post("/financiadores/catalogo-comun/", body)} onClose={() => setCrear(false)} onGuardado={async () => { await consulta.refetch(); setCrear(false); }} />}
    {clasificar && <FormularioPortal titulo={`Clasificar ${clasificar.nombre}`} campos={[campoTipo(clasificar.tipo_producto_compra)]}
      guardar={(body) => api.patch(`/financiadores/catalogo-comun/${clasificar.id}/tipo-compra/`, { tipo_producto_compra: body.tipo_producto_compra || "" })}
      onClose={() => setClasificar(null)} onGuardado={async () => { await consulta.refetch(); setClasificar(null); }} />}
  </Card>;
}

function EspacioFinanciador({ organizacion, usuarioId, plataforma, tab }) {
  const navigate = useNavigate();
  const [parametros] = useSearchParams();
  const [modal, setModal] = useState(null);
  const [mensaje, setMensaje] = useState("");
  const [activacion, setActivacion] = useState("");
  const qc = useQueryClient();
  const { admin, operador } = accesoFinanciador(null, organizacion);
  const scope = ["financiadores", usuarioId, organizacion.id];
  const planes = useQuery({ queryKey: [...scope, "opciones-planes"], queryFn: () => opcionesFinanciador(organizacion.id, "planes"), gcTime: 0 });
  const catalogo = useQuery({ queryKey: [...scope, "catalogo"], queryFn: () => opcionesFinanciador(organizacion.id, "catalogo"), gcTime: 0 });
  const resumen = useQuery({ queryKey: [...scope, "resumen"], queryFn: () => api.get(rutaFinanciador(organizacion.id, "resumen")), enabled: tab !== "inicio", gcTime: 0 });
  const puedeCrear = tab === "catalogo" ? plataforma : !["inicio", "actividad", "aranceles", "autorizaciones", "autorizaciones-emitidas", "fin-cobertura"].includes(tab) && (["padron", "consumos"].includes(tab) ? operador : admin);
  const titulos = { planes: "Nuevo plan", reglas: "Nueva regla de cobertura", padron: "Registrar afiliación", consumos: "Registrar consumo externo", convenios: "Proponer convenio", usuarios: "Invitar usuario", catalogo: "Nueva prestación común" };
  async function actualizado(texto, resultado) {
    await Promise.all([qc.invalidateQueries({ queryKey: scope }), qc.invalidateQueries({ queryKey: ["financiador", usuarioId, organizacion.id] })]);
    if (resultado?.activacion) setActivacion(resultado.activacion);
    setMensaje(texto);
    setModal(null);
  }
  const errorOpciones = planes.error || catalogo.error;
  if (tab === "inicio") return <InicioFinanciador organizacion={organizacion} scope={scope} plataforma={plataforma} />;
  const titulo = SECCIONES.find((item) => item.key === tab)?.label || "Financiador";
  const tituloVisual = tab === "catalogo" ? "Catálogo de prestaciones" : titulo;
  return <>
    {resumen.data?.discrepancias > 0 && <p role="status" className="rounded-md bg-badge-amber-bg p-3 font-semibold text-badge-amber-fg">{resumen.data.discrepancias} discrepancias requieren revisión. Las decisiones ya registradas se conservan.</p>}
    {resumen.error && <p role="status" className="text-sm text-texto-debil">No se pudo consultar el resumen. <button className="text-accent underline" onClick={() => resumen.refetch()}>Reintentar</button></p>}
    {mensaje && <div role="status" className="rounded-md bg-badge-green-bg p-3 text-badge-green-fg">{mensaje}</div>}
    {activacion && <EnlaceActivacion ruta={activacion} onClose={() => setActivacion("")} />}
    <section aria-label={titulo}>
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4"><div><div className="flex items-center gap-2"><h1 className="text-cifra font-bold">{tituloVisual}</h1><Ayuda etiqueta={`Ayuda sobre ${titulo}`}>{DESCRIPCIONES[tab]}</Ayuda></div><p className="mt-1 text-sm text-texto-suave">{RESUMENES_SECCION[tab]}</p></div>{puedeCrear && <div className="flex flex-wrap gap-2">{["padron", "consumos"].includes(tab) && <Button variant="secondary" onClick={() => setModal("importar")}>Importar Excel</Button>}{tab === "padron" ? <Button onClick={() => navigate(`/financiadores/padron/nuevo?${parametrosFicha(parametros, organizacion.id, Number(parametros.get("page") || 1))}`)}>{titulos[tab]}</Button> : <Button onClick={() => setModal("crear")}>{titulos[tab]}</Button>}</div>}</div>
      {errorOpciones && <ErrorPortal error={errorOpciones} reintentar={() => { planes.refetch(); catalogo.refetch(); }} />}
      {tab === "autorizaciones" ? <AutorizacionesFinanciador organizacion={organizacion} scope={scope} /> : tab === "autorizaciones-emitidas" ? <AutorizacionesEmitidas organizacion={organizacion} scope={scope} /> : tab === "actividad" ? <ActividadFinanciador organizacion={organizacion} scope={scope} /> : <ListaPortal key={tab} recurso={tab} organizacion={organizacion} scope={scope} admin={admin} operador={operador} plataforma={plataforma} planes={planes.data || []} catalogo={catalogo.data || []} actualizado={actualizado} />}
    </section>
    {modal === "crear" && <CrearRegistro recurso={tab} organizacion={organizacion} scope={scope} planes={planes} catalogo={catalogo} titulo={titulos[tab]} onClose={() => setModal(null)} onGuardado={async (resultado) => { if (resultado?.activacion) setActivacion(resultado.activacion); await actualizado("Registro guardado."); }} />}
    {modal === "importar" && <ImportacionFinanciador usuarioId={usuarioId} organizacion={organizacion} tipo={tab} scope={scope} onClose={() => setModal(null)} onAplicado={() => Promise.all([qc.invalidateQueries({ queryKey: scope }), qc.invalidateQueries({ queryKey: ["financiador", usuarioId, organizacion.id] })])} />}
  </>;
}

function InicioFinanciador({ organizacion, scope, plataforma }) {
  const sufijo = `?financiador=${organizacion.id}`;
  const meses = Array.from({ length: 6 }, (_, i) => intervaloMes(i - 5));
  const actual = meses[5];
  const periodo = `1 al ${Number(actual.hasta.slice(-2))} de ${new Intl.DateTimeFormat("es-AR", { month: "long" }).format(new Date(`${actual.desde}T12:00:00`))} de ${actual.desde.slice(0, 4)}`;
  const padron = useQuery({ queryKey: [...scope, "padron", "vigentes", "inicio"], queryFn: () => api.get(`${rutaFinanciador(organizacion.id, "padron")}?${new URLSearchParams({ estado: "vigentes", page: 1, page_size: 1 })}`), gcTime: 0, retry: false });
  const estados = ["pendiente", "observada"];
  const autorizaciones = useQueries({ queries: estados.flatMap((estado) => [false, true].map((urgente) => ({
    queryKey: [...scope, "autorizaciones", "inicio", estado, urgente],
    queryFn: () => api.get(`/autorizaciones-cobertura/?${new URLSearchParams({ financiador: organizacion.id, estado, ...(urgente ? { urgente: "true" } : {}), page: 1, page_size: 1 })}`),
    gcTime: 0, retry: false,
  }))) });
  const actividad = useQueries({ queries: meses.map(({ desde, hasta }) => ({
    queryKey: [...scope, "actividad", "inicio", desde, hasta],
    queryFn: () => api.get(`${rutaFinanciador(organizacion.id, "actividad")}?${new URLSearchParams({ desde, hasta, page: 1, page_size: 1 })}`),
    gcTime: 0, retry: false,
  })) });
  const mes = actividad[5];
  const valor = (consulta, dato) => consulta.isLoading ? "…" : consulta.error ? "—" : dato ?? 0;
  const totalAutorizaciones = autorizaciones.some((q) => q.isLoading) ? "…" : autorizaciones.some((q) => q.error) ? "—" : (autorizaciones[0].data?.count ?? 0) + (autorizaciones[2].data?.count ?? 0);
  const urgentes = (autorizaciones[1].data?.count ?? 0) + (autorizaciones[3].data?.count ?? 0);
  const revision = (mes.data?.resumen?.discrepancias ?? 0) + (mes.data?.resumen?.importes_pendientes ?? 0);
  const tarjetas = [
    ["Afiliados vigentes", `/financiadores/padron${sufijo}`, valor(padron, padron.data?.count), "Al día de hoy"],
    ["Autorizaciones por resolver", `/financiadores/autorizaciones${sufijo}`, totalAutorizaciones, `Al día de hoy · ${autorizaciones.some((q) => q.error || q.isLoading) ? "…" : urgentes} urgentes`],
    ["Prestaciones realizadas", `/financiadores/actividad${sufijo}&desde=${actual.desde}&hasta=${actual.hasta}`, valor(mes, mes.data?.resumen?.realizadas), periodo],
    ["Importe asignado", `/financiadores/actividad${sufijo}`, mes.isLoading ? "…" : mes.error ? "—" : importeARS(mes.data?.resumen?.importe_asignado ?? 0), `${periodo} · No representa un saldo pendiente`],
    ["Requieren revisión", `/financiadores/actividad${sufijo}`, valor(mes, revision), `${periodo} · ${mes.error || mes.isLoading ? "…" : `${mes.data?.resumen?.discrepancias ?? 0} discrepancias y ${mes.data?.resumen?.importes_pendientes ?? 0} importes pendientes`}`],
  ];
  const grafico = actividad.map((q, i) => ({ mes: new Intl.DateTimeFormat("es-AR", { month: "short" }).format(new Date(`${meses[i].desde}T12:00:00`)) + (i === 5 ? " · parcial" : ""), realizadas: q.data?.resumen?.realizadas ?? 0 }));
  const errorActividad = actividad.find((q) => q.error);
  return <section>
    {!plataforma && <h2 className="text-xl font-bold">{organizacion.nombre}</h2>}
    <p className="text-sm text-texto-suave">Resumen de cobertura y actividad de la organización.</p>
    {padron.error && <div className="mt-4"><ErrorPortal error={padron.error} reintentar={padron.refetch} /></div>}
    {autorizaciones.find((q) => q.error) && <div className="mt-4"><ErrorPortal error={autorizaciones.find((q) => q.error).error} reintentar={() => autorizaciones.forEach((q) => { if (q.error) q.refetch(); })} /></div>}
    {errorActividad && <div className="mt-4"><ErrorPortal error={errorActividad.error} reintentar={() => actividad.forEach((q) => { if (q.error) q.refetch(); })} /></div>}
    <div className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
      {tarjetas.map(([titulo, ruta, cifra, detalle]) => <Link key={titulo} to={ruta} className="rounded-lg border border-borde bg-superficie p-4 hover:border-accent-100 hover:shadow-card">
        <h3 className="text-xs text-texto-suave">{titulo}</h3><strong className="mt-2 block text-xxl tabular-nums">{cifra}</strong><p className="mt-1 text-xs text-texto-debil">{detalle}</p><span className="mt-2 block text-xs font-semibold text-accent">Ver sección →</span>
      </Link>)}
    </div>
    <Card className="mt-5 p-4"><h3 className="font-semibold">Prestaciones realizadas por mes</h3><p className="mt-1 text-xs text-texto-debil">Últimos 6 meses, hasta {periodo} · Actividad registrada por hospitales de la red. El mes actual es parcial.</p>
      {actividad.some((q) => q.isLoading) ? <Spinner label="Cargando actividad…" /> : errorActividad ? null : grafico.every((item) => item.realizadas === 0) ? <EstadoVacio titulo="No hay prestaciones realizadas en este período" /> : <div className="mt-4 h-64" role="img" aria-label="Prestaciones realizadas por mes"><ResponsiveContainer width="100%" height="100%"><BarChart data={grafico} margin={{ top: 8, right: 8, left: 0, bottom: 8 }}><CartesianGrid strokeDasharray="3 3" stroke="var(--color-division)" /><XAxis dataKey="mes" tick={{ fontSize: 11 }} /><YAxis allowDecimals={false} tick={{ fontSize: 11 }} /><Tooltip /><Bar dataKey="realizadas" name="Prestaciones realizadas" fill="var(--color-accent)" radius={[4, 4, 0, 0]} /></BarChart></ResponsiveContainer></div>}
    </Card>
  </section>;
}

const DESCRIPCIONES = {
  "autorizaciones-emitidas": "Comprobantes de autorización emitidos al cerrar las solicitudes aprobadas. Permiten a Liquidaciones consultar número, prestador, prestaciones, cantidad y vigencia, y descargar el PDF.",
  autorizaciones: "Solicitudes enviadas por los hospitales. Resolver requiere un permiso explícito; aprobar habilita una prestación sin registrarla como realizada ni aceptar un copago.",
  planes: "Administrá los planes que asignás a tus afiliados. Cada plan conserva su código para las cargas masivas. Desactivar un plan impide nuevas asignaciones y conserva las existentes.",
  reglas: "Indicá el porcentaje cubierto y, cuando corresponda, el cupo mensual o anual. Las nuevas vigencias conservan el historial anterior.",
  aranceles: "Aranceles vigentes al consultar, cargados por los hospitales con convenio activo. Se aplica el arancel general salvo una excepción acordada. La cobertura y el copago dependen del plan, el cupo y la prestación, y se confirman antes de realizarla.",
  padron: "Altas y actualizaciones de afiliados. Finalizar o reactivar una afiliación requiere una acción explícita con motivo. Una importación nunca da de baja a quienes no aparecen en el archivo.",
  consumos: `Prestaciones recibidas fuera de ${NOMBRE_SISTEMA}. Se descuentan del cupo del mes o año en que ocurrieron, aunque se registren después.`,
  actividad: `Reservas y prestaciones de tus afiliados registradas por hospitales de ${NOMBRE_SISTEMA}. Sin relación vigente, sólo se muestran operaciones históricas pendientes de resolución. Las discrepancias conservan las decisiones previas y requieren revisión administrativa.`,
  "fin-cobertura": "Define hasta cuándo sigue cubierto un afiliado dado de baja, según el motivo de baja (tabla 02) y su régimen. Cada cambio crea una versión nueva y conserva el historial; las bajas anteriores mantienen la regla que tenían. Sólo la administración del financiador puede editarla.",
  convenios: "Los convenios habilitan la relación con cada hospital. La contraparte debe aceptar la propuesta.",
  "parametros-auditoria": "Plazos y vigencias del circuito de autorizaciones, listas de motivos, contratos capitados, zonas de prestadores y el nomenclador prestacional. Sólo la administración del financiador puede modificarlos; el resto del equipo los consulta.",
  usuarios: "Cada acceso pertenece a esta organización. El rol determina qué puede consultar o modificar la persona.",
  catalogo: "Catálogo compartido por todos los financiadores y hospitales. La plataforma administra su identidad; cada hospital conserva sus aranceles.",
};

const RESUMENES_SECCION = {
  planes: "Planes de cobertura disponibles para los afiliados de esta organización.",
  reglas: "Prestaciones cubiertas por cada plan, porcentajes y cupos vigentes.",
  aranceles: "Precios de las prestaciones en hospitales con convenio vigente. El arancel acordado reemplaza al general.",
  padron: "Afiliaciones registradas. Las importaciones incrementales no dan de baja las afiliaciones omitidas.",
  consumos: "Prestaciones recibidas fuera de la red que se descuentan del cupo disponible.",
  "autorizaciones-emitidas": "Comprobantes de autorización emitidos, para consulta de Liquidaciones.",
  autorizaciones: "Solicitudes de los hospitales para prestaciones que requieren autorización previa.",
  actividad: "Reservas, prestaciones realizadas y liberaciones en hospitales de la red.",
  "fin-cobertura": "Reglas que fijan hasta cuándo sigue cubierto un afiliado tras su baja, con historial de cambios.",
  convenios: "Acuerdos con hospitales de la red y su estado actual.",
  "parametros-auditoria": "Configuración del circuito de autorización de este financiador.",
  usuarios: "Personas que operan en nombre de esta organización.",
  catalogo: "Prestaciones compartidas de la red.",
};

const VACIOS_PORTAL = {
  planes: "Creá un plan para poder asignarlo a los afiliados.",
  reglas: "Definí una regla para indicar qué prestaciones cubre cada plan.",
  padron: "Registrá un afiliado o importá el padrón para comenzar.",
  consumos: "Los consumos externos registrados o importados aparecerán acá.",
  convenios: "Proponé un convenio a un hospital para habilitar la relación.",
  usuarios: "Agregá una persona para darle acceso a este financiador.",
  catalogo: "Agregá una prestación al catálogo común para que los hospitales puedan vincularla.",
};

function EnlaceActivacion({ ruta, onClose }) {
  const [copiado, setCopiado] = useState(false);
  const [error, setError] = useState(false);
  const enlace = new URL(ruta, window.location.origin).href;
  async function copiar() {
    try { await navigator.clipboard.writeText(enlace); setCopiado(true); setError(false); }
    catch { setError(true); }
  }
  return <Card className="space-y-3 p-4"><div className="flex items-center gap-2"><h3 className="font-semibold">Activación del nuevo usuario</h3><Ayuda>Compartí este enlace de un solo uso con la persona para que cree su contraseña.</Ayuda></div><Field label="Enlace de activación"><Input readOnly value={enlace} onFocus={(e) => e.target.select()} /></Field>{error && <p role="alert" className="text-sm text-texto-debil">No se pudo copiar automáticamente. Seleccioná el enlace y copialo.</p>}<div className="flex gap-2"><Button size="sm" variant="secondary" onClick={copiar}>{copiado ? "Enlace copiado" : "Copiar enlace"}</Button><Button size="sm" variant="ghost" onClick={onClose}>Cerrar</Button></div></Card>;
}

function ListaPortal({ recurso, organizacion, scope, admin, operador, plataforma, planes, catalogo, actualizado }) {
  const [parametros, setParametros] = useSearchParams();
  const location = useLocation();
  const { simulacion } = useAuth();
  const qc = useQueryClient();
  const simulando = Boolean(simulacion);
  const [estadoVista, setEstadoVista] = useState("");
  const [guardandoVista, setGuardandoVista] = useState(false);
  const guardandoVistaRef = useRef(false);
  const inicioVista = useRef({ key: location.key, parametros: parametros.toString(), explicita: recurso === "padron" && tieneCriteriosExplicitos(parametros) });
  const hidratacionAplicada = useRef(false);
  const interaccionUsuario = useRef(inicioVista.current.explicita);
  if (location.key !== inicioVista.current.key || parametros.toString() !== inicioVista.current.parametros) interaccionUsuario.current = true;
  const preferenciaHabilitada = recurso === "padron" && !simulando && !interaccionUsuario.current;
  const [vistaListaResuelta, setVistaListaResuelta] = useState(!preferenciaHabilitada);
  const preferencia = useQuery({
    queryKey: [...scope, "padron-vista", simulando ? "simulacion" : "real"],
    queryFn: () => api.get(rutaFinanciador(organizacion.id, "padron/vista")),
    enabled: preferenciaHabilitada,
    retry: false,
    staleTime: 0,
    gcTime: 0,
  });
  const filtrosConfig = useQuery({
    queryKey: [...scope, "padron-filtros", simulando ? "simulacion" : "real"],
    queryFn: () => api.get(rutaFinanciador(organizacion.id, "padron/filtros")),
    enabled: recurso === "padron",
    retry: false,
    staleTime: 0,
    gcTime: 0,
  });
  const restaurandoVista = preferenciaHabilitada && (!preferencia.isFetchedAfterMount || !vistaListaResuelta);
  useEffect(() => {
    if (!preferenciaHabilitada || interaccionUsuario.current) {
      setVistaListaResuelta(true);
      return;
    }
    if (!preferencia.isFetchedAfterMount || hidratacionAplicada.current) return;
    hidratacionAplicada.current = true;
    if (!preferencia.isError && preferencia.data?.columnas) setParametros(aplicarVistaPadron(parametros, preferencia.data), { replace: true });
    setVistaListaResuelta(true);
  }, [preferenciaHabilitada, preferencia.isFetchedAfterMount, preferencia.isError, preferencia.data, parametros, setParametros]);
  const filtrosIniciales = useRef(true);
  const planFiltro = ["reglas", "padron"].includes(recurso) ? parametros.get("plan") || "" : "";
  const estadoFiltro = recurso === "padron" ? estadoDerechoPadron(parametros) : "";
  const convenioFiltro = recurso === "convenios" ? parametros.get("estado") || "activo" : "";
  const [paginaLocal, setPaginaLocal] = useState(1);
  const numeroPagina = Number(parametros.get("page") || 1);
  const page = recurso === "padron" ? (Number.isSafeInteger(numeroPagina) && numeroPagina > 0 ? numeroPagina : 1) : paginaLocal;
  function setPage(valor) {
    const pagina = typeof valor === "function" ? valor(page) : valor;
    if (recurso !== "padron") { setPaginaLocal(pagina); return; }
    const nuevos = new URLSearchParams(parametros);
    if (pagina > 1) nuevos.set("page", String(pagina)); else nuevos.delete("page");
    setParametros(nuevos);
  }
  // La búsqueda del padrón vive en su propia barra (PadronTabla), en la URL.
  const [busqueda, setBusqueda] = useState("");
  const [buscar, setBuscar] = useState("");
  function buscarRegistros(event) {
    event.preventDefault();
    setPage(1); setBuscar(busqueda.trim());
  }
  const [error, setError] = useState(null);
  const [aceptando, setAceptando] = useState(null);
  const [correccion, setCorreccion] = useState(null);
  const [identidad, setIdentidad] = useState(null);
  const [usuario, setUsuario] = useState(null);
  const [vigencia, setVigencia] = useState(null);
  const [filtrosPendientes, setFiltrosPendientes] = useState(false);
  useEffect(() => { setFiltrosPendientes(false); }, [organizacion.id, recurso]);
  function actualizarFiltrosPendientes(pendientes) {
    // El borrador ya expresa una decisión aunque todavía no haya llegado a la URL.
    if (pendientes) interaccionUsuario.current = true;
    setFiltrosPendientes(pendientes);
  }
  const query = recurso === "padron" ? parametrosConsultaPadron(parametros) : new URLSearchParams({ page, search: buscar, page_size: POR_PAGINA });
  if (planFiltro) query.set("plan", planFiltro);
  if (convenioFiltro) query.set("estado", convenioFiltro);
  if (recurso === "padron") query.set("columnas", obtenerColumnasPadron(parametros).join(","));
  const consulta = useQuery({ queryKey: [...scope, recurso, query.toString()], queryFn: () => api.get(`${rutaFinanciador(organizacion.id, recurso)}?${query}`), gcTime: 0, enabled: !restaurandoVista });
  const filas = filasDe(consulta.data);
  const total = consulta.data?.count ?? filas.length;
  const paginas = Math.max(1, Math.ceil(total / (Number(query.get("page_size")) || POR_PAGINA)));
  useEffect(() => {
    if (page > 1 && (consulta.error?.status === 404 || consulta.isSuccess && page > paginas)) setPage(consulta.error ? 1 : paginas);
  }, [consulta.error, consulta.isSuccess, page, paginas]);
  useEffect(() => {
    if (recurso === "padron") return;
    if (filtrosIniciales.current) { filtrosIniciales.current = false; return; }
    setPage(1);
  }, [planFiltro, estadoFiltro, convenioFiltro]);
  const fichaQuery = parametrosFicha(parametros, organizacion.id, page);
  if (planFiltro) fichaQuery.set("plan", planFiltro);
  const busquedaFicha = recurso === "padron" ? parametros.get("search") || "" : buscar;
  if (busquedaFicha) fichaQuery.set("search", busquedaFicha);
  if (page > 1) fichaQuery.set("padron_page", page);
  const columnas = columnasDe(recurso, planes, catalogo, organizacion.id, fichaQuery);
  if (recurso === "padron") columnas.push({ key: "administrativo", label: "Administrativo", render: (r) => <Badge tone={r.estado_administrativo === "activo" ? "green" : "amber"}>{ADMINISTRATIVOS[r.estado_administrativo] || "Sin informar"}</Badge> });
  if (recurso === "consumos" && operador) columnas.push({ key: "corregir", label: "Correcciones", render: (r) => r.corrige ? `Corrige consumo ${r.corrige}` : <Button size="sm" variant="ghost" onClick={() => setCorreccion(r)}>Corregir cantidad</Button> });
  if (recurso === "padron" && operador) columnas.push({ key: "acciones", label: "Acciones", render: (r) => <div className="flex gap-1"><Button size="sm" variant="ghost" onClick={() => setIdentidad(r)}>Editar</Button><Button size="sm" variant="ghost" onClick={() => setVigencia({ accion: r.finalizado_en ? "reactivar-afiliacion" : "finalizar-afiliacion", fila: r })}>{r.finalizado_en ? "Reactivar" : "Finalizar"}</Button></div> });
  if (recurso === "usuarios" && admin) columnas.push({ key: "acceso", label: "Acceso", render: (r) => <Button size="sm" variant="ghost" onClick={() => setUsuario(r)}>Cambiar acceso</Button> });
  if (recurso === "planes" && admin) columnas.push({ key: "acciones", label: "Administración", render: (r) => <Button size="sm" variant="ghost" onClick={() => setVigencia({ accion: "editar-plan", fila: r })}>Editar plan</Button> });
  if (recurso === "convenios" && admin) columnas.push({ key: "acciones", label: "Acciones", render: (r) => <div className="flex flex-wrap gap-2">{r.estado === "propuesto" && r.propuesto_por === "hospital" && <><Button size="sm" variant="secondary" disabled={aceptando != null} onClick={() => aceptar(r)}>{aceptando === r.id ? "Aceptando…" : "Aceptar convenio"}</Button><Button size="sm" variant="ghost" onClick={() => setVigencia({ accion: "rechazar-convenio", fila: r })}>Rechazar propuesta</Button></>}{r.estado === "activo" && <><Button size="sm" variant="ghost" onClick={() => setVigencia({ accion: "plazo-autorizacion", fila: r })}>Plazo de autorización</Button><Button size="sm" variant="ghost" onClick={() => setVigencia({ accion: "cerrar-convenio", fila: r })}>Cerrar convenio</Button></>}{["rechazado", "finalizado"].includes(r.estado) && "—"}</div> });
  async function aceptar(convenio) {
    setError(null); setAceptando(convenio.id);
    try { await api.post(rutaFinanciador(organizacion.id, "aceptar-convenio"), { convenio: convenio.id }); await actualizado("Convenio aceptado."); }
    catch (e) { setError(e); }
    finally { setAceptando(null); }
  }
  function cambiarFiltro(campo, valor) {
    // Padrón filtra desde su propia barra (PadronTabla).
    const nuevos = new URLSearchParams({ financiador: organizacion.id });
    const plan = campo === "plan" ? valor : planFiltro;
    if (plan) nuevos.set("plan", plan);
    if (recurso === "convenios") nuevos.set("estado", valor);
    setParametros(nuevos);
  }
  return <>{recurso === "convenios" && <div aria-label="Estado de convenios" className="mb-4 flex flex-wrap gap-5 border-b border-division">{[["activo", "Vigentes"], ["propuesto", "Propuestos"], ["cerrado", "Cerrados"], ["todos", "Todos"]].map(([valor, etiqueta]) => <button key={valor} type="button" aria-pressed={convenioFiltro === valor} onClick={() => cambiarFiltro("estado", valor)} className={`border-b-2 pb-3 text-sm font-medium ${convenioFiltro === valor ? "border-accent text-accent" : "border-transparent text-texto-suave hover:text-texto"}`}>{etiqueta}</button>)}</div>}
    {["consumos", "aranceles", "catalogo"].includes(recurso) && <form className="mb-6 flex flex-wrap items-center gap-3" onSubmit={buscarRegistros}><div className="min-w-[14rem] flex-1"><Input aria-label={recurso === "aranceles" ? "Buscar por hospital o prestación" : recurso === "catalogo" ? "Buscar por nombre o código" : "Buscar consumo"} placeholder={recurso === "aranceles" ? "Buscar por hospital o prestación" : recurso === "catalogo" ? "Buscar por nombre o código" : "Buscar consumo"} value={busqueda} onChange={(e) => setBusqueda(e.target.value)} /></div><Button variant="secondary" type="submit">Buscar</Button></form>}
    {recurso === "padron" ? <PadronTabla key={organizacion.id} filas={filas} total={total} paginas={paginas} estado={{ cargando: restaurandoVista || consulta.isLoading, refrescando: consulta.isFetching, error: consulta.error, reintentar: consulta.refetch }} parametros={parametros} onParametrosChange={setParametros} onFiltrosPendientesChange={actualizarFiltrosPendientes} planes={planes} filtrosConfig={filtrosConfig.isError ? undefined : filtrosConfig.data} fichaHref={(fila) => `/financiadores/padron/${fila.id}?${fichaQuery}`} renderAcciones={columnas.find((col) => col.key === "acciones")?.render} guardarVista={async () => {
      if (guardandoVistaRef.current || simulando || filtrosPendientes || restaurandoVista) return;
      guardandoVistaRef.current = true;
      setGuardandoVista(true);
      setEstadoVista("");
      try {
        const vista = crearVistaPadron(parametros);
        const resultado = await api.put(rutaFinanciador(organizacion.id, "padron/vista"), vista);
        qc.setQueryData([...scope, "padron-vista", "real"], resultado || vista);
        setEstadoVista("Vista guardada.");
      } catch {
        setEstadoVista("No se pudo guardar la vista. Intentá de nuevo.");
      } finally {
        guardandoVistaRef.current = false;
        setGuardandoVista(false);
      }
    }} puedeGuardarVista={!simulando && !filtrosPendientes && !restaurandoVista && !guardandoVista} estadoVista={guardandoVista ? "Guardando vista…" : estadoVista} barra={<ExportarPadron key={organizacion.id} organizacion={organizacion} query={query} total={total} consultando={consulta.isFetching} filtrosPendientes={filtrosPendientes} errorConsulta={consulta.error} />} /> : <Card className="overflow-hidden">
    {recurso === "reglas" && <div className="border-b border-division p-4"><Field label="Plan"><Select value={planFiltro} onChange={(e) => cambiarFiltro("plan", e.target.value)}><option value="">Todos los planes</option>{planes.map((plan) => <option key={plan.id} value={plan.id}>{plan.nombre}</option>)}</Select></Field></div>}
    {error && <div className="p-4"><ErrorPortal error={error} /></div>}
    {consulta.isLoading ? <Spinner label="Cargando registros…" /> : consulta.error ? <div className="p-4"><ErrorPortal error={consulta.error} reintentar={consulta.refetch} /></div> : filas.length === 0 ? <EstadoVacio titulo={buscar ? "No hay resultados para esta búsqueda" : "Todavía no hay registros"} detalle={buscar ? (recurso === "aranceles" ? "Probá con otro hospital o prestación." : "Probá con otro documento, número o nombre.") : recurso === "aranceles" ? "Se mostrarán las prestaciones vinculadas de los hospitales con convenio activo." : VACIOS_PORTAL[recurso] || "Los registros de esta sección aparecerán acá."} /> : <div className="overflow-x-auto"><table className="w-full text-left text-sm"><thead className="border-b border-division bg-superficie-2 text-texto-debil"><tr>{columnas.map((col) => <th key={col.key} scope="col" className="whitespace-nowrap px-4 py-3 font-semibold">{col.label}</th>)}</tr></thead><tbody>{filas.map((fila) => <tr key={recurso === "aranceles" ? `${fila.convenio}:${fila.id}` : fila.id} className="border-b border-division last:border-0">{columnas.map((col) => <td key={col.key} className="px-4 py-3 align-top">{col.render ? col.render(fila) : fila[col.key] ?? "—"}</td>)}</tr>)}</tbody></table></div>}
    {!consulta.error && !consulta.isLoading && <div className="flex flex-wrap items-center justify-between gap-3 border-t border-division px-4 py-3"><span className="text-sm text-texto-debil">{plural(total, "registro", "registros")} · {total === 0 ? "Sin páginas" : `Página ${page} de ${paginas}`}</span><div className="flex gap-2"><Button size="sm" variant="ghost" disabled={total === 0 || page === 1 || consulta.isFetching} onClick={() => setPage((p) => p - 1)}>Anterior</Button><Button size="sm" variant="ghost" disabled={total === 0 || !consulta.data?.next || consulta.isFetching} onClick={() => setPage((p) => p + 1)}>Siguiente</Button></div></div>}
  </Card>}{correccion && <FormularioPortal titulo="Corregir consumo externo" descripcion={`La cantidad correcta reemplaza el efecto del consumo ${correccion.id}. El registro original y su motivo se conservan. Cero anula su cantidad consumida.`} campos={[{ name: "cantidad", label: "Cantidad correcta", type: "number", min: 0, max: 100000, step: 1, numeric: true, required: true }, { name: "motivo", label: "Motivo de corrección", maxLength: 255, required: true }]} guardar={(body) => api.post(rutaFinanciador(organizacion.id, "corregir-consumo"), { consumo: correccion.id, ...body })} onClose={() => setCorreccion(null)} onGuardado={async () => { setCorreccion(null); await actualizado("Corrección registrada. Se conservó el consumo original."); }} />}
  {identidad && <EditarFichaPadron key={`${organizacion.id}:${identidad.id}`} afiliado={identidad.id} organizacion={organizacion} usuarioId={scope[1]} parametros={parametros} plataforma={plataforma} onClose={() => setIdentidad(null)} />}
  {usuario && <FormularioPortal titulo="Cambiar acceso al financiador" descripcion="El cambio se aplica sólo a esta organización. Se conserva la contraseña del usuario." campos={[{ name: "email", label: "Correo electrónico", default: usuario.email, readOnly: true, required: true }, { name: "nombre", label: "Nombre y apellido", default: usuario.nombre || "", required: true }, { name: "rol", label: "Rol", default: usuario.rol, options: Object.entries(ROLES).map(([id, nombre]) => ({ id, nombre })), required: true }, { name: "activo", boolean: true, default: usuario.activo !== false, render: (value, onChange) => <Checkbox label="Acceso activo a este financiador" checked={Boolean(value)} onChange={(e) => onChange(e.target.checked)} /> }, campoPermisoAutorizaciones(usuario.resuelve_autorizaciones), ...camposPermisosPadron(organizacion, usuario), ...camposAuditoriaMedica(organizacion, usuario), ...camposDesignacionesCircuito(organizacion, usuario), ...camposDesignacionesReintegros(organizacion, usuario), ...camposTesoreria(organizacion, usuario), ...camposPerfilCompras(organizacion, usuario)]} guardar={(body) => api.post(rutaFinanciador(organizacion.id, "usuarios"), organizacion.gestiona_permisos_padron && usuario.perfil_compras
    ? { ...body, perfil_compras: body.perfil_compras || "" } : body)} onClose={() => setUsuario(null)} onGuardado={async (resultado) => { setUsuario(null); await actualizado("Acceso actualizado.", resultado); }} />}
  {vigencia && <EditarVigencia {...vigencia} organizacion={organizacion} planes={planes} guardar={(body) => api.post(rutaFinanciador(organizacion.id, vigencia.accion), body)} onClose={() => setVigencia(null)} onGuardado={async () => { setVigencia(null); await actualizado("Vigencia actualizada. Se conservaron los registros anteriores."); }} />}</>;
}

export function EditarVigencia({ accion, fila, organizacion, planes = [], guardar, onClose, onGuardado }) {
  const activos = planes.filter((plan) => plan.activo !== false);
  const motivo = { name: "motivo", label: "Motivo", maxLength: 255, required: true };
  if (accion === "finalizar-afiliacion") return <FinalizarAfiliacion fila={fila} organizacion={organizacion} guardar={guardar} onClose={onClose} onGuardado={onGuardado} />;
  const configuracion = {
    "plazo-autorizacion": { titulo: "Plazo de respuesta a autorizaciones", descripcion: "Se aplica a nuevas solicitudes de este convenio. Las solicitudes existentes conservan su vencimiento; dejarlo vacío no genera vencimientos automáticos.", campos: [{ name: "plazo_autorizacion_horas", label: "Plazo de respuesta (horas)", default: fila.plazo_autorizacion_horas ?? "", type: "number", numeric: true, min: 1, max: 8760, step: 1 }, motivo], id: { convenio: fila.id }, confirmacion: "Guardar plazo" },
    "editar-plan": { titulo: `Editar plan ${fila.codigo}`, descripcion: "El código se conserva. Un plan inactivo no puede asignarse a nuevas afiliaciones ni casos; las asignaciones existentes se mantienen.", campos: [campoTipoPlan(fila.tipo), { name: "nombre", label: "Nombre del plan", default: fila.nombre, maxLength: 160, required: true }, { name: "activo", boolean: true, default: fila.activo !== false, render: (value, onChange) => <Checkbox label="Plan activo para nuevas asignaciones" checked={Boolean(value)} onChange={(e) => onChange(e.target.checked)} /> }, motivo], id: { plan: fila.id }, confirmacion: "Guardar plan" },
    "reactivar-afiliacion": { titulo: "Reactivar afiliación", descripcion: `${fila.numero} · ${fila.nombre}. La afiliación volverá a estar vigente desde hoy. Se conservan la identidad y los consumos anteriores del período; el cupo no se reinicia. Elegí un plan activo o continuá sin plan.`, campos: [{ name: "plan", label: "Plan", options: activos, default: activos.some((p) => p.id === fila.plan) ? fila.plan : "", numeric: true, empty: "Sin plan" }, motivo], id: { afiliado: fila.id }, confirmacion: "Confirmar reactivación" },
    "cerrar-convenio": { titulo: "Cerrar convenio", descripcion: `${fila.institucion_nombre || fila.financiador_nombre || "Convenio"}. El cierre rige desde ahora: las nuevas evaluaciones quedan sin cobertura por este convenio. Se conservan reservas y cargos anteriores. No genera deuda automática al paciente. Se puede proponer un nuevo convenio posteriormente.`, campos: [motivo], id: { convenio: fila.id }, confirmacion: "Confirmar cierre" },
    "rechazar-convenio": { titulo: "Rechazar propuesta de convenio", descripcion: `${fila.institucion_nombre || fila.financiador_nombre || "Convenio"}. La propuesta no habilitará cobertura. Quedará registrada con el motivo del rechazo y se podrá proponer otro convenio.`, campos: [motivo], id: { convenio: fila.id }, confirmacion: "Confirmar rechazo" },
  }[accion];
  return <FormularioPortal {...configuracion} guardar={(body) => guardar({ ...configuracion.id, ...body })} onClose={onClose} onGuardado={onGuardado} />;
}

function camposPermisosPadron(organizacion, miembro = {}) {
  if (organizacion.gestiona_permisos_padron !== true) return [];
  return [["acceso_padron_salud", "Permitir consultar condiciones de salud del padrón"], ["acceso_padron_cobranza", "Permitir consultar cobranza informada del padrón"]].map(([name, label]) => ({ name, boolean: true, default: Boolean(miembro[name]), render: (checked, onChange) => <div className="flex items-center gap-2"><Checkbox label={label} checked={Boolean(checked)} onChange={(event) => onChange(event.target.checked)} /><Ayuda>Designación específica, independiente de autorizaciones y del otro bloque. Administración y operación pueden editar si están designados; auditoría conserva sólo lectura. No habilita historia clínica.</Ayuda></div> }));
}

const perfilesSurge = { medico: "Auditoría SURGE", externo: "Auditoría 2" };

function camposAuditoriaMedica(organizacion, miembro = {}) {
  if (organizacion.gestiona_permisos_padron !== true) return [];
  return [{ name: "perfil_surge", label: "Acceso exclusivo a SURGE", default: miembro.perfil_surge || "",
    empty: "Sin restricción adicional", options: Object.entries(perfilesSurge).map(([id, nombre]) => ({ id, nombre })),
    ayuda: "Elegí el rol Auditoría sin otras designaciones. Para Auditoría 2 también asigná la persona al circuito de apelaciones.",
  }, { name: "auditoria_medica", boolean: true, default: miembro.auditoria_medica === true,
    render: (checked, onChange) => <div className="flex items-center gap-2"><Checkbox label="Designar para Auditoría Médica de este financiador" checked={Boolean(checked)} onChange={(event) => onChange(event.target.checked)} /><Ayuda>Designación independiente del rol y de resolver autorizaciones. Configura el acceso a futuras prescripciones; este módulo todavía no permite consultarlas. No habilita historia clínica.</Ayuda></div> }];
}

const DESIGNACIONES_CIRCUITO = [["auditoria_administrativa", "Auditoría Administrativa"], ["auditoria_odontologica", "Auditoría Odontológica"], ["auditoria_servicio_social", "Servicio Social"], ["auditoria_gerencia", "Gerencia (autorizaciones)"]];

// Áreas propias de Reintegros (#508); la auditoría reutiliza las del circuito.
const DESIGNACIONES_REINTEGROS = [["reintegros_mesa", "Mesa de reintegros", "El módulo se habilita para los afiliados cuando alguien activo tiene esta designación."],
  ["reintegros_autorizacion", "Autorización de reintegros", "Autoriza los reintegros ya auditados y genera el documento."],
  ["reintegros_liquidacion", "Liquidación de reintegros", "Valoriza el reintegro y lo pasa a Tesorería."]];

function camposDesignacionesReintegros(organizacion, miembro = {}) {
  if (organizacion.gestiona_permisos_padron !== true) return [];
  return DESIGNACIONES_REINTEGROS.map(([name, label, detalle]) => ({ name, boolean: true, default: miembro[name] === true,
    render: (checked, onChange) => <div className="flex items-center gap-2"><Checkbox label={`Designar para ${label}`} checked={Boolean(checked)} onChange={(event) => onChange(event.target.checked)} /><Ayuda>{detalle} No necesita «Resuelve autorizaciones»: para actuar hace falta el rol Administración u Operación. Auditoría Administrativa, Médica y Gerencia se usan también en Reintegros y sí necesitan «Resuelve autorizaciones».</Ayuda></div> }));
}

function camposDesignacionesCircuito(organizacion, miembro = {}) {
  if (organizacion.gestiona_permisos_padron !== true) return [];
  return DESIGNACIONES_CIRCUITO.map(([name, label]) => ({ name, boolean: true, default: miembro[name] === true,
    render: (checked, onChange) => <div className="flex items-center gap-2"><Checkbox label={`Designar para ${label}`} checked={Boolean(checked)} onChange={(event) => onChange(event.target.checked)} /><Ayuda>Designación independiente del rol. La lectura clínica de la prescripción aplica sólo a Médica, Odontológica y Servicio Social. Para actuar en cualquier área también hace falta «Resuelve autorizaciones».</Ayuda></div> }));
}

function camposTesoreria(organizacion, miembro = {}) {
  if (organizacion.gestiona_permisos_padron !== true) return [];
  return [{ name: "tesoreria_proveedores", boolean: true, default: miembro.tesoreria_proveedores === true,
    render: (checked, onChange) => <Checkbox label="Designar para Tesorería de proveedores"
      checked={Boolean(checked)} onChange={(e) => onChange(e.target.checked)} /> }];
}

function camposPerfilCompras(organizacion, miembro = {}) {
  if (organizacion.gestiona_permisos_padron !== true) return [];
  return [{ name: "perfil_compras", label: "Perfil de Compras", default: miembro.perfil_compras || "", empty: "Sin designar",
    options: [{ id: "operador", nombre: "Operador de Compras" }, { id: "jefe", nombre: "Jefe de Compras" }, { id: "gerencia", nombre: "Gerencia" }] }];
}

function campoTipoPlan(valor = "") {
  return { name: "tipo", label: "Tipo de plan", default: valor || "", options: Object.entries(TIPOS_PLAN).map(([id, nombre]) => ({ id, nombre })), empty: "Sin informar" };
}

function campoPermisoAutorizaciones(valor = false) {
  return { name: "resuelve_autorizaciones", boolean: true, default: Boolean(valor), render: (checked, onChange) => <div className="flex items-center gap-2"><Checkbox label="Permitir resolver autorizaciones de este financiador" checked={Boolean(checked)} onChange={(e) => onChange(e.target.checked)} /><Ayuda>Concesión explícita para observar, aprobar o rechazar solicitudes. El rol de lectura por sí solo no concede este permiso.</Ayuda></div> };
}

function columnasDe(recurso, planes, catalogo, financiadorId, fichaQuery) {
  const nombrePlan = (id) => planes.find((p) => p.id === id)?.nombre || (id ? `Plan ${id}` : "Todos los planes");
  const nombrePrestacion = (id) => catalogo.find((p) => p.id === id)?.nombre || (id ? `Prestación ${id}` : "Todas");
  const codigo = { key: "codigo", label: "Código" };
  return {
    planes: [{ key: "nombre", label: "Plan", render: (r) => <><span className="font-medium text-texto">{r.nombre}</span><span className="mt-1 block text-xs text-texto-debil">Código {r.codigo}</span></> }, { key: "activo", label: "Estado", render: (r) => <Badge tone={r.activo === false ? "gray" : "green"}>{r.activo === false ? "Inactivo" : "Vigente"}</Badge> }, { key: "reglas", label: "Reglas", render: (r) => <Link className="text-accent hover:underline" to={`/financiadores/reglas?${new URLSearchParams({ financiador: financiadorId, plan: r.id })}`}>Ver reglas</Link> }],
    aranceles: [
      { key: "prestacion", label: "Prestación" }, { key: "hospital", label: "Hospital" },
      { key: "arancel_general", label: "Arancel general", render: (r) => r.arancel_general == null ? "Sin definir" : importeARS(r.arancel_general) },
      { key: "arancel_acordado", label: "Arancel acordado", render: (r) => r.origen_arancel === "acordado_financiador" && r.arancel != null ? importeARS(r.arancel) : "—" },
      { key: "arancel", label: "Se aplica", render: (r) => r.estado !== "vigente" ? <Badge tone="amber">{({ sin_cobro: "Sin cobro", arancel_pendiente: "Arancel pendiente", politica_pendiente: "Política pendiente" })[r.estado] || r.estado}</Badge> : <Badge tone={r.origen_arancel === "acordado_financiador" ? "info" : "gray"}>{r.origen_arancel === "acordado_financiador" ? "Acordado" : "General"}</Badge> },
    ],
    catalogo: [codigo, { key: "nombre", label: "Prestación" }, { key: "categoria", label: "Tipo" }],
    reglas: [{ key: "prestacion", label: "Prestación", render: (r) => r.prestacion ? nombrePrestacion(r.prestacion) : r.categoria || "Cobertura general" }, { key: "plan", label: "Plan", render: (r) => nombrePlan(r.plan) }, { key: "porcentaje", label: "Cobertura", render: (r) => <>{Number(r.porcentaje).toLocaleString("es-AR")}%{r.requiere_autorizacion && <p className="mt-1 text-xs text-texto-debil">Autorización previa</p>}{etiquetaDictamen(r) && <p className="text-xs text-texto-debil">{etiquetaDictamen(r)}</p>}</> }, { key: "cupo", label: "Tope", render: (r) => r.cupo == null ? "Sin tope" : `${r.cupo} por ${r.periodo === "mes" ? "mes" : "año"} calendario` }, { key: "vigente_desde", label: "Desde", render: (r) => fecha(r.vigente_desde) }],
    padron: [{ key: "nombre", label: "Afiliado", render: (r) => <><Link className="font-medium text-accent hover:underline" to={`/financiadores/padron/${r.id}?${fichaQuery}`}>{r.nombre}</Link><span className="mt-1 block text-xs text-texto-debil">DNI {documentoParcial(r.documento)}</span></> }, { key: "numero", label: "N.º de afiliado" }, { key: "plan", label: "Plan", render: (r) => r.plan ? nombrePlan(r.plan) : "Sin plan" }, { key: "vigente", label: "Estado", render: (r) => { const fin = resumenFinCobertura(r); const finalizada = r.finalizado_en && fin?.cubiertoHoy !== true; return <><Badge tone={finalizada ? "gray" : r.vigente === false ? "amber" : "green"}>{finalizada ? "Finalizada" : r.vigente === false ? "Aún no vigente" : "Vigente"}</Badge><p className="mt-1 text-xs text-texto-debil">{r.finalizado_en ? `Baja ${fecha(r.finalizado_en)}` : `Desde ${fecha(r.desde)}`}</p>{fin && <p className="text-xs text-texto-debil">{fin.titulo}{fin.heredado ? ` · ${fin.origen}` : ""}</p>}</> } }],
    consumos: [{ key: "afiliado", label: "Afiliado", render: (r) => <>{r.afiliado_nombre || `Afiliado ${r.afiliado}`}<p className="mt-1 text-xs text-texto-debil">N.º {r.afiliado_numero || "—"} · DNI {documentoParcial(r.afiliado_documento)}</p></> }, { key: "prestacion", label: "Prestación", render: (r) => nombrePrestacion(r.prestacion) }, { key: "fecha", label: "Fecha", render: (r) => fecha(r.fecha) }, { key: "cantidad", label: "Cantidad" }, { key: "referencia", label: "Referencia" }, { key: "correccion", label: "Estado", render: (r) => r.corrige ? <Badge tone="info">Corrección</Badge> : <Badge tone="green">Registrado</Badge> }],
    convenios: [{ key: "institucion_nombre", label: "Hospital" }, { key: "vigencia", label: "Vigencia", render: (r) => r.cerrado_en ? `Cerrado el ${fechaHora(r.cerrado_en)}` : r.aceptado_en ? `Desde ${fechaHora(r.aceptado_en)}` : "Pendiente de aceptación" }, { key: "plazo_autorizacion_horas", label: "Plazo de autorización", render: (r) => r.plazo_autorizacion_horas == null ? "Sin vencimiento automático" : `${r.plazo_autorizacion_horas} horas` }, { key: "estado", label: "Estado", render: (r) => <><Badge tone={r.estado === "activo" ? "green" : r.estado === "propuesto" ? "amber" : "gray"}>{ESTADOS_CONVENIO[r.estado] || r.estado}</Badge>{r.motivo_cierre && <p className="mt-1 text-xs text-texto-debil">{r.motivo_cierre}</p>}</> }],
    usuarios: [{ key: "nombre", label: "Usuario", render: (r) => <><span className="font-medium text-texto">{r.nombre}</span><span className="mt-1 block text-xs text-texto-debil">{r.email}</span></> }, { key: "rol", label: "Permiso", render: (r) => <>{perfilesSurge[r.perfil_surge] || ROLES[r.rol] || r.rol}{r.auditoria_medica === true && <p className="mt-1 text-xs text-texto-debil">Designación de Auditoría Médica</p>}{[...DESIGNACIONES_CIRCUITO, ...DESIGNACIONES_REINTEGROS].filter(([clave]) => r[clave] === true).map(([clave, nombre]) => <p key={clave} className="mt-1 text-xs text-texto-debil">Designación de {nombre}</p>)}{r.resuelve_autorizaciones && <p className="mt-1 text-xs text-texto-debil">Resuelve autorizaciones</p>}{r.acceso_padron_salud && <p className="mt-1 text-xs text-texto-debil">Condiciones de salud del padrón</p>}{r.acceso_padron_cobranza && <p className="mt-1 text-xs text-texto-debil">Cobranza informada del padrón</p>}</> }, { key: "activo", label: "Estado", render: (r) => <Badge tone={r.activo === false ? "gray" : "green"}>{r.activo === false ? "Inactivo" : "Activo"}</Badge> }],
  }[recurso];
}

function CrearRegistro({ recurso, organizacion, scope, planes, catalogo, titulo, onClose, onGuardado }) {
  const hospitales = useQuery({ queryKey: [...scope, "instituciones"], queryFn: () => opcionesFinanciador(organizacion.id, "instituciones"), enabled: recurso === "convenios", gcTime: 0 });
  const necesitaPlanes = ["padron", "reglas"].includes(recurso);
  const necesitaCatalogo = ["consumos", "reglas"].includes(recurso);
  const error = (necesitaPlanes && planes.error) || (necesitaCatalogo && catalogo.error) || (recurso === "convenios" && hospitales.error);
  const cargando = (necesitaPlanes && planes.isLoading) || (necesitaCatalogo && catalogo.isLoading) || (recurso === "convenios" && hospitales.isLoading);
  if (error || cargando) return <Modal title={titulo} onClose={onClose}>{error ? <ErrorPortal error={error} reintentar={() => { planes.refetch(); catalogo.refetch(); if (recurso === "convenios") hospitales.refetch(); }} /> : <Spinner label="Cargando opciones…" />}</Modal>;
  if (recurso === "reglas") return <FormularioRegla organizacion={organizacion} planes={planes.data || []} catalogo={catalogo.data || []} onClose={onClose} onGuardado={onGuardado} />;
  const p = (planes.data || []).filter((plan) => recurso !== "padron" || plan.activo !== false).map((plan) => ({ ...plan, nombre: plan.activo === false ? `${plan.nombre} (inactivo)` : plan.nombre }));
  const prestaciones = (catalogo.data || []).map((item) => ({ ...item, nombre: `${item.codigo} · ${item.nombre}` }));
  const campos = {
    catalogo: [{ name: "codigo", label: "Código común", maxLength: 60, required: true }, { name: "nombre", label: "Nombre de la prestación", maxLength: 160, required: true }, { name: "categoria", label: "Categoría", maxLength: 80, required: true }],
    planes: [campoTipoPlan(), { name: "codigo", label: "Código del plan", required: true, maxLength: 50 }, { name: "nombre", label: "Nombre del plan", required: true, maxLength: 160 }],
    consumos: [{ name: "afiliado", numeric: true, render: (value, onChange) => <BuscarAfiliado scope={scope} organizacion={organizacion} value={value} onChange={onChange} /> }, { name: "prestacion", label: "Prestación", options: prestaciones, numeric: true, required: true }, { name: "fecha", label: "Fecha de la prestación", type: "date", max: HOY(), required: true }, { name: "cantidad", label: "Cantidad", type: "number", min: 1, step: 1, numeric: true, required: true }, { name: "referencia", label: "Referencia externa (opcional)", ayuda: "Usá la misma referencia para reconocer un registro ya enviado." }, { name: "motivo_duplicado", maxLength: 255, label: "Motivo para registrar un posible duplicado (opcional)", ayuda: "Completalo sólo si verificaste que otro registro similar corresponde a una prestación distinta." }],
    convenios: [{ name: "institucion", label: "Hospital", options: hospitales.data || [], numeric: true, required: true }],
    usuarios: [campoPermisoAutorizaciones(), ...camposPermisosPadron(organizacion), ...camposAuditoriaMedica(organizacion), ...camposDesignacionesCircuito(organizacion), ...camposDesignacionesReintegros(organizacion), ...camposTesoreria(organizacion), ...camposPerfilCompras(organizacion), { name: "email", label: "Correo electrónico", type: "email", required: true }, { name: "nombre", label: "Nombre y apellido", required: true }, { name: "rol", label: "Rol", options: [{ id: "admin", nombre: "Administración: configura y gestiona accesos" }, { id: "operador", nombre: "Operación: padrón y consumos" }, { id: "auditor", nombre: "Auditoría: sólo lectura" }], required: true }],
  }[recurso];
  return <FormularioPortal titulo={titulo} campos={campos} onClose={onClose} onGuardado={onGuardado} descripcion={recurso === "usuarios" ? `El acceso se limita a este financiador. La credencial de una persona que ya usa ${NOMBRE_SISTEMA} se conserva.` : undefined} guardar={(body) => api.post(rutaFinanciador(organizacion.id, recurso), body)} />;
}

function FormularioRegla({ organizacion, planes, catalogo, onClose, onGuardado }) {
  const [datos, setDatos] = useState({ plan: "", destino: "", porcentaje: "", limitar: false, cupo: "", periodo: "anio", vigente_desde: HOY(), requiere_autorizacion: false, sin_dictamen: false, area_dictamen: "medica" });
  const [error, setError] = useState(null);
  const [guardando, setGuardando] = useState(false);
  const categorias = [...new Set(catalogo.map((item) => item.categoria).filter(Boolean))].sort();
  const separador = datos.destino.indexOf(":");
  const tipo = datos.destino.slice(0, separador);
  const valor = datos.destino.slice(separador + 1);
  const nombrePlan = planes.find((plan) => String(plan.id) === datos.plan)?.nombre || "cualquier plan";
  const nombreDestino = tipo === "prestacion" ? catalogo.find((item) => String(item.id) === valor)?.nombre : valor;
  const porcentaje = Number(datos.porcentaje);
  const copago = Number.isFinite(porcentaje) ? Math.max(0, 100 - porcentaje) : null;
  const editar = (campo) => (event) => setDatos((previo) => ({ ...previo, [campo]: event.target.value }));

  async function guardar(event) {
    event.preventDefault();
    setError(null);
    setGuardando(true);
    try {
      const body = {
        plan: datos.plan ? Number(datos.plan) : null,
        prestacion: tipo === "prestacion" ? Number(valor) : null,
        categoria: tipo === "categoria" ? valor : "",
        porcentaje: datos.porcentaje,
        cupo: datos.limitar && tipo === "prestacion" ? Number(datos.cupo) : null,
        periodo: datos.periodo,
        vigente_desde: datos.vigente_desde,
        requiere_autorizacion: datos.requiere_autorizacion,
        sin_dictamen: datos.requiere_autorizacion && datos.sin_dictamen,
        area_dictamen: datos.requiere_autorizacion && !datos.sin_dictamen ? datos.area_dictamen : "",
      };
      const resultado = await api.post(rutaFinanciador(organizacion.id, "reglas"), body);
      await onGuardado(resultado);
    } catch (err) { setError(err); }
    finally { setGuardando(false); }
  }

  return <Modal title="Nueva regla de cobertura" onClose={guardando ? undefined : onClose} width={620}>
    <form className="space-y-5" onSubmit={guardar}>
      {error && <ErrorPortal error={error} />}
      <fieldset disabled={guardando} className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Plan" ayuda="Dejalo en todos para aplicar la regla a cualquier plan."><Select value={datos.plan} onChange={editar("plan")}><option value="">Todos los planes</option>{planes.map((plan) => <option key={plan.id} value={plan.id}>{plan.nombre}{plan.activo === false ? " (inactivo)" : ""}</option>)}</Select></Field>
          <Field label="Prestación o categoría" ayuda="Elegí una prestación concreta o una categoría del catálogo."><Select required value={datos.destino} onChange={(event) => setDatos((previo) => ({ ...previo, destino: event.target.value, limitar: event.target.value.startsWith("categoria:") ? false : previo.limitar }))}><option value="">Seleccioná una opción</option><optgroup label="Prestaciones">{catalogo.map((item) => <option key={item.id} value={`prestacion:${item.id}`}>{item.nombre}</option>)}</optgroup><optgroup label="Categorías">{categorias.map((categoria) => <option key={categoria} value={`categoria:${categoria}`}>{categoria}</option>)}</optgroup></Select></Field>
        </div>
        <Field label="Porcentaje de cobertura" ayuda={datos.porcentaje !== "" && porcentaje >= 0 && porcentaje <= 100 ? `El paciente cubre el ${copago.toLocaleString("es-AR")}% restante, sujeto a la evaluación del caso.` : "Se calcula sobre el arancel aplicable."}><Input required type="number" min="0" max="100" step="0.01" value={datos.porcentaje} onChange={editar("porcentaje")} /></Field>
        <div className="rounded-lg border border-borde p-4">
          <Checkbox label="Limitar la cantidad cubierta" checked={datos.limitar} disabled={tipo === "categoria"} onChange={(event) => setDatos((previo) => ({ ...previo, limitar: event.target.checked }))} />
          {tipo === "categoria" && <p className="mt-1 text-xs text-texto-debil">Los cupos de cantidad se definen para una prestación concreta.</p>}
          {datos.limitar && <div className="mt-4 grid gap-4 sm:grid-cols-2"><Field label="Cantidad máxima"><Input required type="number" min="1" step="1" value={datos.cupo} onChange={editar("cupo")} /></Field><Field label="Período" ayuda="El cupo se renueva al comenzar cada período calendario."><Select value={datos.periodo} onChange={editar("periodo")}><option value="anio">Año calendario</option><option value="mes">Mes calendario</option></Select></Field></div>}
        </div>
        <div className="grid gap-4 sm:grid-cols-2"><Field label="Vigente desde"><Input required type="date" min={HOY()} value={datos.vigente_desde} onChange={editar("vigente_desde")} /></Field><div className="flex items-end pb-2"><Checkbox label="Requiere autorización previa" checked={datos.requiere_autorizacion} onChange={(event) => setDatos((previo) => ({ ...previo, requiere_autorizacion: event.target.checked }))} /></div></div>
        {datos.requiere_autorizacion && <div className="grid gap-4 sm:grid-cols-2"><div className="flex items-end pb-2"><Checkbox label="Sin dictamen profesional (resuelve Auditoría Administrativa)" checked={datos.sin_dictamen} onChange={(event) => setDatos((previo) => ({ ...previo, sin_dictamen: event.target.checked }))} /></div>{!datos.sin_dictamen && <Field label="Área de dictamen"><Select value={datos.area_dictamen} onChange={editar("area_dictamen")}>{AREAS_DICTAMEN.map((area) => <option key={area.valor} value={area.valor}>{area.etiqueta}</option>)}</Select></Field>}</div>}
      </fieldset>
      {nombreDestino && datos.porcentaje !== "" && porcentaje >= 0 && porcentaje <= 100 && <p className="rounded-lg border border-borde bg-superficie-2 p-3 text-sm text-texto-suave">Vista previa: {nombreDestino} tiene cobertura del {porcentaje.toLocaleString("es-AR")}% para {nombrePlan}{datos.limitar && datos.cupo ? `, hasta ${datos.cupo} por ${datos.periodo === "mes" ? "mes" : "año"} calendario` : ", sin cupo de cantidad"}. Las decisiones ya registradas se conservan.</p>}
      <div className="flex justify-end gap-2 border-t border-division pt-4"><Button type="button" variant="ghost" disabled={guardando} onClick={onClose}>Cancelar</Button><Button type="submit" disabled={guardando}>{guardando ? "Guardando…" : "Guardar regla"}</Button></div>
    </form>
  </Modal>;
}

function BuscarAfiliado({ scope, organizacion, value, onChange }) {
  const [texto, setTexto] = useState("");
  const [buscar, setBuscar] = useState("");
  const [seleccionado, setSeleccionado] = useState(null);
  useEffect(() => { const timer = setTimeout(() => setBuscar(texto.trim()), 250); return () => clearTimeout(timer); }, [texto]);
  const consulta = useQuery({ queryKey: [...scope, "buscar-afiliado", buscar], queryFn: () => api.get(`${rutaFinanciador(organizacion.id, "padron")}?${new URLSearchParams({ search: buscar, page: 1 })}`), enabled: buscar.length >= 2, gcTime: 0 });
  const encontrados = filasDe(consulta.data);
  const opciones = seleccionado && !encontrados.some((item) => item.id === seleccionado.id) ? [seleccionado, ...encontrados] : encontrados;
  return <div className="space-y-2"><Field label="Buscar afiliado" ayuda="Ingresá al menos dos caracteres del documento, número o nombre."><Input value={texto} onChange={(e) => setTexto(e.target.value)} /></Field>{consulta.error && <ErrorPortal error={consulta.error} reintentar={consulta.refetch} />}<Field label="Afiliado"><Select required value={value} onChange={(e) => { onChange(e.target.value); setSeleccionado(opciones.find((item) => String(item.id) === e.target.value)); }}><option value="">{consulta.isFetching ? "Buscando…" : "Seleccioná un afiliado"}</option>{opciones.map((item) => <option key={item.id} value={item.id}>{item.numero} · {item.documento} · {item.nombre}</option>)}</Select></Field>{consulta.data?.next && <p className="text-sm text-texto-debil">Hay más resultados. Precisá la búsqueda para encontrar al afiliado.</p>}{buscar.length >= 2 && !consulta.isFetching && !consulta.error && encontrados.length === 0 && <p className="text-sm text-texto-debil">Sin resultados. Primero registrá al afiliado en el padrón.</p>}</div>;
}

export function FormularioPortal({ titulo, campos, descripcion, guardar, onClose, onGuardado, confirmacion = "Guardar" }) {
  const [datos, setDatos] = useState(() => Object.fromEntries(campos.map((campo) => [campo.name, campo.default ?? ""])));
  const [error, setError] = useState(null);
  const [guardando, setGuardando] = useState(false);
  async function enviar(e) {
    e.preventDefault(); setError(null); setGuardando(true);
    const body = Object.fromEntries(campos.map((campo) => [campo.name, campo.boolean ? Boolean(datos[campo.name]) : campo.numeric ? (datos[campo.name] === "" ? null : Number(datos[campo.name])) : String(datos[campo.name]).trim()]));
    for (const campo of campos) if (campo.omitirVacio && body[campo.name] === "") delete body[campo.name];
    try { const resultado = await guardar(body); await onGuardado(resultado); }
    catch (err) { setError(err); }
    finally { setGuardando(false); }
  }
  return <Modal title={titulo} ayuda={descripcion} onClose={guardando ? undefined : onClose} width={620}>
    <form className="space-y-4" onSubmit={enviar}>{error && <ErrorPortal error={error} />}<fieldset disabled={guardando} className="space-y-4">{campos.map(({ name, label, ayuda, options, empty, numeric, boolean, render, omitirVacio, default: valorInicial, ...props }) => <div key={name}>{render ? render(datos[name], (value) => setDatos({ ...datos, [name]: value })) : <Field label={label} ayuda={ayuda}>{options ? <Select {...props} value={datos[name]} onChange={(e) => setDatos({ ...datos, [name]: e.target.value })}><option value="">{empty || "Seleccioná una opción"}</option>{options.map((op) => <option key={op.id} value={op.id}>{op.nombre}</option>)}</Select> : <Input {...props} value={datos[name]} onChange={(e) => setDatos({ ...datos, [name]: e.target.value })} />}</Field>}</div>)}</fieldset><div className="flex justify-end gap-2 border-t border-division pt-4"><Button type="button" variant="ghost" disabled={guardando} onClick={onClose}>Cancelar</Button><Button type="submit" disabled={guardando}>{guardando ? "Guardando…" : confirmacion}</Button></div></form>
  </Modal>;
}
