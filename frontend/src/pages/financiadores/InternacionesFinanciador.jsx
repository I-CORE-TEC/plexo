import { useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/api/client";
import { errorFinanciador } from "@/api/financiadores";
import { POR_PAGINA } from "@/api/queries";
import { Button, Card, Checkbox, Field, Input, Modal, Select, Spinner, Textarea } from "@/components/ui";
import { EstadoVacio } from "@/components/ui/estados";
import { Paginacion } from "@/components/ui/paginacion";
import { fechaCalendario } from "@/lib/format";
import { ErrorAutorizacion } from "./DetalleAutorizacion";

const base = "/internaciones-financiador/";
const verFecha = (fecha) => fecha ? fechaCalendario(fecha) : "—";

function PanelLista({ financiador, scope, recurso = "", tituloVacio, unidad, renderFila }) {
  const [pagina, setPagina] = useState(1);
  const consulta = useQuery({
    queryKey: [...scope, "internaciones", financiador, recurso, pagina],
    queryFn: () => api.get(`${base}${recurso}?financiador=${financiador}&page=${pagina}&page_size=${POR_PAGINA}`),
    gcTime: 0, retry: false,
  });
  if (consulta.isLoading) return <Spinner label="Consultando internaciones…" />;
  if (consulta.error) return <div className="space-y-2"><ErrorAutorizacion error={consulta.error} reintentar={consulta.refetch} />
    {pagina > 1 && <Button variant="secondary" onClick={() => setPagina(1)}>Volver a la primera página</Button>}</div>;
  return <Card>
    {consulta.data?.results?.length ? <ul className="divide-y divide-division">{consulta.data.results.map((fila) => (
      <li key={fila.id} className="flex flex-wrap items-center justify-between gap-3 p-4">{renderFila(fila)}</li>
    ))}</ul> : <EstadoVacio titulo={tituloVacio} />}
    <Paginacion pagina={pagina} total={consulta.data?.count ?? 0} tamanio={POR_PAGINA} onCambiar={setPagina}
      etiqueta={unidad} cargando={consulta.isFetching} />
  </Card>;
}

function ResumenInforme({ informe }) {
  if (!informe) return <p className="text-sm text-texto-debil">Sin informe cargado</p>;
  return <dl className="flex flex-wrap gap-x-5 gap-y-2 text-sm">
    <div><dt className="text-texto-debil">Fecha de visita</dt><dd>{verFecha(informe.fecha_visita)}</dd></div>
    <div><dt className="text-texto-debil">Auditor</dt><dd>{informe.auditor}</dd></div>
    <div><dt className="text-texto-debil">Días reconocidos</dt><dd>{informe.dias_reconocidos}</dd></div>
  </dl>;
}

export function InformesInternaciones({ financiador, scope }) {
  return <section aria-labelledby="titulo-informes-terreno" className="space-y-3">
    <h2 id="titulo-informes-terreno" className="text-lg font-semibold">Informes de auditoría de terreno</h2>
    <PanelLista financiador={financiador} scope={scope} recurso="informes-liquidaciones/" unidad={["internación", "internaciones"]}
      tituloVacio="No hay internaciones registradas" renderFila={(fila) => <>
        <div><p className="font-semibold">{fila.afiliado}</p><p className="text-sm text-texto-debil">
          Internación #{fila.id} · {fila.autorizacion || `Solicitud #${fila.ingreso}`} · Ingreso {verFecha(fila.fecha_ingreso)}
        </p></div><ResumenInforme informe={fila.informe} />
      </>} />
  </section>;
}

export default function InternacionesFinanciador({ financiador, scope, circuito }) {
  const [pendientes, setPendientes] = useState(false);
  const [detalle, setDetalle] = useState(null);
  const [alta, setAlta] = useState(false);
  const qc = useQueryClient();
  const areas = circuito?.areas_designadas || [];
  const medica = areas.includes("medica");
  const puedeEditar = circuito?.resuelve_autorizaciones === true;
  const administrativo = puedeEditar && areas.includes("administrativa");
  const ambito = `?financiador=${financiador}`;
  const invalidar = () => qc.invalidateQueries({ queryKey: [...scope, "internaciones", financiador] });
  return <section aria-labelledby="titulo-internaciones" className="space-y-4">
    <h2 id="titulo-internaciones" className="text-lg font-semibold">Internaciones</h2>
    <div className="flex flex-wrap gap-2">
      {administrativo && <Button onClick={() => setAlta(true)}>Registrar internación</Button>}
      {medica && <Button variant="secondary" aria-pressed={pendientes} onClick={() => setPendientes(!pendientes)}>
        Pendientes de auditoría de terreno
      </Button>}
    </div>
    <PanelLista key={pendientes ? "pendientes" : "todas"} financiador={financiador} scope={scope}
      recurso={pendientes ? "pendientes-terreno/" : ""} unidad={["internación", "internaciones"]}
      tituloVacio={pendientes ? "No hay auditorías de terreno pendientes" : "No hay internaciones registradas"}
      renderFila={(fila) => <>
        <div><p className="font-semibold">{fila.nombre_afiliado} · #{fila.id}</p><p className="text-sm text-texto-debil">
          {fila.institucion} · Ingreso {verFecha(fila.fecha_ingreso)}{fila.fecha_alta && ` · Alta ${verFecha(fila.fecha_alta)}`}
        </p></div>
        <Button variant="secondary" onClick={() => setDetalle(fila.id)}>Ver ficha #{fila.id}</Button>
      </>} />
    {alta && <Modal title="Registrar internación" onClose={() => setAlta(false)}>
      <AltaInternacion guardar={async (datos) => {
        const fila = await api.post(base + ambito, datos);
        setAlta(false);
        setDetalle(fila.id);
        await invalidar();
      }} />
    </Modal>}
    {detalle && <FichaInternacion id={detalle} financiador={financiador} scope={scope} medica={medica}
      editaMedica={medica && puedeEditar} editaAdministrativa={administrativo} invalidar={invalidar} cerrar={() => setDetalle(null)} />}
  </section>;
}

function Formulario({ children, enviar, etiqueta, preparar, columnas = false }) {
  const [error, setError] = useState(null);
  const [ocupado, setOcupado] = useState(false);
  const enVuelo = useRef(false);
  async function guardar(event) {
    event.preventDefault();
    if (enVuelo.current) return;
    const datos = Object.fromEntries(new FormData(event.currentTarget));
    enVuelo.current = true;
    setOcupado(true);
    setError(null);
    try { await enviar(preparar ? preparar(datos) : datos); }
    catch (e) { setError(e); }
    finally { enVuelo.current = false; setOcupado(false); }
  }
  return <form onSubmit={guardar} className="space-y-3">
    <fieldset disabled={ocupado} className={columnas ? "grid gap-3 sm:grid-cols-2" : "space-y-2"}>{children}</fieldset>
    {error && <p role="alert" className="text-sm text-badge-error-fg">{errorFinanciador(error)}</p>}
    <Button type="submit" disabled={ocupado}>{ocupado ? "Guardando…" : etiqueta}</Button>
  </form>;
}

function AltaInternacion({ guardar }) {
  const [capitada, setCapitada] = useState(false);
  return <>
    <p className="mb-3 text-sm text-texto-debil">Usá una solicitud de ingreso existente con institución asignada. Si proviene de Mesa de Entradas se registra como digital.</p>
    <Formulario enviar={guardar} etiqueta="Guardar internación" columnas preparar={({ rechazo_conformado, ...datos }) => ({
      ...datos, ingreso: Number(datos.ingreso), diagnostico_cie10: datos.diagnostico_cie10.trim().toUpperCase(), capitada,
      ...(capitada && rechazo_conformado ? { rechazo_conformado: Number(rechazo_conformado) } : {}),
    })}>
      <Field label="Número de solicitud de ingreso"><Input name="ingreso" type="number" min="1" required /></Field>
      <Field label="Fecha de ingreso"><Input name="fecha_ingreso" type="date" required /></Field>
      <Field label="Tipo de institución"><Select name="tipo_institucion" required defaultValue=""><option value="" disabled>Elegir</option><option value="publica">Pública</option><option value="privada">Privada</option></Select></Field>
      <Field label="Médico solicitante"><Input name="medico_solicitante" maxLength={160} required /></Field>
      <Field label="Diagnóstico CIE-10"><Input name="diagnostico_cie10" maxLength={10} required /></Field>
      <Checkbox label="Capitada" checked={capitada} onChange={(event) => setCapitada(event.target.checked)} />
      {capitada && <Field label="Número del adjunto de rechazo conformado, si existe"><Input name="rechazo_conformado" type="number" min="1" /></Field>}
    </Formulario>
  </>;
}

function FichaInternacion({ id, financiador, scope, medica, editaMedica, editaAdministrativa, invalidar, cerrar }) {
  const [verInforme, setVerInforme] = useState(false);
  const prefijo = `${base}${id}/`;
  const ambito = `?financiador=${financiador}`;
  const consulta = useQuery({
    queryKey: [...scope, "internaciones", financiador, "ficha", id],
    queryFn: () => api.get(prefijo + ambito), gcTime: 0, retry: false,
  });
  const informe = useQuery({
    queryKey: [...scope, "internaciones", financiador, "informe-privado", id],
    queryFn: () => api.get(prefijo + "informe-terreno/" + ambito),
    enabled: medica && verInforme, gcTime: 0, retry: false,
  });
  const ficha = consulta.data;
  function guardar(ruta) {
    return async (datos) => {
      await api.post(prefijo + ruta + ambito, datos);
      await invalidar();
    };
  }
  const datos = ficha && [
    ["Afiliado", `${ficha.nombre_afiliado} · ${ficha.numero_afiliado}`], ["Sexo / edad", `${ficha.sexo || "—"} / ${ficha.edad ?? "—"}`],
    ["Ingreso", verFecha(ficha.fecha_ingreso)], ["Alta", verFecha(ficha.fecha_alta)], ["Institución", `${ficha.institucion} (${ficha.tipo_institucion === "publica" ? "pública" : "privada"})`],
    ["Médico solicitante", ficha.medico_solicitante], ["Modalidad", ficha.modalidad === "digital" ? "Digital" : "Manual"],
    ["Capitada", ficha.capitada ? `Sí · ${ficha.tiene_rechazo ? "Rechazo adjunto" : "Sin rechazo adjunto"}` : "No"],
    ...(medica && ficha.diagnostico_cie10 ? [["Diagnóstico CIE-10", ficha.diagnostico_cie10]] : []),
  ];
  return <Modal title={`Internación #${id}`} onClose={cerrar} width={720}>
    {consulta.isLoading ? <Spinner label="Consultando ficha de internación…" /> :
      consulta.error ? <ErrorAutorizacion error={consulta.error} reintentar={consulta.refetch} /> : ficha && <div className="space-y-5">
        <dl className="grid gap-3 sm:grid-cols-2">{datos.map(([titulo, valor]) => <div key={titulo}><dt className="text-sm text-texto-debil">{titulo}</dt><dd>{valor}</dd></div>)}</dl>
        {ficha.capitada && <RechazoConformado ficha={ficha} url={prefijo + "rechazo-conformado/" + ambito}
          puedeAdjuntar={editaAdministrativa && ficha.modalidad === "manual"} invalidar={invalidar} />}
        <section className="space-y-2">
          <h3 className="font-semibold">Solicitudes enlazadas</h3>
          <ul className="text-sm"><li>Ingreso: solicitud #{ficha.ingreso}</li>
            {ficha.prorrogas.map((p) => <li key={p.id}>Prórroga: solicitud #{p.solicitud} · {p.dias_pedidos} días pedidos</li>)}
          </ul>
          {editaAdministrativa && !ficha.fecha_alta && <Formulario enviar={guardar("prorrogas/")} etiqueta="Vincular prórroga"
            preparar={(f) => ({ solicitud: Number(f.solicitud) })}>
            <Field label="Número de solicitud de prórroga"><Input name="solicitud" type="number" min="1" required /></Field>
          </Formulario>}
        </section>
        <section className="space-y-2">
          <h3 className="font-semibold">Auditoría de terreno</h3>
          <p className="text-sm">{ficha.informe ? "Informe cargado" : ficha.requiere_terreno ? "Pendiente de informe" : "No marcada para auditoría"}</p>
          {ficha.informe && <ResumenInforme informe={ficha.informe} />}
          {editaMedica && !ficha.requiere_terreno && <Formulario enviar={guardar("requerir-terreno/")} etiqueta="Marcar que requiere auditoría de terreno" />}
          {editaMedica && ficha.requiere_terreno && !ficha.informe && <Formulario enviar={guardar("informe-terreno/")} etiqueta="Cargar informe de terreno"
            preparar={(f) => ({ ...f, dias_reconocidos: Number(f.dias_reconocidos) })}>
            <Field label="Fecha de visita"><Input name="fecha_visita" type="date" min={ficha.fecha_ingreso} max={ficha.fecha_alta || undefined} required /></Field>
            <Field label="Días reconocidos"><Input name="dias_reconocidos" type="number" min="0" required /></Field>
            <Field label="Observaciones clínicas (reservadas)"><Textarea name="observaciones" maxLength={8000} required /></Field>
          </Formulario>}
          {medica && ficha.informe && <Button variant="secondary" aria-expanded={verInforme} onClick={() => setVerInforme(!verInforme)}>
            {verInforme ? "Ocultar observaciones clínicas" : "Ver observaciones clínicas"}
          </Button>}
          {medica && verInforme && (informe.isLoading ? <Spinner label="Consultando observaciones…" /> :
            informe.error ? <ErrorAutorizacion error={informe.error} reintentar={informe.refetch} /> :
              <p className="whitespace-pre-wrap break-words text-sm">{informe.data?.observaciones}</p>)}
        </section>
        {editaAdministrativa && !ficha.fecha_alta && <Formulario enviar={guardar("registrar-alta/")} etiqueta="Registrar alta">
          <Field label="Fecha de alta"><Input name="fecha_alta" type="date" min={ficha.fecha_ingreso} required /></Field>
        </Formulario>}
      </div>}
  </Modal>;
}


function RechazoConformado({ ficha, url, puedeAdjuntar, invalidar }) {
  const [error, setError] = useState(null);
  const [descargando, setDescargando] = useState(false);
  const contenedor = useRef(null);
  const enVuelo = useRef(false);
  return <section ref={contenedor} className="space-y-2">
    <h3 className="font-semibold">Rechazo conformado</h3>
    {ficha.tiene_rechazo ? <>
      <Button variant="secondary" disabled={descargando} onClick={async () => {
        if (enVuelo.current) return;
        const vigente = () => Boolean(contenedor.current?.isConnected);
        enVuelo.current = true;
        setDescargando(true);
        setError(null);
        try { await api.download(url, "rechazo-conformado", vigente); }
        catch (e) { if (vigente()) setError(e); }
        finally { enVuelo.current = false; if (vigente()) setDescargando(false); }
      }}>{descargando ? "Descargando…" : "Descargar rechazo conformado"}</Button>
      {error && <ErrorAutorizacion error={error} />}
    </> : puedeAdjuntar ? <Formulario etiqueta="Adjuntar rechazo conformado" enviar={async ({ archivo }) => {
      const datos = new FormData();
      datos.append("archivo", archivo);
      await api.multipart(url, datos);
      await invalidar();
    }}>
      <Field label="Constancia del prestador capitado"><Input type="file" name="archivo" required accept=".pdf,.jpeg,.jpg,.png,.webp" /></Field>
    </Formulario> : <p className="text-sm text-texto-debil">Sin rechazo conformado adjunto en la solicitud de ingreso.</p>}
  </section>;
}
