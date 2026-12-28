import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import { Badge, Button, Card, Field, Input, Select, Textarea } from "@/components/ui";
import { EstadoError, Skeleton } from "@/components/ui/estados";

const URL = "/surge/configuracion";
const categorias = { medicamento: "Medicamentos", tratamiento: "Tratamientos y sesiones", discapacidad: "Discapacidad" };
const tipos = { texto: "Texto", numero: "Número", seleccion: "Selección", fecha: "Fecha", archivo: "Archivo" };
const formatos = { "application/pdf": "PDF", "image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WebP" };
const formatoFecha = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Argentina/Buenos_Aires", year: "numeric", month: "2-digit", day: "2-digit" });
const nuevaVersion = () => ({
  grupo: "", categoria: "tratamiento", tipo: "uso_unico", vigente_desde: formatoFecha.format(new Date()),
  vigente_hasta: null, norma_origen: "", requiere_reintegro: false, meses_empadronamiento: null,
  meses_seguimiento: null, campos: [], documentos: [], items: [], reglas: {},
});
const opciones = (valores) => Object.entries(valores).map(([valor, texto]) => <option key={valor} value={valor}>{texto}</option>);

export function Texto({ label, value, onChange, ...props }) {
  return <Field label={label}><Input aria-label={label} value={value ?? ""} onChange={(e) => onChange(e.target.value)} {...props} /></Field>;
}

export function Eleccion({ label, value, onChange, valores }) {
  return <Field label={label}><Select aria-label={label} value={value ?? ""} onChange={(e) => onChange(e.target.value)}>{opciones(valores)}</Select></Field>;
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

function Visibilidad({ fila, anteriores, actualizar }) {
  const origen = anteriores.find((campo) => campo.clave === fila.visible_si?.campo);
  const alternativas = Object.fromEntries(anteriores.map((campo) => [campo.clave, campo.etiqueta || campo.clave]));
  const elegirOrigen = (campo) => actualizar({ visible_si: campo ? { campo, valor: "" } : null });
  return <>
    <Texto label="Grupo" value={fila.grupo} onChange={(grupo) => actualizar({ grupo })} />
    <Eleccion label="Mostrar cuando" value={fila.visible_si?.campo}
      valores={{ "": "Siempre visible", ...alternativas }} onChange={elegirOrigen} />
    {origen?.tipo === "seleccion"
      ? <Eleccion label="Respuesta esperada" value={fila.visible_si.valor}
        valores={{ "": "Seleccioná", ...Object.fromEntries((origen.opciones || []).filter(Boolean).map((v) => [v, v])) }}
        onChange={(valor) => actualizar({ visible_si: { ...fila.visible_si, valor } })} />
      : origen && <Texto label="Respuesta esperada" value={fila.visible_si.valor}
        type={{ numero: "number", fecha: "date" }[origen.tipo] || "text"}
        onChange={(valor) => actualizar({ visible_si: { ...fila.visible_si, valor } })} />}
  </>;
}

function controlesDeVisibilidad(campos) {
  return campos.filter((campo) => campo.responsable === "afiliado" && campo.clave && campo.tipo !== "archivo");
}

function VistaPrevia({ version }) {
  const [respuestas, setRespuestas] = useState({});
  const visibles = {};
  const secciones = [];
  const filas = [
    ...version.campos.filter((campo) => campo.responsable === "afiliado").map((fila, i) => ({ fila, i, documento: false })),
    ...version.documentos.map((fila, i) => ({ fila, i, documento: true })),
  ];
  for (const entrada of filas) {
    const { fila, i, documento } = entrada;
    const condicion = fila.visible_si;
    if (condicion && (visibles[condicion.campo] ?? "") !== condicion.valor) continue;
    const id = `${documento ? "documento" : "campo"}-${i}`;
    const valor = respuestas[id] ?? "";
    if (!documento && fila.clave) visibles[fila.clave] = valor;
    const grupo = fila.grupo?.trim() || "";
    if (secciones.at(-1)?.grupo !== grupo) secciones.push({ grupo, entradas: [] });
    secciones.at(-1).entradas.push({ ...entrada, id, valor });
  }
  return <section className="space-y-3 rounded-lg border border-borde p-4">
    <h3 className="font-bold">Vista previa del afiliado</h3>
    {secciones.map(({ grupo, entradas }, i) => <fieldset key={i} className="space-y-3">
      {grupo && <legend className="font-semibold">{grupo}</legend>}
      {entradas.map(({ fila, documento, id, valor }) => {
        const label = fila.etiqueta || fila.clave || (documento ? "Documento nuevo" : "Campo nuevo");
        const responder = (respuesta) => setRespuestas((previas) => ({ ...previas, [id]: respuesta }));
        return <Field key={id} label={label}>
          {fila.tipo === "seleccion" && !documento
            ? <Select aria-label={label} value={valor} onChange={(evento) => responder(evento.target.value)}>
                <option value="">Seleccioná</option>{(fila.opciones || []).filter(Boolean).map((opcion, indice) => <option key={indice}>{opcion}</option>)}
              </Select>
            : documento || fila.tipo === "archivo"
              ? <Input aria-label={label} type="file" disabled />
              : <Input aria-label={label} type={{ numero: "number", fecha: "date" }[fila.tipo] || "text"} value={valor}
                onChange={(evento) => responder(evento.target.value)} />}
          {fila.ayuda && <small>{fila.ayuda}</small>}
          {documento && <small>Hasta {fila.limite_mb ?? 20} MB</small>}
          {fila.obligatorio && <small>Obligatorio</small>}
        </Field>;
      })}
    </fieldset>)}
    {version.items.length > 0 && <fieldset className="space-y-3">
      <legend className="font-semibold">Ítems solicitados</legend>
      {version.items.map((item, i) => <Field key={i} label={item.nombre || item.clave || "Ítem nuevo"}>
        <Input aria-label={item.nombre || item.clave || "Ítem nuevo"} type="number" min="0.0001" step="0.0001" />
      </Field>)}
    </fieldset>}
  </section>;
}

export default function ConfiguracionSurge() {
  const [edicion, setEdicion] = useState(null);
  const [vista, setVista] = useState(false);
  const [filtro, setFiltro] = useState("");
  const [error, setError] = useState(null);
  const [guardando, setGuardando] = useState(false);
  const [seccion, setSeccion] = useState("prestaciones");
  const catalogo = useQuery({ queryKey: ["surge-configuracion"], queryFn: () => api.get(`${URL}/prestaciones/`), retry: false });

  function abrir(prestacion, version = nuevaVersion(), nueva = false) {
    setEdicion({ prestacion, version: nueva ? { ...version, id: null, numero: null, publicada_en: null } : version });
    setVista(false);
    setError(null);
  }

  async function guardar(publicar = false) {
    setGuardando(true);
    setError(null);
    try {
      const { prestacion, version } = edicion;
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
      if (publicar) {
        const publicada = await api.post(`${URL}/versiones/${guardada.version.id}/`, {});
        setEdicion({ ...guardada, version: publicada });
      }
    } catch (e) {
      setError(e);
    } finally {
      await catalogo.refetch();
      setGuardando(false);
    }
  }

  if (catalogo.isPending) return <Skeleton className="m-6 h-28" />;
  if (catalogo.isError) return <main className="mx-auto max-w-3xl p-6">
    {catalogo.error.status === 403 || catalogo.error.status === 401
      ? <Card className="space-y-2 p-6"><h1 className="font-bold">Configuración de SURGE</h1><p>Ingresá con una cuenta de PLEXO que tenga el permiso de configuración de SURGE otorgado por I-CORE.</p></Card>
      : <EstadoError error={catalogo.error} onReintentar={catalogo.refetch} />}
    <Link to="/directorio">Volver a PLEXO</Link>
  </main>;

  const version = edicion?.version;
  const cambiar = (clave, valor) => setEdicion((actual) => ({ ...actual, version: { ...actual.version, [clave]: valor } }));
  const editarPrestacion = (clave, valor) => setEdicion((actual) => ({ ...actual, prestacion: { ...actual.prestacion, [clave]: valor } }));
  return <main className="mx-auto max-w-6xl space-y-6 px-4 py-6 text-texto sm:px-8">
    <header className="flex flex-wrap items-center justify-between gap-3">
      <div><Link className="text-sm text-texto-suave" to="/directorio">PLEXO</Link><h1 className="text-cifra font-bold">Configuración de SURGE</h1></div>
      {seccion === "prestaciones" && <Button disabled={guardando} onClick={() => abrir({ codigo: "", nombre: "" })}>Nueva prestación</Button>}
    </header>
    <nav aria-label="Configuración de SURGE" className="flex gap-2">
      <Button variant="secondary" aria-pressed={seccion === "prestaciones"} onClick={() => setSeccion("prestaciones")}>Prestaciones</Button>
      <Button variant="secondary" aria-pressed={seccion === "parametros"} onClick={() => setSeccion("parametros")}>Parámetros y plazos</Button>
      <Button variant="secondary" aria-pressed={seccion === "avisos"} onClick={() => setSeccion("avisos")}>Avisos por correo</Button>
    </nav>
    {seccion === "avisos" ? <ConfiguracionAvisos /> : seccion === "parametros" ? <ConfiguracionParametros /> : <>
    <Card className="space-y-3 p-4">
      <Texto label="Buscar prestación" value={filtro} onChange={setFiltro} />
      {catalogo.data.filter((p) => `${p.nombre} ${p.codigo}`.toLocaleLowerCase().includes(filtro.toLocaleLowerCase())).map((p) =>
        <div key={p.id} className="flex flex-wrap items-center justify-between gap-3 border-t border-borde pt-3">
          <span className="font-semibold">{p.nombre}</span>
          <div className="flex flex-wrap gap-2">
            {p.versiones.map((v) => <Button key={v.id} disabled={guardando} variant="secondary" size="sm" onClick={() => abrir(p, v)}>
              {v.publicada_en ? `Publicada · v${v.numero}` : "Borrador"}
            </Button>)}
          </div>
        </div>)}
    </Card>
    {version && <Card className="space-y-5 p-5">
      <div className="flex flex-wrap items-center gap-3"><h2 className="text-lg font-bold">{edicion.prestacion.nombre || "Nueva prestación"}</h2>
        <Badge tone={version.publicada_en ? "green" : "amber"}>{version.publicada_en ? `Publicada · v${version.numero}` : "Borrador"}</Badge>
      </div>
      <fieldset disabled={guardando || Boolean(version.publicada_en)} className="space-y-5">
        <div className="grid gap-3 sm:grid-cols-2">
          {!edicion.prestacion.id && <>
            <Texto label="Nombre" value={edicion.prestacion.nombre} onChange={(v) => editarPrestacion("nombre", v)} />
            <Texto label="Código" value={edicion.prestacion.codigo} onChange={(v) => editarPrestacion("codigo", v)} />
          </>}
          <Texto label="Grupo" value={version.grupo} onChange={(v) => cambiar("grupo", v)} />
          <Eleccion label="Categoría" value={version.categoria} valores={categorias} onChange={(v) => cambiar("categoria", v)} />
          <Eleccion label="Tipo" value={version.tipo} valores={{ uso_unico: "Uso único", cronica: "Crónica" }} onChange={(v) => {
            setEdicion((actual) => ({ ...actual, version: { ...actual.version, tipo: v, ...(v === "uso_unico" ? { meses_empadronamiento: null, meses_seguimiento: null } : {}) } }));
          }} />
          <Texto label="Norma de origen" value={version.norma_origen} onChange={(v) => cambiar("norma_origen", v)} />
          <Texto type="date" label="Vigente desde" value={version.vigente_desde} onChange={(v) => cambiar("vigente_desde", v)} />
          <Texto type="date" label="Vigente hasta" value={version.vigente_hasta} onChange={(v) => cambiar("vigente_hasta", v || null)} />
          {version.tipo === "cronica" && <>
            <Eleccion label="Empadronamiento" valores={{ 6: "6 meses", 12: "12 meses", "": "Seleccioná" }} value={version.meses_empadronamiento} onChange={(v) => cambiar("meses_empadronamiento", v ? Number(v) : null)} />
            <Texto type="number" min="1" label="Meses de seguimiento" value={version.meses_seguimiento} onChange={(v) => cambiar("meses_seguimiento", v ? Number(v) : null)} />
          </>}
          <Casilla label="Continúa al reintegro SURGE" checked={version.requiere_reintegro} onChange={(v) => cambiar("requiere_reintegro", v)} />
        </div>
        <EditorLista bloqueado={guardando || Boolean(version.publicada_en)} titulo="Campos" filas={version.campos} onChange={(v) => cambiar("campos", v)} crear={() => ({ clave: "", etiqueta: "", tipo: "texto", responsable: "afiliado" })}>
          {(campo, actualizar, indice) => <div className="grid gap-3 sm:grid-cols-2">
            <Texto label="Clave" value={campo.clave} onChange={(v) => actualizar({ clave: v })} />
            <Texto label="Etiqueta" value={campo.etiqueta} onChange={(v) => actualizar({ etiqueta: v })} />
            <Eleccion label="Tipo de campo" value={campo.tipo} valores={tipos} onChange={(v) => actualizar({ tipo: v })} />
            <Eleccion label="Responsable" value={campo.responsable} valores={{ afiliado: "Afiliado", auditor: "Auditor" }} onChange={(v) => actualizar({ responsable: v })} />
            <Texto label="Ayuda" value={campo.ayuda} onChange={(v) => actualizar({ ayuda: v })} />
            <Casilla label="Obligatorio" checked={campo.obligatorio} onChange={(v) => actualizar({ obligatorio: v })} />
            <Visibilidad fila={campo} anteriores={controlesDeVisibilidad(version.campos.slice(0, indice))} actualizar={actualizar} />
            {campo.tipo === "seleccion" && <Texto label="Opciones separadas por coma" value={(campo.opciones || []).join(",")} onChange={(v) => actualizar({ opciones: v.split(",") })} />}
            {campo.tipo === "numero" && <>
              <Texto type="number" label="Mínimo" value={campo.minimo} onChange={(v) => actualizar({ minimo: v === "" ? null : Number(v) })} />
              <Texto type="number" label="Máximo" value={campo.maximo} onChange={(v) => actualizar({ maximo: v === "" ? null : Number(v) })} />
            </>}
          </div>}
        </EditorLista>
        <EditorLista bloqueado={guardando || Boolean(version.publicada_en)} titulo="Documentos" filas={version.documentos} onChange={(v) => cambiar("documentos", v)} crear={() => ({ clave: "", etiqueta: "", formatos: ["application/pdf"], limite_mb: 20 })}>
          {(doc, actualizar) => <div className="grid gap-3 sm:grid-cols-2">
            <Texto label="Clave" value={doc.clave} onChange={(v) => actualizar({ clave: v })} />
            <Texto label="Etiqueta" value={doc.etiqueta} onChange={(v) => actualizar({ etiqueta: v })} />
            <Texto type="number" min="1" max="20" label="Límite en MB" value={doc.limite_mb} onChange={(v) => actualizar({ limite_mb: Number(v) })} />
            <div className="flex flex-wrap gap-3">{Object.entries(formatos).map(([formato, etiqueta]) =>
              <Casilla key={formato} label={etiqueta} checked={doc.formatos.includes(formato)} onChange={(activo) => actualizar({ formatos: activo ? [...doc.formatos, formato] : doc.formatos.filter((f) => f !== formato) })} />)}</div>
            <Eleccion label="Tipo de certificado" value={doc.tipo_certificado}
              valores={{ "": "Otro documento", rnp: "RNP", cud: "CUD" }} onChange={(v) => actualizar({ tipo_certificado: v })} />
            <Casilla label="Documento obligatorio" checked={doc.obligatorio} onChange={(v) => actualizar({ obligatorio: v })} />
            <Visibilidad fila={doc} anteriores={controlesDeVisibilidad(version.campos)} actualizar={actualizar} />
          </div>}
        </EditorLista>
        <EditorLista bloqueado={guardando || Boolean(version.publicada_en)} titulo="Ítems y montos" filas={version.items} onChange={(v) => cambiar("items", v)} crear={() => ({ clave: "", tipo: "sesion" })}>
          {(item, actualizar) => <div className="grid gap-3 sm:grid-cols-2">
            <Texto label="Clave del ítem" value={item.clave} onChange={(v) => actualizar({ clave: v })} />
            <Eleccion label="Tipo de ítem" value={item.tipo} valores={{ medicamento: "Medicamento", dispositivo: "Dispositivo", sesion: "Sesión" }} onChange={(v) => actualizar({ tipo: v })} />
            <Texto label="Nombre" value={item.nombre} onChange={(v) => actualizar({ nombre: v })} />
            <Texto label="Disciplina" value={item.disciplina} onChange={(v) => actualizar({ disciplina: v })} />
            <Casilla label="Pedir profesional o matrícula" checked={item.pide_profesional} onChange={(v) => actualizar({ pide_profesional: v })} />
            <Texto type="number" min="0" step="0.01" label="Monto máximo" value={item.monto_maximo} onChange={(v) => actualizar({ monto_maximo: v })} />
            {item.tipo === "medicamento" && <>
              <Texto label="GTIN" value={item.gtin} onChange={(v) => actualizar({ gtin: v })} />
              <Texto label="Nombre genérico" value={item.nombre_generico} onChange={(v) => actualizar({ nombre_generico: v })} />
            </>}
          </div>}
        </EditorLista>
        <Texto type="number" min="1" label="Tope por afiliado" value={version.reglas.tope_por_afiliado} onChange={(v) =>
          cambiar("reglas", { ...version.reglas, tope_por_afiliado: v ? Number(v) : null })} />
      </fieldset>
      {vista && <VistaPrevia version={version} />}
      {error && <EstadoError error={error} />}
      <div className="flex flex-wrap gap-2">
        <Button variant="secondary" disabled={guardando} onClick={() => setVista(!vista)}>{vista ? "Ocultar vista previa" : "Vista previa"}</Button>
        {version.publicada_en
          ? <Button onClick={() => abrir(edicion.prestacion, version, true)}>Crear borrador desde esta versión</Button>
          : <>
            <Button variant="secondary" disabled={guardando} onClick={() => guardar()}>Guardar borrador</Button>
            <Button disabled={guardando} onClick={() => guardar(true)}>Guardar y publicar</Button>
          </>}
      </div>
    </Card>}
    </>}
  </main>;
}


function ConfiguracionAvisos() {
  const avisos = useQuery({ queryKey: ["surge-avisos"], queryFn: () => api.get(`${URL}/avisos/`), retry: false });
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

function ConfiguracionParametros() {
  const consulta = useQuery({ queryKey: ["surge-parametros"], queryFn: () => api.get(`${URL}/parametros/`) });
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
