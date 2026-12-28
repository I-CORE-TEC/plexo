import { useState } from "react";
import { Icon } from "@/components/icons";
import { Badge, Button, Card } from "@/components/ui";

export const categorias = { medicamento: "Medicamentos", tratamiento: "Tratamientos y sesiones", discapacidad: "Discapacidad" };

const normalizar = texto => texto.trim().toLocaleLowerCase("es").normalize("NFD").replace(/\p{M}/gu, "");
const columnas = "grid grid-cols-[minmax(0,1.55fr)_1.15fr_0.65fr_1fr_14rem] items-center gap-4 px-6";

function agrupar(prestaciones, catalogo, filtro, incluirVacios) {
  const grupos = new Map(catalogo.map(g => [g.id, { ...g, filas: new Map() }]));
  const buscar = normalizar(filtro);
  for (const prestacion of prestaciones) {
    // Cada versión conserva el grupo que tenía cuando fue configurada.
    for (const version of prestacion.versiones) {
      const grupo = grupos.get(version.grupo_id);
      if (!grupo || !normalizar([grupo.nombre, prestacion.nombre, prestacion.codigo].join(" ")).includes(buscar)) continue;
      const { filas } = grupo;
      if (!filas.has(prestacion.id)) filas.set(prestacion.id, { prestacion, versiones: [] });
      filas.get(prestacion.id).versiones.push(version);
    }
  }
  return Array.from(grupos.values()).filter(g => g.filas.size || ((g.activo || incluirVacios) && normalizar(g.nombre).includes(buscar))).sort((a, b) => a.nombre.localeCompare(b.nombre, "es"));
}

function FilaVersion({ prestacion, version, abrir, vistaPrevia, children }) {
  const publicada = Boolean(version.publicada_en);
  return <div className={columnas + " py-4 text-sm"}>
    <div className="min-w-0 break-words">{children}</div>
    <span>{categorias[version.categoria]}</span>
    <span>{version.tipo === "cronica" ? "Crónica" : "Uso único"}</span>
    <span><Badge tone={publicada ? "green" : "amber"} className="h-6 px-2">
      {publicada ? `Publicada · v${version.numero}` : "Borrador"}
    </Badge></span>
    <div className="flex justify-end gap-2">
      <Button size="sm" variant="secondary" onClick={() => abrir(prestacion, version)}>
        <Icon name={publicada ? "eye" : "edit"} size={15} />{publicada ? "Ver" : "Editar"}
      </Button>
      {publicada
        ? <Button size="sm" variant="ghost" className="text-accent" onClick={() => abrir(prestacion, version, true)}>
            <Icon name="plus" size={15} />Nueva versión
          </Button>
        : <Button size="sm" variant="ghost" className="text-accent" onClick={() => vistaPrevia(prestacion, version)}>
            <Icon name="eye" size={16} />Vista previa
          </Button>}
    </div>
  </div>;
}

function FilaPrestacion({ prestacion, versiones, ...acciones }) {
  const [expandida, setExpandida] = useState(false);
  // La API devuelve primero la versión de creación más reciente.
  const [principal, ...otras] = versiones;
  return <div role="group" aria-label={prestacion.nombre} className="border-t border-borde">
    <FilaVersion prestacion={prestacion} version={principal} {...acciones}>
      <div className="font-semibold">{prestacion.nombre}</div>
      {otras.length > 0 && <button type="button" aria-expanded={expandida}
        className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
        onClick={() => setExpandida(!expandida)}>
        <Icon name="chevronRight" size={14} className={expandida ? "rotate-90" : ""} />
        Otras versiones ({otras.length})
      </button>}
    </FilaVersion>
    {expandida && otras.map(v => <div key={v.id} className="border-t border-borde bg-superficie-2">
      <FilaVersion prestacion={prestacion} version={v} {...acciones}>
        <span className="text-texto-suave">Desde {v.vigente_desde.split("-").reverse().join("/")}</span>
      </FilaVersion>
    </div>)}
  </div>;
}

export default function CatalogoPrestaciones({ prestaciones, grupos: catalogo, incluirVacios = false, crear, filtro, abrir, vistaPrevia }) {
  const grupos = agrupar(prestaciones, catalogo, filtro, incluirVacios);
  return <div className="space-y-6">
    {!grupos.length && <Card className="p-8 text-center text-texto-suave">
      {filtro ? "No hay coincidencias para esta búsqueda." : "Todavía no hay prestaciones configuradas."}
    </Card>}
    {grupos.map(({ id, nombre, filas, activo }) => <Card key={id} role="region" aria-label={nombre} className="overflow-hidden">
      <div className="flex items-center gap-3 px-6 py-4">
        <span className="rounded-md bg-accent-50 p-2 text-accent"><Icon name="layers" size={19} /></span>
        <h2 className="break-words text-lg font-bold">{nombre}</h2>
        {!activo && <Badge>Inactivo</Badge>}
        <span className="ml-auto whitespace-nowrap text-sm text-texto-suave">
          {filas.size} {filas.size === 1 ? "prestación" : "prestaciones"}
        </span>
        {activo && <Button size="sm" variant="secondary" onClick={() => crear(id)}>
          <Icon name="plus" size={15} />Nueva prestación
        </Button>}
      </div>
      {!filas.size ? <p className="border-t border-borde px-6 py-5 text-sm text-texto-suave">Este grupo todavía no tiene prestaciones.</p> :
      <div className="overflow-x-auto">
        <div className="min-w-[880px]">
          <div className={columnas + " border-t border-borde bg-superficie-2 py-2.5 text-xs font-semibold text-texto-suave"}>
            <span>Prestación</span><span>Categoría</span><span>Tipo</span><span>Estado</span>
            <span className="pr-3 text-right">Acciones</span>
          </div>
          {Array.from(filas.values()).map(fila => <FilaPrestacion key={fila.prestacion.id}
            {...fila} abrir={abrir} vistaPrevia={vistaPrevia} />)}
        </div>
      </div>}
    </Card>)}
  </div>;
}
