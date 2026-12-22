import { useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { mensajePortal, portal } from "@/api/portal";

import { Alerta, Aviso } from "./comun";
import { Boton, Cabecera, Campo, CLASE_CAMPO, Tarjeta } from "./ui";

export function Surge() {
  const [documento, setDocumento] = useState("");
  const [numero, setNumero] = useState("");
  const [filtro, setFiltro] = useState("");
  const datosAfiliacion = { documento, numero_afiliado: numero };
  const ingreso = useMutation({
    mutationFn: () => portal.post("/surge/ingreso/", datosAfiliacion),
  });

  const formulario = useMutation({
    mutationFn: (prestacion) => portal.post(`/surge/prestaciones/${prestacion.id}/`, datosAfiliacion),
  });

  if (formulario.isSuccess) return <FormularioPrestacion esquema={formulario.data} volver={formulario.reset} />;

  if (ingreso.isSuccess) {
    const prestaciones = ingreso.data.prestaciones.filter((prestacion) =>
      prestacion.nombre.toLocaleLowerCase("es-AR").includes(filtro.trim().toLocaleLowerCase("es-AR"))
    );
    return <div className="space-y-4">
      <Cabecera titulo="Elegir prestación" atras="/mi/inicio">{ingreso.data.financiador}</Cabecera>
      <Campo etiqueta="Buscar prestación">
        <input className={CLASE_CAMPO} value={filtro} onChange={(e) => setFiltro(e.target.value)} />
      </Campo>
      {formulario.isError && <Alerta>{mensajePortal(formulario.error, "No pudimos abrir el formulario.")}</Alerta>}
      {formulario.isPending && <p role="status">Cargando formulario…</p>}
      {prestaciones.length ? <ul className="space-y-2">
        {prestaciones.map((prestacion) => <li key={prestacion.id}>
          <button type="button" disabled={formulario.isPending}
            className="w-full rounded-lg border border-borde bg-superficie px-4 py-3 text-left hover:bg-accent-50 focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-50"
            onClick={() => formulario.mutate(prestacion)}>
            <span className="block font-semibold">{prestacion.nombre}</span>
            <span className="text-sm text-texto-suave">{CATEGORIAS[prestacion.categoria]} · {prestacion.tipo === "cronica" ? "Crónica" : "Uso único"}</span>
          </button>
        </li>)}
      </ul> : <Aviso>{filtro ? "No hay prestaciones que coincidan con la búsqueda." : "No hay prestaciones publicadas disponibles."}</Aviso>}
      <Boton variante="secundario" onClick={() => { ingreso.reset(); formulario.reset(); setFiltro(""); }}>Volver a validar afiliación</Boton>
    </div>;
  }

  function validar(evento) {
    evento.preventDefault();
    ingreso.mutate();
  }

  return <div className="space-y-4">
    <Cabecera titulo="Solicitudes de cobertura" atras="/mi/inicio">
      Ingresá los datos de tu afiliación para validarla con tu obra social.
    </Cabecera>
    <Tarjeta className="p-4">
      <form onSubmit={validar} className="space-y-4">
        <Campo etiqueta="DNI">
          <input className={CLASE_CAMPO} inputMode="numeric" value={documento} pattern="[0-9. ]+"
            required maxLength={30} disabled={ingreso.isPending} onChange={(e) => {
              setDocumento(e.target.value);
              ingreso.reset();
            }} />
        </Campo>
        <Campo etiqueta="Número de afiliado">
          <input className={CLASE_CAMPO} value={numero} required maxLength={80} disabled={ingreso.isPending}
            onChange={(e) => {
              setNumero(e.target.value);
              ingreso.reset();
            }} />
        </Campo>
        {ingreso.isError && <Alerta>{ingreso.error.status === 429
          ? "Alcanzaste el límite de intentos. Volvé a intentar más tarde."
          : mensajePortal(ingreso.error, "No pudimos validar tu afiliación.")}</Alerta>}
        <Boton type="submit" disabled={ingreso.isPending}>{ingreso.isPending ? "Validando…" : "Validar afiliación"}</Boton>
      </form>
    </Tarjeta>
  </div>;
}


const CATEGORIAS = { medicamento: "Medicamentos", tratamiento: "Tratamientos y sesiones", discapacidad: "Discapacidad" };

function FormularioPrestacion({ esquema, volver }) {
  const [respuestas, setRespuestas] = useState({});
  const activas = {};
  const secciones = [];
  const filas = [
    ...esquema.campos.map((fila) => ({ ...fila, documento: false })),
    ...esquema.documentos.map((fila) => ({ ...fila, documento: true })),
  ];
  for (const fila of filas) {
    const condicion = fila.visible_si;
    if (condicion && activas[condicion.campo] !== condicion.valor) continue;
    if (!fila.documento) activas[fila.clave] = respuestas[fila.clave] ?? "";
    const grupo = fila.grupo || (fila.documento ? "Documentos" : "");
    if (secciones.at(-1)?.grupo !== grupo) secciones.push({ grupo, filas: [] });
    secciones.at(-1).filas.push(fila);
  }

  function control(fila) {
    const valor = respuestas[fila.clave] ?? "";
    const cambiar = (evento) => setRespuestas((actuales) => ({ ...actuales, [fila.clave]: evento.target.value }));
    if (fila.documento || fila.tipo === "archivo") {
      return <p className="text-sm text-texto-suave" aria-label="Requisito de archivo">
        Adjunto{fila.limite_mb ? ` · Hasta ${fila.limite_mb} MB` : ""}
      </p>;
    }
    if (fila.tipo === "seleccion") {
      return <select className={CLASE_CAMPO} value={valor} onChange={cambiar} required={fila.obligatorio}>
        <option value="">Seleccioná</option>
        {fila.opciones.map((opcion) => <option key={opcion}>{opcion}</option>)}
      </select>;
    }
    return <input className={CLASE_CAMPO} type={{ numero: "number", fecha: "date" }[fila.tipo] || "text"}
      value={valor} min={fila.minimo ?? undefined} max={fila.maximo ?? undefined}
      required={fila.obligatorio} onChange={cambiar} />;
  }

  return <div className="space-y-4">
    <Cabecera titulo={esquema.nombre}>Formulario versión {esquema.version}</Cabecera>
    <Aviso>Vista del formulario. La carga de adjuntos y el envío estarán disponibles cuando se habilite la presentación de solicitudes.</Aviso>
    {secciones.map(({ grupo, filas: requisitos }, i) => <Tarjeta key={i} className="space-y-3 p-4">
      {grupo && <h2 className="font-semibold">{grupo}</h2>}
      {requisitos.map((fila) => <Campo key={`${fila.documento}-${fila.clave}`}
        etiqueta={`${fila.etiqueta || fila.clave}${fila.obligatorio ? " *" : ""}`} ayuda={fila.ayuda}>
        {control(fila)}
      </Campo>)}
    </Tarjeta>)}
    <Boton variante="secundario" onClick={volver}>Volver a las prestaciones</Boton>
  </div>;
}
