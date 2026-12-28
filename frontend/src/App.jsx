import { lazy, Suspense, useEffect, useState } from "react";
import { Navigate, Route, Routes, useLocation, useParams } from "react-router-dom";
import { api } from "./api/client";
import { useAuth } from "./auth/AuthContext";
import { useInstitucion } from "./auth/InstitutionContext";
import { Shell } from "./components/Shell";
import { Button, Card, Spinner } from "./components/ui";
import { EstadoError } from "./components/ui/estados";
import { EsqueletoArmazon } from "./components/ui/esqueletoArmazon";
import { ROLES, accesoFinanciador, itemsFinanciador } from "./pages/financiadores/menuFinanciador";
import { useTemaDeRuta } from "./lib/tema";

const Login = lazy(() => import("./pages/Login"));
const RecuperarAcceso = lazy(() => import("./pages/CredencialesInstitucionales").then((m) => ({ default: m.RecuperarAcceso })));
const RestablecerAcceso = lazy(() => import("./pages/CredencialesInstitucionales").then((m) => ({ default: m.RestablecerAcceso })));
const ConfirmarEmail = lazy(() => import("./pages/CredencialesInstitucionales").then((m) => ({ default: m.ConfirmarEmail })));
const ConfiguracionSurge = lazy(() => import("./pages/surge/Configuracion"));
const Atlas = lazy(() => import("./pages/Atlas"));
const MiCuenta = lazy(() => import("./pages/CredencialesInstitucionales").then((m) => ({ default: m.MiCuenta })));
const Presentacion = lazy(() => import("./pages/Presentacion"));
const PortalPaciente = lazy(() => import("./pages/portal/Portal"));
const PantallaLlamados = lazy(() => import("./pages/PantallaLlamados"));
const Directorio = lazy(() => import("./pages/Directorio"));
const Inicio = lazy(() => import("./pages/Inicio"));
const Dashboard = lazy(() => import("./pages/Dashboard"));
const MiTrabajo = lazy(() => import("./pages/MiTrabajo"));
const PuestoDetalle = lazy(() => import("./pages/PuestoDetalle"));
const Supervision = lazy(() => import("./pages/Supervision"));
const Notificaciones = lazy(() => import("./pages/Notificaciones"));
const Bandejas = lazy(() => import("./pages/ejecucion/Bandejas"));
const Casos = lazy(() => import("./pages/ejecucion/Casos"));
const CasoDetalle = lazy(() => import("./pages/ejecucion/CasoDetalle"));
const Fila = lazy(() => import("./pages/ejecucion/Fila"));
const Internacion = lazy(() => import("./pages/ejecucion/Internacion"));
const Agenda = lazy(() => import("./pages/ejecucion/Agenda"));
const Farmacia = lazy(() => import("./pages/ejecucion/Farmacia"));
const RedTraslados = lazy(() => import("./pages/ejecucion/RedTraslados"));
const Flujos = lazy(() => import("./pages/diseno/Flujos"));
const FlujoEditor = lazy(() => import("./pages/diseno/FlujoEditor"));
const MapaFlujos = lazy(() => import("./pages/diseno/MapaFlujos"));
const Formularios = lazy(() => import("./pages/diseno/Formularios"));
const FormularioDetalle = lazy(() => import("./pages/diseno/FormularioDetalle"));
const Areas = lazy(() => import("./pages/admin/Areas"));
const Usuarios = lazy(() => import("./pages/admin/Usuarios"));
const Registros = lazy(() => import("./pages/registros/Registros"));
const PacienteDetalle = lazy(() => import("./pages/registros/PacienteDetalle"));
const Legajo = lazy(() => import("./pages/registros/Legajo"));
const ResultadosRecibidos = lazy(() => import("./pages/registros/ResultadosRecibidos"));
const Accesos = lazy(() => import("./pages/auditoria/Accesos"));
const Finanzas = lazy(() => import("./pages/finanzas/Finanzas"));
const MesaEntradasInstitucion = lazy(() => import("./pages/ticketera/MesaEntradasInstitucion"));
const PortalFinanciadores = lazy(() => import("./pages/financiadores/PortalFinanciadores"));
const FichaAfiliado = lazy(() => import("./pages/financiadores/FichaAfiliado"));
const AltaAfiliado = lazy(() => import("./pages/financiadores/AltaAfiliado"));
const CoberturasHospital = lazy(() => import("./pages/financiadores/CoberturasHospital"));
const ActivarFinanciador = lazy(() => import("./pages/financiadores/ActivarFinanciador"));

// Entrada después del login: el super admin ve el directorio; quien tiene una
// institución entra directo y quien tiene varias elige. Vive en /directorio
// porque / es la landing pública.
function Entrada() {
  const { user } = useAuth();
  const { institucion, setInstitucion } = useInstitucion();
  const [estado, setEstado] = useState("cargando");
  const [opciones, setOpciones] = useState([]);
  // A dónde iba antes de pasar por acá (lo deja `Protected`). Sin esto, entrar
  // por un link a un caso terminaba siempre en Inicio.
  const destino = useLocation().state?.desde;

  useEffect(() => {
    if (institucion) return;
    const esPlataforma = user?.is_superuser || user?.simulacion?.ambito === "plataforma"
      || (user?.roles_por_institucion?.global || []).some((rol) => rol === "plataforma" || rol === "auditor")
      || Object.values(user?.capacidades_por_institucion || {})
        .some((caps) => (caps || []).includes("gobierno_plataforma"));
    if (esPlataforma) {
      setEstado("directorio");
      return;
    }
    let activo = true;
    (async () => {
      try {
      const d = await api.get("/instituciones/");
      if (!activo) return;
      // El servidor ya filtra: solo vienen las instituciones autorizadas.
      const lista = d.results || d;
      if (lista.length === 1) {
        setInstitucion(lista[0]);
      } else if (lista.length > 1) {
        setOpciones(lista);
        setEstado("elegir");
      } else {
        setEstado(user?.financiadores?.length ? "financiadores" : "sin-institucion");
      }
      } catch {
        if (activo) setEstado(user?.financiadores?.length ? "financiadores" : "error");
      }
    })();
    return () => { activo = false; };
    // `setInstitucion` cambia de identidad en cada render: con él en la lista,
    // guardar las opciones volvería a disparar la consulta sin fin.
  }, [user, institucion]); // eslint-disable-line react-hooks/exhaustive-deps

  if (institucion) return <Navigate to={destino || "/inicio"} replace />;
  if (estado === "directorio") return <Directorio />;
  if (estado === "elegir") return <ElegirInstitucion opciones={opciones} onElegir={setInstitucion} />;
  if (estado === "financiadores") return <Navigate to="/financiadores" replace />;
  if (estado === "error") return <EstadoError error={new Error("No se pudieron consultar tus instituciones.")} onReintentar={() => window.location.reload()} />;
  if (estado === "sin-institucion" && user?.puede_configurar_surge) return <Navigate to="/surge/configuracion" replace />;
  if (estado === "sin-institucion")
    return <div style={{ padding: 48, textAlign: "center", color: "var(--color-texto-suave)" }}>No tenés ninguna institución asignada. Pedile a un administrador que te dé acceso.</div>;
  return <Spinner label="Cargando…" />;
}

function ElegirInstitucion({ opciones, onElegir }) {
  return (
    <main className="flex min-h-screen items-center justify-center bg-fondo px-5 py-12 text-texto">
      <Card className="w-full max-w-[28rem] p-6 shadow-card">
        <h1 className="text-xl font-bold tracking-tight">Elegí una institución</h1>
        <p className="mt-1 text-sm text-texto-suave">Tu cuenta tiene acceso a {opciones.length} instituciones. Podés cambiarla después desde el menú.</p>
        <ul className="mt-5 space-y-2">
          {opciones.map((inst) => (
            <li key={inst.id} className="flex items-center justify-between gap-3 rounded-md border border-borde bg-superficie-2 px-3 py-2.5">
              <span className="min-w-0">
                <span className="block truncate text-sm font-semibold">{inst.nombre}</span>
                <span className="block truncate text-xs text-texto-suave">{inst.tipo || "Institución"}</span>
              </span>
              <Button size="sm" onClick={() => onElegir(inst)} aria-label={`Ingresar a ${inst.nombre}`}>Ingresar</Button>
            </li>
          ))}
        </ul>
      </Card>
    </main>
  );
}

// Pantalla de inicio según el rol: el operador puro (administrativo/médico) cae
// en su worklist "Mi trabajo"; los roles de configuración/diseño ven el panel.
function InicioHome() {
  const { puedeVer } = useInstitucion();
  const operativo = puedeVer("casos_operar") && !puedeVer("config_institucional") && !puedeVer("diseno_flujos");
  return operativo ? <MiTrabajo /> : <Inicio />;
}

/**
 * Resuelve el estado de sesión común a las rutas protegidas.
 *
 * Devuelve un elemento a renderizar, o null si la sesión está lista.
 * Importa el orden: `error` va ANTES que `!user`. Si no se pudo consultar quién
 * es la persona (sin red, backend caído), mandarla a login sería mentirle: no la
 * echaron, no se pudo preguntar. Se le ofrece reintentar sin perder el token.
 */
function usePuerta() {
  const { user, loading, error, reintentar } = useAuth();
  // Se recuerda a dónde iba: después del login se lo devuelve ahí.
  const loc = useLocation();
  // Esqueleto del armazón y no un spinner suelto: el menú no aparece reducido ni salta.
  if (loading) return <EsqueletoArmazon etiqueta="Cargando sesión…" />;
  if (error)
    return (
      <EstadoError
        error={error}
        onReintentar={reintentar}
        titulo="No se pudo conectar con el servidor"
      />
    );
  if (!user) return <Navigate to="/login" state={{ desde: loc.pathname + loc.search }} replace />;
  return null;
}

// Ruta protegida que además requiere una institución en contexto.
function AccesoDenegado() {
  return (
    <div className="p-lg sm:p-[30px]">
      <Card className="max-w-[36rem] p-6">
        <h1 className="text-lg font-bold">Acceso denegado</h1>
        <p className="mt-2 text-md text-texto-debil">
          Tu rol en esta institución no habilita esta sección.
        </p>
      </Card>
    </div>
  );
}

function PantallaCargando() {
  return (
    <div className="flex min-h-[280px] items-center justify-center">
      <Spinner label="Cargando pantalla..." />
    </div>
  );
}

function Protected({ children, cap }) {
  const puerta = usePuerta();
  const { institucion, puedeVer, cargandoRoles } = useInstitucion();
  const loc = useLocation();
  if (puerta) return puerta;
  // Se recuerda a dónde iba: la entrada elige institución y lo devuelve ahí.
  if (!institucion) return <Navigate to="/directorio" state={{ desde: loc.pathname + loc.search }} replace />;
  if (cargandoRoles) return <EsqueletoArmazon etiqueta="Cargando permisos…" />;
  if (cap && !puedeVer(cap)) return <Shell><AccesoDenegado /></Shell>;
  return <Shell><Suspense fallback={<PantallaCargando />}>{children}</Suspense></Shell>;
}

function AuthOnly({ children }) {
  return usePuerta() ?? children;
}

// «Mi cuenta» es de la persona, no de una institución: se muestra dentro del
// mismo armazón que el resto de su espacio. Con una institución en contexto usa el
// menú del hospital; si no, el de plataforma o el de su financiador (sin el
// selector de organización, que vive en el portal: aquí se usa la primera
// membresía).
function EnArmazonDeCuenta({ children }) {
  const puerta = usePuerta();
  const { user } = useAuth();
  const { institucion, cargandoRoles } = useInstitucion();
  if (puerta) return puerta;
  if (institucion && cargandoRoles) return <EsqueletoArmazon etiqueta="Cargando permisos…" />;
  const contenido = <Suspense fallback={<PantallaCargando />}>{children}</Suspense>;
  if (institucion) return <Shell>{contenido}</Shell>;
  if (accesoFinanciador(user).plataforma) return <Shell plataforma>{contenido}</Shell>;
  const membresia = user?.financiadores?.[0];
  if (!membresia) return <Shell>{contenido}</Shell>;
  const sufijo = user.financiadores.length > 1 ? `?financiador=${membresia.id}` : "";
  return <Shell financiador={{
    nombre: membresia.nombre,
    rol: ROLES[membresia.rol] || "Financiador",
    titulo: "Mi cuenta",
    items: itemsFinanciador({ organizacion: membresia, plataforma: false, sufijo }),
  }}>{contenido}</Shell>;
}

const P = (el, cap) => <Protected cap={cap}>{el}</Protected>;

function RedirigirPaciente({ historia = false }) {
  const { id } = useParams();
  const location = useLocation();
  const search = new URLSearchParams(location.search);
  if (historia && id && !search.has("tab")) search.set("tab", "evolucion");
  const query = search.toString();
  return <Navigate to={`/pacientes${id ? `/${id}` : ""}${query ? `?${query}` : ""}${location.hash}`} replace />;
}

export default function App() {
  // El login sigue la preferencia; la pantalla pública de llamados usa claro.
  useTemaDeRuta();
  return (
    <Suspense fallback={<PantallaCargando />}>
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/recuperar-acceso" element={<RecuperarAcceso />} />
      <Route path="/restablecer-acceso" element={<RestablecerAcceso />} />
      <Route path="/confirmar-email" element={<ConfirmarEmail />} />
      <Route path="/" element={<Presentacion />} />
      <Route path="/presentacion" element={<Navigate to="/" replace />} />
      {/* La maqueta del #66 pasó a ser el portal real (#122): los enlaces viejos llegan ahí. */}
      <Route path="/demo/app-clinica/*" element={<Navigate to="/mi" replace />} />
      {/* Portal del paciente (#120): público, con su propia sesión (api/portal.js). */}
      <Route path="/mi/*" element={<PortalPaciente />} />
      <Route path="/financiadores/activar" element={<ActivarFinanciador />} />
      {/* Pantalla pública de llamados (TV de sala de espera): sin login, por token. */}
      <Route path="/pantalla/:token" element={<PantallaLlamados />} />
      <Route path="/directorio" element={<AuthOnly><Entrada /></AuthOnly>} />
      <Route path="/mi-cuenta" element={<EnArmazonDeCuenta><MiCuenta /></EnArmazonDeCuenta>} />
      <Route path="/surge/configuracion" element={<AuthOnly><ConfiguracionSurge /></AuthOnly>} />
      <Route path="/atlas" element={<AuthOnly><Atlas /></AuthOnly>} />
      <Route path="/financiadores/padron/nuevo" element={<AuthOnly><AltaAfiliado /></AuthOnly>} />
      <Route path="/financiadores/padron/:afiliado" element={<AuthOnly><FichaAfiliado /></AuthOnly>} />
      <Route path="/financiadores/tickets/:ticket" element={<AuthOnly><PortalFinanciadores /></AuthOnly>} />
      <Route path="/financiadores/:seccion?" element={<AuthOnly><PortalFinanciadores /></AuthOnly>} />

      <Route path="/inicio" element={P(<InicioHome />)} />
      <Route path="/dashboard" element={P(<Dashboard />, "supervision")} />
      {/* Avisos personales: también los recibe quien solo es miembro de un financiador (#380). */}
      <Route path="/notificaciones" element={<EnArmazonDeCuenta><Notificaciones /></EnArmazonDeCuenta>} />
      <Route path="/puesto/:id" element={P(<PuestoDetalle />, "casos_operar")} />

      {/* TRABAJO */}
      <Route path="/supervision" element={P(<Supervision />, "supervision")} />
      <Route path="/mesa-de-entradas" element={P(<MesaEntradasInstitucion />)} />
      <Route path="/mesa-de-entradas/:ticket" element={P(<MesaEntradasInstitucion />)} />
      <Route path="/bandeja" element={P(<Bandejas />, "casos_operar")} />
      <Route path="/filas" element={P(<Fila />, "filas")} />
      <Route path="/internacion" element={P(<Internacion />, "internacion")} />
      <Route path="/agenda" element={P(<Agenda />, "turnos")} />
      <Route path="/farmacia" element={P(<Farmacia />, "farmacia_stock")} />
      <Route path="/red" element={P(<RedTraslados />, "traslados_red")} />
      <Route path="/casos" element={P(<Casos />, "casos_operar")} />
      <Route path="/casos/:id" element={P(<CasoDetalle />, "casos_operar")} />

      {/* REGISTROS */}
      <Route path="/pacientes" element={P(<Registros />, "padron_admision")} />
      <Route path="/pacientes/:id" element={P(<PacienteDetalle />, "padron_admision")} />
      <Route path="/padron" element={<RedirigirPaciente />} />
      <Route path="/padron/:id" element={<RedirigirPaciente />} />
      <Route path="/historia" element={<RedirigirPaciente historia />} />
      <Route path="/historia/:id" element={<RedirigirPaciente historia />} />
      <Route path="/legajo" element={P(<Legajo />, "config_institucional")} />
      <Route path="/resultados-recibidos" element={P(<ResultadosRecibidos />, "historia_clinica")} />
      <Route path="/accesos" element={P(<Accesos />, "auditoria")} />
      <Route path="/finanzas" element={P(<Finanzas />)} />
      <Route path="/finanzas/coberturas" element={P(<CoberturasHospital />)} />

      {/* DISEÑO */}
      <Route path="/flujos" element={P(<Flujos />, "diseno_flujos")} />
      <Route path="/flujos/:id" element={P(<FlujoEditor />, "diseno_flujos")} />
      <Route path="/mapa" element={P(<MapaFlujos />, "diseno_flujos")} />
      <Route path="/formularios" element={P(<Formularios />, "diseno_flujos")} />
      <Route path="/formularios/:id" element={P(<FormularioDetalle />, "diseno_flujos")} />

      {/* SISTEMA */}
      {/* Cada sección del área es una página: /estructura/12/staff. La ficha de
          sub-área cuelga aparte porque lleva su propio id y no es una sección. */}
      <Route path="/estructura" element={P(<Areas />, "config_institucional")} />
      <Route path="/estructura/:areaId" element={P(<Areas />, "config_institucional")} />
      <Route path="/estructura/:areaId/sub/:subId" element={P(<Areas />, "config_institucional")} />
      <Route path="/estructura/:areaId/:seccion" element={P(<Areas />, "config_institucional")} />
      <Route path="/administracion" element={P(<Usuarios />, "config_institucional")} />

      <Route path="*" element={<Navigate to="/directorio" replace />} />
    </Routes>
    </Suspense>
  );
}
