// Reintegros al afiliado (#508): bandeja y ficha de las áreas del financiador.
// La ficha abierta y los filtros viven en la URL: se pueden enlazar y el botón
// «Atrás» funciona.
import { useEffect } from "react";
import { useSearchParams } from "react-router-dom";

import Bandeja from "./Bandeja";
import Ficha from "./Ficha";
import { conFiltros } from "./reintegros";

export default function Reintegros({ organizacion, usuarioId }) {
  const [params, setParams] = useSearchParams();
  const id = /^\d+$/.test(params.get("reintegro") || "") ? params.get("reintegro") : "";
  const scope = ["reintegros", usuarioId, organizacion.id];
  const ruta = `/reintegros/financiadores/${organizacion.id}/solicitudes/`;
  const buscarDe = (cambios) => `?${conFiltros(params, cambios)}`;
  useEffect(() => { if (id) window.scrollTo?.(0, 0); }, [id]);
  return id
    ? <Ficha key={id} id={id} ruta={ruta} scope={scope} buscarDe={buscarDe} />
    : <Bandeja ruta={ruta} scope={scope} params={params} setParams={setParams} buscarDe={buscarDe} />;
}
