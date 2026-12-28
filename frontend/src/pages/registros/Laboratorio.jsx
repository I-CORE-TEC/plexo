import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { api } from "@/api/client";
import { useAccion, useDetalle, useLista } from "@/api/queries";
import { useInstitucion } from "@/auth/InstitutionContext";
import { Badge, Button, Field, Modal, Spinner, Tabs, Textarea } from "@/components/ui";
import { EstadoError } from "@/components/ui/estados";
import { FiltroSelect, useFiltroUrl } from "@/components/ui/filtros";
import SelectorBuscable from "@/components/ui/SelectorBuscable";
import { TablaRecurso } from "@/components/ui/tabla";
import { useToast } from "@/components/ui/toast";
import { fechaHora, plural } from "@/lib/format";
import { conComa, decimal, unidadDe } from "@/lib/laboratorio";

/*
 * Lo que el laboratorio deja para hacer (#515, #517): resultados que nadie
 * confirmó, y mensajes que no se pudieron cargar solos.
 *
 * El listado de mensajes no muestra de quién es cada mensaje: para resolverlo hay que
 * abrirlo, y esa apertura queda registrada a nombre de quien lo abre.
 */
const TONOS = { recibido: "info", procesado: "green", revision: "amber", error: "error", rechazado: "gray", descartado: "gray" };
const VISTAS = [
  { value: "revision", label: "Para revisar" }, { value: "error", label: "Con error" },
  { value: "recibido", label: "En espera" }, { value: "procesado", label: "Procesados" },
  { value: "descartado", label: "Descartados" }, { value: "rechazado", label: "Rechazados al recibir" },
];
const PENDIENTES = ["revision", "error"];
const numero = (v) => (/^[<>=]*-?\d+(\.\d+)?$/.test(v) ? decimal(v) : v);
const fechaCorta = (iso) => (iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}` : "—");

export default function Laboratorio() {
  const { institucion } = useInstitucion();
  const [vista, setVista] = useFiltroUrl("vista", "confirmar");
  const pendientes = useLista("mensajes-hl7", { institucion: institucion?.id, pendientes: 1, pageSize: 1 }, { enabled: !!institucion?.id });
  return (
    <div className="px-lg py-[26px] sm:px-[30px]">
      <h2 className="mb-3 text-xl font-bold">Laboratorio</h2>
      <Tabs variant="underline" className="mb-[18px]" valor={vista} onChange={setVista} tabs={[
        { key: "confirmar", label: "Por confirmar" },
        { key: "mensajes", label: "Mensajes a revisar", cuenta: pendientes.data?.count || undefined },
      ]} />
      {vista === "mensajes" ? <Mensajes /> : <PorConfirmar />}
    </div>
  );
}

function PorConfirmar() {
  const { institucion } = useInstitucion();
  const navigate = useNavigate();
  return <>
    <p className="mb-3.5 text-md text-texto-debil">
      Estudios con resultados que ningún profesional confirmó. Primero, los que el laboratorio marcó como críticos.
    </p>
    <TablaRecurso
      clave="porConfirmar"
      recurso="estudios-por-confirmar"
      params={{ institucion: institucion?.id }}
      opcionesConsulta={{ enabled: !!institucion?.id }}
      onRowClick={(e) => navigate(`/pacientes/${e.ciudadano}?tab=estudios#estudio-${e.id}`)}
      vacio={{ titulo: "No hay resultados por confirmar", detalle: "Acá aparecen los que envía un laboratorio y los que se cargan a mano." }}
      columnas={[
        { key: "paciente", label: "Paciente", render: (e) => <div>
          <div className="font-semibold">{e.paciente}</div>
          {e.criticos > 0 && <Badge tone="error">{plural(e.criticos, "crítico", "críticos")}</Badge>}
        </div> },
        { key: "tipo", label: "Estudio", render: (e) => <div><div>{e.tipo}</div><div className="text-sm text-texto-debil">{e.origen || "Carga manual"}</div></div> },
        { key: "fecha", label: "Fecha", render: (e) => <span className="whitespace-nowrap">{fechaCorta(e.fecha)}</span> },
        { key: "sin_confirmar", label: "Sin confirmar", render: (e) => e.sin_confirmar },
        { key: "fuera_de_rango", label: "Fuera de rango", render: (e) => e.fuera_de_rango || "—" },
      ]}
    />
  </>;
}

function Mensajes() {
  const { institucion } = useInstitucion();
  const [estado, setEstado] = useFiltroUrl("estado", "");
  const [abierto, setAbierto] = useState(null);
  return <>
      <p className="mb-3.5 text-md text-texto-debil">
        Los mensajes que coinciden con un paciente se cargan solos, sin confirmar. Acá quedan los que necesitan una decisión.
      </p>
      <TablaRecurso
        clave="hl7"
        recurso="mensajes-hl7"
        params={{ institucion: institucion?.id, ...(estado ? { estado } : { pendientes: 1 }) }}
        ordenInicial="-recibido_at"
        opcionesConsulta={{ enabled: !!institucion?.id }}
        onRowClick={(m) => setAbierto(m.id)}
        barra={<FiltroSelect etiqueta="Estado del mensaje" valor={estado} onChange={setEstado} opciones={VISTAS} todos="Pendientes" />}
        vacio={{ titulo: estado ? "Ningún mensaje en ese estado" : "No hay mensajes para resolver", detalle: "Los mensajes aparecen cuando un laboratorio habilitado envía resultados a esta institución." }}
        columnas={[
          { key: "recibido_at", label: "Recibido", orden: "recibido_at", render: (m) => <span className="whitespace-nowrap">{fechaHora(m.recibido_at)}</span> },
          { key: "prestador_nombre", label: "Laboratorio", render: (m) => <div><div className="font-semibold">{m.prestador_nombre}</div><div className="text-sm text-texto-debil">Mensaje {m.control_id || "sin identificador"}</div></div> },
          { key: "estado", label: "Estado", render: (m) => <Badge tone={TONOS[m.estado]}>{m.estado_display}</Badge> },
          { key: "motivo", label: "Qué pasó", render: (m) => m.motivo_display || "—" },
        ]}
      />
      {abierto && <MensajeModal key={abierto} id={abierto} onClose={() => setAbierto(null)} />}
  </>;
}

function MensajeModal({ id, onClose }) {
  const toast = useToast();
  const { puedeVer, institucion } = useInstitucion();
  const q = useDetalle("mensajes-hl7", id, { gcTime: 0 });
  const [motivo, setMotivo] = useState("");
  const [elegido, setElegido] = useState(null);
  const [busqueda, setBusqueda] = useState("");
  const [termino, setTermino] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setTermino(busqueda.trim()), 300);
    return () => clearTimeout(t);
  }, [busqueda]);
  const m = q.data;
  // El listado de pacientes enmascara el documento; para comparar hace falta la ficha.
  const ficha = useDetalle("ciudadanos", elegido?.id, { gcTime: 0 });
  const enFicha = elegido
    ? ficha.data && { nombre: `${ficha.data.apellido}, ${ficha.data.nombre}`, documento: ficha.data.documento, nacimiento: ficha.data.fecha_nacimiento }
    : m?.candidato;
  const pendiente = m && PENDIENTES.includes(m.estado) && puedeVer("solicitud_estudios");
  const pacientes = useLista("ciudadanos", { institucion: institucion?.id, search: termino, pageSize: 10 }, { enabled: Boolean(pendiente && termino.length > 2) });

  const resolver = useAccion(({ accion, cuerpo }) => api.post(`/mensajes-hl7/${id}/${accion}/`, cuerpo), {
    invalida: ["lista", "detalle"],
    onSuccess: (r) => {
      if (PENDIENTES.includes(r.estado)) { toast.error(r.motivo_display || "El mensaje sigue pendiente."); return; }
      toast.ok(r.estado === "descartado" ? "Mensaje descartado." : "Resultados cargados, sin confirmar.");
      onClose();
    },
    onError: (e) => toast.deError(e, "No se pudo resolver el mensaje."),
  });
  const sinMotivo = motivo.trim().length < 5 || resolver.isPending;
  const valorDistinto = m?.motivo === "valor_distinto";
  const retiro = m?.motivo === "retiro_de_resultado";

  return (
    <Modal title="Mensaje de laboratorio" width={760} onClose={onClose} footer={<Button variant="secondary" onClick={onClose}>Cerrar</Button>}>
      {q.isLoading ? <Spinner /> : q.error ? <EstadoError error={q.error} onReintentar={q.refetch} /> : <div className="flex flex-col gap-5">
        <div>
          <div className="flex flex-wrap items-center gap-2"><strong>{m.prestador_nombre}</strong><Badge tone={TONOS[m.estado]}>{m.estado_display}</Badge></div>
          {m.motivo_display && <p className="mt-1.5 text-md">{m.motivo_display}</p>}
        </div>

        {m.paciente && <section aria-label="Datos del paciente">
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-md">
              <thead className="bg-superficie-2 text-sm text-texto-debil"><tr>
                <th scope="col" className="px-3 py-2"><span className="sr-only">Dato</span></th>
                <th scope="col" className="px-3 py-2">En el mensaje</th><th scope="col" className="px-3 py-2">{elegido ? "En la ficha elegida" : "En la ficha"}</th>
              </tr></thead>
              <tbody>{[
                ["Paciente", `${m.paciente.apellido}, ${m.paciente.nombre}`, enFicha?.nombre],
                ["Documento", m.paciente.documento, enFicha?.documento],
                ["Nacimiento", fechaCorta(m.paciente.nacimiento), enFicha && fechaCorta(enFicha.nacimiento)],
              ].map(([dato, a, b]) => <tr key={dato} className="border-t border-division">
                <th scope="row" className="px-3 py-2 font-semibold">{dato}</th><td className="px-3 py-2">{a || "—"}</td><td className="px-3 py-2">{b || "—"}</td>
              </tr>)}</tbody>
            </table>
          </div>
          {!m.candidato && !elegido && <p className="mt-2 text-sm text-texto-debil">Ningún paciente de la institución tiene ese documento.</p>}
          {!elegido && m.candidato?.diferencias.map((d) => <p key={d} className="mt-1 text-sm font-semibold text-danger">! {d}</p>)}
        </section>}

        {m.informes.map((i, n) => <section key={n} aria-label={i.nombre || "Informe"}>
          <h3 className="text-md font-bold">{i.nombre || "Informe"} <span className="font-normal text-texto-debil">· N.º {i.numero || "sin número"}</span></h3>
          <ul className="mt-1 divide-y divide-division">{i.lineas.map((x, k) => (
            <li key={k} className="flex flex-wrap justify-between gap-x-4 py-1.5 text-md">
              <span>{x.analisis}</span>
              <span className="min-w-0 break-words"><strong className="whitespace-pre-line">{numero(x.valor)} {unidadDe(x.unidad)}</strong>{x.rango && <span className="text-sm text-texto-debil"> · Referencia: {conComa(x.rango)}</span>}
                {x.actual && <span className="block text-sm">Hoy en la historia: <strong>{numero(x.actual.valor)} {unidadDe(x.actual.unidad)}</strong> · {x.actual.estado}</span>}
              </span>
            </li>))}</ul>
        </section>)}

        {m.candidato && (valorDistinto || retiro || m.estado === "procesado") && (
          <Link className="self-start text-md font-semibold text-accent hover:underline" to={`/pacientes/${m.candidato.id}?tab=estudios`}>Abrir los estudios del paciente</Link>
        )}

        {pendiente && <section aria-label="Resolver" className="flex flex-col gap-3 rounded-md border border-borde p-4">
          <h3 className="text-md font-bold">Resolver</h3>
          <Field label="Motivo de la decisión" hint="Al menos cinco letras. Queda registrado con tu nombre."><Textarea value={motivo} maxLength={250} onChange={(e) => setMotivo(e.target.value)} /></Field>
          {valorDistinto ? (
            <Button className="self-start" disabled={sinMotivo} onClick={() => resolver.mutate({ accion: "reprocesar", cuerpo: { motivo, aceptar_cambios: true } })}>Aceptar el cambio del laboratorio</Button>
          ) : retiro ? (
            <p className="text-md">En los estudios del paciente, anulá el resultado si está sin confirmar y volvé a intentar. Si ya está confirmado, corregilo ahí y descartá este mensaje.</p>
          ) : m.paciente && <>
            <SelectorBuscable label="Asignar a un paciente" value={elegido} onChange={setElegido} search={busqueda} onSearchChange={setBusqueda}
              placeholder="Buscar por nombre o documento" loading={pacientes.isFetching || busqueda.trim() !== termino}
              error={pacientes.error ? "No se pudo buscar." : null} onRetry={pacientes.refetch}
              options={termino.length > 2 ? pacientes.filas.map((c) => ({ id: c.id, label: `${c.apellido}, ${c.nombre} · ${c.documento || "sin documento"}` })) : []}
              emptyMessage={termino.length > 2 ? "Ningún paciente coincide." : "Escribí al menos tres letras o números."} />
            <Button className="self-start" disabled={sinMotivo || !elegido || !ficha.data} onClick={() => resolver.mutate({ accion: "asignar", cuerpo: { ciudadano: elegido.id, motivo } })}>Asignar y cargar resultados</Button>
            {elegido && <p className="text-sm">Compará los datos del mensaje con los de la ficha elegida, arriba, antes de asignar.</p>}
          </>}
          <div className="flex flex-wrap gap-2 border-t border-division pt-3">
            {!valorDistinto && <Button variant="secondary" disabled={resolver.isPending} onClick={() => resolver.mutate({ accion: "reprocesar", cuerpo: { motivo } })}>Volver a intentar</Button>}
            <Button variant="secondary" disabled={sinMotivo} onClick={() => resolver.mutate({ accion: "descartar", cuerpo: { motivo } })}>Descartar sin cargar</Button>
          </div>
        </section>}

        <details className="text-sm"><summary className="cursor-pointer font-semibold">Historial del mensaje ({m.eventos.length})</summary>
          <ul className="mt-1.5 flex flex-col gap-1">{m.eventos.map((e) => <li key={e.id}>{fechaHora(e.momento)} · {e.tipo_display}{e.usuario_nombre && ` · ${e.usuario_nombre}`}{e.detalle && ` · ${e.detalle}`}</li>)}</ul>
        </details>
      </div>}
    </Modal>
  );
}
