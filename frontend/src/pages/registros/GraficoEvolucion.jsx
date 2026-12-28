import {
  CartesianGrid, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";

import { desvioDe, rangoDe, valorDe } from "@/lib/laboratorio";

/*
 * Evolución de un análisis: un solo código LOINC y una sola unidad (#515).
 *
 * El eje horizontal es tiempo real y no «una columna por estudio»: dos valores
 * del mismo día y otro de hace un año no pueden verse equidistantes.
 */
const DIA = 86400000;
const corta = (ms) => new Date(ms).toLocaleDateString("es-AR", { day: "2-digit", month: "2-digit", year: "2-digit" });

/** Una fecha sin hora se ubica al mediodía local: a medianoche UTC se vería el día anterior. */
export const momento = (iso) => new Date(iso.length === 10 ? `${iso}T12:00:00` : iso).getTime();

/** Marcas del eje en números redondos que cubren todos los valores. */
function marcas(abajo, arriba) {
  const tramo = (arriba - abajo || Math.abs(arriba) || 1) / 4;
  const base = 10 ** Math.floor(Math.log10(tramo));
  const paso = base * [1, 2, 2.5, 5, 10].find((m) => m * base >= tramo);
  const primera = Math.floor(abajo / paso);
  const ultima = Math.max(Math.ceil(arriba / paso), primera + 1);
  return Array.from({ length: ultima - primera + 1 }, (_, i) => (primera + i) * paso);
}

// Fuera de rango es un rombo relleno; sin confirmar, el contorno solo.
function Punto({ cx, cy, payload }) {
  if (cx == null || cy == null) return null;
  const { r } = payload;
  const estilo = {
    fill: r.estado === "confirmado" ? "var(--color-accent)" : "var(--color-superficie)",
    stroke: r.estado === "confirmado" ? "var(--color-superficie)" : "var(--color-accent)",
    strokeWidth: 2,
  };
  return desvioDe(r)
    ? <rect x={cx - 5} y={cy - 5} width={10} height={10} transform={`rotate(45 ${cx} ${cy})`} {...estilo} />
    : <circle cx={cx} cy={cy} r={5} {...estilo} />;
}

function Detalle({ active, payload, unidad }) {
  const r = payload?.[0]?.payload?.r;
  if (!active || !r) return null;
  const desvio = desvioDe(r);
  return (
    <div role="tooltip" className="rounded-md border border-borde bg-superficie px-3 py-2 text-sm shadow-dropdown">
      <div className="text-md font-bold">{valorDe(r)} {unidad}</div>
      <div className="text-texto-debil">{corta(momento(r.fecha))}</div>
      {desvio && <div className="font-semibold">{desvio.marca} {desvio.texto}</div>}
      {rangoDe(r) && <div className="text-texto-debil">Referencia: {rangoDe(r)}</div>}
      {r.estado !== "confirmado" && <div className="text-texto-debil">Sin confirmar</div>}
    </div>
  );
}

export default function GraficoEvolucion({ serie, unidad, nombre }) {
  const datos = serie.map((r) => ({ t: momento(r.fecha), v: Number(r.valor_numerico), r }));
  // La banda sólo se dibuja si todos los informes usaron el mismo rango: pintar
  // el último haría ver como alterado un valor que con su método era normal.
  const [primero] = serie;
  const mismoRango = serie.every((r) => r.rango_minimo === primero.rango_minimo && r.rango_maximo === primero.rango_maximo);
  const minimo = mismoRango && primero.rango_minimo !== null ? Number(primero.rango_minimo) : null;
  const maximo = mismoRango && primero.rango_maximo !== null ? Number(primero.rango_maximo) : null;
  const banda = minimo !== null && maximo !== null;
  const conRango = [...datos.map((d) => d.v), ...[minimo, maximo].filter((x) => x !== null)];
  const ejeY = marcas(Math.min(...conRango), Math.max(...conRango));
  const [desde, hasta] = [datos[0].t, datos[datos.length - 1].t];
  const aire = Math.max((hasta - desde) * 0.05, DIA);
  const numero = new Intl.NumberFormat("es-AR", { maximumSignificantDigits: 4 });

  return (
    <div>
      <div role="img" aria-label={`Evolución de ${nombre} en ${unidad || "valores sin unidad"}. Los valores están en la tabla.`}
        className="h-64 w-full min-w-0">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={datos} margin={{ top: 12, right: 16, bottom: 4, left: 0 }} accessibilityLayer={false}>
            <CartesianGrid vertical={false} stroke="var(--color-division)" />
            {banda && <ReferenceArea y1={minimo} y2={maximo} fill="var(--color-texto-debil)" fillOpacity={0.12} />}
            {!banda && [minimo, maximo].map((y) => y !== null && (
              <ReferenceLine key={y} y={y} stroke="var(--color-texto-debil)" strokeDasharray="4 4" />
            ))}
            <XAxis dataKey="t" type="number" scale="time" domain={[desde - aire, hasta + aire]} tickFormatter={corta}
              tick={{ fill: "var(--color-texto-debil)", fontSize: 12 }} tickLine={false} minTickGap={24} />
            <YAxis domain={[ejeY[0], ejeY[ejeY.length - 1]]} ticks={ejeY} width={52} tickFormatter={(v) => numero.format(v)}
              tick={{ fill: "var(--color-texto-debil)", fontSize: 12 }} axisLine={false} tickLine={false} />
            <Tooltip content={<Detalle unidad={unidad} />} cursor={{ stroke: "var(--color-texto-debil)" }} />
            <Line dataKey="v" stroke="var(--color-accent)" strokeWidth={2} dot={<Punto />} activeDot={<Punto />}
              isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <p className="mt-2 text-sm text-texto-debil">
        ● dentro del rango o sin rango · ◆ fuera de rango · contorno vacío: sin confirmar.{" "}
        {banda ? "La banda gris es el rango de referencia."
          : !mismoRango && "El rango de referencia cambió entre informes: está en la tabla, valor por valor."}
        {serie.some((r) => r.comparador) && " Un valor con < o > se dibuja en su límite."}
      </p>
    </div>
  );
}
