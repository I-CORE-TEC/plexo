import { Button, Field, Input, Select } from "@/components/ui";
import { operadores, reglasDe, sinValor } from "./condiciones";

const nombres = {
  es: "Es igual a", no_es: "Es distinto de", eq: "Es igual a", ne: "Es distinto de",
  gt: "Mayor que", ge: "Mayor o igual a", lt: "Menor que", le: "Menor o igual a",
  es_alguno: "Es alguno de", incluye: "Incluye", no_incluye: "No incluye", incluye_alguno: "Incluye alguno de",
  anterior: "Anterior a", posterior: "Posterior a", edad_igual: "Edad igual a", edad_menor: "Edad menor a",
  edad_mayor: "Edad mayor a", edad_entre: "Edad entre", vacio: "Está vacío", completo: "Está completo",
  adjuntado: "Con adjunto", no_adjuntado: "Sin adjunto",
};

function Selector({ label, valor, cambiar, opciones }) {
  return <Field label={label}><Select aria-label={label} value={valor} onChange={e => cambiar(e.target.value)}>
    {Object.entries(opciones).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
  </Select></Field>;
}

export default function Visibilidad({ fila, anteriores, actualizar }) {
  const reglas = reglasDe(fila.visible_si);
  const modo = fila.visible_si?.modo || "todas";
  const cambiar = (lista, combinacion = modo) => actualizar({ visible_si: lista.length ? { modo: combinacion, reglas: lista } : null });
  if (!anteriores.length && !reglas.length) return null;
  return <div className="col-span-full space-y-3 rounded-lg border border-borde bg-fondo p-3">
    {reglas.length > 1 && <Selector label="Mostrar si se cumple" valor={modo}
      opciones={{ todas: "Todas las reglas (Y)", alguna: "Alguna regla (O)" }} cambiar={v => cambiar(reglas, v)} />}
    {(reglas.length ? reglas : [{}]).map((r, i) => {
      const origen = anteriores.find(c => c.clave === r.campo);
      const tipo = origen?.tipo;
      const opciones = [...(operadores[tipo] || []), ...(tipo === "archivo" ? [] : ["completo", "vacio"])];
      const op = r.op || opciones[0];
      const poner = regla => cambiar([...reglas.slice(0, i), regla, ...reglas.slice(i + 1)]);
      const quitar = () => cambiar(reglas.filter((_, j) => j !== i));
      const valor = v => poner({ ...r, op, valor: v });
      const lista = ["es_alguno", "incluye_alguno"].includes(op);
      return <div key={i} className="grid grid-cols-2 gap-3">
        <Selector label="Mostrar cuando" valor={r.campo || ""} opciones={{ "": reglas.length > 1 ? "Elegí una pregunta" : "Siempre visible",
          ...Object.fromEntries(anteriores.map(c => [c.clave, c.etiqueta || c.clave])) }}
          cambiar={campo => {
            if (!campo) return quitar();
            const fuente = anteriores.find(c => c.clave === campo);
            poner({ campo, op: operadores[fuente.tipo][0], valor: "", ...(fuente.repetida ? { filas: "alguna" } : {}) });
          }} />
        {origen && <>
          <Selector label="Operador" valor={op} opciones={Object.fromEntries(opciones.map(k => [k, nombres[k]]))}
            cambiar={v => poner({ ...r, op: v, valor: v === "edad_entre" ? ["", ""] : ["es_alguno","incluye_alguno"].includes(v) ? [] : "" })} />
          {origen.repetida && <Selector label="Evaluar en" valor={r.filas || "alguna"}
            opciones={{ alguna: "Alguna fila", todas: "Todas las filas", ninguna: "Ninguna fila" }} cambiar={filas => poner({ ...r, filas })} />}
          {!sinValor.includes(op) && (lista ? <div className="col-span-full flex flex-wrap gap-3">
            {origen.opciones.map(v => <label key={v} className="text-sm"><input type="checkbox" checked={r.valor.includes(v)}
              onChange={e => valor(e.target.checked ? [...r.valor, v] : r.valor.filter(x => x !== v))} /> {v}</label>)}
          </div> : origen.opciones && ["seleccion", "multiple"].includes(tipo) ?
            <Selector label="Respuesta esperada" opciones={{ "": "Seleccioná", ...Object.fromEntries(origen.opciones.map(v => [v,v])) }} valor={r.valor} cambiar={valor} /> :
            op === "edad_entre" ? ["Desde", "Hasta"].map((label, j) => <Field key={j} label={label}>
              <Input type="number" min="0" value={r.valor[j]} onChange={e => valor(r.valor.map((v,k) => k === j ? e.target.value : v))} />
            </Field>) : <Field label="Respuesta esperada"><Input aria-label="Respuesta esperada" value={r.valor ?? ""}
              type={op.startsWith("edad_") || tipo === "numero" ? "number" : tipo === "fecha" ? "date" : "text"}
              onChange={e => valor(e.target.value)} /></Field>)}
        </>}
        {reglas.length > 0 && <div className="self-end"><Button size="sm" variant="ghost" onClick={quitar}>Quitar regla</Button></div>}
      </div>;
    })}
    {reglas.length > 0 && <Button size="sm" variant="secondary" onClick={() => cambiar([...reglas, {}])}>Agregar regla</Button>}
  </div>;
}
