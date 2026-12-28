import { Link } from "react-router-dom";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { api, mensajeError } from "@/api/client";
import { Icon } from "@/components/icons";
import { Badge, Button, Card, Field, Input, Modal } from "@/components/ui";

const rutaPrestaciones = id => `?seccion=prestaciones&grupo=${id}`;
const URL = "/surge/configuracion/grupos/";

export function EditorGrupo({ grupo, cambiarEstado, cerrar, guardar }) {
  const [nombre, setNombre] = useState(grupo?.nombre || "");
  const accion = grupo?.activo ? "Desactivar" : "Activar";
  const cambio = useMutation({
    mutationFn: () => grupo
      ? api.patch(`${URL}${grupo.id}/`, cambiarEstado ? { activo: !grupo.activo } : { nombre })
      : api.post(URL, { nombre }),
    onSuccess: guardar,
  });
  return <Modal title={cambiarEstado ? accion + " grupo" : grupo ? "Editar grupo" : "Nuevo grupo"}
    onClose={() => { if (!cambio.isPending) cerrar(); }}>
    <form className="space-y-5" onSubmit={e => {
      e.preventDefault();
      if (!cambio.isPending) cambio.mutate();
    }}>
      {cambiarEstado ? <div className="space-y-2">
        <p className="font-semibold">{grupo.nombre}</p>
        <p className="text-sm text-texto-suave">{grupo.activo
          ? "Se conservarán las versiones publicadas. Para guardar o publicar borradores tendrás que elegir un grupo activo."
          : "Podrás volver a asignar prestaciones a este grupo."}</p>
      </div> : <Field label="Nombre del grupo">
        <Input aria-label="Nombre del grupo" value={nombre} onChange={e => setNombre(e.target.value)}
          required maxLength={100} placeholder="Ej. Rehabilitación" />
      </Field>}
      {cambio.isError && <p role="alert" className="text-sm text-danger-fuerte">{mensajeError(cambio.error)}</p>}
      <div className="flex justify-end gap-2">
        <Button type="button" variant="secondary" disabled={cambio.isPending} onClick={cerrar}>Cancelar</Button>
        <Button type="submit" disabled={cambio.isPending || !nombre.trim()}>
          {cambiarEstado ? accion + " grupo" : grupo ? "Guardar cambios" : "Crear grupo"}
        </Button>
      </div>
    </form>
  </Modal>;
}

export default function Grupos({ grupos, editar }) {
  return <Card className="overflow-hidden">
    <table className="w-full text-left text-sm">
      <thead className="border-t border-borde bg-superficie-2 text-xs text-texto-suave">
        <tr>{["Grupo", "Prestaciones asociadas", "Estado", "Acciones"].map(t =>
          <th key={t} className="px-6 py-3 font-semibold last:text-right">{t}</th>)}</tr>
      </thead>
      <tbody>{grupos.map(g => <tr key={g.id} className="border-t border-borde">
        <td className="max-w-[23rem] break-words px-6 py-4 font-semibold">
          <Link to={rutaPrestaciones(g.id)} className="inline-flex items-center gap-3 hover:text-accent hover:underline">
            <span className="rounded-md bg-accent-50 p-2 text-accent"><Icon name="layers" size={18} /></span>
            <span className="min-w-0">{g.nombre}</span>
          </Link>
        </td>
        <td className="px-6">
          <div className="flex items-center gap-3">
            <span className="min-w-6 tabular-nums">{g.cantidad}</span>
            <Link to={rutaPrestaciones(g.id)} className="inline-flex items-center gap-1 font-medium text-accent hover:underline">
              Ver prestaciones <Icon name="chevronRight" size={14} />
            </Link>
          </div>
        </td>
        <td className="px-6"><Badge tone={g.activo ? "green" : "neutral"}>{g.activo ? "Activo" : "Inactivo"}</Badge></td>
        <td className="px-6"><div className="flex justify-end gap-2">
          <Button size="sm" variant="secondary" onClick={() => editar({ grupo: g })}><Icon name="edit" size={15} />Editar</Button>
          <Button size="sm" variant="ghost" className="w-24" onClick={() => editar({ grupo: g, cambiarEstado: true })}>
            {g.activo ? "Desactivar" : "Activar"}
          </Button>
        </div></td>
      </tr>)}</tbody>
    </table>
    {!grupos.length && <p className="p-8 text-center text-texto-suave">Creá el primer grupo para organizar las prestaciones.</p>}
  </Card>;
}
