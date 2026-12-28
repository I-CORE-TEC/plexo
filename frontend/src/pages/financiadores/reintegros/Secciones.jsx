// Lo propio de cada paso: datos fiscales, evaluación médica, autorización y liquidación.
import { useRef, useState } from "react";

import { api } from "@/api/client";
import { errorFinanciador } from "@/api/financiadores";
import { importeARS } from "@/api/finanzas";
import { Button, Field, Input, Textarea } from "@/components/ui";
import { fechaCalendario, fechaHora } from "@/lib/format";
import { Alerta, Datos, Fallo, Seccion, useFocoEnError, YA_NO } from "./comunes";
import {
  cuerpoFiscal, erroresDeCampo, erroresFiscales, errorImporteReconocido, fiscalInicial, importeEditable,
  normalizarImporte, resumenPorArea, terminacionCbu, textoEvento,
} from "./reintegros";

const factura = (fiscal) => fiscal.punto_venta || fiscal.numero_comprobante ? `${fiscal.punto_venta}-${fiscal.numero_comprobante}` : "";

const CAMPOS = [
  ["cuit_emisor", "CUIT del emisor", { inputMode: "numeric", maxLength: 16 }],
  ["punto_venta", "Punto de venta", { inputMode: "numeric", maxLength: 5 }],
  ["numero_comprobante", "Número de comprobante", { inputMode: "numeric", maxLength: 8 }],
  ["cae", "CAE", { inputMode: "numeric", maxLength: 14 }],
  ["importe_fiscal", "Importe de la factura", { inputMode: "decimal", maxLength: 18 }],
  ["cbu", "CBU de destino", { inputMode: "numeric", maxLength: 30 }],
];

export function DatosFiscales({ ficha, borrador, onCambio, fallo, ocupado, ejecutar }) {
  const [propios, setPropios] = useState({});
  const inicial = fiscalInicial(ficha);
  const valores = borrador || inicial.valores;
  const editable = ficha.acciones.includes("guardar_fiscal");
  const delServidor = ["guardar_fiscal", "aprobar"].includes(fallo?.accion) ? erroresDeCampo(fallo.error) : {};
  const errores = { ...delServidor, ...propios };
  const ref = useFocoEnError(errores);

  async function guardar(e) {
    e.preventDefault();
    const faltan = erroresFiscales(valores);
    setPropios(faltan);
    if (!Object.keys(faltan).length) await ejecutar("guardar_fiscal", cuerpoFiscal(valores));
  }
  function cambiar(campo, valor) {
    onCambio({ ...valores, [campo]: valor });
    setPropios(({ [campo]: _, ...resto }) => resto);
  }

  return <Seccion id="reintegro-fiscal" titulo="Datos fiscales">
    <div className="rounded-md bg-superficie-2 p-3">
      <h3 className="mb-2 text-sm font-semibold">Lo que declaró el afiliado</h3>
      <Datos filas={[["Prestador", ficha.prestador], ["Fecha", fechaCalendario(ficha.fecha_factura)],
        ["Número", ficha.numero_factura], ["Importe", importeARS(ficha.importe)]]} />
    </div>
    <form ref={ref} noValidate onSubmit={guardar} className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-2">
        {CAMPOS.map(([campo, etiqueta, props]) => <Field key={campo} estable label={etiqueta} error={errores[campo]}
          hint={inicial.sugeridos.includes(campo) && valores[campo] === inicial.valores[campo] ? "Sugerido con lo que declaró el afiliado: verificalo." : undefined}>
          <Input {...props} autoComplete="off" value={valores[campo]} onChange={(e) => cambiar(campo, e.target.value)} />
        </Field>)}
      </div>
      <Fallo fallo={fallo} accion={["guardar_fiscal", "aprobar"]} campos={CAMPOS.map(([c]) => c)} />
      {!editable && <Alerta tono="amber">{YA_NO}</Alerta>}
      <Button type="submit" variant="secondary" disabled={ocupado || !editable}>{ocupado ? "Guardando…" : "Guardar datos"}</Button>
    </form>
  </Seccion>;
}

export function ResumenFiscal({ ficha }) {
  const f = ficha.fiscal;
  return <Seccion id="reintegro-fiscal" titulo="Datos fiscales">
    <Datos filas={[["CUIT del emisor", f.cuit_emisor], ["Factura", factura(f)], ["CAE", f.cae],
      ["Importe de la factura", f.importe_fiscal && importeARS(f.importe_fiscal)], ["CBU de destino", terminacionCbu(f.cbu)]]} />
  </Seccion>;
}

const DICTAMEN = [
  ["patologia", "Patología", "Escribí la patología para registrar el dictamen.", 255, Input],
  ["prestacion", "Medicación o prestación", "Escribí la medicación o prestación para registrar el dictamen.", 255, Input],
  ["fundamento", "Fundamento", "Escribí el fundamento para registrar el dictamen.", 4000, Textarea],
];
export const DICTAMEN_VACIO = { patologia: "", prestacion: "", fundamento: "" };

export function EvaluacionMedica({ ficha, borrador, onCambio, fallo, ocupado, ejecutar, escrito }) {
  const [propios, setPropios] = useState({});
  const puede = ficha.acciones.includes("dictaminar");
  const errores = { ...(fallo?.accion === "dictaminar" ? erroresDeCampo(fallo.error) : {}), ...propios };
  const ref = useFocoEnError(errores);
  const enMedica = ficha.estado === "medica";
  const derivacion = [...ficha.historial].reverse().find((e) => e.accion === "derivar" && e.estado_resultante === "medica");
  const e = ficha.evaluacion;

  async function registrar(evento) {
    evento.preventDefault();
    const faltan = Object.fromEntries(DICTAMEN.filter(([c]) => !borrador[c].trim()).map(([c, , mensaje]) => [c, mensaje]));
    setPropios(faltan);
    if (!Object.keys(faltan).length) await ejecutar("dictaminar", Object.fromEntries(DICTAMEN.map(([c]) => [c, borrador[c].trim()])));
  }

  return <Seccion id="reintegro-medica" titulo="Evaluación médica">
    {e && <div className="space-y-2">
      <p className="text-sm"><span className="font-semibold">Dictamen favorable</span> · {e.medico} · {fechaHora(e.creado)}</p>
      {e.patologia !== undefined && <Datos filas={[["Patología", e.patologia], ["Medicación o prestación", e.prestacion], ["Fundamento", e.fundamento]]} />}
    </div>}
    {enMedica && !puede && <>
      {!ficha.areas.includes("medica") && <p className="text-sm">Sólo personal médico puede completar esta evaluación. Vas a poder seguir el trámite cuando haya un dictamen.</p>}
      <Datos filas={[["Estado", "Esperando dictamen"], ["Derivado el", derivacion && fechaHora(derivacion.creado)]]} />
    </>}
    {(puede || escrito) && <form ref={ref} noValidate onSubmit={registrar} className="space-y-3">
      {DICTAMEN.map(([campo, etiqueta, , largo, Control]) => <Field key={campo} estable label={etiqueta} error={errores[campo]}>
        <Control required maxLength={largo} value={borrador[campo]} onChange={(evento) => {
          onCambio({ ...borrador, [campo]: evento.target.value });
          setPropios(({ [campo]: _, ...resto }) => resto);
        }} />
      </Field>)}
      <Fallo fallo={fallo} accion="dictaminar" campos={DICTAMEN.map(([c]) => c)} />
      {!puede && <Alerta tono="amber">{YA_NO}</Alerta>}
      <p className="text-sm text-texto-debil">El dictamen favorable vuelve a Auditoría administrativa para seguir.</p>
      <Button type="submit" disabled={ocupado || !puede}>{ocupado ? "Registrando…" : "Registrar dictamen"}</Button>
    </form>}
  </Seccion>;
}

export function RevisionPorArea({ ficha }) {
  return <>
    <Seccion id="reintegro-revision" titulo="Datos del reintegro">
      <Datos filas={[["Prestador", ficha.prestador], ["Factura", factura(ficha.fiscal)], ["CAE", ficha.fiscal.cae],
        ["Fecha de la factura", fechaCalendario(ficha.fecha_factura)],
        ["Importe de la factura", importeARS(ficha.fiscal.importe_fiscal)], ["CBU de destino", terminacionCbu(ficha.fiscal.cbu)]]} />
    </Seccion>
    <Seccion id="reintegro-decisiones" titulo="Qué decidió cada área">
      <ul className="space-y-2 text-sm">
        {resumenPorArea(ficha.historial).map((e) => <li key={e.id}><span className="font-semibold">{e.area_etiqueta}</span> · {textoEvento(e)} <span className="text-texto-debil">{fechaHora(e.creado)}</span></li>)}
        <li><span className="font-semibold">Autorización</span> · Pendiente</li>
      </ul>
    </Seccion>
  </>;
}

const DOCUMENTO = [["tramite", "Trámite"], ["afiliado", "Afiliado"], ["numero_afiliado", "Número de afiliado"], ["documento", "DNI"],
  ["prestador", "Prestador"], ["cuit_emisor", "CUIT del emisor"], ["factura", "Factura"], ["fecha_factura", "Fecha de la factura"],
  ["cae", "CAE"], ["importe", "Importe de la factura"], ["cbu", "CBU de destino"], ["autorizado_por", "Autorizado por"]];

export function DocumentoAutorizacion({ ficha, ruta }) {
  const { numero, creado, datos } = ficha.autorizacion;
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState(null);
  const contenedor = useRef(null);
  async function descargar() {
    if (ocupado) return;
    setOcupado(true); setError(null);
    try { await api.download(`${ruta}autorizacion/`, `${numero}.pdf`, () => Boolean(contenedor.current?.isConnected)); }
    catch (e) { setError(e); }
    finally { setOcupado(false); }
  }
  return <Seccion id="reintegro-autorizacion" titulo="Autorización de reintegro">
    {ficha.estado === "liquidacion" && <Alerta tono="green">Reintegro autorizado. El trámite ya está en Liquidación.</Alerta>}
    <Datos filas={[["Autorización", numero], ["Fecha de autorización", fechaHora(creado)], ...DOCUMENTO.map(([clave, etiqueta]) => [etiqueta, datos[clave]])]} />
    <p className="text-sm text-texto-debil">Este documento autoriza el reintegro. No acredita que el pago se haya hecho.</p>
    {error && <Alerta>{errorFinanciador(error)}</Alerta>}
    <div ref={contenedor}><Button type="button" variant="secondary" disabled={ocupado} onClick={descargar}>{ocupado ? "Descargando…" : "Descargar PDF"}</Button></div>
  </Seccion>;
}

export const LIQUIDACION_VACIA = { importe: "", observacion: "" };

export function Liquidacion({ ficha, borrador, onCambio, fallo, ocupado, onCerrar }) {
  const [propio, setPropio] = useState("");
  const puede = ficha.acciones.includes("cerrar_liquidacion");
  const delServidor = fallo?.accion === "cerrar_liquidacion" ? erroresDeCampo(fallo.error) : {};
  const errores = { ...delServidor, ...(propio && { importe_reconocido: propio }) };
  const ref = useFocoEnError(errores);
  const maximo = ficha.fiscal.importe_fiscal;

  function revisar(e) {
    e.preventDefault();
    const error = errorImporteReconocido(borrador.importe, maximo);
    setPropio(error);
    if (!error) onCerrar({ importe_reconocido: normalizarImporte(borrador.importe), observacion: borrador.observacion.trim() });
  }

  return <Seccion id="reintegro-liquidacion" titulo="Valorización del reintegro">
    <Datos filas={[["Importe de la factura", importeARS(maximo)], ["CBU de destino", terminacionCbu(ficha.fiscal.cbu)]]} />
    {puede || borrador.importe || borrador.observacion ? <form ref={ref} noValidate onSubmit={revisar} className="space-y-3">
      <Field estable label="Importe reconocido" error={errores.importe_reconocido} hint={`Hasta ${importeARS(maximo)} (${importeEditable(maximo)}).`}>
        <Input required inputMode="decimal" autoComplete="off" value={borrador.importe} onChange={(e) => { onCambio({ ...borrador, importe: e.target.value }); setPropio(""); }} />
      </Field>
      <Field estable label="Observación (opcional)" error={errores.observacion}>
        <Textarea maxLength={1000} value={borrador.observacion} onChange={(e) => onCambio({ ...borrador, observacion: e.target.value })} />
      </Field>
      <Fallo fallo={fallo} accion="cerrar_liquidacion" campos={["importe_reconocido", "observacion"]} />
      {!puede && <Alerta tono="amber">{YA_NO}</Alerta>}
      <Button type="submit" disabled={ocupado || !puede}>Cerrar liquidación</Button>
    </form> : <p className="text-sm text-texto-debil">Esperando la valorización de Liquidación.</p>}
  </Seccion>;
}

export function LiquidacionCerrada({ ficha }) {
  const cierre = [...ficha.historial].reverse().find((e) => e.accion === "cerrar_liquidacion");
  return <Seccion id="reintegro-liquidacion" titulo="Liquidación cerrada">
    <Alerta tono="green">Liquidación cerrada. El trámite pasó a Tesorería{cierre && ` el ${fechaHora(cierre.creado)}`}.</Alerta>
    <Datos filas={[["Importe de la factura", importeARS(ficha.fiscal.importe_fiscal)], ["Importe reconocido", importeARS(ficha.importe_reconocido)],
      ["CBU de destino", terminacionCbu(ficha.fiscal.cbu)], ["Observación", ficha.observacion_liquidacion]]} />
    <p className="text-sm text-texto-debil">Después del cierre, los importes quedan sólo para consulta. Cerrar no es pagar.</p>
  </Seccion>;
}
