import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { errorFinanciador } from "@/api/financiadores";
import { Badge, Button, Card, Field, Input, Select, Spinner } from "@/components/ui";
import { fechaHora } from "@/lib/format";

const ESTADOS_CORREO = {
  pendiente: "En cola", procesando: "En proceso", enviado: "Aceptado por el servicio de correo",
  descartado: "Descartado", error: "Error de envío",
};
const MEDIOS = { telefono: "Teléfono", whatsapp: "WhatsApp" };
const fecha = (valor) => valor?.slice(0, 10).split("-").reverse().join("/");

export default function EntregaCompra({ ruta, scope, alCambiar }) {
  const consulta = useQuery({ queryKey: [...scope, "entrega"], queryFn: () => api.get(`${ruta}entrega/`), gcTime: 0 });
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState(null);
  const [fechaPago, setFechaPago] = useState("");
  const [medio, setMedio] = useState("");
  const ficha = consulta.data;
  const entrega = ficha?.entrega;

  async function enviar(accion, datos) {
    if (ocupado) return;
    setOcupado(true);
    setError(null);
    try {
      await api.post(`${ruta}${accion}/`, datos);
      await Promise.all([consulta.refetch(), alCambiar()]);
    } catch (err) {
      setError(err);
    } finally {
      setOcupado(false);
    }
  }

  async function descargar(item) {
    setError(null);
    try { await api.download(`${ruta}entregas/${item.id}/pdf/`, `${item.numero}.pdf`); }
    catch (err) { setError(err); }
  }

  return <section aria-label="Autorización de entrega" className="space-y-4">
    {(error || consulta.error) && <p role="alert" className="rounded-md bg-badge-error-bg p-3 text-badge-error-fg">{errorFinanciador(error || consulta.error)}</p>}
    {consulta.isLoading && <Spinner label="Cargando entrega…" />}
    {ficha && <>
      {ficha.puede_emitir && <Button disabled={ocupado} onClick={() => enviar("emitir-entrega", { orden_id: ficha.orden_id })}>
        Emitir autorización de entrega
      </Button>}
      {!entrega && !ficha.puede_emitir && <p className="text-sm text-texto-debil">Todavía no hay una autorización de entrega vigente.</p>}
      {entrega && <Card className="space-y-3 p-4">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="font-semibold">{entrega.numero}</h3>
          {entrega.vencida ? <Badge tone="error">Vencida</Badge>
            : entrega.retiro_desde ? <Badge tone="green">Retiro habilitado</Badge>
              : <Badge tone="amber">Esperando pago anticipado</Badge>}
        </div>
        <dl className="grid gap-2 sm:grid-cols-2">
          <div><dt>Orden de compra</dt><dd>{entrega.orden_numero}</dd></div>
          <div><dt>Producto</dt><dd>{entrega.producto}</dd></div>
          <div><dt>Lugar de retiro</dt><dd>{entrega.lugar}</dd></div>
          <div><dt>Vigencia hasta</dt><dd>{fecha(entrega.vence)}</dd></div>
          {entrega.retiro_desde && <div><dt>Retiro desde</dt><dd>{fecha(entrega.retiro_desde)}</dd></div>}
          {ficha.fecha_pago && <div><dt>Fecha de pago anticipado</dt><dd>{fecha(ficha.fecha_pago)}</dd></div>}
          {entrega.estado_correo_proveedor && <div><dt>Correo al proveedor</dt><dd>{ESTADOS_CORREO[entrega.estado_correo_proveedor]}</dd></div>}
          {entrega.estado_correo_afiliado && <div><dt>Correo al afiliado</dt><dd>{ESTADOS_CORREO[entrega.estado_correo_afiliado]}</dd></div>}
        </dl>
        <div className="flex flex-wrap gap-2">
          {ficha.puede_descargar && <Button size="sm" variant="secondary" onClick={() => descargar(entrega)}>Descargar autorización</Button>}
          {ficha.puede_renovar && <Button disabled={ocupado} onClick={() => enviar("emitir-entrega", {
            orden_id: ficha.orden_id, anterior_id: entrega.id,
          })}>Renovar autorización de entrega</Button>}
        </div>
      </Card>}
      {ficha.puede_informar_pago && <form className="space-y-2" onSubmit={(e) => {
        e.preventDefault();
        enviar("pago-anticipado", { orden_id: ficha.orden_id, fecha: fechaPago });
      }}>
        <Field label="Fecha del pago anticipado"><Input type="date" required disabled={ocupado} value={fechaPago} onChange={(e) => setFechaPago(e.target.value)} /></Field>
        <Button disabled={!fechaPago || ocupado}>Confirmar pago anticipado</Button>
      </form>}
      {entrega?.tarea_aviso && <Card className="space-y-2 p-4">
        <h3 className="font-semibold">Avisar al afiliado</h3>
        {entrega.tarea_aviso.avisado_en ? <p>Aviso registrado por {entrega.tarea_aviso.avisado_por} · {fechaHora(entrega.tarea_aviso.avisado_en)} · {MEDIOS[entrega.tarea_aviso.medio]}</p>
          : <p>{entrega.vencida ? "Autorización vencida" : "Aviso manual pendiente"}</p>}
        {ficha.puede_avisar && <form className="space-y-2" onSubmit={(e) => {
          e.preventDefault();
          enviar("aviso-entrega", { entrega_id: entrega.id, medio });
        }}>
          <Field label="Medio de contacto"><Select required disabled={ocupado} value={medio} onChange={(e) => setMedio(e.target.value)}>
            <option value="">Seleccioná un medio</option>{Object.entries(MEDIOS).map(([id, nombre]) => <option key={id} value={id}>{nombre}</option>)}
          </Select></Field>
          <Button disabled={!medio || ocupado}>Registrar aviso</Button>
        </form>}
      </Card>}
      {ficha.historial.length > 0 && <Card className="space-y-2 p-4">
        <h3 className="font-semibold">Autorizaciones anteriores</h3>
        <ul className="space-y-2">{ficha.historial.map((item) => <li key={item.id} className="flex flex-wrap items-center gap-2">
          <span>{item.numero} · Cerrada el {fecha(item.cerrada_en)}</span>
          {ficha.puede_descargar && <Button size="sm" variant="secondary" onClick={() => descargar(item)}>PDF {item.numero}</Button>}
        </li>)}</ul>
      </Card>}
    </>}
  </section>;
}
