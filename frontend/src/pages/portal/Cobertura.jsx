import { useCoberturaPortal } from "@/api/portal";

import { Consulta, Vacio } from "./comun";
import { diaMesAnio, pesos } from "./datos";
import { Cabecera, Fila, Insignia, TAMANO, Tarjeta, TEXTO } from "./ui";

const TONO_AUTORIZACION = { aprobada: "verde", rechazada: "rojo", pendiente: "ambar", observada: "ambar" };
const TONO_COPAGO = { reservada: "ambar", realizada: "verde", liberada: "gris" };

const vigencia = (a) => (a.vigencia_desde && a.vigencia_hasta ? `Vigente del ${diaMesAnio(a.vigencia_desde)} al ${diaMesAnio(a.vigencia_hasta)}` : null);

function Autorizacion({ a, ultimo }) {
  const cantidad = a.estado === "aprobada" ? `${a.cantidad_aprobada} de ${a.cantidad_solicitada} aprobadas` : `${a.cantidad_solicitada} solicitadas`;
  const detalle = [cantidad, vigencia(a), a.estado === "rechazada" && a.motivo ? `Motivo: ${a.motivo}` : null].filter(Boolean).join(" · ");
  return <li><Fila titulo={a.prestacion} detalle={detalle}
    extremo={<Insignia tono={TONO_AUTORIZACION[a.estado] || "gris"}>{a.estado_display}</Insignia>} ultimo={ultimo && !a.retiros?.length} />
    {a.retiros?.map((retiro, i) => <Fila key={`${retiro.desde}:${i}`} titulo={`Retiro de ${retiro.producto}`}
      detalle={`${retiro.lugar} · Del ${diaMesAnio(retiro.desde)} al ${diaMesAnio(retiro.hasta)}`}
      ultimo={ultimo && i === a.retiros.length - 1} />)}
  </li>;
}

function Copago({ c, ultimo }) {
  const detalle = [diaMesAnio(c.fecha), `Reservado ${pesos(c.importe_reservado)}`, c.importe_aceptado != null ? `Aceptado ${pesos(c.importe_aceptado)}` : null, c.institucion].filter(Boolean).join(" · ");
  return <li><Fila titulo={c.prestacion} detalle={detalle}
    extremo={<Insignia tono={TONO_COPAGO[c.estado] || "gris"}>{c.estado_display}</Insignia>} ultimo={ultimo} /></li>;
}

/** Una sección de la tarjeta: título, lista o texto de vacío. */
function Seccion({ id, titulo, vacio, items, fila }) {
  return <section aria-labelledby={id} className="border-t border-borde">
    <h2 id={id} className={`px-4 pt-3 ${TEXTO.filaDetalle} font-semibold uppercase tracking-wide`}>{titulo}</h2>
    {items.length
      ? <ul>{items.map((x, i) => fila(x, i === items.length - 1))}</ul>
      : <p className={`px-4 py-3 ${TEXTO.filaDetalle}`}>{vacio}</p>}
  </section>;
}

/**
 * Las afiliaciones vigentes por documento (#121). `confirmada`: una institución
 * vinculó la afiliación a esta persona. Si no, sólo coincide el documento del
 * padrón del financiador, y se dice así. Usa las filas de Figma; la pantalla en
 * sí no está en el diseño.
 */
export function Cobertura() {
  const coberturas = useCoberturaPortal();
  return <>
    <Cabecera titulo="Mi cobertura" atras="/mi/inicio" />
    <Consulta consulta={coberturas} cargando="Cargando tu cobertura…" error="No pudimos cargar tu cobertura."
      vacio={<Vacio icono="idCard" titulo="No encontramos una cobertura vigente">Si tenés obra social o prepaga, presentá la credencial en la institución: la registran al atenderte.</Vacio>}>
      {(lista) => <div className="space-y-4">
        {lista.map((c) => <Tarjeta key={c.id} className="overflow-hidden">
          <div className="border-b border-borde px-4 py-3.5">
            <strong className={`block ${TAMANO.t17} font-semibold`}>{c.financiador}</strong>
            <span className={TEXTO.filaDetalle}>{[c.financiador_tipo, c.plan].filter(Boolean).join(" · ")}</span>
          </div>
          <Fila titulo="Número de afiliado" detalle={c.numero} />
          <Fila titulo="Vigente desde" detalle={diaMesAnio(c.desde)} />
          <Fila titulo={c.confirmada ? "Confirmada por tu institución" : "Según tu documento"}
            detalle={c.confirmada ? null : "Figura en el padrón con tu número de documento. Ninguna institución la verificó todavía."}
            extremo={<Insignia tono={c.confirmada ? "verde" : "gris"}>{c.confirmada ? "Confirmada" : "Sin verificar"}</Insignia>} ultimo />
          <Seccion id={`aut-${c.id}`} titulo="Autorizaciones" vacio="Sin autorizaciones registradas" items={c.autorizaciones || []}
            fila={(a, ultimo) => <Autorizacion key={a.id} a={a} ultimo={ultimo} />} />
          <Seccion id={`cop-${c.id}`} titulo="Copagos" vacio="Sin copagos registrados" items={c.copagos || []}
            fila={(x, ultimo) => <Copago key={x.id} c={x} ultimo={ultimo} />} />
        </Tarjeta>)}
      </div>}
    </Consulta>
  </>;
}
