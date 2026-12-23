import { useQuery } from "@tanstack/react-query";

import { importeARS } from "@/api/finanzas";
import { portal } from "@/api/portal";

import { Aviso, Consulta, ErrorConsulta, Vacio } from "./comun";
import { Boton, Cabecera, Fila, Insignia, Tarjeta } from "./ui";

// Reintegros del afiliado (#508): consultas y piezas que comparten el inicio, la
// lista, el alta (`ReintegroNuevo`) y la ficha (`ReintegroDetalle`).

export const CLAVE_REINTEGROS = ["portal", "reintegros"];

export function useOpcionesReintegro() {
  return useQuery({ queryKey: [...CLAVE_REINTEGROS, "opciones"], queryFn: () => portal.get("/reintegros/opciones/") });
}

export function useReintegros() {
  return useQuery({ queryKey: [...CLAVE_REINTEGROS, "lista"], queryFn: () => portal.get("/reintegros/") });
}

const TONOS = { mesa: "acento", documentacion: "ambar", auditoria: "acento", autorizado: "verde", rechazado: "rojo" };

export function EstadoReintegro({ reintegro }) {
  return <Insignia tono={TONOS[reintegro.estado] || "gris"}>{reintegro.estado_etiqueta}</Insignia>;
}

const FECHA_HORA = new Intl.DateTimeFormat("es-AR", {
  timeZone: "America/Argentina/Buenos_Aires", day: "2-digit", month: "2-digit", year: "numeric",
  hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});
const FECHA = new Intl.DateTimeFormat("es-AR", {
  timeZone: "America/Argentina/Buenos_Aires", day: "2-digit", month: "2-digit", year: "numeric",
});
export const fechaYHora = (iso) => FECHA_HORA.format(new Date(iso));
export const fechaDe = (iso) => FECHA.format(new Date(iso));

/** Par «dato / valor» de una ficha o de la revisión. */
export function Dato({ nombre, children }) {
  return <div className="flex flex-wrap justify-between gap-x-3 border-b border-borde py-2.5 last:border-b-0">
    <dt className="text-sm text-texto-suave">{nombre}</dt>
    <dd className="min-w-0 text-sm font-medium [overflow-wrap:anywhere]">{children}</dd>
  </div>;
}

export const SIN_AFILIACION = "No encontramos una afiliación vigente a tu nombre en una obra social que reciba reintegros por este portal.";

export function MisReintegros() {
  const lista = useReintegros();
  const opciones = useOpcionesReintegro();
  const habilitado = opciones.data?.afiliaciones.length > 0;
  const sinAfiliacion = opciones.data && !habilitado;

  return <div className="flex flex-1 flex-col gap-4">
    <Cabecera titulo="Mis reintegros" atras="/mi/inicio" />
    <Consulta consulta={lista} cargando="Cargando tus reintegros…" error="No pudimos cargar tus reintegros.">{(datos) => {
      if (!datos.length) {
        if (opciones.isPending) return <p role="status" className="text-sm text-texto-suave">Cargando…</p>;
        if (sinAfiliacion) return <Vacio icono="shieldCheck" titulo="Por ahora no podés pedir reintegros">{SIN_AFILIACION}</Vacio>;
        return <Vacio icono="fileText" titulo="Todavía no pediste reintegros">Si pagaste una prestación, podés pedir que te devuelvan el dinero.</Vacio>;
      }
      // Primero lo que espera una respuesta de la persona.
      const ordenados = [...datos].sort((a, b) => (b.estado === "documentacion") - (a.estado === "documentacion"));
      return <>
        {ordenados[0].estado === "documentacion" && <Aviso>Te pedimos un documento. Respondé para que el trámite siga.</Aviso>}
        <Tarjeta className="overflow-hidden">
          {ordenados.map((r, i) => <Fila key={r.id} titulo={<span className="[overflow-wrap:anywhere]">{r.prestador}</span>}
            detalle={`${r.numero} · ${importeARS(r.importe).replace(" ", "\u00a0")}`} to={`/mi/reintegros/${r.id}`}
            extremo={<EstadoReintegro reintegro={r} />} ultimo={i === ordenados.length - 1} />)}
        </Tarjeta>
        {sinAfiliacion && <Aviso>{SIN_AFILIACION}</Aviso>}
      </>;
    }}</Consulta>
    {opciones.isError && opciones.data === undefined && <ErrorConsulta consulta={opciones} texto="No pudimos saber si podés pedir un reintegro." />}
    {habilitado && <div className="mt-auto pt-4"><Boton to="/mi/reintegros/nuevo">Pedir un reintegro</Boton></div>}
  </div>;
}
