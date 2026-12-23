// Formularios de confirmación. Lo escrito vive acá mientras el diálogo siga
// abierto: un error o un conflicto no lo borra.
import { useState } from "react";

import { Button, Checkbox, Field, Modal, Select, Textarea } from "@/components/ui";
import { Alerta, Fallo, useFocoEnError, YA_NO } from "./comunes";
import { DOCUMENTOS_PEDIBLES, erroresDeCampo } from "./reintegros";

const SIN_SALUD = "El motivo lo leen el afiliado y las demás áreas: no escribas diagnósticos ni datos de salud.";

function textos(accion, estado) {
  if (accion === "derivar") return { titulo: "Derivar trámite", motivo: "Motivo de la derivación", falta: "Escribí el motivo para poder derivar.", confirmar: "Derivar" };
  if (accion === "devolver") return { titulo: "Devolver a Auditoría administrativa", motivo: "Motivo", falta: "Escribí el motivo para poder devolver.", confirmar: "Devolver" };
  if (accion === "pedir_documentacion") return { titulo: "Pedir documentación", motivo: "Motivo", ayuda: "El afiliado va a leer este texto.", falta: "Escribí el motivo para enviar el pedido.", confirmar: "Enviar pedido" };
  const mesa = estado === "mesa";
  return {
    titulo: mesa ? "Rechazar solicitud" : "Rechazar trámite",
    intro: mesa ? "El afiliado va a recibir el motivo que escribas. Por ejemplo, que la factura no se lee." : "El trámite vuelve a Mesa de Entradas y se avisa al afiliado.",
    motivo: "Motivo del rechazo", ayuda: "Lo leen Mesa de Entradas y el afiliado.", falta: "Escribí el motivo para poder rechazar.", confirmar: "Confirmar rechazo",
  };
}

export function ModalMotivo({ accion, ficha, fallo, ocupado, ejecutar, onClose }) {
  const [t] = useState(() => textos(accion, ficha.estado));
  const [medico] = useState(() => ficha.estado === "medica");
  const [motivo, setMotivo] = useState("");
  const [documentos, setDocumentos] = useState([]);
  const [destino, setDestino] = useState("medica");
  const [propios, setPropios] = useState({});
  const errores = { ...(fallo?.accion === accion ? erroresDeCampo(fallo.error) : {}), ...propios };
  const ref = useFocoEnError(errores);
  const disponible = ficha.acciones.includes(accion);
  const marcar = (clave, si) => setDocumentos((previos) => si ? [...previos, clave] : previos.filter((c) => c !== clave));

  async function enviar(e) {
    e.preventDefault();
    const faltan = {
      ...(!motivo.trim() && { motivo: t.falta }),
      ...(accion === "pedir_documentacion" && !documentos.length && { documentos: "Elegí al menos un documento." }),
    };
    setPropios(faltan);
    if (Object.keys(faltan).length) return;
    const campos = {
      motivo: motivo.trim(),
      ...(accion === "pedir_documentacion" && { documentos: [...documentos].sort() }),
      ...(accion === "derivar" && { destino }),
    };
    if (await ejecutar(accion, campos)) onClose();
  }

  return <Modal title={t.titulo} onClose={ocupado ? undefined : onClose} width={560}>
    <form ref={ref} noValidate onSubmit={enviar} className="space-y-4">
      {t.intro && <p className="text-sm text-texto-suave">{t.intro}</p>}
      {accion === "derivar" && <Field label="Destino"><Select value={destino} onChange={(e) => setDestino(e.target.value)}>
        <option value="medica">Auditoría médica</option><option value="gerencia">Gerencia</option>
      </Select></Field>}
      {accion === "pedir_documentacion" && <fieldset className="space-y-2" aria-describedby={errores.documentos ? "pedir-documentos-error" : undefined}>
        <legend className="mb-1.5 font-semibold text-texto-suave">Qué documento falta</legend>
        {Object.entries(DOCUMENTOS_PEDIBLES).map(([clave, nombre]) => <Checkbox key={clave} label={nombre}
          aria-invalid={errores.documentos ? true : undefined} checked={documentos.includes(clave)} onChange={(e) => marcar(clave, e.target.checked)} />)}
        {errores.documentos && <p id="pedir-documentos-error" className="text-sm text-badge-error-fg">{errores.documentos}</p>}
      </fieldset>}
      {medico && accion !== "derivar" && <Alerta tono="amber">{SIN_SALUD}</Alerta>}
      {accion === "pedir_documentacion" && ["autorizar", "liquidacion"].includes(ficha.estado) && documentos.some((c) => c === "factura" || c === "cbu")
        && <Alerta tono="amber">Cuando el afiliado responda, el trámite vuelve a Auditoría administrativa y hay que autorizarlo otra vez.</Alerta>}
      <Field estable label={t.motivo} hint={t.ayuda} error={errores.motivo}>
        <Textarea required maxLength={1000} value={motivo} onChange={(e) => setMotivo(e.target.value)} />
      </Field>
      <Fallo fallo={fallo} accion={accion} campos={["motivo", "documentos"]} />
      {!disponible && <Alerta tono="amber">{YA_NO}</Alerta>}
      <div className="flex flex-wrap justify-end gap-2">
        <Button type="button" variant="ghost" disabled={ocupado} onClick={onClose}>Cancelar</Button>
        <Button type="submit" variant={accion === "rechazar" ? "danger" : "primary"} disabled={ocupado || !disponible}>{ocupado ? "Enviando…" : t.confirmar}</Button>
      </div>
    </form>
  </Modal>;
}

export function ModalConfirmar({ titulo, confirmar, ocupado, onConfirmar, onClose, children }) {
  return <Modal title={titulo} onClose={ocupado ? undefined : onClose}>
    <div className="space-y-4 text-sm">
      {children}
      <div className="flex flex-wrap justify-end gap-2">
        <Button type="button" variant="ghost" disabled={ocupado} onClick={onClose}>Cancelar</Button>
        <Button type="button" disabled={ocupado} onClick={onConfirmar}>{ocupado ? "Enviando…" : confirmar}</Button>
      </div>
    </div>
  </Modal>;
}
