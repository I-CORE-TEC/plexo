import { useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import { ESTADOS_CARGA, importeARS } from "@/api/finanzas";
import { Button, Checkbox, Field, Input, Modal, Select, Textarea } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { AyudaFinanzas } from "./ControlesFinanzas";
import { CampoAprobado } from "./AprobacionFinanzas";

const CONFIGURAR = "configurar_gastos_esperados";
const TITULOS = {
  gasto: "Registrar gasto", reemplazo: "Reemplazar carga", concepto: "Nuevo concepto de gasto",
  expectativa: "Agregar gasto mensual", indicar: "Indicar estado de carga",
  version: "Modificar configuración de gastos mensuales",
  aprobar: "Aprobar gasto", rechazar: "Rechazar gasto", ajuste: "Ajustar gasto aprobado",
};

export default function FormularioGasto({ tipo, fila, mes, institucion, permisos, areas, conceptos, onClose }) {
  const qc = useQueryClient();
  const toast = useToast();
  const guardandoRef = useRef(false);
  // Una clave por apertura del formulario: un reintento del mismo alta no duplica el gasto.
  const claveReintento = useRef(crypto.randomUUID());
  const [guardando, setGuardando] = useState(false);
  const [error, setError] = useState("");
  const [incierto, setIncierto] = useState(false);
  const [eleccionAprobado, setEleccionAprobado] = useState(true);
  const [datos, setDatos] = useState({
    area: fila ? (fila.area == null ? "null" : String(fila.area)) : "null",
    concepto: fila?.concepto ? String(fila.concepto) : "",
    importe: tipo === "reemplazo" ? fila.importe : "",
    monto_referencia: fila?.monto_referencia ?? "",
    mes: tipo === "version" ? "" : mes,
    hasta: tipo === "version" ? (fila.vigente_hasta?.slice(0, 7) || "") : "",
    codigo: "", nombre: "", sensible: false, motivo: "", comprobante: "",
    estado: fila?.estado_carga || "falta_cargar",
  });
  const set = (campo, valor) => setDatos((d) => ({ ...d, [campo]: valor }));
  const esCarga = ["gasto", "reemplazo"].includes(tipo);
  const configuraAmbito = esCarga || tipo === "expectativa";
  const esExpectativa = ["expectativa", "version"].includes(tipo);
  const accion = esCarga ? "registrar_gastos" : CONFIGURAR;
  const area = datos.area === "null" ? null : Number(datos.area);
  const concepto = conceptos.find((c) => String(c.id) === datos.concepto);
  const puedeAprobar = !permisos.isFetching && (tipo === "ajuste"
    ? permisos.permite("aprobar_gastos", fila.area, fila.sensible)
    : datos.area !== "" && Boolean(concepto) && permisos.permite("aprobar_gastos", area, concepto.sensible));
  const aprobado = puedeAprobar && eleccionAprobado;
  const close = () => { if (!guardandoRef.current) onClose(); };

  async function guardar(e) {
    e.preventDefault();
    if (guardandoRef.current || incierto) return;
    setError("");
    if (configuraAmbito && (!concepto || datos.area === "" || !permisos.permite(accion, area, concepto.sensible))) {
      setError("Elegí un concepto y un área habilitados por tus permisos.");
      return;
    }
    if (tipo === "version" && !permisos.permite(CONFIGURAR, fila.area, fila.sensible)) {
      setError("No tenés permiso para modificar este gasto mensual.");
      return;
    }
    if (esExpectativa && datos.hasta && datos.hasta <= datos.mes) {
      setError("El fin exclusivo debe ser posterior al mes de inicio.");
      return;
    }
    if (tipo === "version" && !datos.motivo.trim()) {
      setError("Explicá el motivo del cambio de vigencia.");
      return;
    }
    guardandoRef.current = true;
    setGuardando(true);
    try {
      let resultado;
      if (esCarga) resultado = await api.post("/gastos/", {
        institucion: institucion.id, concepto: concepto.id, area,
        importe: datos.importe.replace(",", "."), periodo_economico: `${datos.mes}-01`, aprobado,
        clave_reintento: claveReintento.current, referencia_documento: datos.comprobante.trim(),
        ...(tipo === "reemplazo" ? { reemplaza: fila.id } : {}),
      });
      if (tipo === "concepto") await api.post("/conceptos-gasto/", {
        institucion: institucion.id, nombre: datos.nombre, sensible: datos.sensible,
        ...(datos.codigo.trim() ? { codigo: datos.codigo.trim() } : {}),
      });
      if (esExpectativa) await api.post("/expectativas-gasto/", {
        institucion: institucion.id, concepto: tipo === "version" ? fila.concepto : concepto.id,
        area: tipo === "version" ? fila.area : area, vigente_desde: `${datos.mes}-01`,
        vigente_hasta: datos.hasta ? `${datos.hasta}-01` : null,
        monto_referencia: datos.monto_referencia === "" ? null : String(datos.monto_referencia).replace(",", "."),
        ...(tipo === "version" ? { reemplaza: fila.id, motivo_correccion: datos.motivo.trim() } : {}),
      });
      if (tipo === "indicar") await api.post(`/expectativas-gasto/${fila.id}/indicar/`, {
        periodo_economico: `${mes}-01`, estado: datos.estado,
      });
      if (tipo === "aprobar") await api.post(`/gastos/${fila.id}/aprobar/`, {});
      if (tipo === "rechazar") await api.post(`/gastos/${fila.id}/rechazar/`, { motivo: datos.motivo });
      if (tipo === "ajuste") await api.post("/ajustes-gasto/", {
        gasto: fila.id, importe: datos.importe.replace(",", "."), motivo: datos.motivo, aprobado,
      });
      await qc.invalidateQueries({ queryKey: ["finanzas"] });
      toast.ok(esCarga ? `Gasto #${resultado.id} registrado: ${resultado.estado === "aprobado" ? "aprobado" : "pendiente de aprobación"}.` : "Operación registrada.");
      if (esCarga) for (const aviso of resultado.advertencias || []) toast.info(aviso);
      onClose();
    } catch (err) {
      const mensajes = typeof err.data === "object" ? Object.values(err.data || {}).flat().join(" · ") : err.message;
      const sinConfirmacion = !err.status || err.status >= 500;
      setIncierto(sinConfirmacion);
      setError(sinConfirmacion ? "No se pudo confirmar si la operación quedó registrada. Cerrá y actualizá los registros antes de volver a cargarla." : mensajes);
    } finally {
      guardandoRef.current = false;
      setGuardando(false);
    }
  }

  return <Modal title={TITULOS[tipo]} onClose={close} width={540}>
    <form onSubmit={guardar} className="space-y-4">
      <p className="text-md text-texto-debil">{institucion.nombre} · {tipo === "version" ? "Cambio de vigencia" : `Período ${configuraAmbito ? datos.mes : mes}`}</p>
      {fila && <div className="rounded-md border border-borde bg-superficie-2 p-3 text-md">
        <strong>{fila.concepto_nombre}</strong><br />{fila.area_nombre || "Institucional — sin área asignada"}
        {fila.importe != null && <div className="mt-1 font-mono">Original: {importeARS(fila.importe)}</div>}
      </div>}
      <fieldset disabled={guardando} className="space-y-4">
        {tipo === "concepto" && <>
          <Field label="Nombre"><Input required maxLength={160} value={datos.nombre} onChange={(e) => set("nombre", e.target.value)} /></Field>
          <details className="rounded-md border border-borde p-3">
            <summary className="cursor-pointer font-medium">Opciones avanzadas</summary>
            <div className="mt-3"><Field label="Código de referencia (opcional)" ayuda="Se genera automáticamente si lo dejás vacío. Usá uno propio sólo si necesitás identificarlo con un código existente."><Input maxLength={60} value={datos.codigo} onChange={(e) => set("codigo", e.target.value)} /></Field></div>
          </details>
          {permisos.permite(CONFIGURAR, null, true) && <Checkbox label="Concepto sensible" checked={datos.sensible} onChange={(e) => set("sensible", e.target.checked)} />}
        </>}
        {configuraAmbito && <>
          <Field label="Área del gasto"><Select required value={datos.area} onChange={(e) => { set("area", e.target.value); set("concepto", ""); }}>
            {permisos.permite(accion, null) && <option value="null">Institucional — sin área asignada</option>}
            {areas.filter((a) => permisos.permite(accion, a.id)).map((a) => <option key={a.id} value={a.id}>{a.nombre}</option>)}
          </Select></Field>
          <Field label="Concepto" ayuda="Catálogo compartido de esta institución, no un catálogo propio del área."><Select required value={datos.concepto} onChange={(e) => set("concepto", e.target.value)}>
            <option value="">Elegí un concepto</option>
            {conceptos.filter((c) => c.activo && datos.area !== "" && permisos.permite(accion, area, c.sensible)).map((c) => <option key={c.id} value={c.id}>{c.nombre}{c.sensible ? " · Sensible" : ""}</option>)}
          </Select></Field>
          <Field label={esCarga ? "Período económico" : "Vigente desde"}><Input type="month" required value={datos.mes} onChange={(e) => set("mes", e.target.value)} /></Field>
        </>}
        {tipo === "version" && <Field label="Aplicar el cambio desde"><Input type="month" required min={fila.vigente_desde.slice(0, 7)} value={datos.mes} onChange={(e) => set("mes", e.target.value)} /></Field>}
        {esExpectativa && <Field label="Vigente hasta (opcional)" ayuda="Fin exclusivo: ese mes ya no se incluye. Vacío significa sin fin declarado.">
          <Input type="month" value={datos.hasta} onChange={(e) => set("hasta", e.target.value)} />
        </Field>}
        {esExpectativa && <Field label="Monto de referencia mensual en ARS (opcional)" ayuda="Se compara con lo aprobado. Alcanzarlo no declara la carga completa ni aprueba gastos."><Input inputMode="decimal" pattern="[0-9]+([.,][0-9]{1,2})?" value={datos.monto_referencia} onChange={(e) => set("monto_referencia", e.target.value)} /></Field>}
        {(esCarga || tipo === "ajuste") && <Field label={tipo === "ajuste" ? "Ajuste en ARS (positivo o negativo)" : "Importe en ARS"} ayuda="Hasta dos decimales, sin separador de miles.">
          <Input required inputMode="decimal" pattern={tipo === "ajuste" ? "-?[0-9]+([.,][0-9]{1,2})?" : "[0-9]+([.,][0-9]{1,2})?"} value={datos.importe} onChange={(e) => set("importe", e.target.value)} />
        </Field>}
        {esCarga && <Field label="Comprobante (opcional)" ayuda="Número o referencia del comprobante de origen. No se valida fiscalmente; si ya existe en otro gasto, te avisamos sin bloquear."><Input maxLength={120} value={datos.comprobante} onChange={(e) => set("comprobante", e.target.value)} /></Field>}
        {["rechazar", "ajuste", "version"].includes(tipo) && <Field label="Motivo"><Textarea required maxLength={255} value={datos.motivo} onChange={(e) => set("motivo", e.target.value)} /></Field>}
        {tipo === "indicar" && <Field label="Estado de carga"><Select value={datos.estado} onChange={(e) => set("estado", e.target.value)}>
          {Object.entries(ESTADOS_CARGA).map(([key, value]) => <option key={key} value={key}>{value.label}</option>)}
        </Select></Field>}
      </fieldset>
      {(esCarga || tipo === "ajuste") && <CampoAprobado puedeAprobar={puedeAprobar} aprobado={aprobado} onChange={setEleccionAprobado} disabled={guardando || incierto} />}
      {esCarga && datos.area !== "" && <AyudaFinanzas titulo="Qué registra este gasto"><p>Registrar un gasto no registra un pago ni asigna costos a pacientes. Su aprobación se decide con el campo Aprobado.</p></AyudaFinanzas>}
      {tipo === "indicar" && <AyudaFinanzas titulo="Qué significa el estado de carga"><p>La indicación describe si el área terminó de informar los gastos de este concepto y mes. Los gastos pendientes conservan su aprobación separada. No verifica las atenciones ni habilita un reparto.</p></AyudaFinanzas>}
      {esExpectativa && <AyudaFinanzas titulo="Cómo funcionan los gastos mensuales"><p>La configuración indica qué concepto debe informar el área cada mes. Permite detectar un gasto olvidado aunque todavía no se haya registrado. No genera gastos, cuentas ni pagos automáticamente. No necesitás configurarlo nuevamente cada mes.</p>{tipo === "version" && <p>Conserva concepto y área. Desde el inicio elegido se usará esta configuración; los meses anteriores y su historial no se borran. Si elegís el mismo inicio original, debés conservar su fin. No copia indicaciones de carga ni crea gastos o pagos.</p>}</AyudaFinanzas>}
      {tipo === "aprobar" && <div className="flex items-center gap-2"><p className="text-md text-texto-suave">El gasto quedará aprobado.</p><AyudaFinanzas titulo="Después de aprobar"><p>Su importe original se conserva. Las correcciones posteriores se registran mediante ajustes.</p></AyudaFinanzas></div>}
      {error && <p role="alert" className="text-md text-danger">{error}</p>}
      <div className="flex justify-end gap-2 border-t border-division pt-4">
        <Button type="button" variant="ghost" disabled={guardando} onClick={close}>Cancelar</Button>
        <Button type="submit" disabled={guardando || incierto}>{guardando ? "Guardando…" : "Confirmar"}</Button>
      </div>
    </form>
  </Modal>;
}
