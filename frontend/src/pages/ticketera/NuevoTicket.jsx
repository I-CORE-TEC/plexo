import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { claveTicketera, crearTicket } from "@/api/ticketera";
import { Button, Field, Input, Modal, Select, Textarea } from "@/components/ui";
import { SelectorArchivos } from "./componentes";
import { consultaOrganizacion, motivosPara, validarAdjuntos } from "./logicaTicketera";

const VACIO = { modo: "propio", tipo: "", motivo: "", descripcion: "", nombre: "", identificacion: "", contacto: "", canal: "" };

export default function NuevoTicket({ organizacion, usuarioId, contexto, base, onClose }) {
  const qc = useQueryClient();
  const [form, setForm] = useState(VACIO);
  const [archivos, setArchivos] = useState([]);
  const [creado, setCreado] = useState(null);
  const puedeTerceros = Boolean(contexto.permisos?.cargar_por_terceros);
  const interno = contexto.tipos_solicitante.find((t) => t.codigo === "personal_interno");
  const tercero = puedeTerceros && form.modo === "tercero";
  const tipoId = tercero ? form.tipo : interno?.id != null ? String(interno.id) : "";
  const motivos = motivosPara(contexto.motivos, tipoId);
  // Si el tipo cambia y el motivo elegido deja de ser válido, el motivo se descarta.
  const motivo = motivos.find((m) => String(m.id) === form.motivo);
  const errores = validarAdjuntos(archivos, contexto.adjuntos);
  const campo = (clave) => (e) => setForm((actual) => ({ ...actual, [clave]: e.target.value }));
  const completo = Boolean(tipoId && motivo && form.descripcion.trim() && (!tercero || (form.nombre.trim() && form.canal)));

  const crear = useMutation({
    mutationFn: () => crearTicket(organizacion, {
      tipo_solicitante: tipoId, motivo: motivo.id, descripcion: form.descripcion.trim(),
      ...(tercero ? { solicitante_nombre: form.nombre.trim(), solicitante_identificacion: form.identificacion.trim(), solicitante_contacto: form.contacto.trim(), canal: form.canal } : {}),
    }, archivos),
    onSuccess: (ticket) => {
      setCreado(ticket);
      qc.invalidateQueries({ queryKey: claveTicketera(usuarioId, organizacion, "tickets") });
    },
  });

  function enviar(e) {
    e.preventDefault();
    if (completo && !errores.length && !crear.isPending) crear.mutate();
  }
  function reiniciar() { setForm(VACIO); setArchivos([]); setCreado(null); crear.reset(); }

  const cerrar = crear.isPending ? undefined : onClose;

  if (creado) return <Modal title="Nuevo ticket" onClose={onClose} width={620}>
    <div className="space-y-4 text-center">
      <p className="text-sm font-semibold text-texto-suave">Tu ticket se creó correctamente</p>
      <p role="status" className="font-mono text-xxl font-bold text-accent">{creado.codigo}</p>
      <p>Guardá este número para seguir tu ticket.</p>
      <div className="flex flex-wrap justify-center gap-3">
        <Link to={`${base}/${creado.id}?${consultaOrganizacion(organizacion)}`} onClick={onClose} className="inline-flex h-10 items-center rounded-md px-4.5 text-md font-medium plexo-cta text-sobre-accent">Ver ticket</Link>
        <Button type="button" variant="secondary" onClick={reiniciar}>Crear otro ticket</Button>
      </div>
    </div>
  </Modal>;

  return <Modal title="Nuevo ticket" onClose={cerrar} width={620}>
    <form onSubmit={enviar} noValidate className="space-y-4">
      <div className="space-y-2">
        {puedeTerceros ? <>
          <p id="quien-solicita" className="text-sm font-medium">¿Quién solicita?</p>
          <div role="radiogroup" aria-labelledby="quien-solicita" className="flex flex-wrap gap-x-6 gap-y-2">
            {[["propio", "Para mí"], ["tercero", "A nombre de otra persona"]].map(([valor, rotulo]) => <label key={valor} className="flex cursor-pointer items-center gap-2 text-md">
              <input type="radio" name="modo" value={valor} checked={form.modo === valor} onChange={campo("modo")} className="size-4 accent-accent" />{rotulo}
            </label>)}
          </div>
          {tercero && <div className="grid gap-4 pt-2 sm:grid-cols-2">
            <Field label="Tipo de solicitante"><Select value={form.tipo} onChange={campo("tipo")} required><option value="">Elegí un tipo</option>{contexto.tipos_solicitante.map((t) => <option key={t.id} value={t.id}>{t.nombre}</option>)}</Select></Field>
            <Field label="Canal de ingreso"><Select value={form.canal} onChange={campo("canal")} required><option value="">Elegí un canal</option>{contexto.canales.filter((c) => c.valor !== "web" && c.valor !== "portal").map((c) => <option key={c.valor} value={c.valor}>{c.etiqueta}</option>)}</Select></Field>
            <Field label="Nombre y apellido del solicitante"><Input value={form.nombre} onChange={campo("nombre")} maxLength={160} required /></Field>
            <Field label="Identificación"><Input value={form.identificacion} onChange={campo("identificacion")} maxLength={40} placeholder="DNI o CUIT (opcional)" /></Field>
            <div className="sm:col-span-2"><Field label="Contacto"><Input value={form.contacto} onChange={campo("contacto")} maxLength={160} placeholder="Teléfono o correo (opcional)" /></Field></div>
          </div>}
        </> : <p className="text-md">{interno ? `${interno.nombre} · Vos` : "No hay un tipo de solicitante disponible para tu cuenta."}</p>}
      </div>
      <div className="space-y-2">
        <Field label="Motivo"><Select value={motivo ? form.motivo : ""} onChange={campo("motivo")} required disabled={!tipoId}>
          <option value="">{tipoId ? "Elegí un motivo" : "Primero elegí quién solicita"}</option>
          {motivos.map((m) => <option key={m.id} value={m.id}>{m.nombre}</option>)}
        </Select></Field>
        {motivo && <p className="text-sm text-texto-suave">Llega a: <strong>{motivo.area?.nombre}</strong></p>}
      </div>
      <Field label="Descripción"><Textarea value={form.descripcion} onChange={campo("descripcion")} rows={5} maxLength={5000} required /></Field>
      <SelectorArchivos label="Adjuntos" archivos={archivos} onChange={setArchivos} config={contexto.adjuntos} errores={errores} />
      {crear.error && <p role="alert" className="rounded-md border border-borde bg-badge-error-bg p-3 text-badge-error-fg">{crear.error.message}</p>}
      <div className="flex justify-end gap-2 border-t border-division pt-4">
        <Button type="button" variant="ghost" onClick={cerrar} disabled={crear.isPending}>Cancelar</Button>
        <Button type="submit" disabled={!completo || errores.length > 0 || crear.isPending}>{crear.isPending ? "Creando…" : "Crear ticket"}</Button>
      </div>
    </form>
  </Modal>;
}
