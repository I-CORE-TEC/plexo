import { useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { api } from "@/api/client";
import { query, useAccion, useLista } from "@/api/queries";
import { useInstitucion } from "@/auth/InstitutionContext";
import { Icon } from "@/components/icons";
import { Badge, Button, Field, Input, Modal, Spinner, Textarea } from "@/components/ui";
import { EstadoError } from "@/components/ui/estados";
import { useToast } from "@/components/ui/toast";

const PACS_CAIDO = "El servidor de imágenes no responde. El resto de la historia clínica sigue disponible; probá de nuevo en unos minutos.";
const pacsCaido = (e) => e?.status === 503;
const soloFecha = (iso) => (iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}` : "sin fecha");

/** Imágenes asociadas a los estudios. Sin servidor de imágenes, no aparece nada. */
export function useImagenes(ciudadanoId) {
  const { institucion } = useInstitucion();
  const servicio = useQuery({
    queryKey: ["imagenes-disponible", institucion?.id],
    queryFn: () => api.get(`/imagenes/disponible/?institucion=${institucion.id}`),
    enabled: !!institucion?.id, staleTime: 5 * 60 * 1000,
  });
  const disponible = Boolean(servicio.data?.disponible);
  const q = useLista("imagenes", { ciudadano: ciudadanoId, pageSize: 200 }, { enabled: disponible });
  return { disponible, error: q.error, de: (estudio) => q.filas.filter((r) => r.estudio === estudio && r.estado !== "rechazada") };
}

/** `admiteAsociar`: falso en un estudio de laboratorio, que no tiene imágenes. */
export function ImagenesDeEstudio({ estudio, referencias, admiteAsociar }) {
  const toast = useToast();
  const { puedeVer } = useInstitucion();
  const [dialogo, setDialogo] = useState(null);
  const [abriendo, setAbriendo] = useState(null);
  const puedeAsociar = admiteAsociar && puedeVer("solicitud_estudios");
  const puedeRevisar = puedeVer("config_institucional");

  async function abrir(referencia) {
    // La ventana se abre antes de pedir el enlace: si se abriera después, el
    // navegador la bloquearía por no venir de un clic.
    const ventana = window.open("", "_blank");
    if (!ventana) { toast.error("El navegador bloqueó la ventana del visor. Permití las ventanas emergentes de este sitio."); return; }
    ventana.opener = null;
    ventana.document.title = "Abriendo imágenes…";
    setAbriendo(referencia.id);
    try {
      ventana.location.replace((await api.post(`/imagenes/${referencia.id}/abrir/`, {})).url);
    } catch (e) {
      ventana.close();
      if (pacsCaido(e)) toast.error(PACS_CAIDO);
      else toast.deError(e, "No se pudieron abrir las imágenes.");
    } finally {
      setAbriendo(null);
    }
  }

  if (!referencias.length && !puedeAsociar) return null;
  return (
    <div className="mt-3 w-full border-t border-division pt-2.5">
      {referencias.map((r) => (
        <div key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-1.5">
          <div className="min-w-0 flex-1 basis-56">
            <div className="text-md font-medium">Imágenes · {r.descripcion || r.modalidad || "estudio"}</div>
            <div className="text-sm text-texto-debil">{[r.modalidad, soloFecha(r.fecha), `asociadas por ${r.asociada_por_nombre}`].filter(Boolean).join(" · ")}</div>
            {r.estado === "revision" && <ul className="mt-1 list-disc pl-5 text-sm">{r.diferencias.map((d) => <li key={d}>{d}</li>)}</ul>}
          </div>
          {r.estado === "confirmada" ? (
            <Button size="sm" variant="secondary" disabled={abriendo === r.id} onClick={() => abrir(r)}>
              <Icon name="eye" size={14} /> {abriendo === r.id ? "Abriendo…" : "Ver imágenes"}
              <span className="sr-only"> en una ventana nueva</span>
            </Button>
          ) : <div className="flex flex-wrap items-center gap-2">
            <Badge tone="amber">A revisar por un administrador</Badge>
            {puedeRevisar && <Button size="sm" variant="secondary" onClick={() => setDialogo({ tipo: "revisar", r })}>Revisar</Button>}
          </div>}
        </div>
      ))}
      {puedeAsociar && !referencias.length ? (
        <Button size="sm" variant="ghost" aria-label={`Asociar imágenes a ${estudio.tipo}`} onClick={() => setDialogo({ tipo: "asociar" })}>
          <Icon name="plus" size={14} /> Asociar imágenes
        </Button>
      ) : null}
      {dialogo?.tipo === "asociar" && <AsociarModal estudio={estudio} onClose={() => setDialogo(null)} />}
      {dialogo?.tipo === "revisar" && <RevisarModal referencia={dialogo.r} onClose={() => setDialogo(null)} />}
    </div>
  );
}

function AsociarModal({ estudio, onClose }) {
  const toast = useToast();
  const [escrito, setEscrito] = useState("");
  const [uid, setUid] = useState("");
  const q = useQuery({
    queryKey: ["imagenes-candidatos", estudio.id, uid],
    queryFn: () => api.get(`/imagenes/candidatos/${query({ estudio: estudio.id, uid })}`),
    retry: false, gcTime: 0,
  });
  const asociar = useAccion((c) => api.post("/imagenes/", { estudio: estudio.id, study_uid: c.study_uid }), {
    onSuccess: (r) => {
      if (r.estado === "confirmada") toast.ok("Imágenes asociadas al estudio.");
      else toast.error("Los datos del paciente no coinciden. Un administrador tiene que revisarlo antes de poder abrirlas.");
      onClose();
    },
    onError: (e) => (pacsCaido(e) ? toast.error(PACS_CAIDO) : toast.deError(e, "No se pudieron asociar las imágenes.")),
  });
  return (
    <Modal title={`Asociar imágenes · ${estudio.tipo}`} width={620} onClose={onClose}
      footer={<Button variant="secondary" onClick={onClose}>Cerrar</Button>}>
      <p className="mb-3 text-md">{uid ? "Resultado de la búsqueda por identificador." : "Estudios del servidor de imágenes con el documento del paciente."}</p>
      {q.isFetching ? <Spinner label="Consultando el servidor de imágenes…" />
        : pacsCaido(q.error) ? (
          <div role="alert" className="flex flex-wrap items-center justify-between gap-2 text-md">
            <span className="min-w-0 flex-1 basis-56">{PACS_CAIDO}</span>
            <Button size="sm" variant="secondary" onClick={() => q.refetch()}>Reintentar</Button>
          </div>
        )
        : q.error ? <EstadoError error={q.error} onReintentar={q.refetch} />
          : !q.data.length ? <p className="text-md text-texto-debil">No se encontró ningún estudio.</p>
            : <ul className="divide-y divide-division">
              {q.data.map((c) => (
                <li key={c.study_uid} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                  <div className="min-w-0 flex-1 basis-56">
                    <div className="text-md font-medium">{c.descripcion || "Sin descripción"}</div>
                    <div className="text-sm text-texto-debil">{[c.modalidad, soloFecha(c.fecha)].filter(Boolean).join(" · ")}</div>
                    {c.diferencias.map((d) => <div key={d} className="text-sm font-semibold text-danger">! {d}</div>)}
                  </div>
                  {c.ya_asociado ? <Badge tone="gray">Ya asociado</Badge>
                    : <Button size="sm" variant="secondary" disabled={asociar.isPending} onClick={() => asociar.mutate(c)}>
                      {c.diferencias.length ? "Enviar a revisión" : "Asociar"}
                    </Button>}
                </li>
              ))}
            </ul>}
      <form className="mt-4 flex flex-wrap items-end gap-2 border-t border-division pt-4" onSubmit={(e) => { e.preventDefault(); setUid(escrito.trim()); }}>
        <div className="min-w-0 flex-1 basis-56">
          <Field label="¿No aparece? Buscá por identificador (Study UID)"><Input value={escrito} maxLength={64} onChange={(e) => setEscrito(e.target.value)} /></Field>
        </div>
        <Button type="submit" variant="secondary">Buscar</Button>
      </form>
    </Modal>
  );
}

function RevisarModal({ referencia, onClose }) {
  const toast = useToast();
  const [motivo, setMotivo] = useState("");
  const revisar = useAccion((confirmar) => api.post(`/imagenes/${referencia.id}/revisar/`, { confirmar, motivo }), {
    onSuccess: (_r, confirmar) => { toast.ok(confirmar ? "Asociación confirmada." : "Asociación descartada."); onClose(); },
    onError: (e) => toast.deError(e, "No se pudo guardar la revisión."),
  });
  const q = useQuery({
    queryKey: ["imagenes-comparar", referencia.id], queryFn: () => api.get(`/imagenes/${referencia.id}/comparar/`), retry: false, gcTime: 0,
  });
  const listo = motivo.trim().length >= 5 && !revisar.isPending;
  // Rechazar se puede siempre; para confirmar hay que haber visto los dos datos.
  const puedeConfirmar = listo && Boolean(q.data);
  return (
    <Modal title="Revisar imágenes" onClose={onClose} footer={<>
      <Button variant="secondary" disabled={!listo} onClick={() => revisar.mutate(false)}>No son de este paciente</Button>
      <Button disabled={!puedeConfirmar} onClick={() => revisar.mutate(true)}>Confirmar que son suyas</Button>
    </>}>
      <p className="text-md">Los datos que traen las imágenes no coinciden con la ficha:</p>
      {q.isLoading ? <Spinner label="Consultando el servidor de imágenes…" /> : q.error ? (
        <div role="alert" className="my-3 flex flex-wrap items-center justify-between gap-2 text-md">
          <span className="min-w-0 flex-1 basis-56">{pacsCaido(q.error) ? PACS_CAIDO : "No se pudieron comparar los datos."}</span>
          <Button size="sm" variant="secondary" onClick={() => q.refetch()}>Reintentar</Button>
        </div>
      ) : (
        <div className="my-3 overflow-x-auto">
          <table className="w-full border-collapse text-left text-md">
            <thead className="bg-superficie-2 text-sm text-texto-debil"><tr>
              <th scope="col" className="px-3 py-2"><span className="sr-only">Dato</span></th>
              <th scope="col" className="px-3 py-2">En las imágenes</th><th scope="col" className="px-3 py-2">En la ficha</th>
            </tr></thead>
            <tbody>{[["Apellido", "apellido"], ["Nombre", "nombre"], ["Documento", "documento"], ["Nacimiento", "nacimiento"]].map(([titulo, k]) => (
              <tr key={k} className="border-t border-division">
                <th scope="row" className="px-3 py-2 font-semibold">{titulo}</th>
                {[q.data.recibido, q.data.ficha].map((d, i) => <td key={i} className="px-3 py-2">{(k === "nacimiento" ? d[k] && soloFecha(d[k]) : d[k]) || "—"}</td>)}
              </tr>))}</tbody>
          </table>
        </div>
      )}
      <Field label="Motivo de la decisión" hint="Al menos cinco letras. Queda registrado."><Textarea value={motivo} maxLength={300} onChange={(e) => setMotivo(e.target.value)} /></Field>
    </Modal>
  );
}
