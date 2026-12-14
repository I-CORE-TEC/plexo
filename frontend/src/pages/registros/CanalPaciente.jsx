import { useState } from "react";

import { api } from "@/api/client";
import { useAccion, useLista } from "@/api/queries";
import { Badge, Button, Card, Field, Input, Modal, Textarea } from "@/components/ui";
import { EstadoError } from "@/components/ui/estados";
import { useToast } from "@/components/ui/toast";
import { fechaHora } from "@/lib/format";

export const ALCANCES = { turnos: "Turnos", llamados: "Llamados", resultados: "Resultados" };
const MODOS = { escrito: "Escrito", verbal: "Verbal", digital: "Digital" };
const TIPOS = { celular: "Celular", correo: "Correo" };
const MOTIVO_NN = "Paciente sin documento (NN): no puede tener contacto verificado ni consentimiento de comunicaciones hasta que se identifique.";

/** Texto de un error DRF: `{campo: [msg]}` o `{detail}`. */
export function textoError(e, campo) {
  const d = e?.data;
  if (campo && d?.[campo]) return [].concat(d[campo]).join(" ");
  if (d?.detail) return String(d.detail);
  return "";
}

/** Registra el consentimiento de comunicaciones (alta o revocación). */
export function registrarComunicaciones({ ciudadanoId, otorgado, modo, alcance = [], observaciones = "" }) {
  return api.post("/consentimientos-comunicaciones/", {
    ciudadano: Number(ciudadanoId), otorgado, modo, alcance: otorgado ? alcance : [], observaciones: observaciones.trim(),
  });
}

/** Casillas de alcance, todas marcadas de entrada: el paciente desmarca. */
export function AlcanceChecks({ alcance, onChange, disabled }) {
  const alternar = (k) => onChange(alcance.includes(k) ? alcance.filter((x) => x !== k) : [...alcance, k]);
  return (
    <fieldset disabled={disabled}>
      <legend className="mb-2 text-sm font-semibold text-texto-suave">Alcance *</legend>
      <div className="flex flex-wrap gap-3">
        {Object.entries(ALCANCES).map(([k, et]) => (
          <label key={k} className="flex cursor-pointer items-center gap-2 text-sm text-texto-suave">
            <input type="checkbox" checked={alcance.includes(k)} onChange={() => alternar(k)} className="accent-accent" />
            {et}
          </label>
        ))}
      </div>
      {!alcance.length && <p role="alert" className="mt-1.5 text-sm text-badge-error-fg">Elegí al menos un alcance: sin alcance no hay consentimiento válido.</p>}
    </fieldset>
  );
}

function Alcances({ alcance }) {
  return <span className="inline-flex flex-wrap gap-1">{(alcance || []).map((a) => <Badge key={a} tone="blue">{ALCANCES[a] || a}</Badge>)}</span>;
}

function Confirmar({ titulo, children, etiqueta, pendiente, error, onClose, onConfirmar, deshabilitado }) {
  return (
    <Modal title={titulo} onClose={onClose} footer={<>
      <Button variant="secondary" onClick={onClose}>Cancelar</Button>
      <Button disabled={pendiente || deshabilitado} onClick={onConfirmar}>{pendiente ? "Guardando..." : etiqueta}</Button>
    </>}>
      <div className="flex flex-col gap-3 text-sm text-texto-medio">
        {children}
        {error && <p role="alert" className="text-badge-error-fg">{error}</p>}
      </div>
    </Modal>
  );
}

function ContactoFila({ c, nn, accionando, onAccion }) {
  return (
    <li className="flex flex-col gap-1.5 border-b border-division py-2.5 last:border-0">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="text-texto-debil">{TIPOS[c.tipo] || c.tipo}</span>
        <span className="font-semibold text-texto-suave">{c.valor}</span>
        {c.preferido && c.activo && <Badge tone="blue">Preferido</Badge>}
        <Badge tone={c.verificado ? "green" : "amber"}>
          {c.verificado ? `Verificado${c.verificado_via ? ` (${c.verificado_via})` : ""}` : "Sin verificar"}
        </Badge>
      </div>
      {c.verificado && c.verificado_at && (
        <div className="text-xs text-texto-debil">{fechaHora(c.verificado_at)}{c.verificado_por_nombre ? ` - ${c.verificado_por_nombre}` : ""}</div>
      )}
      {c.activo && (
        <div className="flex flex-wrap gap-2">
          {!c.verificado && <Button variant="secondary" className="text-xs" disabled={nn || accionando}
            aria-label={`Verificar en mostrador ${c.valor}`} onClick={() => onAccion("verificar", c)}>Verificar en mostrador</Button>}
          {!c.preferido && <Button variant="secondary" className="text-xs" disabled={accionando}
            aria-label={`Marcar preferido ${c.valor}`} onClick={() => onAccion("preferido", c)}>Marcar preferido</Button>}
          <Button variant="secondary" className="text-xs" disabled={accionando}
            aria-label={`Desactivar ${c.valor}`} onClick={() => onAccion("desactivar", c)}>Desactivar</Button>
        </div>
      )}
    </li>
  );
}

export function ContactosCard({ ciudadanoId, documento }) {
  const toast = useToast();
  const nn = !documento;
  const q = useLista("contactos-ciudadano", { ciudadano: ciudadanoId, pageSize: 50 });
  const [agregando, setAgregando] = useState(false);
  const [confirmando, setConfirmando] = useState(null);
  const [inactivos, setInactivos] = useState(false);
  const [errorAccion, setErrorAccion] = useState("");

  const patch = useAccion(({ c, cuerpo }) => api.patch(`/contactos-ciudadano/${c.id}/`, cuerpo), {
    invalida: ["lista", "detalle"],
    onSuccess: () => { setConfirmando(null); toast.ok("Contacto actualizado."); },
    onError: (e) => { setErrorAccion(textoError(e) || "No se pudo actualizar el contacto."); },
  });
  const verificar = useAccion((c) => api.post(`/contactos-ciudadano/${c.id}/verificar/`, { via: "mostrador" }), {
    invalida: ["lista", "detalle"],
    onSuccess: () => { setConfirmando(null); toast.ok("Contacto verificado en mostrador."); },
    onError: (e) => { setErrorAccion(textoError(e) || "No se pudo verificar el contacto."); },
  });

  const activos = q.filas.filter((c) => c.activo);
  const historicos = q.filas.filter((c) => !c.activo);

  function onAccion(tipo, c) {
    setErrorAccion("");
    if (tipo === "preferido") return patch.mutate({ c, cuerpo: { preferido: true } });
    setConfirmando({ tipo, c });
  }

  return (
    <Card className="p-[18px]">
      <h2 className="mb-3 text-xs font-bold uppercase tracking-wider text-texto-debil">Contactos</h2>
      {nn && <p className="mb-2 text-sm text-texto-debil">{MOTIVO_NN}</p>}
      {q.isLoading ? <div className="text-sm text-texto-debil">Buscando contactos...</div>
        : q.error ? <EstadoError error={q.error} onReintentar={q.refetch} />
        : !activos.length ? <div className="text-sm text-texto-debil">Sin contactos activos.</div>
        : <ul>{activos.map((c) => <ContactoFila key={c.id} c={c} nn={nn} accionando={patch.isPending || verificar.isPending} onAccion={onAccion} />)}</ul>}

      {historicos.length > 0 && <>
        <button onClick={() => setInactivos((v) => !v)} aria-expanded={inactivos} className="mt-2 text-sm font-semibold text-accent hover:underline">
          {inactivos ? "Ocultar contactos inactivos" : `Ver contactos inactivos (${historicos.length})`}
        </button>
        {inactivos && <ul className="mt-1.5">{historicos.map((c) => (
          <li key={c.id} className="py-1 text-sm text-texto-debil">
            {TIPOS[c.tipo] || c.tipo} {c.valor} - inactivo{c.verificado ? ", estaba verificado" : ""}
          </li>))}</ul>}
      </>}

      <div className="mt-3.5"><Button variant="secondary" className="text-sm" onClick={() => setAgregando(true)}>Agregar contacto</Button></div>
      <div className="mt-3 text-xs text-texto-debil">
        La verificación por código llegará con WhatsApp (E9). Hasta entonces se verifica en mostrador.
      </div>

      {agregando && <ContactoModal ciudadanoId={ciudadanoId} onClose={() => setAgregando(false)} />}
      {confirmando?.tipo === "verificar" && (
        <Confirmar titulo="Verificar en mostrador" etiqueta="Confirmar verificación" pendiente={verificar.isPending} error={errorAccion}
          onClose={() => setConfirmando(null)} onConfirmar={() => verificar.mutate(confirmando.c)}>
          <p>Confirmá que el paciente está presente y confirmó que el {TIPOS[confirmando.c.tipo]?.toLowerCase()} <strong>{confirmando.c.valor}</strong> es suyo.</p>
        </Confirmar>)}
      {confirmando?.tipo === "desactivar" && (
        <Confirmar titulo="Desactivar contacto" etiqueta="Desactivar" pendiente={patch.isPending} error={errorAccion}
          onClose={() => setConfirmando(null)} onConfirmar={() => patch.mutate({ c: confirmando.c, cuerpo: { activo: false } })}>
          <p>Se va a desactivar <strong>{confirmando.c.valor}</strong>. No se borra nada: queda en el historial como contacto inactivo.</p>
        </Confirmar>)}
    </Card>
  );
}

function ContactoModal({ ciudadanoId, onClose }) {
  const toast = useToast();
  const [tipo, setTipo] = useState("celular");
  const [valor, setValor] = useState("");
  const [preferido, setPreferido] = useState(false);
  const [error, setError] = useState("");
  const [errorValor, setErrorValor] = useState("");
  const crear = useAccion(() => api.post("/contactos-ciudadano/", { ciudadano: Number(ciudadanoId), tipo, valor: valor.trim(), preferido }), {
    invalida: ["lista", "detalle"],
    onSuccess: () => { toast.ok("Contacto agregado."); onClose(); },
    onError: (e) => {
      setErrorValor(textoError(e, "valor"));
      setError(e?.data?.valor ? "" : textoError(e) || "No se pudo agregar el contacto.");
    },
  });
  return (
    <Modal title="Agregar contacto" onClose={onClose} footer={<>
      <Button variant="secondary" onClick={onClose}>Cancelar</Button>
      <Button disabled={crear.isPending || !valor.trim()} onClick={() => crear.mutate()}>{crear.isPending ? "Guardando..." : "Agregar"}</Button>
    </>}>
      <div className="flex flex-col gap-3.5">
        <Field label="Tipo *">
          <select value={tipo} onChange={(e) => setTipo(e.target.value)} className="w-full rounded-md border border-borde bg-superficie px-3 py-2 text-sm">
            {Object.entries(TIPOS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </Field>
        <Field label="Valor *" error={errorValor} hint="El celular se guarda normalizado (E.164). Nace sin verificar.">
          <Input value={valor} onChange={(e) => setValor(e.target.value)} autoFocus />
        </Field>
        <label className="flex items-center gap-2 text-sm text-texto-suave">
          <input type="checkbox" checked={preferido} onChange={(e) => setPreferido(e.target.checked)} className="accent-accent" />
          Marcar como preferido
        </label>
        {error && <p role="alert" className="text-sm text-badge-error-fg">{error}</p>}
      </div>
    </Modal>
  );
}

export function ComunicacionesCard({ ciudadanoId, documento, estado }) {
  const toast = useToast();
  const nn = !documento;
  const [pidiendo, setPidiendo] = useState(null);
  const [historial, setHistorial] = useState(false);
  const vigente = estado?.otorgado === true;
  return (
    <Card className="p-[18px]">
      <h2 className="mb-3 text-xs font-bold uppercase tracking-wider text-texto-debil">Consentimiento de comunicaciones</h2>
      {nn && <p className="mb-2 text-sm text-texto-debil">{MOTIVO_NN}</p>}
      {estado == null ? (
        <div className="text-md text-texto-debil">Sin registro. <span className="text-texto-medio">No consta que se haya pedido; no es lo mismo que una negativa.</span></div>
      ) : (
        <>
          <Badge tone={estado.otorgado ? "green" : "amber"}>{estado.otorgado ? "Otorgado" : "Revocado"}</Badge>
          <div className="mt-2 text-sm text-texto-debil">{fechaHora(estado.momento)}{estado.modo ? ` - ${MODOS[estado.modo] || estado.modo}` : ""}</div>
          {estado.otorgado && <div className="mt-1 text-sm text-texto-medio"><span className="text-texto-debil">Alcance: </span><Alcances alcance={estado.alcance} /></div>}
        </>
      )}
      <button onClick={() => setHistorial((v) => !v)} aria-expanded={historial} className="mt-2 block text-sm font-semibold text-accent hover:underline">
        {historial ? "Ocultar historial de comunicaciones" : "Ver historial de comunicaciones"}
      </button>
      {historial && <HistorialComunicaciones ciudadanoId={ciudadanoId} />}
      <div className="mt-3.5 flex flex-wrap gap-2">
        <Button variant="secondary" className="text-sm" disabled={nn} onClick={() => setPidiendo("otorgar")}>
          {vigente ? "Registrar nuevo consentimiento de comunicaciones" : "Registrar consentimiento de comunicaciones"}
        </Button>
        {vigente && <Button variant="secondary" className="text-sm" disabled={nn} onClick={() => setPidiendo("revocar")}>Revocar comunicaciones</Button>}
      </div>
      <div className="mt-3 text-xs text-texto-debil">Revocar es inmediato y total. Cada cambio es un registro nuevo; nada se edita.</div>
      {pidiendo && <ComunicacionesModal ciudadanoId={ciudadanoId} otorgar={pidiendo === "otorgar"} onClose={() => setPidiendo(null)}
        onListo={() => { toast.ok(pidiendo === "otorgar" ? "Consentimiento de comunicaciones registrado." : "Revocación registrada."); setPidiendo(null); }} />}
    </Card>
  );
}

function HistorialComunicaciones({ ciudadanoId }) {
  const q = useLista("consentimientos-comunicaciones", { ciudadano: ciudadanoId, pageSize: 50 });
  if (q.isLoading) return <div className="mt-2 text-sm text-texto-debil">Buscando historial...</div>;
  if (q.error) return <EstadoError error={q.error} onReintentar={q.refetch} />;
  if (!q.filas.length) return <div className="mt-2 text-sm text-texto-debil">Sin registros.</div>;
  return (
    <ol className="mt-2.5 flex flex-col gap-2.5 border-t border-division pt-2.5">
      {q.filas.map((c) => (
        <li key={c.id} className="text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={c.otorgado ? "green" : "amber"}>{c.otorgado ? "Otorgado" : "Revocado"}</Badge>
            <span className="text-texto-debil">{fechaHora(c.momento)}</span>
          </div>
          <div className="mt-0.5 text-texto-debil">{MODOS[c.modo] || c.modo}{c.tomado_por_nombre ? ` - lo tomó ${c.tomado_por_nombre}` : ""}</div>
          {c.otorgado && <Alcances alcance={c.alcance} />}
          {c.observaciones && <div className="text-texto-medio">{c.observaciones}</div>}
        </li>
      ))}
    </ol>
  );
}

function ComunicacionesModal({ ciudadanoId, otorgar, onClose, onListo }) {
  const [modo, setModo] = useState("");
  const [alcance, setAlcance] = useState(Object.keys(ALCANCES));
  const [obs, setObs] = useState("");
  const [error, setError] = useState("");
  const guardar = useAccion(() => registrarComunicaciones({ ciudadanoId, otorgado: otorgar, modo, alcance, observaciones: obs }), {
    invalida: ["lista", "detalle"],
    onSuccess: onListo,
    onError: (e) => setError(textoError(e, "ciudadano") || textoError(e, "alcance") || textoError(e) || "No se pudo registrar el consentimiento de comunicaciones."),
  });
  const valido = modo && (!otorgar || alcance.length > 0);
  return (
    <Modal title={otorgar ? "Consentimiento de comunicaciones" : "Revocar comunicaciones"} onClose={onClose} footer={<>
      <Button variant="secondary" onClick={onClose}>Cancelar</Button>
      <Button disabled={guardar.isPending || !valido} onClick={() => { setError(""); guardar.mutate(); }}>
        {guardar.isPending ? "Registrando..." : otorgar ? "Registrar" : "Revocar"}
      </Button>
    </>}>
      <div className="flex flex-col gap-3.5">
        {!otorgar && <p className="text-sm text-texto-medio">La revocación es inmediata y total: el paciente deja de recibir comunicaciones de todos los alcances. El consentimiento anterior queda en el historial.</p>}
        <Field label="Modo *">
          <select value={modo} onChange={(e) => setModo(e.target.value)} className="w-full rounded-md border border-borde bg-superficie px-3 py-2 text-sm" autoFocus>
            <option value="">Elegí un modo</option>
            {Object.entries(MODOS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </Field>
        {otorgar && <AlcanceChecks alcance={alcance} onChange={setAlcance} />}
        <Field label="Observaciones"><Textarea value={obs} onChange={(e) => setObs(e.target.value)} /></Field>
        {error && <p role="alert" className="text-sm text-badge-error-fg">{error}</p>}
      </div>
    </Modal>
  );
}
