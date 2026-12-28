import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";

import { guardarArchivo, mensajePortal, portal } from "@/api/portal";

import { Alerta, Aviso, Exito } from "./comun";
import { Boton, Cabecera, Campo, CLASE_CAMPO, Tarjeta } from "./ui";

export function Surge() {
  const qc = useQueryClient();
  const [documento, setDocumento] = useState("");
  const [numero, setNumero] = useState("");
  const [filtro, setFiltro] = useState("");
  const [nueva, setNueva] = useState(false);
  const [tipo, setTipo] = useState("");
  const [recibida, setRecibida] = useState(null);
  const datosAfiliacion = { documento, numero_afiliado: numero };
  const ingreso = useMutation({
    mutationFn: () => portal.post("/surge/ingreso/", datosAfiliacion),
  });

  const formulario = useMutation({
    mutationFn: ({ id, expedienteAnterior }) => portal.post(`/surge/prestaciones/${id}/`, {
      ...datosAfiliacion,
      ...(expedienteAnterior ? { expediente_anterior_id: expedienteAnterior } : {}),
    }),
  });

  const solicitudes = useQuery({
    queryKey: ["portal", "surge-solicitudes"],
    queryFn: () => portal.get("/surge/solicitudes/"),
    enabled: ingreso.isSuccess,
  });

  if (formulario.isSuccess) return <FormularioPrestacion
    esquema={formulario.data} afiliacion={datosAfiliacion} volver={formulario.reset}
    alEnviar={(solicitud) => {
      setRecibida(solicitud.numero);
      setNueva(false);
      setTipo("");
      formulario.reset();
      qc.setQueryData(["portal", "surge-solicitudes"], (listado) =>
        [solicitud, ...(listado ?? []).filter((anterior) => anterior.id !== solicitud.id)].slice(0, 100)
      );
      void solicitudes.refetch();
    }}
  />;

  if (ingreso.isSuccess && !nueva) return <MisSolicitudes
    consulta={solicitudes} recibida={recibida} alCrear={() => { setRecibida(null); formulario.reset(); setNueva(true); }}
    formulario={formulario} alPedirAdicional={(solicitud) => {
      setRecibida(null);
      formulario.mutate({ id: solicitud.prestacion_id, expedienteAnterior: solicitud.id });
    }}
  />;

  if (ingreso.isSuccess && !tipo) {
    const opciones = Object.keys(CATEGORIAS).filter((categoria) =>
      ingreso.data.prestaciones.some((prestacion) => prestacion.categoria === categoria)
    );
    return <div className="space-y-4">
      <Cabecera titulo="Elegir tipo de trámite">{ingreso.data.financiador}</Cabecera>
      {opciones.map((categoria) => <Boton key={categoria} variante="secundario" onClick={() => setTipo(categoria)}>
        {CATEGORIAS[categoria]}
      </Boton>)}
      {!opciones.length && <Aviso>No hay prestaciones publicadas disponibles.</Aviso>}
      <Boton variante="secundario" onClick={() => setNueva(false)}>Volver a mis solicitudes</Boton>
    </div>;
  }

  if (ingreso.isSuccess) {
    const prestaciones = ingreso.data.prestaciones.filter((prestacion) =>
      prestacion.categoria === tipo && prestacion.nombre.toLocaleLowerCase("es-AR").includes(filtro.trim().toLocaleLowerCase("es-AR"))
    );
    return <div className="space-y-4">
      <Cabecera titulo="Elegir prestación">{CATEGORIAS[tipo]}</Cabecera>
      <Campo etiqueta="Buscar prestación">
        <input className={CLASE_CAMPO} value={filtro} onChange={(e) => setFiltro(e.target.value)} />
      </Campo>
      {formulario.isError && <Alerta>{mensajePortal(formulario.error, "No pudimos abrir el formulario.")}</Alerta>}
      {formulario.isPending && <p role="status">Cargando formulario…</p>}
      {prestaciones.length ? <ul className="space-y-2">
        {prestaciones.map((prestacion) => <li key={prestacion.id}>
          <button type="button" disabled={formulario.isPending}
            className="w-full rounded-lg border border-borde bg-superficie px-4 py-3 text-left hover:bg-accent-50 focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-50"
            onClick={() => formulario.mutate(prestacion)}>
            <span className="block font-semibold">{prestacion.nombre}</span>
            <span className="text-sm text-texto-suave">{CATEGORIAS[prestacion.categoria]} · {prestacion.tipo === "cronica" ? "Crónica" : "Uso único"}</span>
          </button>
        </li>)}
      </ul> : <Aviso>{filtro ? "No hay prestaciones que coincidan con la búsqueda." : "No hay prestaciones publicadas disponibles."}</Aviso>}
      <Boton variante="secundario" onClick={() => { setTipo(""); setFiltro(""); formulario.reset(); }}>Cambiar tipo de trámite</Boton>
    </div>;
  }

  function validar(evento) {
    evento.preventDefault();
    ingreso.mutate();
  }

  return <div className="space-y-4">
    <Cabecera titulo="Solicitudes de cobertura" atras="/mi/inicio">
      Ingresá los datos de tu afiliación para validarla con tu obra social.
    </Cabecera>
    <Tarjeta className="p-4">
      <form onSubmit={validar} className="space-y-4">
        <Campo etiqueta="DNI">
          <input className={CLASE_CAMPO} inputMode="numeric" value={documento} pattern="[0-9. ]+"
            required maxLength={30} disabled={ingreso.isPending} onChange={(e) => {
              setDocumento(e.target.value);
              ingreso.reset();
            }} />
        </Campo>
        <Campo etiqueta="Número de afiliado">
          <input className={CLASE_CAMPO} value={numero} required maxLength={80} disabled={ingreso.isPending}
            onChange={(e) => {
              setNumero(e.target.value);
              ingreso.reset();
            }} />
        </Campo>
        {ingreso.isError && <Alerta>{ingreso.error.status === 429
          ? "Alcanzaste el límite de intentos. Volvé a intentar más tarde."
          : mensajePortal(ingreso.error, "No pudimos validar tu afiliación.")}</Alerta>}
        <Boton type="submit" disabled={ingreso.isPending}>{ingreso.isPending ? "Validando…" : "Validar afiliación"}</Boton>
      </form>
    </Tarjeta>
  </div>;
}


const FECHA_SURGE = new Intl.DateTimeFormat("es-AR", { timeZone: "America/Argentina/Buenos_Aires" });
const CATEGORIAS = { medicamento: "Medicamentos", tratamiento: "Tratamientos y sesiones", discapacidad: "Discapacidad" };

function MisSolicitudes({ consulta, recibida, alCrear, formulario, alPedirAdicional }) {
  const [abierta, setAbierta] = useState(null);
  const descarga = useMutation({
    mutationFn: async (id) => {
      const { blob, nombre } = await portal.archivo(`/surge/adjuntos/${id}/`);
      guardarArchivo(blob, nombre);
    },
  });

  if (abierta) return <DetalleSolicitud id={abierta} volver={() => {
    setAbierta(null);
    void consulta.refetch();
  }} />;

  return <div className="space-y-4">
    <Cabecera titulo="Mis solicitudes" atras="/mi/inicio" />
    {recibida && <Exito>Recibimos tu solicitud {recibida}.</Exito>}
    {consulta.isPending && <p role="status">Cargando solicitudes…</p>}
    {formulario.isError && <Alerta>{mensajePortal(formulario.error, "No pudimos abrir el pedido adicional.")}</Alerta>}
    {formulario.isPending && <p role="status">Cargando formulario…</p>}
    {consulta.isError && <Alerta>{mensajePortal(consulta.error, "No pudimos cargar tus solicitudes.")}</Alerta>}
    {descarga.isError && <Alerta>{mensajePortal(descarga.error, "No pudimos descargar el adjunto.")}</Alerta>}
    {consulta.data?.length === 0 && <Aviso>Todavía no tenés solicitudes.</Aviso>}
    {consulta.data?.map((solicitud) => <Tarjeta key={solicitud.id} className="space-y-2 p-4">
      <p className="text-xs text-texto-suave">{solicitud.numero}</p>
      <h2 className="font-semibold">{solicitud.prestacion}</h2>
      <p className="text-sm">{solicitud.estado}</p>
      {solicitud.expediente_anterior && <p className="text-sm">Pedido adicional de {solicitud.expediente_anterior}</p>}
      <Boton chico variante="secundario" onClick={() => setAbierta(solicitud.id)}>Ver solicitud</Boton>
      {solicitud.admite_pedido_adicional && <Boton chico variante="secundario" disabled={formulario.isPending}
        onClick={() => alPedirAdicional(solicitud)}>Pedir terapia adicional</Boton>}
      {solicitud.plazo_afiliado && <p className="text-sm text-texto-suave">
        {new Date(solicitud.plazo_afiliado) < new Date()
          ? "Plazo de respuesta vencido"
          : `Respondé antes del ${FECHA_SURGE.format(new Date(solicitud.plazo_afiliado))}.`}
      </p>}
      {solicitud.estado_codigo === "pendiente" && <p className="text-sm text-texto-suave">
        Plazo de auditoría hasta el {new Intl.DateTimeFormat("es-AR", { timeZone: "America/Argentina/Buenos_Aires" }).format(new Date(solicitud.plazo_auditoria))}
      </p>}
      {solicitud.adjuntos.map((adjunto) => <Boton key={adjunto.id} chico variante="secundario"
        disabled={descarga.isPending} onClick={() => descarga.mutate(adjunto.id)}>Descargar {adjunto.nombre}</Boton>)}
    </Tarjeta>)}
    <Boton disabled={formulario.isPending} onClick={alCrear}>Nueva solicitud</Boton>
  </div>;
}

function FormularioPrestacion({ esquema, afiliacion, alEnviar, volver }) {
  const [respuestas, setRespuestas] = useState(() => esquema.respuestas_previas ?? {});
  const [archivos, setArchivos] = useState({});
  const [vencimientos, setVencimientos] = useState({});
  const [claveEnvio] = useState(() => crypto.randomUUID());
  const envio = useMutation({
    mutationFn: (datos) => portal.enviar("/surge/solicitudes/", datos),
    onSuccess: alEnviar,
  });
  const activas = {};
  const secciones = [];
  const filas = [
    ...esquema.campos.map((fila) => ({ ...fila, documento: false })),
    ...(esquema.items || []).flatMap(({ clave, nombre, disciplina, pide_profesional }) => [
      { clave, etiqueta: nombre, ayuda: disciplina, tipo: "numero", minimo: 0.0001, grupo: "Ítems solicitados", item: true },
      ...(pide_profesional ? [{
        clave, etiqueta: `Profesional o matrícula de ${nombre}`, tipo: "texto", grupo: "Ítems solicitados",
        profesional: true,
      }] : []),
    ]),
    ...esquema.documentos.map((fila) => ({ ...fila, documento: true })),
  ];
  for (const fila of filas) {
    const condicion = fila.visible_si;
    if (fila.profesional && !respuestas[`item_${fila.clave}`]) continue;
    if (condicion && activas[condicion.campo] !== condicion.valor) continue;
    if (!fila.documento && !fila.item && !fila.profesional) activas[fila.clave] = respuestas[`campo_${fila.clave}`] ?? "";
    const grupo = fila.grupo || (fila.documento ? "Documentos" : "");
    if (secciones.at(-1)?.grupo !== grupo) secciones.push({ grupo, filas: [] });
    secciones.at(-1).filas.push(fila);
  }

  function enviar(evento) {
    evento.preventDefault();
    const datos = new FormData();
    Object.entries(afiliacion).forEach(([clave, valor]) => datos.set(clave, valor));
    datos.set("version_id", esquema.version_id);
    if (esquema.requisitos_id != null) datos.set("requisitos_id", esquema.requisitos_id);
    if (esquema.expediente_anterior) datos.set("expediente_anterior_id", esquema.expediente_anterior.id);
    datos.set("clave_envio", claveEnvio);
    for (const { filas: requisitos } of secciones) {
      for (const fila of requisitos) {
        const clave = `${fila.documento ? "documento" : fila.item ? "item" : fila.profesional ? "profesional" : "campo"}_${fila.clave}`;
        const adjunto = archivos[clave];
        if (adjunto) {
          datos.set(clave, adjunto);
          if (vencimientos[clave]) datos.set("vence_" + clave, vencimientos[clave]);
        } else if (!fila.documento && fila.tipo !== "archivo") {
          datos.set(clave, respuestas[clave] ?? "");
        }
      }
    }
    envio.mutate(datos);
  }

  function control(fila) {
    const claveRespuesta = `${fila.item ? "item" : fila.profesional ? "profesional" : "campo"}_${fila.clave}`;
    const valor = respuestas[claveRespuesta] ?? "";
    const cambiar = (evento) => setRespuestas((actuales) => ({ ...actuales, [claveRespuesta]: evento.target.value }));
    if (fila.documento || fila.tipo === "archivo") {
      const clave = `${fila.documento ? "documento" : fila.item ? "item" : fila.profesional ? "profesional" : "campo"}_${fila.clave}`;
      return <input type="file" className={CLASE_CAMPO} accept={fila.formatos?.join(",") || "application/pdf,image/jpeg,image/png,image/webp"}
        required={fila.obligatorio && !fila.reutilizable && !archivos[clave]} onChange={(evento) => {
          const archivo = evento.target.files[0];
          setArchivos((actuales) => ({ ...actuales, [clave]: archivo }));
        }} />;
    }
    if (fila.tipo === "seleccion") {
      return <select className={CLASE_CAMPO} value={valor} onChange={cambiar} required={fila.obligatorio}>
        <option value="">Seleccioná</option>
        {fila.opciones.map((opcion) => <option key={opcion}>{opcion}</option>)}
      </select>;
    }
    return <input className={CLASE_CAMPO} type={{ numero: "number", fecha: "date" }[fila.tipo] || "text"}
      value={valor} min={fila.minimo ?? undefined} max={fila.maximo ?? undefined} step={fila.tipo === "numero" ? "any" : undefined}
      required={fila.obligatorio} onChange={cambiar} />;
  }

  return <div className="space-y-4">
    <Cabecera titulo={esquema.nombre}>Formulario versión {esquema.version}</Cabecera>
    {esquema.expediente_anterior && <Aviso>Pedido adicional vinculado a {esquema.expediente_anterior.numero}.</Aviso>}
    <form className="space-y-4" onSubmit={enviar}>
    <fieldset className="space-y-4" disabled={envio.isPending}>
    {secciones.map(({ grupo, filas: requisitos }, i) => <Tarjeta key={i} className="space-y-3 p-4">
      {grupo && <h2 className="font-semibold">{grupo}</h2>}
      {requisitos.map((fila) => {
        const clave = `${fila.documento ? "documento" : fila.item ? "item" : fila.profesional ? "profesional" : "campo"}_${fila.clave}`;
        return <div key={clave} className="space-y-2">
          <Campo etiqueta={`${fila.etiqueta || fila.clave}${fila.obligatorio ? " *" : ""}`} ayuda={fila.ayuda}>{control(fila)}</Campo>
          {fila.reutilizable && !archivos[clave] && <p className="text-sm text-texto-suave">
            Se usará el documento vigente del expediente anterior. Podés adjuntar uno nuevo.
          </p>}
          {archivos[clave] && <Campo etiqueta="Fecha de vencimiento del adjunto (opcional)">
            <input className={CLASE_CAMPO} type="date" value={vencimientos[clave] ?? ""}
              onChange={(e) => setVencimientos((actuales) => ({ ...actuales, [clave]: e.target.value }))} />
          </Campo>}
        </div>;
      })}
    </Tarjeta>)}
    </fieldset>
    {envio.isError && <Alerta>{mensajePortal(envio.error, "No pudimos enviar la solicitud. Revisá los datos y los adjuntos.")}</Alerta>}
    <Boton type="submit" disabled={envio.isPending}>{envio.isPending ? "Enviando…" : "Enviar solicitud"}</Boton>
    </form>
    <Boton variante="secundario" disabled={envio.isPending} onClick={volver}>
      {esquema.expediente_anterior ? "Volver a mis solicitudes" : "Volver a las prestaciones"}
    </Boton>
  </div>;
}

function DetalleSolicitud({ id, volver }) {
  const [motivo, setMotivo] = useState("");
  const [adjuntos, setAdjuntos] = useState([]);
  const [certificados, setCertificados] = useState({});
  const [errorAdjuntos, setErrorAdjuntos] = useState("");
  const [itemApelado, setItemApelado] = useState("");
  const url = `/surge/solicitudes/${id}/`;
  const detalle = useQuery({ queryKey: ["portal", "surge-solicitud", id], queryFn: () => portal.get(url), gcTime: 0 });
  const respuesta = useMutation({
    mutationFn: (accion) => {
      if (!adjuntos.length || !["reenviar", "apelar"].includes(accion)) return portal.post(url, { accion, motivo });
      const datos = new FormData();
      datos.set("accion", accion);
      datos.set("motivo", motivo);
      if (accion === "apelar") datos.set("item_apelado", itemApelado);
      const renovaciones = Object.entries(certificados).filter(([, valor]) => valor.clave)
        .map(([indice, valor]) => ({ indice: Number(indice), ...valor }));
      if (renovaciones.length) datos.set("certificados", JSON.stringify(renovaciones));
      adjuntos.forEach((archivo) => datos.append("adjuntos", archivo));
      return portal.enviar(url, datos);
    },
    onSuccess: async () => {
      setMotivo("");
      setAdjuntos([]);
      setCertificados({});
      setErrorAdjuntos("");
      setItemApelado("");
      await detalle.refetch();
    },
  });
  const descarga = useMutation({
    mutationFn: async (adjunto) => {
      const { blob, nombre } = await portal.archivo(`/surge/adjuntos/${adjunto.id}/`);
      guardarArchivo(blob, nombre);
    },
  });
  const datos = detalle.data;

  function elegirAdjuntos(evento) {
    const archivos = Array.from(evento.target.files || []);
    let problema = "";
    if (archivos.length > 5) problema = "Podés adjuntar hasta 5 archivos.";
    else if (archivos.some((archivo) => archivo.size > 20 * 1024 * 1024)) problema = "Cada archivo puede pesar hasta 20 MB.";
    if (problema) evento.target.value = "";
    setErrorAdjuntos(problema);
    setAdjuntos(problema ? [] : archivos);
    setCertificados({});
  }
  const apelaciones = datos?.apelaciones_disponibles ?? [];
  const plazoVencido = datos?.plazo_afiliado && new Date(datos.plazo_afiliado) < new Date();

  return <div className="space-y-4">
    <Boton variante="secundario" onClick={volver}>Volver a mis solicitudes</Boton>
    {detalle.isPending && <p role="status">Cargando solicitud…</p>}
    {detalle.isError && <Alerta>{mensajePortal(detalle.error, "No pudimos cargar la solicitud.")}</Alerta>}
    {datos && <>
      <Cabecera titulo={datos.prestacion}>{datos.numero} · {datos.estado}</Cabecera>
      {datos.autorizada_hasta && <p>Autorización vigente hasta el {datos.autorizada_hasta.split("-").reverse().join("/")}.</p>}
      {datos.plazo_afiliado && <Aviso>{plazoVencido ? "El plazo para responder venció." :
        `Respondé antes del ${new Intl.DateTimeFormat("es-AR", { timeZone: "America/Argentina/Buenos_Aires" }).format(new Date(datos.plazo_afiliado))}.`}</Aviso>}
      {datos.historial.map((evento) => <Tarjeta key={evento.id} className="space-y-1 p-4">
        <p className="text-sm font-semibold">{evento.actor} · {evento.estado}</p>
        {evento.cantidades?.nombre_item_apelado && <p>Ítem apelado: {evento.cantidades.nombre_item_apelado}</p>}
        {evento.motivo && <p className="whitespace-pre-wrap break-words">{evento.motivo}</p>}
        {evento.adjuntos?.map((adjunto) => <Boton key={adjunto.id} chico variante="secundario"
          disabled={descarga.isPending} onClick={() => descarga.mutate(adjunto)}>Descargar {adjunto.nombre}</Boton>)}
        {evento.cantidades?.pedido && <p>Pediste {evento.cantidades.pedido} · Autorizado {evento.cantidades.autorizado}</p>}
        {evento.cantidades?.items?.map((item) => <div key={item.clave} className="border-t border-borde pt-2">
          <p className="font-medium">{item.nombre}</p>
          <p>Pediste {item.pedido} · Autorizado {item.autorizado}</p>
          {item.motivo && <p className="whitespace-pre-wrap break-words">{item.motivo}</p>}
        </div>)}
      </Tarjeta>)}
      {!plazoVencido && (datos.estado_codigo === "observado" || itemApelado) && <form className="space-y-3" onSubmit={(evento) => {
        evento.preventDefault();
        respuesta.mutate(itemApelado ? "apelar" : "reenviar");
      }}>
        {itemApelado && <p className="font-semibold">Apelación · {apelaciones.find((item) => item.clave === itemApelado)?.nombre}</p>}
        <Campo etiqueta={itemApelado ? "Motivo de la apelación" : "Respuesta a Auditoría Médica"}>
          <textarea className={CLASE_CAMPO} rows={4} required maxLength={2000} value={motivo}
            onChange={(evento) => setMotivo(evento.target.value)} />
        </Campo>
        <Campo etiqueta="Adjuntar documentación" ayuda="Hasta 5 archivos. Máximo 20 MB por archivo.">
          <input className={CLASE_CAMPO} type="file" multiple accept={datos.formatos_respuesta?.join(",")}
            onChange={elegirAdjuntos} required={Boolean(itemApelado)} disabled={respuesta.isPending} />
        </Campo>
        {adjuntos.map((archivo, indice) => <fieldset key={indice} className="space-y-2">
          <legend>{archivo.name}</legend>
          <Campo etiqueta="Tipo de documento">
            <select className={CLASE_CAMPO} value={certificados[indice]?.clave ?? ""}
              onChange={(e) => setCertificados({ ...certificados, [indice]: { ...certificados[indice], clave: e.target.value } })}>
              <option value="">Otro documento</option>
              {datos.certificados_renovables?.map((item) => <option key={item.clave} value={item.clave}>{item.etiqueta}</option>)}
            </select>
          </Campo>
          {certificados[indice]?.clave && <Campo etiqueta="Vencimiento del certificado">
            <input className={CLASE_CAMPO} type="date" required value={certificados[indice]?.vencimiento ?? ""}
              onChange={(e) => setCertificados({ ...certificados, [indice]: { ...certificados[indice], vencimiento: e.target.value } })} />
          </Campo>}
        </fieldset>)}
        {errorAdjuntos && <Alerta>{errorAdjuntos}</Alerta>}
        <Boton type="submit" disabled={respuesta.isPending || Boolean(errorAdjuntos)}>{itemApelado ? "Enviar apelación" : "Reenviar solicitud"}</Boton>
        {itemApelado && <Boton type="button" variante="secundario" onClick={() => {
          setItemApelado(""); setMotivo(""); setAdjuntos([]); setCertificados({}); setErrorAdjuntos("");
        }}>Cancelar</Boton>}
      </form>}
      {!itemApelado && apelaciones.map((item) => <Tarjeta key={item.clave} className="space-y-2 p-4">
        <p>{item.intentos_restantes === 1 ? "Te queda 1 apelación" : `Te quedan ${item.intentos_restantes} apelaciones`}</p>
        <Boton variante="secundario" disabled={respuesta.isPending} onClick={() => setItemApelado(item.clave)}>Apelar {item.nombre}</Boton>
      </Tarjeta>)}
      {datos.estado_codigo === "confirmacion" && !itemApelado && !plazoVencido &&
        <Boton disabled={respuesta.isPending} onClick={() => respuesta.mutate("confirmar")}>Aceptar lo autorizado</Boton>}
      {descarga.isError && <Alerta>{mensajePortal(descarga.error, "No pudimos descargar el adjunto.")}</Alerta>}
      {respuesta.isError && <Alerta>{mensajePortal(respuesta.error, "No pudimos guardar la respuesta.")}</Alerta>}
    </>}
  </div>;
}


export function EnlaceSolicitudSurge() {
  const { solicitudId } = useParams();
  const navegar = useNavigate();
  return <DetalleSolicitud key={solicitudId} id={solicitudId} volver={() => navegar("/mi/surge")} />;
}
