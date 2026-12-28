import FechaMovimiento from "../surge/FechaMovimiento";
import { claveRespuesta } from "../surge/secciones";
import FormularioPorPasos from "../surge/FormularioPorPasos";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocation, useNavigate, useParams } from "react-router-dom";

import { fechaCalendario } from "@/lib/format";
import { Icon } from "@/components/icons";
import { guardarArchivo, mensajePortal, portal, sesionPortal } from "@/api/portal";

import { PlazoSurge, useAhoraSurge } from "./PlazoSurge";
import { Alerta, Aviso, Cargando, ErrorConsulta, Exito, Vacio } from "./comun";
import { Boton, Cabecera, Campo, CLASE_CAMPO, Fila, Insignia, Tarjeta, TEXTO } from "./ui";

export function Surge() {
  const qc = useQueryClient();
  const [documento, setDocumento] = useState("");
  const [numero, setNumero] = useState("");
  const [filtro, setFiltro] = useState("");
  const [nueva, setNueva] = useState(false);
  const [tipo, setTipo] = useState("");
  const [recibida, setRecibida] = useState(null);
  const [constancia] = useState(() => sesionPortal.constanciaSurge);
  const ingreso = useMutation({
    mutationFn: () => portal.post("/surge/ingreso/", { documento, numero_afiliado: numero }),
  });
  const reanudar = useQuery({
    queryKey: ["portal", "surge-reanudar", constancia],
    enabled: Boolean(constancia) && !ingreso.isSuccess,
    gcTime: 0,
    staleTime: Infinity,
    retry: false,
    queryFn: async () => {
      try {
        return await portal.post("/surge/reanudar/", { constancia });
      } catch (error) {
        if (![400, 403].includes(error.status)) throw error;
        if (sesionPortal.constanciaSurge === constancia) sesionPortal.constanciaSurge = null;
        return null;
      }
    },
  });
  const catalogo = ingreso.data ?? reanudar.data;
  const datosAfiliacion = { constancia: catalogo?.constancia };

  const formulario = useMutation({
    mutationFn: ({ id, expedienteAnterior }) => portal.post(`/surge/prestaciones/${id}/`, {
      ...datosAfiliacion,
      ...(expedienteAnterior ? { expediente_anterior_id: expedienteAnterior } : {}),
    }),
  });

  const solicitudes = useQuery({
    queryKey: ["portal", "surge-solicitudes"],
    queryFn: () => portal.get("/surge/solicitudes/"),
    enabled: Boolean(catalogo),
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

  if (catalogo && !nueva) return <MisSolicitudes
    consulta={solicitudes} recibida={recibida} alCrear={() => { setRecibida(null); formulario.reset(); setNueva(true); }}
    formulario={formulario} alPedirAdicional={(solicitud) => {
      setRecibida(null);
      formulario.mutate({ id: solicitud.prestacion_id, expedienteAnterior: solicitud.id });
    }}
  />;

  if (catalogo && !tipo) {
    const opciones = Object.keys(CATEGORIAS).filter((categoria) =>
      catalogo.prestaciones.some((prestacion) => prestacion.categoria === categoria)
    );
    return <div className="space-y-4">
      <Cabecera titulo="Elegir tipo de trámite" volver={() => setNueva(false)} etiquetaVolver="Volver a mis solicitudes" />
      <p className={TEXTO.cuerpo}>{catalogo.financiador}</p>
      {opciones.length ? <Tarjeta className="overflow-hidden">
        {opciones.map((categoria, i) => <Fila key={categoria} titulo={CATEGORIAS[categoria]}
          ultimo={i === opciones.length - 1} onClick={() => setTipo(categoria)} />)}
      </Tarjeta> : <Vacio icono="fileText" titulo="No hay prestaciones publicadas disponibles." />}
    </div>;
  }

  if (catalogo) {
    const prestaciones = catalogo.prestaciones.filter((prestacion) =>
      prestacion.categoria === tipo && prestacion.nombre.toLocaleLowerCase("es-AR").includes(filtro.trim().toLocaleLowerCase("es-AR"))
    );
    return <div className="space-y-4">
      <Cabecera titulo="Elegir prestación" etiquetaVolver="Cambiar tipo de trámite"
        volver={() => { setTipo(""); setFiltro(""); formulario.reset(); }} />
      <p className={TEXTO.cuerpo}>{CATEGORIAS[tipo]}</p>
      <Campo etiqueta="Buscar prestación">
        <input type="search" className={CLASE_CAMPO} value={filtro} onChange={(e) => setFiltro(e.target.value)} />
      </Campo>
      {formulario.isError && <Alerta>{mensajePortal(formulario.error, "No pudimos abrir el formulario.")}</Alerta>}
      {formulario.isPending && <Cargando texto="Cargando formulario…" />}
      {prestaciones.length ? <Tarjeta className="overflow-hidden">
        <fieldset disabled={formulario.isPending} className="min-w-0 disabled:opacity-50">
          {prestaciones.map((prestacion, i) => <Fila key={prestacion.id} titulo={prestacion.nombre}
            ultimo={i === prestaciones.length - 1} onClick={() => formulario.mutate(prestacion)} />)}
        </fieldset>
      </Tarjeta> : <Vacio icono="fileText" titulo={filtro ? "No hay prestaciones que coincidan con la búsqueda." : "No hay prestaciones publicadas disponibles."} />}
    </div>;
  }

  if (constancia && reanudar.isPending) return <Cargando texto="Consultando tu afiliación…" />;
  if (reanudar.isError) return <div className="space-y-4">
    <Cabecera titulo="Solicitudes de cobertura" atras="/mi/inicio" />
    <Alerta>{mensajePortal(reanudar.error, "No pudimos consultar tu afiliación.")}</Alerta>
    <Boton onClick={() => reanudar.refetch()}>Reintentar</Boton>
  </div>;

  function validar(evento) {
    evento.preventDefault();
    ingreso.mutate(undefined, {
      onSuccess: ({ constancia }) => {
        sesionPortal.constanciaSurge = constancia;
        setDocumento("");
        setNumero("");
      },
    });
  }

  return <div className="space-y-4">
    <Cabecera titulo="Solicitudes de cobertura" atras="/mi/inicio" />
    <p className={TEXTO.cuerpo}>
      Ingresá los datos de tu afiliación para validarla con tu obra social.
    </p>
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

function EstadoSolicitud({ datos }) {
  return <div className="flex flex-wrap items-center justify-between gap-2">
    <div className={`flex flex-wrap items-center gap-x-2 ${TEXTO.filaDetalle}`}>
      <span>{datos.numero}</span>
      {datos.presentada_en && <time dateTime={datos.presentada_en}>
        Presentada el {FECHA_SURGE.format(new Date(datos.presentada_en))}
      </time>}
    </div>
    <Insignia tono={["observado", "confirmacion"].includes(datos.estado_codigo) ? "ambar" : "acento"}>{datos.estado}</Insignia>
  </div>;
}

const unidades = new Intl.NumberFormat("es-AR", { maximumFractionDigits: 4 });

function CantidadesAutorizadas({ autorizacion }) {
  return autorizacion.cantidades.map(({ nombre, pedido, autorizado, sesiones }, indice) => {
    const singular = Number(pedido) === 1;
    const unidad = sesiones ? (singular ? "sesión autorizada" : "sesiones autorizadas")
      : (singular ? "unidad autorizada" : "unidades autorizadas");
    return <p key={indice} className="break-words">
      {nombre && <span>{nombre} · </span>}
      <strong>{unidades.format(autorizado)} de {unidades.format(pedido)} {unidad}</strong>
    </p>;
  });
}

function AutorizacionAceptada({ datos, ahora }) {
  const autorizacion = datos.autorizacion;
  const decision = datos.historial.find(evento => evento.id === autorizacion.decision_id);
  return <Tarjeta className="space-y-3 p-4">
    <h2 className={TEXTO.cabecera}>{autorizacion.confirmada_en ? "Autorización confirmada" : "Autorización aprobada"}</h2>
    <div className="space-y-1 rounded-md bg-accent-50 p-3 text-base">
      <CantidadesAutorizadas autorizacion={autorizacion} />
      {datos.autorizada_desde && <p className="text-sm">Vigencia desde el {fechaCalendario(datos.autorizada_desde)}</p>}
      <PlazoSurge solicitud={datos} ahora={ahora} />
    </div>
    <div className="flex flex-wrap items-center gap-2 text-sm">
      {autorizacion.confirmada_en ? "Aceptaste esta autorización el" : "Aprobada el"}
      <FechaMovimiento fecha={autorizacion.confirmada_en || autorizacion.fecha} />
    </div>
    {decision?.motivo && <div className="text-sm">
      <h3 className="font-semibold">Motivo de la decisión</h3>
      <p className="whitespace-pre-wrap break-words">{decision.motivo}</p>
    </div>}
    {decision?.cantidades?.items?.filter(item => item.motivo).map(item =>
      <p key={item.clave} className="whitespace-pre-wrap break-words text-sm"><strong>{item.nombre}</strong> · {item.motivo}</p>)}
  </Tarjeta>;
}

function MisSolicitudes({ consulta, recibida, alCrear, formulario, alPedirAdicional }) {
  const ahora = useAhoraSurge();
  const [abierta, setAbierta] = useState(null);

  if (abierta) return <DetalleSolicitud id={abierta} volver={() => {
    setAbierta(null);
    void consulta.refetch();
  }} />;

  return <div className="space-y-4">
    <Cabecera titulo="Mis solicitudes" atras="/mi/inicio" />
    {recibida && <Exito>Recibimos tu solicitud {recibida}.</Exito>}
    <Boton icono="plus" disabled={formulario.isPending} onClick={alCrear}>Nueva solicitud</Boton>
    {consulta.isPending && <Cargando texto="Cargando solicitudes…" />}
    {formulario.isError && <Alerta>{mensajePortal(formulario.error, "No pudimos abrir el pedido adicional.")}</Alerta>}
    {formulario.isPending && <Cargando texto="Cargando formulario…" />}
    {consulta.isError && <ErrorConsulta consulta={consulta} texto="No pudimos cargar tus solicitudes." />}
    {consulta.data?.length === 0 && <Vacio icono="fileText" titulo="Todavía no tenés solicitudes.">Acá vas a poder seguir el estado de tus pedidos de cobertura.</Vacio>}
    {consulta.data?.map((solicitud) => {
      const observada = solicitud.estado_codigo === "observado";
      const parcial = solicitud.estado_codigo === "confirmacion";
      const pendiente = (observada || parcial) && (!solicitud.plazo_afiliado || Date.parse(solicitud.plazo_afiliado) > ahora);
      return <Tarjeta key={solicitud.id} className={`space-y-3 p-4 ${pendiente ? "ring-2 ring-badge-amber-bg" : ""}`}>
        <EstadoSolicitud datos={solicitud} />
        <h2 className={TEXTO.cabecera}>{solicitud.prestacion}</h2>
        {solicitud.autorizacion && <CantidadesAutorizadas autorizacion={solicitud.autorizacion} />}
        {solicitud.expediente_anterior && <p className="text-sm">Pedido adicional de {solicitud.expediente_anterior}</p>}
        <PlazoSurge solicitud={solicitud} ahora={ahora} />
        <Boton chico variante={pendiente ? "primario" : "secundario"} icono={pendiente ? "bell" : undefined}
          onClick={() => setAbierta(solicitud.id)}>
          {parcial ? "Ver autorización parcial" : observada ? "Ver observación" : "Ver solicitud"}
        </Boton>
        {solicitud.admite_pedido_adicional && <Boton chico variante="secundario" disabled={formulario.isPending}
          onClick={() => alPedirAdicional(solicitud)}>Pedir terapia adicional</Boton>}
      </Tarjeta>;
    })}
  </div>;
}

function FormularioPrestacion({ esquema, afiliacion, alEnviar, volver }) {
  const [claveEnvio] = useState(() => crypto.randomUUID());
  const envio = useMutation({
    mutationFn: (datos) => portal.enviar("/surge/solicitudes/", datos),
    onSuccess: alEnviar,
  });

  function enviar({ secciones, respuestas, archivos, vencimientos }) {
    const datos = new FormData();
    Object.entries(afiliacion).forEach(([clave, valor]) => datos.set(clave, valor));
    datos.set("version_id", esquema.version_id);
    if (esquema.requisitos_id != null) datos.set("requisitos_id", esquema.requisitos_id);
    if (esquema.expediente_anterior) datos.set("expediente_anterior_id", esquema.expediente_anterior.id);
    datos.set("clave_envio", claveEnvio);
    for (const { id, repetible, ids, filas: requisitos } of secciones) {
      if (repetible) datos.set("filas_" + id, ids.length);
      for (const fila of requisitos) {
        if (fila.marca || fila.tipo === "informacion") continue;
        const local = claveRespuesta(fila);
        const clave = repetible ? claveRespuesta({ ...fila, filaId: fila.indice }) : local;
        const adjunto = archivos[local];
        if (adjunto) {
          datos.set(clave, adjunto);
          if (vencimientos[local]) datos.set("vence_" + clave, vencimientos[local]);
        } else if (fila.tipo === "multiple") {
          for (const valor of respuestas[local] || []) datos.append(clave, valor);
        } else if (!fila.documento && fila.tipo !== "archivo") {
          datos.set(clave, respuestas[local] ?? "");
        }
      }
    }
    envio.mutate(datos);
  }

  return <div className="space-y-4 md:w-[42rem] md:self-center">
    <Cabecera titulo={esquema.nombre} volver={volver} bloqueado={envio.isPending}
      etiquetaVolver={esquema.expediente_anterior ? "Volver a mis solicitudes" : "Volver a las prestaciones"} />
    {esquema.expediente_anterior && <Aviso>Pedido adicional vinculado a {esquema.expediente_anterior.numero}.</Aviso>}
    <FormularioPorPasos esquema={esquema} enviar={enviar} enviando={envio.isPending}
      error={envio.isError && <Alerta>{mensajePortal(envio.error, "No pudimos enviar la solicitud. Revisá los datos y los adjuntos.")}</Alerta>} />
    <p className={TEXTO.filaDetalle}>Formulario versión {esquema.version}</p>
  </div>;
}

function ArchivosSolicitud({ archivos, descarga }) {
  return <ul className="flex flex-wrap gap-2 pt-2">
    {archivos.map((archivo, indice) => {
      const etiqueta = archivo.etiqueta || archivo.nombre || "Documento";
      const texto = `Descargar ${etiqueta} (${indice + 1} de ${archivos.length})`;
      return <li key={archivo.id}>
        <button type="button" aria-label={texto} title={texto}
          className="flex size-11 items-center justify-center rounded-md bg-accent-50 text-accent hover:bg-accent-100 focus-visible:outline-accent disabled:opacity-50"
          disabled={descarga.isPending} onClick={() => descarga.mutate(archivo)}>
          <Icon name="fileText" size={21} />
        </button>
      </li>;
    })}
  </ul>;
}

function valorPresentado({ valor, tipo }) {
  if (Array.isArray(valor)) return valor.join(", ");
  if (tipo === "fecha") return valor.split("-").reverse().join("/");
  return String(valor);
}

function RespuestasSolicitud({ secciones }) {
  return secciones.map(({ titulo, campos }, indice) => <Tarjeta key={indice} className="p-4">
    <h2 className={TEXTO.cabecera}>{titulo}</h2>
    <dl className="mt-2 divide-y divide-borde">
      {campos.map((campo, i) => <div key={i} className="flex flex-wrap justify-between gap-x-4 gap-y-1 py-2 text-sm">
        <dt className="text-texto-suave [overflow-wrap:anywhere]">{campo.etiqueta}</dt>
        <dd className="whitespace-pre-wrap font-medium [overflow-wrap:anywhere]">{valorPresentado(campo)}</dd>
      </div>)}
    </dl>
  </Tarjeta>);
}

function DetalleSolicitud({ id, volver, etiquetaVolver = "Volver a mis solicitudes" }) {
  const qc = useQueryClient();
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
      await Promise.all([
        detalle.refetch(),
        qc.invalidateQueries({ queryKey: ["portal", "surge-observaciones"] }),
        qc.invalidateQueries({ queryKey: ["portal", "surge-solicitudes"], refetchType: "none" }),
      ]);
    },
  });
  const descarga = useMutation({
    mutationFn: async (adjunto) => {
      const { blob, nombre } = await portal.archivo(`/surge/adjuntos/${adjunto.id}/`);
      guardarArchivo(blob, nombre);
    },
  });
  const datos = detalle.data;
  const originales = datos?.presentacion?.archivos ?? [];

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
  const extras = new Map();
  for (const { accion, cantidades } of datos?.historial ?? []) {
    if (accion !== "sesiones_extra") continue;
    const anterior = extras.get(cantidades.item)?.total ?? 0;
    extras.set(cantidades.item, { nombre: cantidades.nombre, total: anterior + Number(cantidades.extra) });
  }
  const observacion = datos?.estado_codigo === "observado" && datos.historial.findLast(evento => evento.accion === "observar");
  const ahora = useAhoraSurge();
  const plazoVencido = datos?.plazo_afiliado && Date.parse(datos.plazo_afiliado) <= ahora;
  const parcial = datos?.estado_codigo === "confirmacion" && datos.historial.findLast(evento => evento.accion === "autorizar_parcial");

  return <div className="space-y-4">
    <Cabecera titulo={datos?.prestacion ?? "Detalle de solicitud"} volver={volver} etiquetaVolver={etiquetaVolver} />
    {detalle.isPending && <Cargando texto="Cargando solicitud…" />}
    {detalle.isError && <Alerta>{mensajePortal(detalle.error, "No pudimos cargar la solicitud.")}</Alerta>}
    {datos && <>
      <EstadoSolicitud datos={datos} />
      {datos.autorizacion ? <AutorizacionAceptada datos={datos} ahora={ahora} /> : <PlazoSurge solicitud={datos} ahora={ahora} />}
      {extras.size > 0 && <Tarjeta className="space-y-2 p-4">
        <h2 className={TEXTO.cabecera}>Sesiones extra autorizadas</h2>
        {Array.from(extras, ([clave, {nombre, total}]) => <p key={clave}>
          {nombre} · <strong>{total} {total === 1 ? "sesión extra" : "sesiones extra"}</strong>
        </p>)}
      </Tarjeta>}
      {parcial && <Tarjeta className="space-y-2 p-4">
        <h2 className={TEXTO.cabecera}>Autorización parcial</h2>
        <FechaMovimiento fecha={parcial.fecha} />
        {parcial.cantidades?.pedido && <p>Cantidad autorizada <strong>{Number(parcial.cantidades.autorizado)} de {Number(parcial.cantidades.pedido)}</strong></p>}
        {parcial.cantidades?.items?.map(item => <div key={item.clave}>
          <p className="font-medium">{item.nombre}</p>
          <p>Pediste {Number(item.pedido)} · Autorizado {Number(item.autorizado)}</p>
          {item.motivo && <p className={TEXTO.nota}>{item.motivo}</p>}
        </div>)}
        {parcial.motivo && <p className="whitespace-pre-wrap break-words text-sm">{parcial.motivo}</p>}
        {parcial.adjuntos?.length > 0 && <ArchivosSolicitud archivos={parcial.adjuntos} descarga={descarga} />}
      </Tarjeta>}
      {!plazoVencido && !itemApelado && apelaciones.map((item) => <Tarjeta key={item.clave} className="space-y-2 p-4">
        <p>{item.intentos_restantes === 1 ? "Te queda 1 apelación" : `Te quedan ${item.intentos_restantes} apelaciones`}</p>
        <Boton variante="secundario" disabled={respuesta.isPending} onClick={() => setItemApelado(item.clave)}>Apelar {item.nombre}</Boton>
      </Tarjeta>)}
      {datos.estado_codigo === "confirmacion" && !itemApelado && !plazoVencido &&
        <Boton disabled={respuesta.isPending} onClick={() => respuesta.mutate("confirmar")}>Aceptar lo autorizado</Boton>}
      {observacion && <Tarjeta className="space-y-2 p-4">
        <h2 className={TEXTO.cabecera}>Observación de Auditoría Médica</h2>
        <FechaMovimiento fecha={observacion.fecha} />
        <p className="whitespace-pre-wrap break-words text-sm">{observacion.motivo}</p>
        {observacion.adjuntos?.length > 0 && <ArchivosSolicitud archivos={observacion.adjuntos} descarga={descarga} />}
      </Tarjeta>}
      {respuesta.isSuccess && respuesta.variables === "reenviar" && <Exito>Recibimos tu respuesta. La solicitud volvió a auditoría.</Exito>}
      {!plazoVencido && (datos.estado_codigo === "observado" || itemApelado) && <Tarjeta className="p-4"><form className="space-y-3" onSubmit={(evento) => {
        evento.preventDefault();
        respuesta.mutate(itemApelado ? "apelar" : "reenviar");
      }}>
        {itemApelado && <p className="font-semibold">Apelación · {apelaciones.find((item) => item.clave === itemApelado)?.nombre}</p>}
        <Campo etiqueta={itemApelado ? "Motivo de la apelación" : "Respuesta a Auditoría Médica"}>
          <textarea className={`${CLASE_CAMPO} min-h-28 py-3`} rows={4} required maxLength={2000} value={motivo}
            onChange={(evento) => setMotivo(evento.target.value)} />
        </Campo>
        <Campo etiqueta="Adjuntar documentación" ayuda="Hasta 5 archivos. Máximo 20 MB por archivo.">
          <input className={CLASE_CAMPO} type="file" multiple accept={datos.formatos_respuesta?.join(",")}
            onChange={elegirAdjuntos} required={Boolean(itemApelado)} disabled={respuesta.isPending} />
        </Campo>
        {datos.certificados_renovables?.length > 0 && adjuntos.map((archivo, indice) => <fieldset key={indice} className="min-w-0 space-y-2">
          <legend className="max-w-full break-words text-sm">{archivo.name}</legend>
          <Campo etiqueta="Tipo de documento">
            <select className={CLASE_CAMPO} value={certificados[indice]?.clave ?? ""}
              onChange={(e) => setCertificados({ ...certificados, [indice]: { clave: e.target.value } })}>
              <option value="">Otro documento</option>
              {datos.certificados_renovables.map((item) => <option key={item.clave} value={item.clave}>{item.etiqueta}</option>)}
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
      </form></Tarjeta>}
      {respuesta.isError && <Alerta>{mensajePortal(respuesta.error, "No pudimos guardar la respuesta.")}</Alerta>}
      <RespuestasSolicitud secciones={datos.presentacion?.secciones ?? []} />
      {originales.length > 0 && <Tarjeta className="p-4">
        <h2 className={TEXTO.cabecera}>Documentación adjunta</h2>
        <ArchivosSolicitud archivos={originales} descarga={descarga} />
      </Tarjeta>}
      {datos.historial.length > 0 && <Tarjeta className="p-4">
        <h2 className={TEXTO.cabecera}>Historial</h2>
        <ol className="mt-2 divide-y divide-borde">
          {datos.historial.slice().reverse().map(evento => <li key={evento.id} className="space-y-1 py-3 text-sm last:pb-0">
            <p className="font-semibold">{evento.estado} · {evento.actor}</p>
            <FechaMovimiento fecha={evento.fecha} />
            {evento !== observacion && evento !== parcial && <>
              {evento.accion === "sesiones_extra" && <p>{evento.cantidades.nombre} · <strong>+{evento.cantidades.extra} {Number(evento.cantidades.extra) === 1 ? "sesión extra" : "sesiones extra"}</strong></p>}
              {evento.cantidades?.nombre_item_apelado && <p>Ítem apelado: {evento.cantidades.nombre_item_apelado}</p>}
              {evento.motivo && <p className="whitespace-pre-wrap break-words">{evento.motivo}</p>}
              {evento.adjuntos?.length > 0 && <ArchivosSolicitud archivos={evento.adjuntos} descarga={descarga} />}
              {evento.cantidades?.pedido && <p>Pediste {unidades.format(evento.cantidades.pedido)} · Autorizado {unidades.format(evento.cantidades.autorizado)}</p>}
              {evento.cantidades?.items?.map((item) => <div key={item.clave} className="border-t border-borde pt-2">
                <p className="font-medium">{item.nombre}</p>
                <p>Pediste {unidades.format(item.pedido)} · Autorizado {unidades.format(item.autorizado)}</p>
                {item.motivo && <p className="whitespace-pre-wrap break-words">{item.motivo}</p>}
              </div>)}
            </>}
          </li>)}
        </ol>
      </Tarjeta>}
      {descarga.isError && <Alerta>{mensajePortal(descarga.error, "No pudimos descargar el adjunto.")}</Alerta>}
    </>}
  </div>;
}


export function EnlaceSolicitudSurge() {
  const { solicitudId } = useParams();
  const navegar = useNavigate();
  const desdeInicio = useLocation().state?.desdeInicio;
  return <DetalleSolicitud key={solicitudId} id={solicitudId}
    etiquetaVolver={desdeInicio ? "Volver al inicio" : "Volver a mis solicitudes"}
    volver={() => navegar(desdeInicio ? "/mi/inicio" : "/mi/surge")} />;
}
