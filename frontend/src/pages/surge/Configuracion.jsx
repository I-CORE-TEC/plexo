import { cambiarTipoCampo, tipoDeCampo } from "./secciones";
import Visibilidad from "./Visibilidad";
import Preguntas from "./Preguntas";
import Grupos, { EditorGrupo } from "./Grupos";
import CatalogoPrestaciones, { categorias } from "./CatalogoPrestaciones";
import { Icon } from "@/components/icons";
import EditorSecciones, { SelectorSeccion, tiposItem } from "./EditorSecciones";
import FormularioPorPasos from "./FormularioPorPasos";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "@/api/client";
import { Shell } from "@/components/Shell";
import { Badge, Button, Card, Field, Input, Select, Textarea } from "@/components/ui";
import { EstadoError, Skeleton } from "@/components/ui/estados";

const URL = "/surge/configuracion";
const basicos = { texto: "Texto", texto_largo: "Texto largo", numero: "Número", seleccion: "Selección", fecha: "Fecha", archivo: "Archivo" };
const tipos = { ...basicos, multiple: "Selección múltiple", informacion: "Texto informativo" };
const formatos = { "application/pdf": "PDF", "image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WebP" };
const formatoFecha = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Argentina/Buenos_Aires", year: "numeric", month: "2-digit", day: "2-digit" });
const nuevaVersion = () => ({
  grupo_id: null, categoria: "tratamiento", tipo: "uso_unico", vigente_desde: formatoFecha.format(new Date()),
  vigente_hasta: null, norma_origen: "", requiere_reintegro: false, meses_empadronamiento: null,
  meses_seguimiento: null, campos: [], documentos: [], items: [], reglas: {},
});
const opciones = (valores) => Object.entries(valores).map(([valor, texto]) => <option key={valor} value={valor}>{texto}</option>);

export function Texto({ label, value, onChange, ayuda, hint, ...props }) {
  return <Field label={label} ayuda={ayuda} hint={hint}><Input aria-label={label} value={value ?? ""} onChange={(e) => onChange(e.target.value)} {...props} /></Field>;
}

export function Eleccion({ label, value, onChange, valores, disabled }) {
  return <Field label={label}><Select disabled={disabled} aria-label={label} value={value ?? ""} onChange={(e) => onChange(e.target.value)}>{opciones(valores)}</Select></Field>;
}

export function Casilla({ label, checked, onChange }) {
  return <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={Boolean(checked)} onChange={(e) => onChange(e.target.checked)} />{label}</label>;
}

export function EditorLista({ titulo, filas, onChange, crear, bloqueado, children }) {
  const [arrastre, setArrastre] = useState(null);
  const [destinoArrastre, setDestinoArrastre] = useState(null);
  function mover(indice, destino) {
    if (bloqueado || indice === destino) return;
    const resultado = [...filas];
    const [fila] = resultado.splice(indice, 1);
    resultado.splice(destino, 0, fila);
    onChange(resultado);
  }
  function terminarArrastre() {
    setArrastre(null);
    setDestinoArrastre(null);
  }
  return <section className="space-y-3">
    <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-bold">{titulo}</h3>
      <Button type="button" variant="secondary" onClick={() => onChange([...filas, crear()])}>Agregar</Button>
    </div>
    {filas.map((fila, i) => <Card
      key={i}
      className={`space-y-3 p-4 ${destinoArrastre === i && arrastre !== i ? "ring-2 ring-accent" : ""}`}
      onDragOver={(evento) => {
        if (arrastre === null || bloqueado) return;
        evento.preventDefault();
        evento.dataTransfer.dropEffect = "move";
        setDestinoArrastre(i);
      }}
      onDrop={(evento) => {
        if (arrastre === null || bloqueado) return;
        evento.preventDefault();
        mover(arrastre, i);
        terminarArrastre();
      }}
    >
      {!bloqueado && filas.length > 1 && <span
        draggable
        className="inline-flex cursor-grab select-none items-center gap-2 text-xs font-semibold text-texto-suave active:cursor-grabbing"
        onDragStart={(evento) => {
          evento.dataTransfer.effectAllowed = "move";
          evento.dataTransfer.setData("text/plain", String(i));
          setArrastre(i);
        }}
        onDragEnd={terminarArrastre}
      ><span aria-hidden="true">⠿</span> Arrastrar para ordenar</span>}
      {children(fila, (cambios) => onChange(filas.map((actual, indice) => indice === i ? { ...actual, ...cambios } : actual)), i)}
      <div className="flex flex-wrap gap-2">
        <Button type="button" size="sm" variant="secondary" disabled={i === 0} onClick={() => mover(i, i - 1)}>Subir</Button>
        <Button type="button" size="sm" variant="secondary" disabled={i === filas.length - 1} onClick={() => mover(i, i + 1)}>Bajar</Button>
        <Button type="button" size="sm" variant="secondary" onClick={() => onChange(filas.filter((_, indice) => indice !== i))}>Quitar</Button>
      </div>
    </Card>)}
  </section>;
}

function VistaPrevia({ version }) {
  return <section className="mx-auto max-w-3xl space-y-4 rounded-lg border border-borde p-5">
    <h3 className="font-bold">Vista previa del afiliado</h3>
    <FormularioPorPasos esquema={version} />
  </section>;
}

function Asignacion({ version, fila, actualizar, item }) {
  if (!version.reglas.secciones?.length || fila.responsable === "auditor") return null;
  return <Field label="Sección del formulario">
    <SelectorSeccion pasos={version.reglas.secciones} valor={fila.seccion} item={item}
      cambiar={seccion => actualizar({ seccion })} />
  </Field>;
}

function EditarContenido({ permiteCantidad, bloque, fila, version, actualizar, fuentes }) {
  if (bloque === "campos") {
    const campo = fila;
    if (campo.tipo === "informacion") return <div className="space-y-3">
      <Field label="Texto informativo"><Textarea aria-label="Texto informativo" rows={4} maxLength={2000}
        value={campo.etiqueta} onChange={e => actualizar({ etiqueta: e.target.value })} /></Field>
      <Asignacion version={version} fila={fila} actualizar={actualizar} />
      <Visibilidad fila={campo} anteriores={fuentes} actualizar={actualizar} />
    </div>;
    const auditor = campo.responsable === "auditor";
    const esPedido = !auditor && campo.clave === "pedido";
    const opcionesCampo = auditor ? { ...basicos } : { ...basicos, multiple: tipos.multiple };
    if (!auditor && (permiteCantidad || esPedido)) {
      opcionesCampo.pedido = "Cantidad solicitada";
    }
    return <div className="grid gap-3 sm:grid-cols-2">
      <Texto label="Etiqueta" value={campo.etiqueta} onChange={(v) => actualizar({ etiqueta: v })} />
      <Eleccion label="Tipo de campo" disabled={!permiteCantidad && esPedido}
        value={esPedido ? "pedido" : tipoDeCampo(campo)} valores={opcionesCampo}
        onChange={tipo => actualizar(cambiarTipoCampo(tipo))} />
      <Texto label="Ayuda" value={campo.ayuda} onChange={(v) => actualizar({ ayuda: v })} />
      <Casilla label="Obligatorio" checked={campo.obligatorio} onChange={(v) => actualizar({ obligatorio: v })} />
      <Asignacion version={version} fila={campo} actualizar={actualizar} />
      <Visibilidad fila={campo} anteriores={fuentes} actualizar={actualizar} />
      {["seleccion", "multiple"].includes(campo.tipo) && campo.responsable === "afiliado" && <Eleccion label="Presentación"
        value={campo.presentacion || "lista"} valores={{ lista: "Lista de opciones", buscador: "Buscador" }} onChange={presentacion => actualizar({ presentacion })} />}
      {["seleccion", "multiple"].includes(campo.tipo) && <Texto label="Opciones separadas por coma" value={(campo.opciones || []).join(",")} onChange={(v) => actualizar({ opciones: v.split(",") })} />}
      {campo.tipo === "numero" && <>
        <Texto type="number" label="Mínimo" value={campo.minimo} onChange={(v) => actualizar({ minimo: v === "" ? null : Number(v) })} />
        <Texto type="number" label="Máximo" value={campo.maximo} onChange={(v) => actualizar({ maximo: v === "" ? null : Number(v) })} />
      </>}
    </div>;
  }
  if (bloque === "documentos") {
    const doc = fila;
    return <div className="grid gap-3 sm:grid-cols-2">
      <Texto label="Etiqueta" value={doc.etiqueta} onChange={(v) => actualizar({ etiqueta: v })} />
      <Texto type="number" min="1" max="20" label="Límite en MB" value={doc.limite_mb} onChange={(v) => actualizar({ limite_mb: Number(v) })} />
      <div className="flex flex-wrap gap-3">{Object.entries(formatos).map(([formato, etiqueta]) =>
        <Casilla key={formato} label={etiqueta} checked={doc.formatos.includes(formato)} onChange={(activo) => actualizar({ formatos: activo ? [...doc.formatos, formato] : doc.formatos.filter((f) => f !== formato) })} />)}</div>
      <Eleccion label="Tipo de certificado" value={doc.tipo_certificado}
        valores={{ "": "Otro documento", rnp: "RNP", cud: "CUD" }} onChange={(v) => actualizar({ tipo_certificado: v })} />
      <Casilla label="Documento obligatorio" checked={doc.obligatorio} onChange={(v) => actualizar({ obligatorio: v })} />
      <Asignacion version={version} fila={doc} actualizar={actualizar} />
      <Visibilidad fila={doc} anteriores={fuentes} actualizar={actualizar} />
    </div>;
  }
  if (bloque === "items") {
    const medicamento = fila.tipo === "medicamento";
    return <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <Eleccion label="Tipo de ítem" value={fila.tipo} valores={tiposItem} onChange={tipo => actualizar({ tipo })} />
        <Asignacion version={version} fila={fila} actualizar={actualizar} item />
        <Texto label={medicamento ? "Nombre comercial" : "Nombre"} value={fila.nombre} onChange={nombre => actualizar({ nombre })} />
        {medicamento && <>
          <Texto label="Nombre genérico" value={fila.nombre_generico} onChange={nombre_generico => actualizar({ nombre_generico })} />
          <Texto label="GTIN" inputMode="numeric" value={fila.gtin} onChange={gtin => actualizar({ gtin })} />
        </>}
        {fila.tipo === "sesion" && <>
          <Texto label="Disciplina" value={fila.disciplina} onChange={disciplina => actualizar({ disciplina })} />
          <Casilla label="Pedir profesional o matrícula" checked={fila.pide_profesional}
            onChange={pide_profesional => actualizar({ pide_profesional })} />
        </>}
      </div>
      <div className="space-y-1 border-t border-borde pt-4">
        <Texto type="number" min="0" step="0.01" label="Monto máximo de reintegro" value={fila.monto_maximo}
          onChange={monto_maximo => actualizar({ monto_maximo })} />
        <p className="text-xs text-texto-suave">El afiliado completa la cantidad solicitada. El monto se guarda para el recupero.</p>
      </div>
    </div>;
  }
}

const secciones = [
  { key: "grupos", label: "Grupos", icon: "layers", to: "?seccion=grupos" },
  { key: "prestaciones", label: "Prestaciones", icon: "clipboard", to: "?seccion=prestaciones" },
  { key: "preguntas", label: "Catálogo de preguntas", icon: "layers", to: "?seccion=preguntas" },
  { key: "parametros", label: "Parámetros y plazos", icon: "reloj", to: "?seccion=parametros" },
  { key: "avisos", label: "Avisos por correo", icon: "inbox", to: "?seccion=avisos" },
];

export default function ConfiguracionSurge() {
  const [params] = useSearchParams();
  const actual = secciones.find(s => s.key === params.get("seccion")) || secciones[0];
  return <Shell plataforma menuPlataforma={{
    nombre: "SURGE", descripcion: "Configuración · I-CORE", titulo: actual.label,
    activo: actual.key, items: secciones,
  }}>
    <ContenidoConfiguracion seccion={actual.key} titulo={actual.label} grupoId={params.get("grupo")} />
  </Shell>;
}

function ContenidoConfiguracion({ seccion, titulo, grupoId }) {
  const [edicion, setEdicion] = useState(null);
  const [pestana, setPestana] = useState("Datos generales");
  const [vista, setVista] = useState(false);
  const [busqueda, setBusqueda] = useState({});
  const filtro = busqueda.grupoId === grupoId ? busqueda.texto : "";
  const setFiltro = texto => setBusqueda({ grupoId, texto });
  const [origen, setOrigen] = useState(null);
  const [error, setError] = useState(null);
  const [estadoGuardado, setEstadoGuardado] = useState("");
  const [guardando, setGuardando] = useState(false);
  const [editorGrupo, setEditorGrupo] = useState(null);
  const catalogo = useQuery({
    queryKey: ["surge-configuracion"],
    queryFn: async () => {
      const [prestaciones, grupos] = await Promise.all([api.get(`${URL}/prestaciones/`), api.get(`${URL}/grupos/`)]);
      return { prestaciones, grupos };
    },
    retry: false,
  });

  const parametros = useQuery({
    queryKey: ["surge-parametros"],
    queryFn: () => api.get(`${URL}/parametros/`),
    enabled: catalogo.isSuccess,
    retry: false,
  });

  function abrir(prestacion, version = nuevaVersion(), nueva = false, pestanaInicial) {
    setEstadoGuardado("");
    setOrigen(grupoId);
    setEdicion({ prestacion, version: nueva ? { ...version, id: null, numero: null, publicada_en: null } : version });
    setPestana(pestanaInicial ?? (prestacion.id ? "Cuestionario" : "Datos generales"));
    setVista(false);
    setError(null);
  }

  function actualizarDiseno(cambios) {
    const siguiente = { ...edicion, version: { ...edicion.version, ...cambios } };
    setEdicion(siguiente);
    if (!siguiente.version.grupo_id || !siguiente.version.norma_origen?.trim() ||
      (!siguiente.prestacion.id && (!siguiente.prestacion.nombre?.trim() || !siguiente.prestacion.codigo?.trim()))) {
      setEstadoGuardado("Sin guardar. Completá nombre, código, grupo y norma de origen en Datos generales.");
      return;
    }
    guardar(false, siguiente);
  }

  async function guardar(publicar = false, datos = edicion) {
    if (vigenciaInvalida) return;
    setGuardando(true);
    setError(null);
    try {
      const { prestacion, version } = datos;
      let guardada;
      if (!prestacion.id) {
        const creada = await api.post(`${URL}/prestaciones/`, { prestacion, version });
        guardada = { prestacion: creada, version: creada.versiones[0] };
      } else {
        const borrador = version.id
          ? await api.put(`${URL}/versiones/${version.id}/`, version)
          : await api.post(`${URL}/prestaciones/${prestacion.id}/versiones/`, version);
        guardada = { prestacion, version: borrador };
      }
      setEdicion(guardada);
      setEstadoGuardado("Borrador guardado");
      if (publicar) {
        const publicada = await api.post(`${URL}/versiones/${guardada.version.id}/`, {});
        setEdicion({ ...guardada, version: publicada });
      }
    } catch (e) {
      setError(e);
      setEstadoGuardado("No se guardó. Revisá los datos del borrador.");
    } finally {
      await catalogo.refetch();
      setGuardando(false);
    }
  }

  if (catalogo.isPending) return <Skeleton className="m-6 h-28" />;
  if (catalogo.isError) return <div className="mx-auto max-w-3xl p-6">
    {catalogo.error.status === 403 || catalogo.error.status === 401
      ? <Card className="space-y-2 p-6"><h1 className="font-bold">Configuración de SURGE</h1><p>Ingresá con una cuenta de PLEXO que tenga el permiso de configuración de SURGE otorgado por I-CORE.</p></Card>
      : <EstadoError error={catalogo.error} onReintentar={catalogo.refetch} />}
    <Link to="/directorio">Volver a PLEXO</Link>
  </div>;

  const { grupos, prestaciones } = catalogo.data;
  const grupoElegido = grupos.find(g => String(g.id) === grupoId);
  const version = !grupoId || grupoId === origen ? edicion?.version : null;
  const vigenciaInvalida = Boolean(version?.vigente_desde && version.vigente_hasta && version.vigente_hasta < version.vigente_desde);
  const avisoVigencia = vigenciaInvalida && (
    <p id="error-vigencia" role="alert" className="mt-2 text-sm font-medium text-danger-fuerte">
      La fecha de fin debe ser igual o posterior a la de inicio.
    </p>
  );
  const grupoActual = grupos.find(g => g.id === version?.grupo_id);
  function crearPrestacion(grupo_id = null) {
    setFiltro("");
    abrir({ codigo: "", nombre: "" }, { ...nuevaVersion(), grupo_id });
  }
  const cambiar = (clave, valor) => setEdicion((actual) => ({ ...actual, version: { ...actual.version, [clave]: valor } }));
  const editarPrestacion = (clave, valor) => setEdicion((actual) => ({ ...actual, prestacion: { ...actual.prestacion, [clave]: valor } }));
  return <div className="mx-auto space-y-6 px-4 py-6 text-texto sm:px-8" style={{ maxWidth: version ? 1580 : 1152 }}>
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="space-y-1">
        {seccion === "prestaciones" && version && (
          <button type="button" disabled={guardando} onClick={() => setEdicion(null)}
            className="inline-flex items-center gap-1 rounded-sm py-1 text-sm font-semibold text-accent hover:underline focus-visible:outline-accent disabled:opacity-50">
            <Icon name="back" size={16} />Volver al catálogo
          </button>
        )}
        {seccion === "prestaciones" && grupoId && !version && (
          <Link to="?seccion=grupos" className="inline-flex items-center gap-1 text-sm font-medium text-accent hover:underline">
            <Icon name="back" size={15} />Volver a grupos
          </Link>
        )}
        <h1 className="text-cifra font-bold">{seccion === "grupos" ? "Grupos de prestaciones" : titulo}</h1>
      </div>
      {seccion === "grupos" && <Button onClick={() => setEditorGrupo({})}>
        <Icon name="plus" size={17} />Nuevo grupo
      </Button>}
      {seccion === "prestaciones" && !version && (
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative w-[21rem] max-w-full">
            <Icon name="search" className="pointer-events-none absolute left-3 top-3 text-texto-suave" size={17} />
            <Input type="search" className="w-full pl-10" aria-label="Buscar prestación"
              placeholder="Buscar por grupo, prestación o código" value={filtro} onChange={e => setFiltro(e.target.value)} />
          </div>
          {grupoId
            ? <Link to="?seccion=prestaciones" className="text-sm font-medium text-accent hover:underline">Ver todas las prestaciones</Link>
            : <Button disabled={guardando} onClick={() => crearPrestacion()}>
                <Icon name="plus" size={17} />Nueva prestación
              </Button>}
        </div>
      )}
    </div>
    <AvisoParametros consulta={parametros} enParametros={seccion === "parametros"} />
    {editorGrupo && <EditorGrupo {...editorGrupo} cerrar={() => setEditorGrupo(null)}
      guardar={async grupo => {
        await catalogo.refetch();
        if (editorGrupo.asignar) cambiar("grupo_id", grupo.id);
        setEditorGrupo(null);
      }} />}
    {seccion === "preguntas" && <Preguntas EditarContenido={EditarContenido} tipos={tipos} />}
    {seccion === "grupos" && <Grupos grupos={grupos} editar={setEditorGrupo} />}
    {/* Conservá los cambios locales al consultar otra sección del menú. */}
    <div hidden={seccion !== "avisos"}><ConfiguracionAvisos activo={seccion === "avisos"} /></div>
    <div hidden={seccion !== "parametros"}>
      <ConfiguracionParametros consulta={parametros} />
    </div>
    {seccion === "prestaciones" && <>
    {!version && (grupoId && !grupoElegido
      ? <Card className="p-6">No se encontró el grupo solicitado.</Card>
      : <CatalogoPrestaciones prestaciones={prestaciones} grupos={grupoElegido ? [grupoElegido] : grupos}
          incluirVacios={Boolean(grupoElegido)} crear={crearPrestacion} filtro={filtro} abrir={abrir}
          vistaPrevia={(prestacion, version) => {
            setEstadoGuardado("");
            setOrigen(grupoId);
            setEdicion({ prestacion, version, soloVista: true });
          }} />)}
    {version && edicion.soloVista && <Card className="mx-auto max-w-3xl space-y-5 p-6">
      <h2 className="text-lg font-bold">{edicion.prestacion.nombre}</h2>
      <VistaPrevia version={version} />
    </Card>}
    {version && !edicion.soloVista && <Card className="space-y-5 p-5">
      <div className="flex flex-wrap items-center gap-3"><h2 className="text-lg font-bold">{edicion.prestacion.nombre || "Nueva prestación"}</h2>
        <Badge tone={version.publicada_en ? "green" : "amber"}>{version.publicada_en ? `Publicada · v${version.numero}` : "Borrador"}</Badge>
        <div className="ml-auto flex flex-wrap gap-2">
          <Button variant="secondary" disabled={guardando} onClick={() => setVista(!vista)}>{vista ? "Cerrar vista previa" : pestana === "Cuestionario" ? "Ampliar vista previa" : "Vista previa"}</Button>
          {!version.publicada_en && <>
            <Button variant="secondary" disabled={guardando || vigenciaInvalida} onClick={() => guardar()}>Guardar borrador</Button>
            <Button disabled={guardando || vigenciaInvalida} onClick={() => guardar(true)}>Guardar y publicar</Button>
          </>}
        </div>
      </div>
      {version.publicada_en && <div role="note" className="flex flex-wrap items-center gap-4 rounded-lg border border-accent-100 bg-accent-50 px-4 py-3">
        <div className="flex min-w-0 flex-1 basis-80 items-start gap-3">
          <Icon name="eye" size={20} className="mt-0.5 shrink-0 text-accent" />
          <div>
            <p className="font-semibold text-accent">Versión publicada · Solo lectura</p>
            <p className="mt-1 text-sm text-texto">Para modificar esta prestación, creá un borrador. Las solicitudes en curso conservan su versión original.</p>
          </div>
        </div>
        <Button disabled={guardando} onClick={() => abrir(edicion.prestacion, version, true, pestana)}>
          <Icon name="copy" size={16} />Crear borrador desde esta versión
        </Button>
      </div>}
      {error && <EstadoError error={error} />}
      {(vista || pestana !== "Datos generales") && avisoVigencia}
      <div hidden={vista && pestana !== "Cuestionario"} className="space-y-5">
        <nav aria-label="Prestación" className="flex flex-wrap gap-2 border-b border-borde">
          {["Datos generales", "Cuestionario", "Reglas"].map(t => (
            <button key={t} type="button" aria-pressed={pestana === t} disabled={guardando} onClick={() => { setVista(false); setPestana(t); setEstadoGuardado(""); }}
              className="border-b-2 border-transparent px-3 py-2 text-sm font-semibold aria-pressed:border-accent aria-pressed:text-accent">{t}</button>
          ))}
        </nav>
        <fieldset disabled={guardando || Boolean(version.publicada_en)} hidden={pestana !== "Datos generales"}>
          <div className="grid gap-3 sm:grid-cols-2">
            {!edicion.prestacion.id && <>
              <Texto label="Nombre" value={edicion.prestacion.nombre} onChange={(v) => editarPrestacion("nombre", v)} />
              <Texto label="Código" value={edicion.prestacion.codigo} onChange={(v) => editarPrestacion("codigo", v)} />
            </>}
            {version.publicada_en ? <Texto label="Grupo" value={version.grupo} readOnly /> :
              <div className="space-y-1">
                <div className="flex items-end gap-2">
                  <div className="min-w-0 flex-1">
                    <Field label="Grupo">
                      <Select aria-label="Grupo" value={version.grupo_id ?? ""}
                        onChange={e => cambiar("grupo_id", Number(e.target.value) || null)}>
                        <option value="">Seleccioná un grupo</option>
                        {grupos.filter(g => g.activo || g.id === version.grupo_id).map(g =>
                          <option key={g.id} value={g.id} disabled={!g.activo}>{g.nombre}{g.activo ? "" : " (inactivo)"}</option>)}
                      </Select>
                    </Field>
                  </div>
                  <Button variant="secondary" onClick={() => setEditorGrupo({ asignar: true })}>
                    <Icon name="plus" size={15} />Nuevo grupo
                  </Button>
                </div>
                {grupoActual && !grupoActual.activo && <p className="text-sm">Seleccioná un grupo activo para guardar.</p>}
              </div>}
            <Eleccion label="Categoría" value={version.categoria} valores={categorias} onChange={(v) => cambiar("categoria", v)} />
            <Eleccion label="Tipo" value={version.tipo} valores={{ uso_unico: "Uso único", cronica: "Crónica" }} onChange={(v) => {
              setEdicion((actual) => ({ ...actual, version: { ...actual.version, tipo: v, ...(v === "uso_unico" ? { meses_empadronamiento: null, meses_seguimiento: null } : {}) } }));
            }} />
            <Texto label="Norma de origen" ayuda={<em>Normativa que respalda esta versión de la prestación.</em>}
              value={version.norma_origen} onChange={(v) => cambiar("norma_origen", v)} />
            <Texto type="date" label="Vigente desde" value={version.vigente_desde} onChange={(v) => cambiar("vigente_desde", v)} />
            <Texto type="date" label="Vigente hasta" value={version.vigente_hasta}
              hint="Si dejás este campo vacío, la versión queda sin vencimiento."
              min={version.vigente_desde || undefined} aria-invalid={vigenciaInvalida || undefined}
              aria-describedby={vigenciaInvalida ? "error-vigencia" : undefined}
              onChange={(v) => cambiar("vigente_hasta", v || null)} />
          </div>
          {!vista && pestana === "Datos generales" && avisoVigencia}
        </fieldset>
        {pestana === "Cuestionario" && <EditorSecciones ampliada={vista} EditarContenido={EditarContenido} tipos={tipos} version={version} Visibilidad={Visibilidad}
          bloqueado={Boolean(version.publicada_en)} guardando={guardando}
          actualizar={actualizarDiseno} estado={guardando ? "Guardando…" : version.publicada_en ? "" : estadoGuardado} />}
        <fieldset hidden={pestana !== "Reglas"} disabled={guardando || Boolean(version.publicada_en)}>
          <ReglasPrestacion version={version} cambiar={cambiar} />
        </fieldset>
      </div>
      {vista && pestana !== "Cuestionario" && <VistaPrevia version={version} />}
    </Card>}
    </>}
  </div>;
}


function Regla({ titulo, descripcion, children }) {
  return <div className="grid items-center gap-4 py-5 lg:grid-cols-[minmax(0,1fr)_26rem] lg:gap-10">
    <div>
      <h3 className="font-semibold">{titulo}</h3>
      {descripcion && <p className="mt-1 max-w-2xl text-sm leading-5 text-texto-suave">{descripcion}</p>}
    </div>
    {children}
  </div>;
}

function ReglasPrestacion({ version, cambiar }) {
  const cronica = version.tipo === "cronica";
  const tope = version.reglas.tope_por_afiliado;
  const periodo = version.reglas.periodo_tope || "anio";
  const pedido = version.campos.find(campo => campo.clave === "pedido" && campo.tipo === "numero");
  const numericas = version.campos.filter(campo => campo.responsable === "afiliado" && campo.tipo === "numero");
  const conCantidad = version.items.length > 0 || Boolean(pedido);
  return <div className="divide-y divide-borde">
    <Regla titulo="Reintegro SURGE">
      <Casilla label="Esta prestación requiere reintegro ante la Superintendencia." checked={version.requiere_reintegro}
        onChange={valor => cambiar("requiere_reintegro", valor)} />
    </Regla>
    <Regla titulo="Límite de cobertura" descripcion="Si el pedido y lo ya autorizado para esta prestación superan el tope, el auditor recibe una alerta y decide. El afiliado puede enviar la solicitud.">
      <div className="space-y-2">
        <div className="grid grid-cols-[2fr_3fr] gap-3">
          <Texto type="number" min="1" step="1" label="Tope por afiliado" placeholder="Sin tope"
            value={tope} onChange={valor => cambiar("reglas", { ...version.reglas, periodo_tope: periodo, tope_por_afiliado: valor ? Number(valor) : null })} />
          <Eleccion label="Período del tope" value={periodo} valores={{ mes: "Mes calendario", anio: "Año calendario", tratamiento: "Por tratamiento" }}
            onChange={valor => cambiar("reglas", { ...version.reglas, periodo_tope: valor })} />
        </div>
        <p className="text-xs text-texto-suave">Se suma el pedido actual a las cantidades ya autorizadas, incluidas las sesiones extra.
          {periodo === "tratamiento" ? " Cada tratamiento incluye el pedido inicial y sus adicionales vinculados." :
            " El conteo se reinicia " + (periodo === "mes" ? "el primer día de cada mes." : "el 1 de enero.")}</p>
        {tope != null && !conCantidad && <p role="alert" className="text-sm text-badge-amber-fg">
          {numericas.length
            ? <>Para calcular el tope, entrá en Cuestionario, editá {numericas.length === 1 && numericas[0].etiqueta
              ? <>«{numericas[0].etiqueta}»</> : "la pregunta que indica la cantidad"} y elegí «Cantidad solicitada» en Tipo de campo.</>
            : "Para calcular el tope, agregá un ítem de cobertura o una pregunta de tipo «Cantidad solicitada»."}
        </p>}
      </div>
    </Regla>
    {cronica && <>
      <Regla titulo="Vigencia del empadronamiento" descripcion="Se cuenta desde la aprobación del empadronamiento vinculado o desde la última actualización del legajo médico, la que sea más reciente.">
        <Eleccion label="Empadronamiento" valores={{ 6: "6 meses", 12: "12 meses", "": "Seleccioná" }}
          value={version.meses_empadronamiento} onChange={valor => cambiar("meses_empadronamiento", valor ? Number(valor) : null)} />
      </Regla>
      <Regla titulo="Controles periódicos" descripcion="Indicá cada cuántos meses se recomienda revisar el tratamiento. Este dato es informativo y no genera turnos ni avisos automáticos.">
        <Texto type="number" min="1" step="1" label="Meses de seguimiento" placeholder="Sin seguimiento"
          value={version.meses_seguimiento} onChange={valor => cambiar("meses_seguimiento", valor ? Number(valor) : null)} />
      </Regla>
    </>}
  </div>;
}

function ConfiguracionAvisos({ activo }) {
  const avisos = useQuery({ enabled: activo, queryKey: ["surge-avisos"], queryFn: () => api.get(`${URL}/avisos/`), retry: false });
  if (avisos.isPending) return <Skeleton className="h-32" />;
  if (avisos.isError) return <EstadoError error={avisos.error} onReintentar={avisos.refetch} />;
  return <section className="grid gap-4 sm:grid-cols-2">
    {avisos.data.map((aviso) => <EditorAviso key={aviso.evento} aviso={aviso} />)}
  </section>;
}

function EditorAviso({ aviso }) {
  const qc = useQueryClient();
  const [edicion, setEdicion] = useState(aviso);
  const guardado = useMutation({
    mutationFn: (datos) => api.put(`${URL}/avisos/${aviso.evento}/`, datos),
    onSuccess: (datos) => {
      const actual = { ...aviso, ...datos };
      setEdicion(actual);
      qc.setQueryData(["surge-avisos"], (previos) => previos?.map((fila) => fila.evento === aviso.evento ? actual : fila));
    },
  });
  const cambiar = (clave, valor) => {
    guardado.reset();
    setEdicion((previo) => ({ ...previo, [clave]: valor }));
  };
  return <Card className="space-y-3 p-4">
    <h2 className="font-semibold">{aviso.nombre}</h2>
    <form className="space-y-3" onSubmit={(evento) => {
      evento.preventDefault();
      guardado.mutate(edicion);
    }}>
      <fieldset className="space-y-3" disabled={guardado.isPending}>
        <Casilla label="Aviso activo" checked={edicion.activo} onChange={(valor) => cambiar("activo", valor)} />
        <Texto label="Asunto" value={edicion.asunto} maxLength={160} required onChange={(valor) => cambiar("asunto", valor)} />
        <Field label="Mensaje" hint="Variables disponibles: {estado} y {enlace}.">
          <Textarea aria-label="Mensaje" value={edicion.plantilla} required onChange={(evento) => cambiar("plantilla", evento.target.value)} />
        </Field>
      </fieldset>
      {guardado.isError && <EstadoError error={guardado.error} />}
      {guardado.isSuccess && <p role="status" className="text-sm">Aviso guardado.</p>}
      <Button type="submit" disabled={guardado.isPending}>Guardar aviso</Button>
    </form>
  </Card>;
}

const CAMPOS_PARAMETROS = {
  dias_habiles_auditor: "Días hábiles del auditor",
  dias_responder_observacion: "Días para responder una observación",
  dias_confirmar_o_apelar: "Días para confirmar o apelar",
  apelaciones_por_item: "Apelaciones por ítem",
  meses_presentar_reintegro: "Meses para presentar un reintegro",
};

function AvisoParametros({ consulta, enParametros }) {
  if (consulta.isPending || (consulta.isError && enParametros)) return null;
  if (consulta.isSuccess && Object.keys(CAMPOS_PARAMETROS).every(campo => consulta.data?.[campo] != null)) {
    return null;
  }
  return <div role="alert" className="flex flex-wrap items-center gap-4 rounded-lg border border-badge-amber-fg/20 bg-badge-amber-bg px-5 py-4 text-badge-amber-fg">
    <Icon name="alert" size={21} />
    <div className="min-w-[16rem] flex-1 space-y-1 text-sm">
      <p className="font-bold">{consulta.isError ? "No se pudieron verificar los parámetros de SURGE" : "Falta configurar los parámetros y plazos"}</p>
      <p>{consulta.isError
        ? "Reintentá la consulta para comprobar si los plazos están configurados."
        : "Los afiliados no pueden enviar solicitudes hasta que guardes los cinco parámetros generales."}</p>
    </div>
    {consulta.isError
      ? <Button size="sm" variant="secondary" disabled={consulta.isFetching} onClick={() => consulta.refetch()}>Reintentar</Button>
      : !enParametros && <Link to="?seccion=parametros" className="inline-flex items-center gap-1 text-sm font-semibold underline underline-offset-4">
          Completar parámetros <Icon name="chevronRight" size={15} />
        </Link>}
  </div>;
}

function ConfiguracionParametros({ consulta }) {
  if (consulta.isPending) return <Skeleton className="h-32" />;
  if (consulta.isError) return <EstadoError error={consulta.error} onReintentar={consulta.refetch} />;
  return <EditorParametros datos={consulta.data ?? {}} />;
}

function EditorParametros({ datos }) {
  const qc = useQueryClient();
  const [edicion, setEdicion] = useState(datos);
  const guardado = useMutation({
    mutationFn: () => api.put(`${URL}/parametros/`, edicion),
    onSuccess: (resultado) => qc.setQueryData(["surge-parametros"], resultado),
  });
  return <Card className="p-5">
    <form className="space-y-4" onSubmit={(evento) => { evento.preventDefault(); guardado.mutate(); }}>
      <fieldset className="grid gap-3 sm:grid-cols-2" disabled={guardado.isPending}>
        <legend className="font-semibold">Parámetros generales</legend>
        {Object.entries(CAMPOS_PARAMETROS).map(([clave, etiqueta]) => <Texto key={clave}
          label={etiqueta} type="number" required step="1" min={clave === "apelaciones_por_item" ? 0 : 1}
          value={edicion[clave]} onChange={(valor) => {
            guardado.reset();
            setEdicion((previa) => ({ ...previa, [clave]: valor }));
          }} />)}
      </fieldset>
      {guardado.isError && <EstadoError error={guardado.error} />}
      {guardado.isSuccess && <p role="status">Parámetros guardados.</p>}
      <Button type="submit" disabled={guardado.isPending}>Guardar parámetros</Button>
    </form>
  </Card>;
}
