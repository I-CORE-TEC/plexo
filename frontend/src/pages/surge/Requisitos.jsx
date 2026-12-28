import { cambiarTipoCampo, claveDisponible, tipoDeCampo } from "./secciones";
import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { Button, Card } from "@/components/ui";
import { EstadoError, Skeleton } from "@/components/ui/estados";
import { Casilla, EditorLista, Eleccion, Texto } from "./Configuracion";

const FORMATOS = {
  "application/pdf": "PDF", "image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WebP",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "Word",
};
const TIPOS = { texto: "Texto", texto_largo: "Texto largo", numero: "Número", seleccion: "Selección", fecha: "Fecha", archivo: "Archivo" };
const NUEVOS = { campos_extra: [], campos_quitados: [], documentos_extra: [], documentos_quitados: [] };

export default function Requisitos({ organizacion, usuarioId }) {
  const url = `/surge/financiadores/${organizacion.id}/requisitos/`;
  const [seleccion, setSeleccion] = useState(null);
  const [edicion, setEdicion] = useState(null);
  const catalogo = useQuery({
    queryKey: ["surge-requisitos", usuarioId, organizacion.id], queryFn: () => api.get(url), gcTime: 0,
  });

  if (catalogo.isPending) return <Skeleton className="h-32" />;
  if (catalogo.isError) return <EstadoError error={catalogo.error} onReintentar={catalogo.refetch} />;
  const base = catalogo.data.find((version) => version.id === seleccion);
  return <section className="space-y-4">
    <h1 className="text-cifra font-bold">Requisitos SURGE</h1>
    <p className="text-sm text-texto-suave">{organizacion.nombre}</p>
    <Eleccion label="Prestación" value={seleccion} valores={{ "": "Elegí una prestación",
      ...Object.fromEntries(catalogo.data.map((version) => [version.id, `${version.nombre} · base v${version.numero}`])) }}
      onChange={(id) => { setEdicion(null); setSeleccion(id ? Number(id) : null); }} />
    {base && <Card className="flex flex-wrap gap-2 p-4">
      <Button variant="secondary" onClick={() => setEdicion({ ...NUEVOS, clave: crypto.randomUUID() })}>Nuevo borrador</Button>
      {base.versiones.map((version) => <Button key={version.id} variant="secondary" onClick={() => setEdicion({
        ...version, clave: crypto.randomUUID(),
      })}>{version.publicada_en ? `Publicada · v${version.numero}` : "Borrador"}</Button>)}
    </Card>}
    {base && edicion && <Editor key={edicion.clave} base={base} inicial={edicion} url={url} refrescar={catalogo.refetch} />}
  </section>;
}

function completarClaves(base, extras, alternativa) {
  const usadas = [...base, ...extras].map(fila => fila.clave);
  return extras.map(fila => {
    if (fila.clave) return fila;
    const clave = claveDisponible(fila.etiqueta, usadas, alternativa);
    usadas.push(clave);
    return { ...fila, clave };
  });
}

function Editor({ base, inicial, url, refrescar }) {
  const [edicion, setEdicion] = useState(inicial);
  const cambiar = (clave, valor) => setEdicion((previa) => ({ ...previa, [clave]: valor }));
  const guardar = useMutation({
    mutationFn: async (publicar) => {
      if ([...edicion.campos_extra, ...edicion.documentos_extra].some(fila => !fila.etiqueta?.trim() && !fila.clave)) {
        throw new Error("Completá la etiqueta de cada requisito adicional.");
      }
      return api.post(url, {
        base_id: base.id, ...(edicion.id ? { version_id: edicion.id } : {}), publicar,
        requisitos: {
          ...edicion,
          campos_extra: completarClaves(base.campos, edicion.campos_extra, "pregunta"),
          documentos_extra: completarClaves(base.documentos, edicion.documentos_extra, "documento"),
        },
      });
    },
    onSuccess: async (version) => { setEdicion(version); await refrescar(); },
  });

  function destino(grupo, fila, editar) {
    const opciones = base[grupo].filter(original =>
      (original.clave === fila.clave || !edicion[grupo + "_quitados"].includes(original.clave)) &&
      !edicion[grupo + "_extra"].some(otra => otra !== fila && otra.clave === original.clave));
    if (!opciones.length) return null;
    const actual = opciones.find(original => original.clave === fila.clave);
    return <Eleccion label="Aplicar como" value={actual?.clave || ""}
      valores={{ "": "Requisito adicional", ...Object.fromEntries(opciones.map(original =>
        [original.clave, "Reemplazar " + (original.etiqueta || original.clave)])) }}
      onChange={clave => editar({ clave })} />;
  }

  return <Card className="space-y-4 p-5">
    <h2 className="font-bold">{edicion.publicada_en ? `Requisitos publicados · v${edicion.numero}` : "Borrador de requisitos"}</h2>
    <fieldset className="space-y-4" disabled={guardar.isPending || Boolean(edicion.publicada_en)}>
      {["campos", "documentos"].map((grupo) => <fieldset key={grupo} className="space-y-2">
        <legend className="font-semibold">{grupo === "campos" ? "Campos del formulario base" : "Documentos del formulario base"}</legend>
        {base[grupo].map((fila) => <Casilla key={fila.clave} label={`Quitar ${fila.etiqueta || fila.clave}`}
          checked={edicion[`${grupo}_quitados`].includes(fila.clave)} onChange={(activo) => {
            const clave = `${grupo}_quitados`;
            cambiar(clave, activo ? [...edicion[clave], fila.clave] : edicion[clave].filter((id) => id !== fila.clave));
          }} />)}
      </fieldset>)}
      <EditorLista titulo="Campos adicionales" filas={edicion.campos_extra} onChange={(v) => cambiar("campos_extra", v)}
        bloqueado={guardar.isPending || Boolean(edicion.publicada_en)}
        crear={() => ({ clave: "", etiqueta: "", tipo: "texto", responsable: "afiliado" })}>
        {(fila, editar) => <div className="grid gap-3 sm:grid-cols-2">
          <Texto label="Etiqueta" value={fila.etiqueta} onChange={(etiqueta) => editar({ etiqueta })} />
          {destino("campos", fila, editar)}
          <Eleccion label="Tipo" value={tipoDeCampo(fila)} valores={TIPOS} onChange={tipo => editar(cambiarTipoCampo(tipo))} />
          <Eleccion label="Responsable" value={fila.responsable} valores={{ afiliado: "Afiliado", auditor: "Auditoría Médica" }}
            onChange={(responsable) => editar({ responsable })} />
          {fila.tipo === "seleccion" && <Texto label="Opciones separadas por coma" value={(fila.opciones || []).join(",")}
            onChange={(v) => editar({ opciones: v.split(",") })} />}
          <Casilla label="Campo obligatorio" checked={fila.obligatorio} onChange={(obligatorio) => editar({ obligatorio })} />
        </div>}
      </EditorLista>
      <EditorLista titulo="Documentos adicionales" filas={edicion.documentos_extra} onChange={(v) => cambiar("documentos_extra", v)}
        bloqueado={guardar.isPending || Boolean(edicion.publicada_en)}
        crear={() => ({ clave: "", etiqueta: "", formatos: ["application/pdf"], limite_mb: 20 })}>
        {(fila, editar) => <div className="grid gap-3 sm:grid-cols-2">
          <Texto label="Etiqueta" value={fila.etiqueta} onChange={(etiqueta) => editar({ etiqueta })} />
          {destino("documentos", fila, editar)}
          <Texto label="Límite en MB" type="number" min="1" max="20" value={fila.limite_mb}
            onChange={(v) => editar({ limite_mb: Number(v) })} />
          <div className="flex flex-wrap gap-3">{Object.entries(FORMATOS).map(([formato, nombre]) =>
            <Casilla key={formato} label={nombre} checked={fila.formatos.includes(formato)} onChange={(activo) =>
              editar({ formatos: activo ? [...fila.formatos, formato] : fila.formatos.filter((actual) => actual !== formato) })} />)}
          </div>
          <Casilla label="Documento obligatorio" checked={fila.obligatorio} onChange={(obligatorio) => editar({ obligatorio })} />
        </div>}
      </EditorLista>
    </fieldset>
    {guardar.isError && <EstadoError error={guardar.error} />}
    {guardar.isSuccess && <p role="status">Requisitos guardados.</p>}
    {edicion.publicada_en
      ? <Button variant="secondary" onClick={() => setEdicion({ ...edicion, id: null, numero: null, publicada_en: null })}>Crear borrador a partir de esta versión</Button>
      : <div className="flex flex-wrap gap-2">
        <Button variant="secondary" disabled={guardar.isPending} onClick={() => guardar.mutate(false)}>Guardar borrador</Button>
        <Button disabled={guardar.isPending} onClick={() => guardar.mutate(true)}>Guardar y publicar</Button>
      </div>}
  </Card>;
}
