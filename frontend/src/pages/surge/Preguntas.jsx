import { claveDisponible, tipoDeCampo } from "./secciones";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, mensajeError } from "@/api/client";
import { Button, Card, Input, Modal } from "@/components/ui";

const url = "/surge/configuracion/preguntas/";
const key = ["surge-preguntas"];
const nueva = { tipo: "texto", responsable: "afiliado", clave: "", etiqueta: "" };

export default function Preguntas({ EditarContenido, tipos, elegir, usadas = [] }) {
  const [busqueda, setBusqueda] = useState("");
  const [editor, setEditor] = useState(null);
  const cliente = useQueryClient();
  const consulta = useQuery({ queryKey: key, queryFn: () => api.get(url) });
  const guardar = useMutation({
    mutationFn: ({ id, campo, activa }) => {
      if (campo && !id) {
        campo = { ...campo, clave: claveDisponible(campo.etiqueta, consulta.data.map(p => p.clave)) };
      }
      const datos = campo ? { clave: campo.clave, campo } : { activa };
      return id ? api.patch(url + id + "/", datos) : api.post(url, datos);
    },
    onSuccess: async () => {
      await cliente.invalidateQueries({ queryKey: key });
      setEditor(null);
    },
  });
  const filas = (consulta.data || []).filter(p => (!elegir || p.activa) &&
    (p.campo.etiqueta || "").toLowerCase().includes(busqueda.trim().toLowerCase()));
  const error = (consulta.error || guardar.error) &&
    <p role="alert" className="text-sm text-danger-fuerte">{mensajeError(consulta.error || guardar.error)}</p>;
  return <div className="space-y-4">
    <div className="flex items-center justify-between gap-3">
      <Input type="search" aria-label="Buscar pregunta" placeholder="Buscar por pregunta" className="max-w-[28rem]"
        value={busqueda} onChange={e => setBusqueda(e.target.value)} />
      <Button onClick={() => { guardar.reset(); setEditor({ campo: nueva }); }}>Nueva pregunta</Button>
    </div>
    <p className="text-sm text-texto-suave">Cada prestación conserva su copia. Los cambios del catálogo se aplican a las próximas incorporaciones.</p>
    {!editor && error}
    <Card className="divide-y divide-borde">
      {!filas.length && <p className="p-5 text-sm">{consulta.isPending ? "Cargando…" : "No hay preguntas para mostrar."}</p>}
      {filas.map(({ id, campo, activa }) => <div key={id} className="flex items-center gap-3 p-4 text-sm">
        <div className="min-w-0 flex-1 break-words font-medium">{campo.etiqueta}
          <div className="text-xs text-texto-suave">{tipos[tipoDeCampo(campo)]}{!activa && " · Inactiva"}</div>
        </div>
        {elegir ? <Button size="sm" disabled={usadas.includes(campo.clave)} onClick={() => elegir(campo)}>
          {usadas.includes(campo.clave) ? "Ya incluida" : "Usar pregunta"}
        </Button> : <>
          <Button size="sm" variant="secondary" onClick={() => { guardar.reset(); setEditor({ id, campo }); }}>Editar</Button>
          <Button size="sm" variant="ghost" disabled={guardar.isPending} onClick={() => guardar.mutate({ id, activa: !activa })}>
            {activa ? "Desactivar" : "Activar"}
          </Button>
        </>}
      </div>)}
    </Card>
    {editor && <Modal title={editor.id ? "Editar pregunta" : "Nueva pregunta"} width={660} onClose={() => setEditor(null)}
      footer={<Button disabled={guardar.isPending || !consulta.data || !editor.campo.etiqueta?.trim()} onClick={() => guardar.mutate(editor)}>Guardar pregunta</Button>}>
      <EditarContenido bloque="campos" fila={editor.campo} fuentes={[]} version={{ reglas: {} }}
        actualizar={cambios => setEditor({ ...editor, campo: { ...editor.campo, ...cambios } })} />
      {error}
    </Modal>}
  </div>;
}
