import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { api } from "@/api/client";
import { POR_PAGINA } from "@/api/queries";
import { Button, Card, Field, Input, Spinner } from "@/components/ui";
import { EstadoVacio } from "@/components/ui/estados";
import { Buscador } from "@/components/ui/filtros";
import { fechaHora } from "@/lib/format";
import { Paginacion } from "@/components/ui/paginacion";
import { ErrorAutorizacion } from "./DetalleAutorizacion";
import { InformesInternaciones } from "./InternacionesFinanciador";
import { consultaEmitidas, textoPrestaciones, textoVigencia } from "./autorizacionesEmitidas.js";

/** Autorizaciones emitidas (#387): consulta para Liquidaciones, visible a todo miembro del financiador. */
export default function AutorizacionesEmitidas({ organizacion, scope }) {
  const [verInformes, setVerInformes] = useState(false);
  const [texto, setTexto] = useState("");
  const [search, setSearch] = useState("");
  const [desde, setDesde] = useState("");
  const [hasta, setHasta] = useState("");
  const [pagina, setPagina] = useState(1);
  useEffect(() => {
    if (texto.trim() === search) return undefined;
    const espera = setTimeout(() => { setSearch(texto.trim()); setPagina(1); }, 300);
    return () => clearTimeout(espera);
  }, [texto, search]);
  const query = consultaEmitidas({ financiador: organizacion.id, search, desde, hasta, page: pagina, pageSize: POR_PAGINA });
  const consulta = useQuery({
    queryKey: [...scope, "autorizaciones-emitidas", query.toString()],
    queryFn: () => api.get(`/autorizaciones-cobertura/emitidas/?${query}`),
    gcTime: 0, retry: false,
  });
  const filas = consulta.data?.results || [];
  const cambiarFecha = (poner) => (event) => { poner(event.target.value); setPagina(1); };
  return <div className="space-y-5">
    <Button variant="secondary" aria-expanded={verInformes} onClick={() => setVerInformes(!verInformes)}>
      {verInformes ? "Volver a autorizaciones emitidas" : "Informes de auditoría de terreno"}
    </Button>
    {verInformes ? <InformesInternaciones financiador={organizacion.id} scope={scope} /> : <>
    <div className="grid gap-3 sm:grid-cols-[1.4fr_1fr_1fr] sm:items-end">
      <Buscador className="sm:mb-0.5" aria-label="Buscar por número, afiliado o prestador" placeholder="Buscar por número, afiliado o prestador" maxLength={120} valor={texto} onChange={setTexto} />
      <Field label="Emitida desde"><Input size="sm" type="date" max={hasta || undefined} value={desde} onChange={cambiarFecha(setDesde)} /></Field>
      <Field label="Emitida hasta"><Input size="sm" type="date" min={desde || undefined} value={hasta} onChange={cambiarFecha(setHasta)} /></Field>
    </div>
    <Card className="overflow-hidden">{consulta.isLoading ? <Spinner label="Consultando autorizaciones emitidas…" /> : consulta.error ? <div className="p-4"><ErrorAutorizacion error={consulta.error} reintentar={consulta.refetch} />{pagina > 1 && <Button className="mt-3" variant="secondary" onClick={() => setPagina(1)}>Volver a la primera página</Button>}</div> : <>
      {!filas.length ? <EstadoVacio titulo="No hay autorizaciones emitidas para estos filtros" detalle="Los comprobantes aparecerán acá al cerrarse las solicitudes aprobadas." /> : <div className="overflow-x-auto"><table className="w-full text-left text-sm">
        <thead className="border-b border-division bg-superficie-2 text-texto-debil"><tr>
          {["Número", "Afiliado", "Prestador", "Prestaciones", "Cantidad", "Vigencia", "Emitida", "PDF"].map((titulo) => <th key={titulo} scope="col" className="px-4 py-3 font-semibold">{titulo}</th>)}
        </tr></thead>
        <tbody className="divide-y divide-division">{filas.map((fila) => <tr key={fila.id}>
          <td className="whitespace-nowrap px-4 py-3 align-top font-medium text-texto">{fila.numero}</td>
          <td className="px-4 py-3 align-top"><span className="font-medium text-texto">{fila.afiliado_nombre}</span><p className="mt-1 text-xs text-texto-debil">{fila.afiliado_numero}</p></td>
          <td className="px-4 py-3 align-top">{fila.prestador || fila.institucion || <span className="text-texto-debil">Sin prestador</span>}</td>
          <td className="px-4 py-3 align-top"><ul className="space-y-1">{textoPrestaciones(fila.prestaciones).map((linea) => <li key={linea}>{linea}</li>)}</ul></td>
          <td className="px-4 py-3 align-top">{fila.cantidad}</td>
          <td className="px-4 py-3 align-top">{textoVigencia(fila.vigencia_desde, fila.vigencia_hasta)}</td>
          <td className="px-4 py-3 align-top">{fechaHora(fila.emitido_en)}</td>
          <td className="px-4 py-3 align-top"><DescargaComprobante solicitud={fila.solicitud} numero={fila.numero} financiador={organizacion.id} /></td>
        </tr>)}</tbody>
      </table></div>}
      <Paginacion pagina={pagina} total={consulta.data?.count ?? 0} tamanio={POR_PAGINA} onCambiar={setPagina}
        etiqueta={["autorización", "autorizaciones"]} cargando={consulta.isFetching} />
    </>}</Card>
    </>}
  </div>;
}

function DescargaComprobante({ solicitud, numero, financiador }) {
  const contenedor = useRef(null);
  const enVuelo = useRef(false);
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState(null);
  const vigente = () => Boolean(contenedor.current?.isConnected);
  async function descargar() {
    if (enVuelo.current) return;
    enVuelo.current = true; setOcupado(true); setError(null);
    try { await api.download(`/autorizaciones-cobertura/${solicitud}/comprobante/?financiador=${financiador}`, `${numero || "comprobante"}.pdf`, vigente); }
    catch (e) { if (vigente()) setError(e); }
    finally { enVuelo.current = false; if (vigente()) setOcupado(false); }
  }
  return <span ref={contenedor} className="inline-flex flex-col items-start gap-1">
    <Button type="button" size="sm" variant="secondary" disabled={ocupado} aria-label={`Descargar PDF de ${numero}`} onClick={descargar}>{ocupado ? "Descargando…" : "PDF"}</Button>
    {error && <ErrorAutorizacion error={error} />}
  </span>;
}
