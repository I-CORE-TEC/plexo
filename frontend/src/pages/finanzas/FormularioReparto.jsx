import { useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/api/client";
import { importeCentavos } from "@/api/finanzas";
import { query } from "@/api/queries";
import { Button, Field, Modal, Select, Input } from "@/components/ui";
import { useToast } from "@/components/ui/toast";
import { AyudaFinanzas } from "./ControlesFinanzas";

const ACCION = "configurar_repartos";

export default function FormularioReparto({ tipo, fila, mes, institucion, permisos, areas, conceptos, onClose }) {
  const qc = useQueryClient();
  const toast = useToast();
  const enCurso = useRef(false);
  const esCobertura = tipo === "cobertura-reparto";
  const esCorreccion = Boolean(fila);
  const [area, setArea] = useState(fila?.area == null ? "null" : String(fila.area));
  const [concepto, setConcepto] = useState(fila?.concepto ? String(fila.concepto) : "");
  const [desde, setDesde] = useState(fila?.vigente_desde?.slice(0, 7) || mes);
  const [motivo, setMotivo] = useState("");
  const [baseReparto, setBaseReparto] = useState(fila?.base || "actividad");
  const [confirmacionOperativa, setConfirmacionOperativa] = useState(false);
  const [error, setError] = useState("");
  const [advertencias, setAdvertencias] = useState([]);
  const [guardando, setGuardando] = useState(false);
  const areasPermitidas = areas.filter((item) => permisos.permite(ACCION, item.id));
  const areaElegida = areas.find((item) => String(item.id) === area);
  const conceptoElegido = conceptos.find((item) => String(item.id) === concepto);
  const datosCompletos = Boolean(area && desde && (esCobertura || conceptoElegido));
  const puedeVerImportes = permisos.permite("ver_gastos", Number(area), conceptoElegido?.sensible);
  const verificacion = useQuery({
    queryKey: ["finanzas", permisos.usuarioId, institucion.id, "verificacion-reparto", area, concepto, desde, puedeVerImportes],
    queryFn: () => api.get(`/coberturas-actividad/verificacion/${query({
      institucion: institucion.id,
      area,
      periodo_economico: `${desde}-01`,
      concepto: esCobertura ? undefined : concepto,
      incluir_importes: puedeVerImportes,
    })}`),
    enabled: datosCompletos,
    staleTime: 0,
    gcTime: 0,
  });
  const horasSinArea = !esCobertura && baseReparto === "horas_internacion" && area === "null";
  const puedeGuardar = datosCompletos
    && !horasSinArea
    && permisos.permite(ACCION, Number(area), conceptoElegido?.sensible)
    && verificacion.data?.integridad_tecnica
    && !verificacion.error
    && (!esCobertura || confirmacionOperativa)
    && (!esCorreccion || motivo.trim());

  async function guardar(e) {
    e.preventDefault();
    if (!puedeGuardar || enCurso.current) return;
    enCurso.current = true;
    setGuardando(true);
    setError("");
    try {
      const base = {
        institucion: institucion.id,
      area: area === "null" ? null : Number(area),
        vigente_desde: `${desde}-01`,
        ...(esCorreccion ? {
          reemplaza: fila.id,
          motivo_correccion: motivo.trim(),
          ...(fila.vigente_desde?.slice(0, 7) === desde
            ? { vigente_hasta: fila.vigente_hasta }
            : {}),
        } : {}),
      };
      const creado = await api.post(esCobertura ? "/coberturas-actividad/" : "/reglas-reparto/", {
        ...base,
        ...(esCobertura
          ? { confirmacion_operativa: confirmacionOperativa }
          : { concepto: Number(concepto), base: baseReparto }),
      });
      await qc.invalidateQueries({ queryKey: ["finanzas"] });
      toast.ok(esCobertura ? "Actividad verificada para repartir." : "Regla de reparto registrada.");
      // La regla ya está guardada: si hay un posible doble conteo, se muestra
      // antes de cerrar para que quien configura lo revise (no bloquea).
      if (creado?.advertencias?.length) { setAdvertencias(creado.advertencias); return; }
      onClose();
    } catch (err) {
      setError(typeof err.data === "object"
        ? Object.values(err.data || {}).flat().join(" · ")
        : (err.message || "No se pudo registrar la configuración."));
    } finally {
      enCurso.current = false;
      setGuardando(false);
    }
  }

  const resumen = verificacion.error ? null : verificacion.data;
  const estadoTitulo = !resumen?.integridad_tecnica
    ? "Actividad incompleta"
    : resumen?.cobertura_operativa_confirmada
      ? "Actividad verificada"
      : "Integridad técnica verificada";

  if (advertencias.length) return <Modal title="Regla registrada: revisá un posible doble conteo" onClose={onClose} width={640}
    footer={<Button onClick={onClose}>Entendido</Button>}>
    <div role="status" className="space-y-3 text-md">
      <p>La regla se guardó. Detectamos que el concepto podría representar el mismo recurso que un costo directo ya configurado:</p>
      <ul className="list-disc space-y-2 pl-5">{advertencias.map((item) => <li key={item.componente}>{item.mensaje}</li>)}</ul>
      <p className="text-sm text-texto-debil">Es un aviso por coincidencia de código o nombre; no bloquea ni cambia el reparto.</p>
    </div>
  </Modal>;

  return <Modal title={esCorreccion
    ? `Corregir ${esCobertura ? "cobertura" : "regla"}`
    : esCobertura ? "Habilitar actividad para reparto" : "Agregar regla de reparto"}
  onClose={() => { if (!enCurso.current) onClose(); }} width={640}>
    <form onSubmit={guardar} className="space-y-4">
      <AyudaFinanzas titulo={esCobertura ? "Cómo verificar la actividad" : "Cómo funciona la regla"}><p>{esCobertura
        ? "Primero comprobamos los registros del sistema. Después confirmás desde qué mes el área carga aquí toda su actividad."
        : "Elegí qué concepto se distribuye entre las atenciones completadas del área. Antes de confirmar verás cantidades y, si tu permiso lo incluye, importes."}</p><p>El control técnico comprueba que cada atención completada tenga su registro financiero correcto. La confirmación del área indica que no quedan atenciones registradas sólo en papel u otro sistema.</p></AyudaFinanzas>
      <Field label="Área"><Select required value={area} disabled={esCorreccion} onChange={(e) => setArea(e.target.value)}>
        <option value="null">Institucional — sin área asignada</option>
        {areasPermitidas.map((item) => <option key={item.id} value={item.id}>{item.nombre}</option>)}
      </Select></Field>
      {!esCobertura && <Field label="Concepto de gasto"><Select required value={concepto} disabled={esCorreccion} onChange={(e) => setConcepto(e.target.value)}>
        <option value="">Elegí un concepto</option>
        {conceptos.filter((item) => item.activo && permisos.permite(ACCION, Number(area), item.sensible)).map((item) => <option key={item.id} value={item.id}>{item.nombre}{item.sensible ? " · Sensible" : ""}</option>)}
      </Select></Field>}
      {!esCobertura && <Field label="Repartir según">
        <Select value={baseReparto} onChange={(e) => setBaseReparto(e.target.value)}>
          <option value="actividad">Cantidad de atenciones</option>
          <option value="horas_internacion">Horas de internación</option>
        </Select>
        <p className="mt-1 text-sm text-texto-debil">{baseReparto === "horas_internacion"
          ? "Cada caso recibe una parte proporcional a las horas que estuvo internado en el área durante el mes. Si un caso no tiene una atención a la que atribuirla, su parte queda sin distribuir y se explica el motivo."
          : "El gasto se divide en partes iguales entre las atenciones completadas del área en el mes."}</p>
        {horasSinArea && <p role="alert" className="mt-1 text-sm text-danger">El reparto por horas de internación requiere elegir un área.</p>}
      </Field>}
      <Field label="Desde el mes"><Input type="month" required value={desde} onChange={(e) => setDesde(e.target.value)} /></Field>

      {verificacion.isLoading && <p className="text-sm text-texto-debil">Verificando actividad y totales…</p>}
      {verificacion.error && <p role="alert" className="text-md text-danger">No se pudo verificar la actividad. No se habilitará el reparto.</p>}
      {resumen && <section className={`rounded-lg border p-4 ${resumen.integridad_tecnica ? "border-badge-green-fg/40 bg-badge-green-bg" : "border-danger/40 bg-badge-error-bg"}`}>
        <h3 className="font-semibold">{estadoTitulo}</h3>
        <p className="mt-1 text-sm text-texto-debil">
          Control de registros: {resumen.atenciones_contrastables} atenciones completadas, {resumen.atenciones_registradas} registros financieros, diferencia {resumen.diferencias}.
        </p>
        <dl className="mt-3 grid gap-2 sm:grid-cols-3">
          <div><dt className="text-sm text-texto-debil">Total de atenciones</dt><dd className="font-semibold tabular-nums">{resumen.atenciones_registradas}</dd></div>
          {puedeVerImportes && resumen.incluye_importes !== false && <>
            <div><dt className="text-sm text-texto-debil">Importe aprobado visible</dt><dd className="font-semibold whitespace-nowrap">{importeCentavos(resumen.importe_total_centavos)}</dd></div>
            <div><dt className="text-sm text-texto-debil">Estimado por atención</dt><dd className="font-semibold whitespace-nowrap">{resumen.importe_estimado_por_atencion_centavos == null ? "Sin actividad" : importeCentavos(resumen.importe_estimado_por_atencion_centavos)}</dd></div>
          </>}
        </dl>
        {(!puedeVerImportes || resumen.incluye_importes === false) && <p className="mt-3 text-sm text-texto-debil">Podés configurar el reparto sin consultar importes. Tu permiso no incluye la lectura de gastos.</p>}
        {!resumen.integridad_tecnica && <p className="mt-3 text-sm text-danger">Hay {resumen.diferencias} diferencia(s). El reparto quedará pendiente hasta corregirlas.</p>}
        {resumen.integridad_tecnica && !resumen.cobertura_operativa_confirmada && !esCobertura && <p className="mt-3 text-sm text-texto-debil">La regla puede registrarse, pero el importe no se repartirá hasta confirmar la cobertura operativa del área.</p>}
      </section>}

      {esCobertura && resumen?.integridad_tecnica && <label className="flex items-start gap-3 rounded-lg border border-division p-3 text-sm">
        <input type="checkbox" className="mt-1" checked={confirmacionOperativa} onChange={(e) => setConfirmacionOperativa(e.target.checked)} />
        <span>Confirmo que desde {desde || "el mes elegido"} {areaElegida?.nombre || "el área"} registra todas sus atenciones en este sistema. Esta confirmación es distinta del control técnico mostrado arriba.</span>
      </label>}
      {esCorreccion && <Field label="Motivo de la corrección"><Input required value={motivo} onChange={(e) => setMotivo(e.target.value)} placeholder="Explicá brevemente por qué cambia" /></Field>}
      <AyudaFinanzas titulo="Qué cambia al confirmar"><p>Esta configuración distribuye costos internos. No crea cargos, pagos ni tareas para el personal clínico.</p></AyudaFinanzas>
      {error && <p role="alert" className="text-md text-danger">{error}</p>}
      <div className="flex justify-end gap-2">
        <Button type="button" variant="ghost" disabled={guardando} onClick={onClose}>Cancelar</Button>
        <Button type="submit" disabled={!puedeGuardar || guardando}>{guardando
          ? "Guardando…"
          : esCobertura ? "Verificar y habilitar" : "Registrar regla"}</Button>
      </div>
    </form>
  </Modal>;
}
