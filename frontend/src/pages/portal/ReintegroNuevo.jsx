import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { importeARS } from "@/api/finanzas";
import { mensajePortal, portal } from "@/api/portal";
import { Icon } from "@/components/icons";
import { fechaCalendario } from "@/lib/format";

import { Alerta, CampoTexto, Consulta, Resultado, Vacio } from "./comun";
import { Area, AvisoCalidad, ConError, DocumentoArchivo } from "./ReintegroArchivo";
import {
  armarSolicitud, claveDeEnvio, erroresDelServidor, huellaEnvio, normalizarImporte, validarDocumentos, validarPaso1,
} from "./reintegros";
import { CLAVE_REINTEGROS, Dato, fechaYHora, SIN_AFILIACION, useOpcionesReintegro } from "./Reintegros";
import { Boton, Cabecera, CLASE_CAMPO, Paso, Tarjeta, TAMANO, TEXTO } from "./ui";

const TITULOS = { 1: "¿Qué pagaste?", 2: "Sumá los documentos", 3: "Revisá y enviá" };
// Errores que no tienen un campo propio en la pantalla: van en el resumen.
const SIN_CAMPO = ["adjuntos", "acepta_terminos", "terminos_version", "clave_envio"];

export function NuevoReintegro() {
  const opciones = useOpcionesReintegro();
  return <div className="flex flex-1 flex-col">
    <Consulta consulta={opciones} cargando="Cargando…" error="No pudimos abrir el pedido de reintegro.">{(datos) => (
      datos.afiliaciones.length
        ? <Formulario opciones={datos} releer={opciones.refetch} />
        : <>
          <Cabecera titulo="Pedir un reintegro" atras="/mi/reintegros" />
          <Vacio icono="shieldCheck" titulo="Por ahora no podés pedir reintegros">{SIN_AFILIACION}</Vacio>
        </>
    )}</Consulta>
    {/* Mientras no hay datos, `Consulta` no trae el «atrás». */}
    {!opciones.data && !opciones.isPending && <Boton variante="texto" to="/mi/reintegros" className="mt-3">Volver a Mis reintegros</Boton>}
  </div>;
}

function Formulario({ opciones, releer }) {
  const qc = useQueryClient();
  const { afiliaciones, documentos, terminos } = opciones;
  const [paso, setPaso] = useState(1);
  const [datos, setDatos] = useState(() => ({
    afiliacion: afiliaciones.length === 1 ? String(afiliaciones[0].id) : "",
    motivo: "", prestador: "", fecha_factura: "", numero_factura: "", importe: "",
  }));
  const [archivos, setArchivos] = useState({});
  const [otros, setOtros] = useState([]);
  const [errores, setErrores] = useState({});
  const [resumenGuardado, setResumen] = useState("");
  const [fallo, setFallo] = useState("");
  // La versión aceptada: si los términos cambian, la aceptación deja de valer.
  const [aceptada, setAceptada] = useState(null);
  const acepta = aceptada === terminos.version;

  const clave = useRef(null);
  const enviando = useRef(false);
  const siguienteOtro = useRef(0);
  const foco = useRef(null);
  const titulo = useRef(null);
  const aviso = useRef(null);
  useEffect(() => {
    const destino = foco.current === "titulo" ? titulo.current : foco.current === "aviso" ? aviso.current : null;
    if (!destino) return;
    destino.focus();
    foco.current = null;
  });

  const envio = useMutation({
    // Sin red el pedido tiene que fallar y avisar, no quedar en pausa.
    networkMode: "always",
    mutationFn: (form) => portal.enviar("/reintegros/", form),
    onSuccess: () => {
      foco.current = "titulo";
      qc.invalidateQueries({ queryKey: [...CLAVE_REINTEGROS, "lista"] });
    },
    onError: (error) => {
      const delServidor = error.status === 400 ? erroresDelServidor(error.data) : null;
      if (!delServidor) {
        foco.current = "titulo";
        setFallo(mensajePortal(error, "Revisá tu conexión e intentá de nuevo."));
        return;
      }
      if (delServidor.errores.terminos_version) {
        setAceptada(null);
        releer();
      }
      setFallo("");
      setErrores(delServidor.errores);
      setResumen("No pudimos tomar algunos datos. Revisá lo que está marcado.");
      setPaso(delServidor.paso);
      foco.current = "aviso";
    },
    onSettled: () => { enviando.current = false; },
  });

  // El resumen sólo tiene sentido mientras quede algo marcado.
  const resumen = Object.keys(errores).length ? resumenGuardado : "";

  const irA = (numero) => {
    setPaso(numero);
    setResumen("");
    foco.current = "titulo";
  };
  const frenar = (nuevos) => {
    setErrores(nuevos);
    setResumen("Faltan datos para continuar. Revisá los campos marcados.");
    foco.current = "aviso";
  };
  const sinError = (...campos) => setErrores((actuales) => {
    const quedan = { ...actuales };
    for (const campo of campos) delete quedan[campo];
    return quedan;
  });
  const cambiar = (campo) => (evento) => {
    const valor = evento.target.value;
    setDatos((actuales) => ({ ...actuales, [campo]: valor }));
    sinError(campo);
  };

  function continuar(evento) {
    evento.preventDefault();
    const hoy = new Intl.DateTimeFormat("en-CA").format(new Date());
    const nuevos = paso === 1 ? validarPaso1(datos, hoy) : validarDocumentos(documentos, archivos, otros);
    if (Object.keys(nuevos).length) return frenar(nuevos);
    if (paso === 1) sinError(...Object.keys(validarPaso1({ afiliacion: "", motivo: "", prestador: "", fecha_factura: "", numero_factura: "", importe: "" }, hoy)));
    else setErrores({});
    irA(paso + 1);
  }

  function enviar() {
    if (!acepta || enviando.current) return;
    enviando.current = true;
    const contenido = { afiliacion: datos.afiliacion, datos, archivos, otros: otros.map(({ nombre, archivo }) => ({ nombre, archivo })), version: terminos.version };
    clave.current = claveDeEnvio(clave.current, huellaEnvio(contenido));
    envio.mutate(armarSolicitud({ ...contenido, clave: clave.current.clave }));
  }

  if (envio.isSuccess) return <Confirmacion reintegro={envio.data} titulo={titulo} />;

  if (fallo) return <div ref={titulo} tabIndex={-1} className="flex flex-1 flex-col outline-none">
    <Resultado titulo="No pudimos enviar tu solicitud" acciones={<>
      <Boton onClick={enviar} disabled={envio.isPending}>{envio.isPending ? "Enviando…" : "Reintentar"}</Boton>
      <Boton variante="secundario" disabled={envio.isPending} onClick={() => { setFallo(""); irA(3); }}>Volver a revisar</Boton>
    </>}>
      <p role="alert">{fallo}</p>
      <p>Todavía no tiene número de trámite.</p>
      <p>Tus datos y documentos siguen cargados en esta pantalla. No la cierres antes de reintentar.</p>
    </Resultado>
  </div>;

  const sueltos = [...SIN_CAMPO, ...(afiliaciones.length === 1 ? ["afiliacion"] : [])].map((c) => errores[c]).filter(Boolean);
  const afiliado = afiliaciones.find((a) => String(a.id) === datos.afiliacion);

  return <>
    <Cabecera titulo="Pedir un reintegro" atras={paso === 1 ? "/mi/reintegros" : undefined} />
    <Paso numero={paso} />
    <h2 ref={titulo} tabIndex={-1} className={`mt-4 outline-none ${TEXTO.titulo}`}>{TITULOS[paso]}</h2>
    {(resumen || sueltos.length > 0) && <div ref={aviso} tabIndex={-1} className="outline-none">
      <Alerta>{[resumen, ...sueltos].filter(Boolean).join(" ")}</Alerta>
    </div>}

    {paso === 1 && <form noValidate onSubmit={continuar} className="flex flex-1 flex-col">
      {afiliaciones.length > 1 && <Selector etiqueta="Afiliación" value={datos.afiliacion} onChange={cambiar("afiliacion")} error={errores.afiliacion}>
        <option value="">Elegí una</option>
        {afiliaciones.map((a) => <option key={a.id} value={a.id}>{a.financiador} · {a.numero}</option>)}
      </Selector>}
      {afiliado && <Tarjeta className="mt-4 px-4 py-1">
        <dl>
          <Dato nombre="Afiliado">{afiliado.nombre}</Dato>
          <Dato nombre="Número de afiliado">{afiliado.numero}</Dato>
          <Dato nombre="Obra social">{afiliado.financiador}</Dato>
        </dl>
      </Tarjeta>}
      <p className={`mt-2 text-texto-suave ${TAMANO.t13}`}>Tomamos estos datos del padrón de tu obra social.</p>
      <Area etiqueta="Motivo del reintegro" ayuda="Contanos por qué tuviste que pagar la prestación." rows={3} maxLength={2000}
        value={datos.motivo} onChange={cambiar("motivo")} error={errores.motivo} />
      <div className="mt-4 space-y-4">
        <CampoTexto etiqueta="Prestador o profesional" maxLength={160} value={datos.prestador} onChange={cambiar("prestador")} error={errores.prestador} />
        <CampoTexto etiqueta="Fecha de la factura" type="date" value={datos.fecha_factura} onChange={cambiar("fecha_factura")} error={errores.fecha_factura} />
        <CampoTexto etiqueta="Número de factura" ayuda="El resto de los datos fiscales los completa la obra social." inputMode="numeric" maxLength={20}
          value={datos.numero_factura} onChange={cambiar("numero_factura")} error={errores.numero_factura} />
        <CampoTexto etiqueta="Importe total" inputMode="decimal" maxLength={20} value={datos.importe} onChange={cambiar("importe")} error={errores.importe} />
      </div>
      <div className="mt-auto pt-8"><Boton type="submit">Continuar</Boton></div>
    </form>}

    {paso === 2 && <form noValidate onSubmit={continuar} className="mt-4 flex flex-1 flex-col gap-3">
      <AvisoCalidad reglas={opciones} />
      {documentos.map((documento) => <DocumentoArchivo key={documento.clave} {...documento} reglas={opciones}
        archivo={archivos[documento.clave]} error={errores[documento.clave]}
        alElegir={(archivo) => { setArchivos((a) => ({ ...a, [documento.clave]: archivo })); sinError(documento.clave, "adjuntos"); }}
        alFallar={(mensaje) => setErrores((e) => ({ ...e, [documento.clave]: mensaje }))}
        alQuitar={() => { setArchivos((a) => ({ ...a, [documento.clave]: undefined })); sinError(documento.clave); }} />)}
      {otros.map((otro, i) => {
        const cambiarOtro = (cambio) => setOtros((lista) => lista.map((o) => (o.id === otro.id ? { ...o, ...cambio } : o)));
        // Los errores van por posición: al sacar uno, los demás se corren.
        const limpiarOtros = () => sinError("adjuntos", ...otros.flatMap((_, n) => [`otro_${n + 1}`, `nombre_otro_${n + 1}`]));
        return <div key={otro.id} className="space-y-2">
          <DocumentoArchivo nombre={otro.nombre.trim() || `Otro documento ${i + 1}`} reglas={opciones}
            archivo={otro.archivo} error={errores[`otro_${i + 1}`]}
            alElegir={(archivo) => { cambiarOtro({ archivo }); sinError(`otro_${i + 1}`); }}
            alFallar={(mensaje) => setErrores((e) => ({ ...e, [`otro_${i + 1}`]: mensaje }))}
            alQuitar={() => cambiarOtro({ archivo: null })}>
            <CampoTexto etiqueta="Qué documento es" required maxLength={80} value={otro.nombre} error={errores[`nombre_otro_${i + 1}`]}
              onChange={(e) => { cambiarOtro({ nombre: e.target.value }); sinError(`nombre_otro_${i + 1}`); }} />
          </DocumentoArchivo>
          <Boton chico variante="texto" aria-label={`Sacar otro documento ${i + 1} de la solicitud`}
            onClick={() => { setOtros((lista) => lista.filter((o) => o.id !== otro.id)); limpiarOtros(); }}>Sacar este documento</Boton>
        </div>;
      })}
      {otros.length < opciones.max_otros && <Boton variante="texto"
        onClick={() => { siguienteOtro.current += 1; const id = siguienteOtro.current; setOtros((lista) => [...lista, { id, nombre: "", archivo: null }]); }}>Agregar otro documento</Boton>}
      <div className="mt-auto space-y-3 pt-6">
        <Boton type="submit">Continuar</Boton>
        <Boton variante="secundario" onClick={() => irA(1)}>Volver al paso anterior</Boton>
      </div>
    </form>}

    {paso === 3 && <div className="flex flex-1 flex-col gap-4 pt-4">
      <Tarjeta className="px-4 py-1">
        <dl>
          <Dato nombre="Afiliado">{afiliado?.nombre} · {afiliado?.numero}</Dato>
          <Dato nombre="Prestador">{datos.prestador}</Dato>
          <Dato nombre="Factura">{datos.numero_factura} del {fechaCalendario(datos.fecha_factura)}</Dato>
          <Dato nombre="Importe">{importeARS(normalizarImporte(datos.importe))}</Dato>
          <Dato nombre="Motivo">{datos.motivo}</Dato>
        </dl>
      </Tarjeta>
      <Tarjeta className="px-4 py-1">
        <dl>
          {documentos.filter((d) => archivos[d.clave]).map((d) => <Dato key={d.clave} nombre={d.nombre}>{archivos[d.clave].name}</Dato>)}
          {otros.map((otro) => <Dato key={otro.id} nombre={otro.nombre}>{otro.archivo?.name}</Dato>)}
        </dl>
      </Tarjeta>
      <section aria-labelledby="reintegro-terminos" className="space-y-2">
        <h3 id="reintegro-terminos" className={TEXTO.filaTitulo}>Términos y condiciones</h3>
        {terminos.provisorio && <p className="rounded-md bg-badge-amber-bg p-3 text-sm text-badge-amber-fg">Texto provisorio, pendiente de aprobación</p>}
        <p className={`whitespace-pre-line ${TEXTO.nota}`}>{terminos.texto}</p>
        <p className={TEXTO.nota}>Al tocar el botón aceptás los términos. Vale como tu firma.</p>
        <Boton variante={acepta ? "primario" : "secundario"} aria-pressed={acepta} disabled={envio.isPending}
          onClick={() => { setAceptada(acepta ? null : terminos.version); sinError("acepta_terminos", "terminos_version"); setResumen(""); }}>
          {acepta && <Icon name="shieldCheck" size={18} />}Acepto los términos
        </Boton>
      </section>
      <div className="mt-auto space-y-3 pt-4">
        {!acepta && <p id="reintegro-falta-aceptar" className={`text-center ${TEXTO.nota}`}>Para enviar la solicitud, primero aceptá los términos.</p>}
        <Boton onClick={enviar} disabled={!acepta || envio.isPending} aria-describedby={acepta ? undefined : "reintegro-falta-aceptar"}>
          {envio.isPending ? "Enviando…" : "Enviar solicitud"}
        </Boton>
        <Boton variante="secundario" disabled={envio.isPending} onClick={() => irA(2)}>Volver al paso anterior</Boton>
      </div>
    </div>}
  </>;
}

function Selector({ etiqueta, error, children, ...resto }) {
  return <ConError etiqueta={etiqueta} error={error}>{(atributos, borde) => (
    <select {...resto} {...atributos} className={`${CLASE_CAMPO} ${borde}`}>{children}</select>
  )}</ConError>;
}

const QUE_SIGUE = [
  ["Revisamos tus documentos", "Controlamos que se lean bien y que tu afiliación esté en el padrón."],
  ["Evaluamos el pedido", "Si falta algo, te lo pedimos con el motivo."],
  ["Te contamos el resultado", "Vas a verlo en Mis reintegros."],
];

function Confirmacion({ reintegro, titulo }) {
  return <div ref={titulo} tabIndex={-1} className="flex flex-1 flex-col outline-none">
    <Resultado icono="shieldCheck" tono="ok" titulo="Recibimos tu solicitud" acciones={<>
      <Boton to={`/mi/reintegros/${reintegro.id}`}>Ver mi reintegro</Boton>
      <Boton variante="secundario" to="/mi/inicio">Volver al inicio</Boton>
    </>}>
      <p>Guardá este número para seguir el trámite.</p>
      <Tarjeta className="px-4 py-1 text-texto">
        <dl>
          <Dato nombre="Número de trámite">{reintegro.numero}</Dato>
          <Dato nombre="Enviada">{fechaYHora(reintegro.creado)}</Dato>
          <Dato nombre="Importe de la factura">{importeARS(reintegro.importe)}</Dato>
          <Dato nombre="Estado">{reintegro.estado_etiqueta}</Dato>
        </dl>
      </Tarjeta>
      <h3 className={`pt-2 text-texto ${TEXTO.filaTitulo}`}>Qué sigue</h3>
      <ol className="list-decimal space-y-2 pl-5">
        {QUE_SIGUE.map(([paso, detalle]) => <li key={paso}><strong className="block font-medium text-texto">{paso}</strong>{detalle}</li>)}
      </ol>
    </Resultado>
  </div>;
}
