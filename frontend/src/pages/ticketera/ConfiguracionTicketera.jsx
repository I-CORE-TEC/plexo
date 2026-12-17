// Configuración de la Ticketera (solo administración): áreas con sus integrantes y
// referentes, y motivos con tipos de solicitante y área destino. Contrato: S29.
import { useId, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { Badge, Button, Card, Checkbox, Field, Input, Modal, Select, Spinner } from "@/components/ui";
import { EstadoError, EstadoVacio } from "@/components/ui/estados";
import {
  actualizarArea, actualizarMotivo, claveTicketera, crearArea, crearMotivo,
  guardarParametros, listarAreas, listarMotivos, obtenerParametros, usuariosTicketera,
} from "@/api/ticketera";
import { errorFinanciador } from "@/api/financiadores";
import { ROLES } from "../financiadores/menuFinanciador";
import {
  areasDestino, cuerpoArea, cuerpoMotivo, formularioArea, formularioMotivo, idUsuario, marcarCoordinador,
  miembrosDisponibles, puedeDesactivarArea, puedeEditarActivoMotivo, quitarRol, renombrarRol, validarArea,
  validarDiasAlerta, validarMotivo,
} from "./configuracion";

const plural = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;

function AlertaServidor({ error }) {
  if (!error) return null;
  return <div role="alert" className="mb-4 rounded-md border border-borde bg-badge-error-bg p-3 text-sm text-badge-error-fg">{errorFinanciador(error)}</div>;
}

function DialogoArea({ area, financiadorId, usuarioId, onClose, onGuardada }) {
  const formId = useId();
  const [form, setForm] = useState(() => formularioArea(area));
  const [errores, setErrores] = useState({});
  const miembros = useQuery({
    queryKey: claveTicketera(usuarioId, financiadorId, "config", "miembros"),
    queryFn: () => usuariosTicketera(financiadorId),
  });
  const guardar = useMutation({
    mutationFn: (cuerpo) => (area ? actualizarArea(area.id, cuerpo) : crearArea(financiadorId, cuerpo)),
    onSuccess: onGuardada,
  });
  const bloqueadaActiva = !puedeDesactivarArea(area);
  const disponibles = useMemo(() => miembrosDisponibles(miembros.data, form.integrantes), [miembros.data, form.integrantes]);
  const cambiar = (campo, valor) => setForm((f) => ({ ...f, [campo]: valor }));
  const agregar = (usuario) => {
    const miembro = (miembros.data || []).find((m) => String(idUsuario(m)) === String(usuario));
    if (!miembro) return;
    setForm((f) => ({ ...f, integrantes: [...f.integrantes, {
      usuario: idUsuario(miembro), nombre: miembro.nombre || miembro.email, email: miembro.email, rol: miembro.rol, rolArea: "", referente: false,
    }] }));
  };
  const marcarReferente = (usuario, referente) =>
    setForm((f) => ({ ...f, integrantes: f.integrantes.map((i) => (i.usuario === usuario ? { ...i, referente } : i)) }));
  const asignarRol = (usuario, rolArea) =>
    setForm((f) => ({ ...f, integrantes: f.integrantes.map((i) => (i.usuario === usuario ? { ...i, rolArea } : i)) }));
  const agregarRol = () => setForm((f) => ({ ...f, roles: [...f.roles, { nombre: "", coordinador: false }] }));
  const quitar = (usuario) => setForm((f) => ({ ...f, integrantes: f.integrantes.filter((i) => i.usuario !== usuario) }));
  const enviar = (evento) => {
    evento.preventDefault();
    const invalidos = validarArea(form);
    setErrores(invalidos);
    if (Object.keys(invalidos).length) return;
    guardar.mutate(cuerpoArea(form));
  };
  const cerrar = () => { if (!guardar.isPending) onClose(); };

  return <Modal title={area ? "Editar área" : "Nueva área"} width={600} onClose={cerrar}
    footer={<>
      <Button type="button" variant="secondary" onClick={cerrar} disabled={guardar.isPending}>Cancelar</Button>
      <Button type="submit" form={formId} disabled={guardar.isPending}>{guardar.isPending ? "Guardando…" : "Guardar área"}</Button>
    </>}>
    <form id={formId} onSubmit={enviar} noValidate className="space-y-4">
      <AlertaServidor error={guardar.error} />
      <Field label="Nombre" error={errores.nombre} hint={area ? undefined : "Una delegación del interior se da de alta como un área más."}>
        <Input value={form.nombre} maxLength={120} onChange={(e) => cambiar("nombre", e.target.value)} />
      </Field>
      <div>
        <Checkbox label="Área activa" checked={form.activa} disabled={bloqueadaActiva}
          aria-describedby={bloqueadaActiva ? `${formId}-mesa` : undefined}
          onChange={(e) => cambiar("activa", e.target.checked)} />
        {bloqueadaActiva && <p id={`${formId}-mesa`} className="mt-1 text-sm text-texto-tenue">La mesa de entradas recibe los tickets de «Otros» y siempre está activa.</p>}
      </div>
      <section aria-labelledby={`${formId}-roles`} className="space-y-3">
        <div className="flex items-center justify-between gap-3">
          <h3 id={`${formId}-roles`} className="text-base font-semibold text-texto-suave">Roles</h3>
          <Button type="button" size="sm" variant="secondary" onClick={agregarRol}>Agregar rol</Button>
        </div>
        <p className="text-sm text-texto-debil">Los roles son etiquetas del área (por ejemplo NN1, NN2). El coordinador recibe el aviso si nadie toma un ticket.</p>
        {form.roles.length === 0
          ? <p className="text-sm text-texto-debil">Esta área todavía no tiene roles.</p>
          : <ul className="space-y-2">
            {form.roles.map((r, idx) => <li key={idx} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-2 sm:grid-cols-[minmax(0,1fr)_8.5rem_auto]">
              <Input className="col-span-2 sm:col-span-1" aria-label={`Nombre del rol ${idx + 1}`} value={r.nombre} maxLength={60} placeholder="Nombre del rol"
                onChange={(e) => setForm((f) => renombrarRol(f, idx, e.target.value))} />
              <Checkbox label="Coordinador" aria-label={`Coordinador: ${r.nombre || `rol ${idx + 1}`}`} checked={r.coordinador}
                onChange={(e) => setForm((f) => ({ ...f, roles: marcarCoordinador(f.roles, idx, e.target.checked) }))} />
              <Button type="button" size="sm" variant="ghost" className="justify-self-end" aria-label={`Quitar rol ${r.nombre || idx + 1}`}
                onClick={() => setForm((f) => quitarRol(f, idx))}>Quitar</Button>
            </li>)}
          </ul>}
        {errores.roles && <div role="alert" className="text-sm text-badge-error-fg">{errores.roles}</div>}
      </section>
      <section aria-labelledby={`${formId}-integrantes`} className="space-y-3">
        <h3 id={`${formId}-integrantes`} className="text-base font-semibold text-texto-suave">Integrantes</h3>
        {miembros.isLoading ? <Spinner label="Cargando personas…" /> : miembros.error ? <div role="alert" className="rounded-md border border-borde bg-badge-error-bg p-3 text-sm text-badge-error-fg">
          <p>{errorFinanciador(miembros.error)}</p>
          <Button type="button" className="mt-2" size="sm" variant="secondary" onClick={() => miembros.refetch()}>Reintentar</Button>
        </div> : <Field label="Agregar integrante" hint={disponibles.length ? "Solo personas con acceso activo a esta organización." : "No quedan personas con acceso activo para agregar."}>
          <Select aria-label="Agregar integrante" value="" disabled={!disponibles.length} onChange={(e) => agregar(e.target.value)}>
            <option value="">Elegí una persona</option>
            {disponibles.map((m) => <option key={idUsuario(m)} value={idUsuario(m)}>{m.nombre || m.email} · {m.email}</option>)}
          </Select>
        </Field>}
        {form.integrantes.length === 0
          ? <p className="text-sm text-texto-debil">Esta área todavía no tiene integrantes. Sin integrantes nadie puede trabajar sus tickets, salvo administración.</p>
          : <ul className="divide-y divide-division rounded-md border border-borde">
            {form.integrantes.map((i) => <li key={i.usuario} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-2 p-3 sm:grid-cols-[minmax(0,1fr)_11rem_8.5rem_auto]">
              <div className="col-span-2 min-w-0 sm:col-span-1">
                <div className="truncate font-medium text-texto">{i.nombre}</div>
                <div className="truncate text-sm text-texto-debil">{i.email} · {ROLES[i.rol] || i.rol}</div>
              </div>
              <Select className="col-span-2 w-full sm:col-span-1" aria-label={`Rol de ${i.nombre}`} value={i.rolArea || ""} onChange={(e) => asignarRol(i.usuario, e.target.value)}>
                <option value="">Sin rol</option>
                {form.roles.filter((r) => r.nombre.trim()).map((r) => <option key={r.nombre} value={r.nombre.trim()}>{r.nombre.trim()}</option>)}
              </Select>
              <Checkbox label="Referente" aria-label={`Referente: ${i.nombre}`} checked={i.referente}
                onChange={(e) => marcarReferente(i.usuario, e.target.checked)} />
              <Button type="button" size="sm" variant="ghost" className="justify-self-end" aria-label={`Quitar ${i.nombre}`} onClick={() => quitar(i.usuario)}>Quitar</Button>
            </li>)}
          </ul>}
        {errores.integrantes && <div role="alert" className="text-sm text-badge-error-fg">{errores.integrantes}</div>}
      </section>
    </form>
  </Modal>;
}

function TarjetaParametros({ financiadorId, usuarioId }) {
  const qc = useQueryClient();
  const id = useId();
  const clave = claveTicketera(usuarioId, financiadorId, "config", "parametros");
  const parametros = useQuery({ queryKey: clave, queryFn: () => obtenerParametros(financiadorId) });
  const [texto, setTexto] = useState(null); // null: sin editar, se muestra el valor del servidor
  const [error, setError] = useState("");
  const [aviso, setAviso] = useState("");
  const guardar = useMutation({
    mutationFn: (dias) => guardarParametros(financiadorId, { dias_alerta_sin_tomar: dias }),
    onSuccess: (datos) => {
      qc.setQueryData(clave, datos);
      setTexto(null);
      setAviso("Parámetros guardados.");
    },
  });
  const valor = texto ?? String(parametros.data?.dias_alerta_sin_tomar ?? "");
  const enviar = (evento) => {
    evento.preventDefault();
    setAviso("");
    const r = validarDiasAlerta(valor);
    setError(r.error || "");
    if (!r.error) guardar.mutate(r.dias);
  };

  return <Card>
    <div className="border-b border-division p-4"><h2 className="text-lg font-bold text-texto">Parámetros</h2></div>
    {parametros.isLoading ? <Spinner label="Cargando parámetros…" />
      : parametros.error ? <EstadoError error={parametros.error} onReintentar={parametros.refetch} titulo="No se pudieron cargar los parámetros" />
        : <form onSubmit={enviar} noValidate className="space-y-3 p-4">
          <AlertaServidor error={guardar.error} />
          <div className="w-full sm:w-96">
            <Field label="Días para avisar al coordinador si nadie toma un ticket" error={error} hint="En 0, avisa en la próxima revisión.">
              <Input id={`${id}-dias`} type="number" inputMode="numeric" min={0} max={365} step={1} value={valor}
                onChange={(e) => { setTexto(e.target.value); setAviso(""); }} />
            </Field>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <Button type="submit" size="sm" disabled={guardar.isPending}>{guardar.isPending ? "Guardando…" : "Guardar parámetros"}</Button>
            <p role="status" className={aviso ? "text-sm text-badge-green-fg" : "sr-only"}>{aviso}</p>
          </div>
        </form>}
  </Card>;
}

function DialogoMotivo({ motivo, areas, tipos, financiadorId, onClose, onGuardado }) {
  const formId = useId();
  const [form, setForm] = useState(() => formularioMotivo(motivo));
  const [errores, setErrores] = useState({});
  const guardar = useMutation({
    mutationFn: (cuerpo) => (motivo ? actualizarMotivo(motivo.id, cuerpo) : crearMotivo(financiadorId, cuerpo)),
    onSuccess: onGuardado,
  });
  const protegido = !puedeEditarActivoMotivo(motivo);
  const destinos = useMemo(() => areasDestino(areas, form.area_destino), [areas, form.area_destino]);
  const cambiar = (campo, valor) => setForm((f) => ({ ...f, [campo]: valor }));
  const alternarTipo = (id, marcado) =>
    setForm((f) => ({ ...f, tipos: marcado ? [...f.tipos, id] : f.tipos.filter((t) => t !== id) }));
  const enviar = (evento) => {
    evento.preventDefault();
    const invalidos = validarMotivo(form);
    setErrores(invalidos);
    if (Object.keys(invalidos).length) return;
    guardar.mutate(cuerpoMotivo(form));
  };
  const cerrar = () => { if (!guardar.isPending) onClose(); };

  return <Modal title={motivo ? "Editar motivo" : "Nuevo motivo"} width={560} onClose={cerrar}
    footer={<>
      <Button type="button" variant="secondary" onClick={cerrar} disabled={guardar.isPending}>Cancelar</Button>
      <Button type="submit" form={formId} disabled={guardar.isPending}>{guardar.isPending ? "Guardando…" : "Guardar motivo"}</Button>
    </>}>
    <form id={formId} onSubmit={enviar} noValidate className="space-y-4">
      <AlertaServidor error={guardar.error} />
      <Field label="Nombre" error={errores.nombre}>
        <Input value={form.nombre} maxLength={160} onChange={(e) => cambiar("nombre", e.target.value)} />
      </Field>
      <fieldset aria-describedby={errores.tipos ? `${formId}-tipos` : undefined}>
        <legend className="mb-1.5 text-base font-semibold text-texto-suave">Tipos de solicitante</legend>
        <div className="grid gap-2 sm:grid-cols-2">
          {tipos.map((t) => <Checkbox key={t.id} label={t.nombre} checked={form.tipos.includes(t.id)}
            onChange={(e) => alternarTipo(t.id, e.target.checked)} />)}
        </div>
        {errores.tipos && <div id={`${formId}-tipos`} className="mt-1 text-sm text-badge-error-fg">{errores.tipos}</div>}
      </fieldset>
      <Field label="Área destino" error={errores.area_destino}>
        <Select aria-label="Área destino" value={form.area_destino} disabled={protegido} onChange={(e) => cambiar("area_destino", e.target.value)}>
          <option value="">Elegí un área</option>
          {destinos.map((a) => <option key={a.id} value={a.id}>{a.nombre}{a.activa === false ? " (inactiva)" : ""}</option>)}
        </Select>
      </Field>
      <div>
        <Checkbox label="Motivo activo" checked={form.activo} disabled={protegido}
          aria-describedby={protegido ? `${formId}-otros` : undefined} onChange={(e) => cambiar("activo", e.target.checked)} />
        {protegido && <p id={`${formId}-otros`} className="mt-1 text-sm text-texto-tenue">Otros siempre está activo y llega a Mesa de entradas.</p>}
      </div>
    </form>
  </Modal>;
}

export default function ConfiguracionTicketera({ financiadorId, contexto, usuarioId }) {
  const qc = useQueryClient();
  const [dialogo, setDialogo] = useState(null); // { tipo: "area" | "motivo", item }
  const [aviso, setAviso] = useState("");
  const tipos = contexto?.tipos_solicitante || [];
  const areas = useQuery({
    queryKey: claveTicketera(usuarioId, financiadorId, "config", "areas"),
    queryFn: () => listarAreas(financiadorId),
  });
  const motivos = useQuery({
    queryKey: claveTicketera(usuarioId, financiadorId, "config", "motivos"),
    queryFn: () => listarMotivos(financiadorId),
  });
  const nombreArea = useMemo(() => new Map((areas.data || []).map((a) => [a.id, a])), [areas.data]);
  const nombreTipo = useMemo(() => new Map(tipos.map((t) => [t.id, t.nombre])), [tipos]);

  const guardado = (mensaje) => async () => {
    setDialogo(null);
    setAviso(mensaje);
    await qc.invalidateQueries({ queryKey: claveTicketera(usuarioId, financiadorId) });
  };
  const abrir = (tipo, item = null) => { setAviso(""); setDialogo({ tipo, item }); };

  return <div className="space-y-6">
    <p className="text-sm text-texto-suave">Los cambios se aplican de inmediato, sin despliegue. Desactivar un área o un motivo nunca los borra ni afecta a los tickets existentes.</p>
    <p role="status" className={aviso ? "rounded-md border border-borde bg-badge-green-bg p-3 text-sm text-badge-green-fg" : "sr-only"}>{aviso}</p>

    <Card>
      <div className="flex flex-col gap-3 border-b border-division p-4 sm:flex-row sm:items-center sm:justify-between">
        <h2 className="text-lg font-bold text-texto">Áreas</h2>
        <Button size="sm" onClick={() => abrir("area")}>Nueva área</Button>
      </div>
      {areas.isLoading ? <Spinner label="Cargando áreas…" />
        : areas.error ? <EstadoError error={areas.error} onReintentar={areas.refetch} titulo="No se pudieron cargar las áreas" />
          : (areas.data || []).length === 0 ? <EstadoVacio titulo="Todavía no hay áreas" detalle="Creá la primera área para recibir tickets." />
            : <ul className="divide-y divide-division">
              {areas.data.map((a) => {
                const referentes = (a.integrantes || []).filter((i) => i.referente).length;
                return <li key={a.id} className="flex flex-col gap-2 p-4 sm:flex-row sm:items-center sm:justify-between">
                  <div className="min-w-0 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-texto">{a.nombre}</span>
                      {a.es_mesa_entradas && <Badge tone="info">Mesa de entradas</Badge>}
                      <Badge tone={a.activa ? "green" : "gray"}>{a.activa ? "Activa" : "Inactiva"}</Badge>
                    </div>
                    <div className="text-sm text-texto-debil">{plural((a.integrantes || []).length, "integrante", "integrantes")} · {plural(referentes, "referente", "referentes")}</div>
                  </div>
                  <Button size="sm" variant="secondary" aria-label={`Editar área ${a.nombre}`} onClick={() => abrir("area", a)}>Editar</Button>
                </li>;
              })}
            </ul>}
    </Card>

    <Card>
      <div className="flex flex-col gap-3 border-b border-division p-4 sm:flex-row sm:items-center sm:justify-between">
        <h2 className="text-lg font-bold text-texto">Motivos</h2>
        <Button size="sm" onClick={() => abrir("motivo")} disabled={!areas.data}>Nuevo motivo</Button>
      </div>
      {motivos.isLoading || areas.isLoading ? <Spinner label="Cargando motivos…" />
        : motivos.error ? <EstadoError error={motivos.error} onReintentar={motivos.refetch} titulo="No se pudieron cargar los motivos" />
          : (motivos.data || []).length === 0 ? <EstadoVacio titulo="Todavía no hay motivos" detalle="Cada motivo define qué tipos de solicitante lo ven y a qué área llega." />
            : <ul className="divide-y divide-division">
              {motivos.data.map((m) => {
                const destino = nombreArea.get(m.area_destino);
                return <li key={m.id} className="flex flex-col gap-2 p-4 sm:flex-row sm:items-center sm:justify-between">
                  <div className="min-w-0 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-texto">{m.nombre}</span>
                      {m.es_otros && <Badge tone="info">Protegido</Badge>}
                      <Badge tone={m.activo ? "green" : "gray"}>{m.activo ? "Activo" : "Inactivo"}</Badge>
                    </div>
                    <div className="text-sm text-texto-debil">
                      Tipos: {(m.tipos || []).map((t) => nombreTipo.get(t)).filter(Boolean).join(", ") || "ninguno"}
                      {" · "}Área destino: {destino ? destino.nombre : "—"}
                      {destino && !destino.activa && <span className="font-medium text-badge-amber-fg"> (inactiva)</span>}
                    </div>
                  </div>
                  <Button size="sm" variant="secondary" aria-label={`Editar motivo ${m.nombre}`} onClick={() => abrir("motivo", m)}>Editar</Button>
                </li>;
              })}
            </ul>}
    </Card>

    <TarjetaParametros financiadorId={financiadorId} usuarioId={usuarioId} />

    {dialogo?.tipo === "area" && <DialogoArea key={dialogo.item?.id ?? "nueva"} area={dialogo.item} financiadorId={financiadorId} usuarioId={usuarioId}
      onClose={() => setDialogo(null)} onGuardada={guardado("Área guardada.")} />}
    {dialogo?.tipo === "motivo" && <DialogoMotivo key={dialogo.item?.id ?? "nuevo"} motivo={dialogo.item} areas={areas.data || []} tipos={tipos} financiadorId={financiadorId}
      onClose={() => setDialogo(null)} onGuardado={guardado("Motivo guardado.")} />}
  </div>;
}
