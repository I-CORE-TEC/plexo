import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../../api/client";
import { Badge, Button, Checkbox, ConfirmDialog, Field, Input, Modal, Select, Spinner, Textarea } from "../../components/ui";
import { Icon } from "../../components/icons";
import { estadoCaso, estadoVersion } from "../../lib/dominio";
import { TIPOS_NODO, catDe } from "@/lib/nodos";
import { useToast } from "@/components/ui/toast";

const NODO_W = 200;
// Alto del nodo. Es FIJO, no un mínimo: las conexiones salen y entran a media
// altura, y con nodos de alto variable las flechas apuntaban al centro de un
// rectángulo que no era el que se veía. El alto alcanza para el título en dos
// líneas más una de detalle, que es todo lo que el nodo muestra.
const NODO_H = 96;
const GRID = 20; // paso de la grilla de puntos del lienzo (para snap-to-grid)
// Tamaño MÍNIMO del «mundo» del lienzo. Crece con el contenido: un flujo
// largo necesita más superficie, y con el mundo fijo los nodos que caían más
// allá del borde quedaban inalcanzables — pasaba al ordenar el diagrama
// automáticamente, que estira la cadena a lo ancho.
//
// El crecimiento va por saltos de 400px y no al milímetro: si siguiera cada
// arrastre, el minimapa cambiaría de escala mientras se mueve un nodo y
// dejaría de servir como referencia.
const MUNDO_MIN_W = 2200;
const MUNDO_MIN_H = 1300;
const PASO_MUNDO = 400;

function tamanoMundo(nodos) {
  const alBorde = (v, min) => Math.max(min, Math.ceil((v + 300) / PASO_MUNDO) * PASO_MUNDO);
  return {
    w: alBorde(Math.max(0, ...nodos.map((n) => n.x + NODO_W)), MUNDO_MIN_W),
    h: alBorde(Math.max(0, ...nodos.map((n) => n.y + NODO_H)), MUNDO_MIN_H),
  };
}
const PALETA = TIPOS_NODO.map((tipo) => ({ tipo, ...catDe(tipo) }));

// Ancho de ventana por debajo del cual el lienzo no entra entre los dos paneles
// laterales (188 + 300, más los 244 del menú del Shell). Por debajo, los paneles
// arrancan colapsados.
const ANCHO_COMODO = 1100;
const esAngosto = () => typeof window !== "undefined" && window.innerWidth < ANCHO_COMODO;
// Por debajo de este ancho el minimapa (168px) deja de orientar y sólo tapa
// media pantalla, encimándose además con la barra de zoom.
const LIENZO_MIN_MINIMAPA = 500;

// Operadores de regla en lenguaje natural (los usa el RuleBuilder y la etiqueta
// automática de las ramas de Decisión en el lienzo).
// Roles que pueden registrar una atención. No están todos los del sistema: un
// configurador o un admin no atienden pacientes, y ofrecerlos acá invitaría a
// modelar un flujo que después nadie puede ejecutar.
const ROLES_FIRMA = [
  { value: "medico", label: "Médico / profesional" },
  { value: "enfermeria", label: "Enfermería" },
  { value: "administrativo", label: "Administrativo" },
  { value: "jefe_area", label: "Jefe / Supervisor de área" },
];

const OPERADOR_LABEL = {
  "=": "es igual a", "!=": "es distinto de",
  ">": "mayor que", "<": "menor que", ">=": "mayor o igual que", "<=": "menor o igual que",
  contiene: "contiene", no_contiene: "no contiene",
  en: "es alguno de", no_en: "no es ninguno de",
  entre: "está entre", vacio: "está vacío", no_vacio: "tiene algún valor",
};

// Operadores que no llevan valor: preguntan por la presencia del dato.
const SIN_VALOR = new Set(["vacio", "no_vacio"]);
// Operadores cuyo valor es una lista separada por comas.
const CON_LISTA = new Set(["en", "no_en", "entre"]);

/**
 * Una condición guardada es una hoja `{campo, operador, valor}` o una compuesta
 * `{op, reglas}`. Acá se trabaja siempre con la lista, y al guardar se vuelve a
 * la forma mínima: así las conexiones de una sola regla —que son todas las ya
 * existentes— conservan su formato y no hace falta migrar nada.
 *
 * El motor admite anidar («(A y B) o C»); este constructor es plano. Cubre el
 * caso real («mayor de 65 Y dolor torácico») sin el costo de un editor de
 * árboles; si algún flujo lo necesita, la capacidad ya está del lado del motor.
 */
function condicionALista(cond) {
  if (!cond || (!cond.campo && !cond.reglas)) return { op: "y", reglas: [] };
  if (cond.reglas) return { op: cond.op || "y", reglas: cond.reglas.filter((r) => !r.reglas) };
  return { op: "y", reglas: [cond] };
}

function listaACondicion(op, reglas) {
  const utiles = reglas.filter((r) => r.campo);
  if (utiles.length === 0) return {};        // rama por defecto
  if (utiles.length === 1) return utiles[0]; // forma hoja, como estaba
  return { op, reglas: utiles };
}

// `max_page_size` de la paginación del backend (config/pagination.py).
const PAGINA_MAX = 200;

/**
 * El host de una URL configurada, para mostrarla en el lienzo.
 *
 * Es el dato que se quiere ver de un vistazo cuando la pregunta es «¿qué de
 * esto sale a internet y a dónde?». La URL entera no entra en un nodo de 184px
 * y una URL a medio escribir no tiene por qué romper el dibujo del flujo.
 */
function hostDe(url) {
  try {
    return new URL(String(url)).host;
  } catch {
    return "";
  }
}

/**
 * Trae TODAS las páginas de un listado, no la primera.
 *
 * La API pagina de a 25 y estos catálogos se leían con `d.results`: en una
 * institución con más de 25 formularios —uno por área es lo normal: admisión,
 * triage, consentimientos, enfermería— los siguientes no aparecían en el
 * desplegable del nodo y nada lo decía, la lista simplemente terminaba. Con los
 * grupos es peor: el paso queda sin responsable, y un nodo sin grupos es un paso
 * ABIERTO A TODOS. Y los campos de los formularios que quedaban afuera no se
 * podían usar en ninguna Decisión, con lo cual las reglas ya creadas sobre ellos
 * se dibujaban en el lienzo como «campo > 65».
 */
async function traerTodo(url) {
  const sep = url.includes("?") ? "&" : "?";
  const todo = [];
  // Cota dura: 50 páginas son 10.000 filas. Si una institución tuviera más, el
  // problema es otro y un bucle sin fin en el editor no lo arregla.
  for (let pagina = 1; pagina <= 50; pagina++) {
    const d = await api.get(`${url}${sep}page_size=${PAGINA_MAX}&page=${pagina}`);
    if (Array.isArray(d)) return d; // endpoints que no paginan
    todo.push(...(d.results || []));
    if (!d.next) break;
  }
  return todo;
}

export default function FlujoEditor() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [flujo, setFlujo] = useState(null);
  const [version, setVersionState] = useState(null); // versión completa (nodos+conexiones)
  const [verId, setVerId] = useState(null);
  /*
   * Selección de nodos.
   *
   * El conjunto es la ÚNICA fuente de verdad y `sel` se deriva de él: con dos
   * estados en paralelo (uno para la ficha y otro para las acciones masivas) se
   * desincronizan a la primera. La ficha sólo tiene sentido con un nodo elegido;
   * con varios aparece la barra de acciones del grupo.
   */
  const [seleccion, setSeleccion] = useState(() => new Set());
  const sel = seleccion.size === 1 ? [...seleccion][0] : null;
  const seleccionRef = useRef(seleccion);
  seleccionRef.current = seleccion;

  const seleccionarSolo = useCallback((id) => {
    setSeleccion(id == null ? new Set() : new Set([id]));
  }, []);
  const alternarSeleccion = useCallback((id) => setSeleccion((s) => {
    const n = new Set(s);
    if (n.has(id)) n.delete(id);
    else n.add(id);
    return n;
  }), []);
  // Alias para no reescribir las decenas de `setSel(...)` que ya existían.
  const setSel = seleccionarSolo;
  const [selConexion, setSelConexion] = useState(null); // id de conexión seleccionada en el lienzo
  const [hoverConn, setHoverConn] = useState(null); // id de conexión bajo el cursor
  const [hoverNodo, setHoverNodo] = useState(null); // id de nodo bajo el cursor
  const [problemas, setProblemas] = useState(null);
  const revisionValidacion = useRef(0);
  function setVersion(actualizacion) {
    revisionValidacion.current += 1;
    setProblemas((actual) => actual ? {
      ...actual, desactualizado: true, puede_publicar: false, problemas: [], errores: 0, avisos: 0,
    } : null);
    setVersionState(actualizacion);
  }
  const [conectarDesde, setConectarDesde] = useState(null);
  const [campos, setCampos] = useState([]); // campos disponibles para reglas
  const [cargando, setCargando] = useState(true);
  const [errorCarga, setErrorCarga] = useState(null);
  const [sim, setSim] = useState(null); // modo Probar: {current, valores, camino, fin}
  const [repro, setRepro] = useState(null); // Reproducir: {camino, idx}
  const [guardado, setGuardado] = useState("idle"); // idle | guardando | guardado | error
  const toast = useToast();
  const avisosDeshacer = useRef(new Set());
  useEffect(() => () => {
    for (const id of avisosDeshacer.current) toast.cerrar(id);
    avisosDeshacer.current.clear();
  }, [toast, id, verId]);
  const [publicando, setPublicando] = useState(false);
  const [creandoVersion, setCreandoVersion] = useState(false);
  const [validando, setValidando] = useState(false);
  const guardadoTimer = useRef(null);

  // Indicador de autosave (barra superior) + feedback de error de red.
  function marcarGuardando() { setGuardado("guardando"); }
  function marcarGuardado() {
    setGuardado("guardado");
    clearTimeout(guardadoTimer.current);
    guardadoTimer.current = setTimeout(() => setGuardado("idle"), 1800);
  }
  function mostrarToast(t) {
    const extra = t.accion ? { accion: { label: t.accion.label, onClick: t.accion.fn } } : undefined;
    const id = t.tipo === "error" ? toast.error(t.msg, extra) : toast.ok(t.msg, extra);
    if (t.accion) avisosDeshacer.current.add(id);
  }
  /**
   * Falla de guardado.
   *
   * El servidor manda el motivo escrito para leerse («Esta versión ya está
   * publicada y no se edita: los casos en curso están parados sobre estos nodos.
   * Sacá una versión nueva…»). Descartarlo y culpar siempre a la conexión hace
   * que la persona reintente, acomode diez nodos, y termine reportando «se cae
   * internet» en vez de «tengo que sacar una versión nueva», que es el botón que
   * tiene al lado. El texto de red queda para las fallas SIN respuesta.
   */
  function marcarError(e) {
    setGuardado("error");
    const detalle = typeof e?.data?.detail === "string" ? e.data.detail : null;
    mostrarToast({ tipo: "error", msg: detalle || "No se pudo guardar. Revisá tu conexión e intentá de nuevo." });
  }

  const cargarVersion = useCallback(async (vid) => {
    const v = await api.get(`/versiones-flujo/${vid}/`);
    setVersion(v);
  }, []);

  const cargarTodo = useCallback(async () => {
    setCargando(true);
    setErrorCarga(null);
    try {
      const f = await api.get(`/flujos/${id}/`);
      setFlujo(f);
      const v = (f.versiones || [])[0];
      if (v) {
        setVerId(v.id);
        await cargarVersion(v.id);
      }
      // Campos disponibles para reglas: los de los formularios de la institución.
      const fs = await traerTodo(`/formularios/?institucion=${f.institucion}`);
      const lista = fs.flatMap((form) =>
        (form.campos || []).map((c) => ({
          id: c.id, label: c.label, formulario: form.titulo, formularioId: form.id,
          opciones: c.opciones, tipo: c.tipo, requerido: c.requerido,
          // Unidad y rango: los usa el ensayo para pedir el número como lo va a
          // pedir la pantalla real (el motor rechaza lo que se salga del rango).
          unidad: c.unidad, minimo: c.minimo, maximo: c.maximo,
        }))
      );
      setCampos(lista);
    } catch (e) {
      setErrorCarga(e?.data?.detail || e?.message || "No se pudo cargar el flujo.");
    } finally {
      setCargando(false);
    }
  }, [id, cargarVersion]);

  useEffect(() => {
    cargarTodo();
  }, [cargarTodo]);

  // --- Drag de nodos (Pointer Events: mouse + touch + lápiz) ---------------
  const drag = useRef(null);
  const canvasRef = useRef(null);
  // Ref con la versión actual: el listener se monta una sola vez y lee de acá,
  // así no re-suscribimos en cada movimiento ni quedan listeners colgados.
  const versionRef = useRef(version);
  versionRef.current = version;

  /*
   * Una versión publicada NO se edita, y ahora la pantalla entera lo respeta.
   *
   * El servidor rechaza cualquier escritura del grafo —los casos en curso están
   * parados sobre esos nodos— con un mensaje escrito para leerse. El editor lo
   * decía sólo en un cartel: la paleta seguía invitando a agregar nodos, los
   * nodos se arrastraban, los campos del panel se editaban y el botón rojo
   * «Eliminar nodo» seguía ahí. La pantalla decía tres cosas contradictorias a la
   * vez —el cartel dice que no se edita, el nodo se ve movido como si se hubiera
   * guardado, y el toast culpa a la red—, así que se acomodaban diez nodos, se
   * cambiaban responsables, y al recargar no quedaba nada.
   */
  const soloLectura = !!version && version.estado !== "borrador";
  const [guardandoCircuito, setGuardandoCircuito] = useState(false);

  async function cambiarTipoCircuito(tipo) {
    if (soloLectura || guardandoCircuito) return;
    setGuardandoCircuito(true);
    marcarGuardando();
    const versionId = version.id;
    try {
      const actualizada = await api.patch(`/versiones-flujo/${versionId}/`, { tipo_circuito: tipo });
      setVersion((actual) => actual.id === versionId ? { ...actual, tipo_circuito: actualizada.tipo_circuito } : actual);
      marcarGuardado();
    } catch (e) { marcarError(e); }
    finally { setGuardandoCircuito(false); }
  }

  const [dragId, setDragId] = useState(null);
  // Arrastre de conexión desde el handle de salida de un nodo (línea-fantasma).
  const conn = useRef(null);
  const [ghost, setGhost] = useState(null); // { x1, y1, x2, y2 }
  // Zoom del lienzo (0.4–1.6). zoomRef permite leerlo desde los listeners de
  // puntero montados una sola vez sin re-suscribir.
  const [zoom, setZoom] = useState(1);
  const zoomRef = useRef(1);
  zoomRef.current = zoom;
  const scrollRef = useRef(null);
  // Se marca en cuanto la persona toca el zoom o desplaza el lienzo. El encuadre
  // inicial llega un frame después de que aparecen los nodos, y sin esto un giro
  // de rueda hecho en ese instante quedaba deshecho por el encuadre que venía
  // atrás: el lienzo «no respondía» al primer intento.
  const tocado = useRef(false);

  const LIMITE_ZOOM = [0.3, 2];
  const acotarZoom = (z) => Math.min(LIMITE_ZOOM[1], Math.max(LIMITE_ZOOM[0], +z.toFixed(3)));

  // Acercar/alejar con los botones de la barra de zoom.
  function zoomBoton(delta) {
    tocado.current = true;
    setZoom((z) => acotarZoom(z + delta));
  }

  /**
   * Zoom con la rueda, anclado al cursor.
   *
   * Anclarlo importa: si el zoom sale del origen, acercarse a un nodo del medio
   * del lienzo lo manda fuera de la pantalla y hay que volver a buscarlo. Con el
   * ancla, el punto que está bajo el mouse se queda donde está.
   *
   * Con Ctrl/Cmd —el gesto estándar de zoom, y el que hace el pellizco en un
   * trackpad— o con la rueda sola, porque en un flujo de 40 nodos moverse es
   * sobre todo acercarse y alejarse. Shift+rueda queda para el scroll lateral.
   */
  function onRueda(e) {
    if (e.shiftKey) return; // scroll horizontal del navegador
    const cont = scrollRef.current;
    if (!cont) return;
    e.preventDefault();

    tocado.current = true;
    const z = zoomRef.current;
    // deltaMode 1 = líneas (Firefox); se normaliza para que no salte de golpe.
    const paso = e.deltaMode === 1 ? e.deltaY * 16 : e.deltaY;
    const z2 = acotarZoom(z * Math.exp(-paso * 0.0015));
    if (z2 === z) return;

    const caja = cont.getBoundingClientRect();
    const mx = e.clientX - caja.left;
    const my = e.clientY - caja.top;
    // Punto del lienzo (sin escalar) que está bajo el cursor.
    const cx = (cont.scrollLeft + mx) / z;
    const cy = (cont.scrollTop + my) / z;

    setZoom(z2);
    // El scroll se ajusta después de que el sizer haya cambiado de tamaño.
    requestAnimationFrame(() => {
      cont.scrollLeft = Math.max(0, cx * z2 - mx);
      cont.scrollTop = Math.max(0, cy * z2 - my);
    });
  }

  /*
   * La rueda se suscribe a mano porque `onWheel` de React es pasivo y no puede
   * llamar a `preventDefault`.
   *
   * Se engancha con una ref-callback y no con un `useEffect`: mientras el flujo
   * carga, el editor devuelve un spinner y el contenedor del lienzo todavía no
   * existe, así que el efecto corría con `scrollRef.current` en null y el zoom
   * no se enganchaba nunca — sin ningún error a la vista. Con la ref-callback,
   * React avisa exactamente cuando el nodo entra y sale del DOM; no hay lista de
   * dependencias que adivinar.
   */
  const onRuedaRef = useRef(onRueda);
  onRuedaRef.current = onRueda;
  const manejarRueda = useCallback((e) => onRuedaRef.current(e), []);

  const montarScroll = useCallback((el) => {
    if (scrollRef.current) scrollRef.current.removeEventListener("wheel", manejarRueda);
    scrollRef.current = el;
    if (el) el.addEventListener("wheel", manejarRueda, { passive: false });
  }, [manejarRueda]);

  /* --- Desplazar el lienzo (pan) --------------------------------------------
   *
   * Arrastrar el fondo con el botón primario ya dibuja la marquesina de
   * selección, así que el desplazamiento necesita gestos propios. Se ofrecen los
   * tres que trae cualquier editor de diagramas, para que ninguno sea el único
   * camino:
   *
   *   · botón del medio, desde donde sea (incluso sobre un nodo);
   *   · barra espaciadora sostenida + arrastre;
   *   · herramienta «Mano» (tecla H; V vuelve a Selección), la única visible en
   *     pantalla y la que descubre quien no conoce las otras dos.
   *
   * Se intercepta en la FASE DE CAPTURA del viewport: si esperáramos al burbujeo,
   * el nodo o la marquesina ya se habrían quedado con el gesto.
   */
  const [herramienta, setHerramienta] = useState("sel"); // "sel" | "mano"
  const [espacio, setEspacio] = useState(false);
  const [paneando, setPaneando] = useState(false);
  const panRef = useRef(null);
  const modoMano = herramienta === "mano" || espacio;
  const modoManoRef = useRef(false);
  modoManoRef.current = modoMano;

  function onViewportPointerDown(e) {
    const cont = scrollRef.current;
    if (!cont) return;
    const conMano = modoManoRef.current && e.button === 0;
    const conRueda = e.button === 1;
    if (!conMano && !conRueda) return;
    // Cortar el evento acá evita tres cosas a la vez: la marquesina, el arrastre
    // del nodo que esté debajo y el autoscroll que Windows engancha al botón
    // del medio.
    e.preventDefault();
    e.stopPropagation();
    tocado.current = true;
    panRef.current = { x: e.clientX, y: e.clientY, sl: cont.scrollLeft, st: cont.scrollTop };
    setPaneando(true);
  }

  useEffect(() => {
    if (!paneando) return;
    function onMove(e) {
      const p = panRef.current, cont = scrollRef.current;
      if (!p || !cont) return;
      // El scroll se mueve al revés que el puntero: el lienzo sigue a la mano.
      cont.scrollLeft = p.sl - (e.clientX - p.x);
      cont.scrollTop = p.st - (e.clientY - p.y);
    }
    function terminar() { panRef.current = null; setPaneando(false); }
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", terminar);
    window.addEventListener("pointercancel", terminar);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", terminar);
      window.removeEventListener("pointercancel", terminar);
    };
  }, [paneando]);

  /*
   * Espacio sostenido y las teclas de herramienta.
   *
   * Va en su propio efecto, montado una sola vez: el bloque grande de atajos se
   * re-suscribe con cada cambio de selección, y un keyup de espacio que cayera
   * justo en ese hueco dejaría la mano pegada. `blur` cubre el caso de soltar la
   * tecla con la ventana en segundo plano (alt-tab), que no dispara keyup.
   */
  useEffect(() => {
    const enTexto = (t) => {
      const tag = t?.tagName;
      return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || t?.isContentEditable;
    };
    function onDown(e) {
      if (enTexto(e.target) || e.ctrlKey || e.metaKey || e.altKey) return;
      if (e.code === "Space") {
        // Sin esto el espacio scrollea la página mientras se arrastra.
        e.preventDefault();
        if (!e.repeat) setEspacio(true);
        return;
      }
      const k = e.key.toLowerCase();
      if (k === "h") setHerramienta("mano");
      else if (k === "v") setHerramienta("sel");
    }
    function onUp(e) { if (e.code === "Space") setEspacio(false); }
    function soltar() { setEspacio(false); }
    window.addEventListener("keydown", onDown);
    window.addEventListener("keyup", onUp);
    window.addEventListener("blur", soltar);
    return () => {
      window.removeEventListener("keydown", onDown);
      window.removeEventListener("keyup", onUp);
      window.removeEventListener("blur", soltar);
    };
  }, []);
  /**
   * Ordena el diagrama solo: columnas por profundidad, filas dentro de cada una.
   *
   * Sirve para dos momentos concretos: un flujo que creció a los tirones y quedó
   * enredado, y uno recién importado o duplicado donde todos los nodos están
   * amontonados.
   *
   * Se registra como UNA operación del historial. Es lo que lo hace usable:
   * alguien pasó un rato acomodando ese diagrama a mano y un clic no puede
   * perder ese trabajo sin vuelta atrás.
   */
  async function ordenar() {
    const v = versionRef.current;
    const nodos = v?.nodos || [];
    if (nodos.length < 2) return;

    /*
     * Profundidad por NIVELES desde el inicio (recorrido en anchura).
     *
     * No por «camino más largo»: un flujo clínico tiene ciclos —observar,
     * reevaluar, volver a observar— y ahí la relajación por camino más largo no
     * converge, sigue sumando una vuelta por pasada. Con este mismo flujo daba
     * columnas 0,1,2,3 y de golpe 47,48,49,50: el diagrama quedaba estirado
     * cuatro mil píxeles y fuera de la pantalla.
     *
     * Por niveles cada nodo se fija la primera vez que se lo alcanza, así que un
     * ciclo no lo mueve nunca más.
     */
    const salidas = new Map();
    for (const c of v.conexiones) {
      if (!salidas.has(c.origen)) salidas.set(c.origen, []);
      salidas.get(c.origen).push(c.destino);
    }
    const prof = new Map();
    const raiz = nodos.find((n) => n.tipo === "inicio") || nodos[0];
    let frontera = [raiz.id];
    prof.set(raiz.id, 0);
    let nivel = 0;
    while (frontera.length) {
      nivel += 1;
      const siguiente = [];
      for (const id of frontera) {
        for (const d of salidas.get(id) || []) {
          if (prof.has(d)) continue;
          prof.set(d, nivel);
          siguiente.push(d);
        }
      }
      frontera = siguiente;
    }
    // Los que no cuelgan del inicio (todavía sin conectar) van al final.
    for (const n of nodos) if (!prof.has(n.id)) prof.set(n.id, nivel);

    const columnas = new Map();
    for (const n of nodos) {
      const d = prof.get(n.id);
      if (!columnas.has(d)) columnas.set(d, []);
      columnas.get(d).push(n);
    }

    // Dentro de cada columna, se ordena por la altura promedio de los nodos que
    // apuntan a cada uno (baricentro). Es el truco barato que evita que las
    // conexiones se crucen: sin esto el orden sería arbitrario y el diagrama
    // ordenado quedaría más enredado que el original.
    const fila = new Map();
    for (const d of [...columnas.keys()].sort((a, b) => a - b)) {
      const lista = columnas.get(d);
      lista.sort((a, b) => {
        const centro = (n) => {
          const previos = v.conexiones
            .filter((c) => c.destino === n.id && fila.has(c.origen))
            .map((c) => fila.get(c.origen));
          return previos.length ? previos.reduce((s, x) => s + x, 0) / previos.length : n.y / 200;
        };
        return centro(a) - centro(b);
      });
      lista.forEach((n, i) => fila.set(n.id, i));
    }

    const PAD = 60;
    const GAP_X = 110;
    const GAP_Y = 40;
    const antes = new Map();
    const despues = new Map();
    for (const n of nodos) {
      antes.set(n.id, { x: n.x, y: n.y });
      despues.set(n.id, {
        x: PAD + prof.get(n.id) * (NODO_W + GAP_X),
        y: PAD + fila.get(n.id) * (NODO_H + GAP_Y),
      });
    }
    const quedaIgual = [...despues].every(([id, p]) => {
      const o = antes.get(id);
      return o.x === p.x && o.y === p.y;
    });
    if (quedaIgual) return;

    const mover = (m) => Promise.all([...m].map(([id, p]) => aplicarPos(id, p.x, p.y)));
    registrarCambio(() => mover(antes), () => mover(despues));
    // Se ESPERA a que las posiciones nuevas estén aplicadas antes de encuadrar:
    // `ajustar` lee el bounding box de `versionRef`, y lanzado un frame después
    // lo calculaba con las posiciones viejas y dejaba el lienzo mirando a un
    // lugar vacío.
    await mover(despues);
    // `label`, no `txt`: el Toast pinta `accion.label` y con la otra clave el
    // botón salía vacío, justo en la operación que reubica TODOS los nodos.
    mostrarToast({ tipo: "ok", msg: "Diagrama ordenado", accion: { label: "Deshacer", fn: deshacer } });
    ajustar();
  }

  // Ajustar al contenido: calcula el bounding box de los nodos, elige el zoom
  // que lo encuadra y centra el lienzo en esa zona.
  function ajustar(topeZoom = 2, pisoZoom = 0.3) {
    const ns = versionRef.current?.nodos || [];
    const cont = scrollRef.current;
    if (!ns.length || !cont) { setZoom(1); return; }
    const minX = Math.min(...ns.map((n) => n.x));
    const minY = Math.min(...ns.map((n) => n.y));
    const maxX = Math.max(...ns.map((n) => n.x + NODO_W));
    const maxY = Math.max(...ns.map((n) => n.y + NODO_H));
    const w = Math.max(1, maxX - minX), h = Math.max(1, maxY - minY);
    const pad = 80;
    const k = Math.min(topeZoom, Math.max(pisoZoom, Math.min((cont.clientWidth - pad) / w, (cont.clientHeight - pad) / h)));
    setZoom(k);
    requestAnimationFrame(() => {
      // Si el diagrama entra, se centra; si no entra (hay un piso de zoom para
      // que los nodos sigan siendo legibles), se alinea al comienzo. Centrar
      // algo más ancho que la pantalla deja el nodo de inicio cortado contra el
      // borde izquierdo, que es justo por donde uno empieza a leer.
      const sobraX = cont.clientWidth - w * k, sobraY = cont.clientHeight - h * k;
      cont.scrollLeft = Math.max(0, minX * k - (sobraX > 0 ? sobraX / 2 : pad / 2));
      cont.scrollTop = Math.max(0, minY * k - (sobraY > 0 ? sobraY / 2 : pad / 2));
    });
  }
  /*
   * Encuadre inicial.
   *
   * El editor abría siempre en el origen al 100 %: un flujo que no arranca
   * pegado a la esquina superior izquierda —o que es más ancho que la pantalla—
   * se veía cortado, y lo primero que había que hacer al entrar era buscarlo.
   * Ahora la vista entra encuadrada sobre el diagrama.
   *
   * El tope de 1 es a propósito: sin él, un flujo de tres nodos se abría
   * ampliado al 200 % y daba la impresión de estar dentro de un nodo.
   */
  const encuadrado = useRef(null);
  useEffect(() => {
    if (!version || !scrollRef.current) return;
    const clave = `${flujo?.id}:${verId}`;
    if (encuadrado.current === clave) return;
    encuadrado.current = clave;
    // Un frame de espera: los nodos recién montados todavía no tienen su
    // posición aplicada y el encuadre saldría del lienzo vacío.
    // Entre 0.6 y 1: por debajo de 0.6 los títulos de los nodos dejan de leerse
    // y el encuadre "completo" muestra un diagrama que no se entiende. Un flujo
    // muy largo entra recortado a propósito, empezando por su inicio.
    const t = requestAnimationFrame(() => { if (!tocado.current) ajustar(1, 0.6); });
    return () => cancelAnimationFrame(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [flujo?.id, verId, version]);

  /**
   * Trae un nodo al centro de la vista y lo selecciona.
   *
   * Es la pieza que le falta a un lienzo grande: sin esto, encontrar un nodo en
   * un flujo de 40 es arrastrar el scroll a ojo hasta dar con él.
   */
  function irAlNodo(id) {
    const n = versionRef.current?.nodos.find((x) => x.id === id);
    const cont = scrollRef.current;
    if (!n || !cont) return;
    const z = zoomRef.current;
    cont.scrollTo({
      left: Math.max(0, (n.x + NODO_W / 2) * z - cont.clientWidth / 2),
      top: Math.max(0, (n.y + NODO_H / 2) * z - cont.clientHeight / 2),
      behavior: "smooth",
    });
    setSel(id);
    setSelConexion(null);
  }

  // Historial de cambios reversibles (mover/editar nodos y conexiones). Cada
  // entrada guarda su operación inversa concreta (un PATCH), por eso es segura:
  // no recrea ids. Crear/borrar nodos quedan fuera (el borrado tiene su «Deshacer»).
  const undoStack = useRef([]);
  const redoStack = useRef([]);
  const [, setHistTick] = useState(0);
  /*
   * Paneles laterales colapsables.
   *
   * Arrancan según el ancho de la ventana. La fila es paleta (188px) + lienzo +
   * propiedades (300px), y con los dos abiertos a 1024px —una tablet, o la
   * máquina de escritorio administrativa— el lienzo queda en 292px: menos de dos
   * nodos, que miden 184. A 390px queda en 0px y el diagrama directamente no se
   * dibuja. La salida existía (dos chevrones sin texto) y nada indicaba que
   * hubiera que tocarlos: lo que la persona concluye es que el diseñador «no anda
   * en esta computadora».
   */
  const [paletaAbierta, setPaletaAbierta] = useState(() => !esAngosto());

  /*
   * Ficha del nodo: id del nodo cuya configuración está abierta en la ventana.
   *
   * Antes esto vivía en un panel fijo de 300 px a la derecha que estaba SIEMPRE
   * en pantalla, la mayor parte del tiempo diciendo «seleccioná un nodo». El
   * lienzo pagaba ese cartel con un tercio de su ancho.
   */
  const [fichaId, setFichaId] = useState(null);
  /** Abre la ficha de un nodo y lo deja como único elegido. */
  const abrirFicha = useCallback((id) => {
    if (id == null) return;
    setSeleccion(new Set([id]));
    setFichaId(id);
  }, []);
  // Lo que se está por borrar, a la espera de confirmación:
  // {tipo:"nodos", ids, nodos, conexiones} | {tipo:"conexion", conexion}
  const [aConfirmar, setAConfirmar] = useState(null);

  function onNodoPointerDown(e, nodo) {
    e.stopPropagation();
    if (e.button != null && e.button !== 0) return; // solo botón primario

    // Shift/Ctrl suma o quita de la selección sin arrastrar: es el gesto que
    // todo el mundo espera y evita tener que encerrar los nodos con la marquesina.
    if (e.shiftKey || e.ctrlKey || e.metaKey) {
      alternarSeleccion(nodo.id);
      return;
    }

    // Agarrar un nodo que YA está en la selección arrastra el grupo entero;
    // agarrar uno de afuera pasa a seleccionarlo solo a él.
    const enGrupo = seleccionRef.current.has(nodo.id) && seleccionRef.current.size > 1;
    if (!enGrupo) seleccionarSolo(nodo.id);

    // En una versión publicada el nodo se puede elegir para LEER su
    // configuración, pero no se arrastra: el PATCH de posición vuelve 409 y el
    // nodo quedaba dibujado donde nadie lo guardó.
    if (soloLectura) return;

    const ids = enGrupo ? [...seleccionRef.current] : [nodo.id];
    const rect = canvasRef.current.getBoundingClientRect();
    const z = zoomRef.current;
    drag.current = {
      id: nodo.id,
      dx: (e.clientX - rect.left) / z - nodo.x,
      dy: (e.clientY - rect.top) / z - nodo.y,
      // Posición de partida de cada nodo movido: hace falta para el snap y para
      // registrar el movimiento en el historial como una sola operación.
      origen: new Map(
        ids.map((id) => {
          const n = versionRef.current.nodos.find((x) => x.id === id);
          return [id, { x: n.x, y: n.y }];
        }),
      ),
      moved: false,
    };
    setDragId(nodo.id);
    try { e.currentTarget.setPointerCapture(e.pointerId); } catch { /* no soportado */ }
  }

  useEffect(() => {
    function onMove(e) {
      if (!drag.current) return;
      const rect = canvasRef.current.getBoundingClientRect();
      const z = zoomRef.current;
      const { id, dx, dy, origen } = drag.current;
      const x = Math.max(0, (e.clientX - rect.left) / z - dx);
      const y = Math.max(0, (e.clientY - rect.top) / z - dy);
      // Todo el grupo se mueve el mismo delta que el nodo agarrado: así conserva
      // su forma en vez de amontonarse en el cursor.
      const base = origen.get(id);
      const ddx = x - base.x;
      const ddy = y - base.y;
      drag.current.moved = true;
      setVersion((v) => ({
        ...v,
        nodos: v.nodos.map((n) => {
          const o = origen.get(n.id);
          return o ? { ...n, x: Math.max(0, o.x + ddx), y: Math.max(0, o.y + ddy) } : n;
        }),
      }));
    }
    async function onUp() {
      if (!drag.current) return;
      const { moved, origen } = drag.current;
      drag.current = null;
      setDragId(null);
      if (!moved) return;

      // Snap a la grilla de 20px que dibuja el lienzo: flujos prolijos sin esfuerzo.
      const destino = new Map();
      for (const [id] of origen) {
        const n = versionRef.current?.nodos.find((x) => x.id === id);
        if (n) destino.set(id, { x: Math.round(n.x / GRID) * GRID, y: Math.round(n.y / GRID) * GRID });
      }
      const cambio = [...destino].some(([id, d]) => {
        const o = origen.get(id);
        return d.x !== o.x || d.y !== o.y;
      });

      const mover = (posiciones) => Promise.all(
        [...posiciones].map(([id, p]) => aplicarPos(id, p.x, p.y)),
      );
      if (!cambio) {
        // Sin desplazamiento neto: re-encajar en la grilla sin tocar el historial.
        setVersion((v) => ({
          ...v,
          nodos: v.nodos.map((n) => (destino.has(n.id) ? { ...n, ...destino.get(n.id) } : n)),
        }));
        return;
      }
      // Una sola entrada de historial para todo el grupo: deshacer tiene que
      // devolver el movimiento completo, no nodo por nodo.
      registrarCambio(() => mover(origen), () => mover(destino));
      mover(destino);
    }
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
  }, []);

  // Inicia el arrastre de una conexión desde el handle de salida de un nodo.
  function onHandlePointerDown(e, nodo) {
    e.stopPropagation();
    if (e.button != null && e.button !== 0) return;
    if (soloLectura) return; // el POST de la conexión vuelve 409
    conn.current = { fromId: nodo.id };
    const rect = canvasRef.current.getBoundingClientRect();
    const z = zoomRef.current;
    setGhost({ x1: nodo.x + NODO_W, y1: nodo.y + NODO_H / 2, x2: (e.clientX - rect.left) / z, y2: (e.clientY - rect.top) / z });
    try { e.currentTarget.setPointerCapture(e.pointerId); } catch { /* no soportado */ }
  }

  useEffect(() => {
    function onMove(e) {
      if (!conn.current) return;
      const rect = canvasRef.current.getBoundingClientRect();
      const z = zoomRef.current;
      setGhost((g) => (g ? { ...g, x2: (e.clientX - rect.left) / z, y2: (e.clientY - rect.top) / z } : g));
    }
    async function onUp(e) {
      if (!conn.current) return;
      const from = conn.current.fromId;
      conn.current = null;
      setGhost(null);
      const host = document.elementFromPoint(e.clientX, e.clientY)?.closest?.("[data-nodo]");
      const toId = host ? Number(host.getAttribute("data-nodo")) : null;
      if (toId == null || toId === from) return;
      if (versionRef.current.conexiones.some((c) => c.origen === from && c.destino === toId)) return;
      marcarGuardando();
      try {
        const c = await api.post("/conexiones/", { version: verId, origen: from, destino: toId });
        setVersion((v) => ({ ...v, conexiones: [...v.conexiones, c] }));
        marcarGuardado();
      } catch (e) { marcarError(e); }
    }
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
  }, [verId]);

  // --- Acciones ------------------------------------------------------------
  // Coloca el nodo nuevo cerca del centro del área visible del lienzo (no
  // apilado en una esquina) y alineado a la grilla.
  function posicionNuevoNodo() {
    const cont = canvasRef.current?.parentElement;
    const off = ((version?.nodos.length || 0) % 5) * GRID;
    const bx = cont ? cont.scrollLeft + cont.clientWidth / 2 - NODO_W / 2 : 360;
    const by = cont ? cont.scrollTop + cont.clientHeight / 2 - NODO_H / 2 : 160;
    return { x: Math.max(0, Math.round((bx + off) / GRID) * GRID), y: Math.max(0, Math.round((by + off) / GRID) * GRID) };
  }

  async function agregarNodo(tipo) {
    const cat = catDe(tipo);
    const { x, y } = posicionNuevoNodo();
    marcarGuardando();
    try {
      const n = await api.post("/nodos/", { version: verId, tipo, titulo: cat.name, x, y });
      setVersion((v) => ({ ...v, nodos: [...v.nodos, n] }));
      // Se abre la ficha: el nodo nuevo se llama «Formulario» y no hace nada
      // hasta que se le asigne uno. Antes eso lo mostraba el panel fijo; ahora
      // hay que traerlo, o agregar un nodo termina en un rectángulo mudo.
      abrirFicha(n.id);
      marcarGuardado();
    } catch (e) { marcarError(e); }
  }

  async function clickNodo(nodo, e) {
    // Con modificador, el pointerdown ya resolvió la selección: volver a fijarla
    // acá la reduciría a un solo nodo y shift+clic no serviría de nada.
    if (e && (e.shiftKey || e.ctrlKey || e.metaKey)) return;
    if (conectarDesde && conectarDesde !== nodo.id) {
      // No duplicar una conexión que ya existe entre ese par.
      if (version.conexiones.some((c) => c.origen === conectarDesde && c.destino === nodo.id)) {
        setConectarDesde(null);
        return;
      }
      const origen = conectarDesde;
      setConectarDesde(null);
      marcarGuardando();
      try {
        const c = await api.post("/conexiones/", { version: verId, origen, destino: nodo.id });
        setVersion((v) => ({ ...v, conexiones: [...v.conexiones, c] }));
        marcarGuardado();
      } catch (e) { marcarError(e); }
      return;
    }
    setSel(nodo.id);
  }

  // --- Historial (undo/redo) ----------------------------------------------
  function registrarCambio(undo, redo) {
    undoStack.current.push({ undo, redo });
    if (undoStack.current.length > 60) undoStack.current.shift();
    redoStack.current = [];
    setHistTick((t) => t + 1);
  }
  async function deshacer() {
    const cmd = undoStack.current.pop();
    if (!cmd) return;
    redoStack.current.push(cmd);
    setHistTick((t) => t + 1);
    await cmd.undo();
  }
  async function rehacer() {
    const cmd = redoStack.current.pop();
    if (!cmd) return;
    undoStack.current.push(cmd);
    setHistTick((t) => t + 1);
    await cmd.redo();
  }

  // Aplicadores «silenciosos»: mutan + persisten SIN registrar en el historial
  // (los usan tanto las acciones del usuario como el propio undo/redo).
  // Restaura un nodo tal como estaba, sin tocar el resto del grafo. Revertir con
  // una foto de la versión ENTERA borra de la pantalla los otros cambios que sí
  // se guardaron bien, y el configurador los rehace sobre un lienzo que ya no
  // coincide con la base.
  const revertirNodo = (anterior) => {
    if (!anterior) return;
    setVersion((v) => ({ ...v, nodos: v.nodos.map((n) => (n.id === anterior.id ? anterior : n)) }));
  };

  async function aplicarPos(nodoId, x, y) {
    const anterior = versionRef.current.nodos.find((n) => n.id === nodoId);
    if (!anterior) return;
    setVersion((v) => ({ ...v, nodos: v.nodos.map((n) => (n.id === nodoId ? { ...n, x, y } : n)) }));
    marcarGuardando();
    try { await api.patch(`/nodos/${nodoId}/`, { x, y }); marcarGuardado(); }
    // Sin revertir, el nodo queda DIBUJADO en una posición que no está guardada
    // en ningún lado: al recargar vuelve a su lugar y el acomodado se perdió sin
    // que nada lo dijera.
    catch (e) { revertirNodo(anterior); marcarError(e); }
  }
  async function aplicarNodo(nodoId, cambios) {
    const anterior = versionRef.current.nodos.find((n) => n.id === nodoId);
    setVersion((v) => ({ ...v, nodos: v.nodos.map((x) => (x.id === nodoId ? { ...x, ...cambios } : x)) }));
    marcarGuardando();
    try {
      const n = await api.patch(`/nodos/${nodoId}/`, cambios);
      setVersion((v) => ({ ...v, nodos: v.nodos.map((x) => (x.id === nodoId ? n : x)) }));
      marcarGuardado();
    } catch (e) { revertirNodo(anterior); marcarError(e); }
  }

  async function actualizarNodo(nodoId, cambios) {
    const prev = version.nodos.find((n) => n.id === nodoId);
    if (prev) {
      const inverso = {};
      for (const k of Object.keys(cambios)) inverso[k] = prev[k];
      registrarCambio(() => aplicarNodo(nodoId, inverso), () => aplicarNodo(nodoId, cambios));
    }
    await aplicarNodo(nodoId, cambios);
  }

  const borrarNodo = (nodoId) => borrarNodos([nodoId]);

  /**
   * Borra uno o VARIOS nodos como una sola operación.
   *
   * Antes el borrado múltiple era `[...seleccion].forEach(borrarNodo)`: N
   * borrados, N toasts, y `mostrarToast` pisa el anterior — de ocho nodos
   * borrados sobrevivía un único «Deshacer», el del último, y los otros siete
   * había que reconstruirlos a mano (formulario asignado, grupos, SLA,
   * condiciones y pantalla de llamados incluidos). Ctrl+Z tampoco ayuda: el
   * borrado queda fuera del historial a propósito.
   */
  async function borrarNodos(ids) {
    const v = versionRef.current;
    const nodos = v.nodos.filter((n) => ids.includes(n.id));
    if (!nodos.length) return;
    const conexiones = v.conexiones.filter((c) => ids.includes(c.origen) || ids.includes(c.destino));
    const snapshot = v;
    setVersion((prev) => ({
      ...prev,
      nodos: prev.nodos.filter((n) => !ids.includes(n.id)),
      conexiones: prev.conexiones.filter((c) => !ids.includes(c.origen) && !ids.includes(c.destino)),
    }));
    setSeleccion(new Set());
    if (ids.includes(conectarDesde)) setConectarDesde(null);
    marcarGuardando();
    try {
      for (const n of nodos) await api.del(`/nodos/${n.id}/`);
      marcarGuardado();
      const cuantas = conexiones.length
        ? ` y ${conexiones.length} conexión${conexiones.length > 1 ? "es" : ""}`
        : "";
      mostrarToast({
        tipo: "ok",
        msg: nodos.length === 1
          ? `Se eliminó «${nodos[0].titulo}»${cuantas}.`
          : `Se eliminaron ${nodos.length} nodos${cuantas}.`,
        accion: { label: "Deshacer", fn: () => restaurarNodos(nodos, conexiones) },
      });
    } catch (e) { setVersion(snapshot); marcarError(e); }
  }

  // Rehace los nodos borrados y sus conexiones (remapeando los ids a los nuevos).
  async function restaurarNodos(nodos, conexiones) {
    marcarGuardando();
    try {
      const creados = [];
      const mapa = new Map(); // id viejo → id nuevo
      for (const nodo of nodos) {
        const n = await api.post("/nodos/", {
          version: verId, tipo: nodo.tipo, titulo: nodo.titulo, descripcion: nodo.descripcion,
          x: nodo.x, y: nodo.y, config: nodo.config || {}, formulario: nodo.formulario, grupos: nodo.grupos || [],
        });
        creados.push(n);
        mapa.set(nodo.id, n.id);
      }
      const nuevas = [];
      for (const c of conexiones) {
        // La otra punta debe seguir existiendo; si no, se omite esa conexión.
        const origen = mapa.get(c.origen) ?? c.origen;
        const destino = mapa.get(c.destino) ?? c.destino;
        const existe = (gid) => creados.some((x) => x.id === gid) || versionRef.current.nodos.some((x) => x.id === gid);
        if (!existe(origen) || !existe(destino)) continue;
        nuevas.push(await api.post("/conexiones/", { version: verId, origen, destino, etiqueta: c.etiqueta, condicion: c.condicion }));
      }
      setVersion((v) => ({ ...v, nodos: [...v.nodos, ...creados], conexiones: [...v.conexiones, ...nuevas] }));
      setSeleccion(new Set(creados.map((n) => n.id)));
      marcarGuardado();
    } catch (e) { marcarError(e); }
  }

  /**
   * Quitar una conexión se lleva su etiqueta y su CONDICIÓN completa.
   *
   * En un nodo Decisión la conexión ES la regla: «mayor de 65 Y dolor torácico»
   * son varios minutos de RuleBuilder y un clic de distancia de desaparecer. No
   * estaba en el historial ni ofrecía «Deshacer» —a diferencia del borrado de
   * nodos y de la edición de la propia conexión—, así que si nadie lo notaba la
   * decisión quedaba con una rama menos y todos los casos caían por la rama por
   * defecto: pacientes que tenían que ir a una especialidad siguen por el camino
   * general.
   */
  async function borrarConexion(cid) {
    const conexion = versionRef.current.conexiones.find((c) => c.id === cid);
    const snapshot = versionRef.current;
    setVersion((v) => ({ ...v, conexiones: v.conexiones.filter((c) => c.id !== cid) }));
    if (selConexion === cid) setSelConexion(null);
    marcarGuardando();
    try {
      await api.del(`/conexiones/${cid}/`);
      marcarGuardado();
      if (conexion) {
        mostrarToast({
          tipo: "ok",
          msg: `Se quitó la conexión${conexion.etiqueta ? ` «${conexion.etiqueta}»` : ""}.`,
          accion: { label: "Deshacer", fn: () => restaurarConexion(conexion) },
        });
      }
    } catch (e) { setVersion(snapshot); marcarError(e); }
  }

  async function restaurarConexion(conexion) {
    // Los dos extremos tienen que seguir existiendo: si se borró el nodo, la
    // conexión no tiene dónde volver.
    const existe = (gid) => versionRef.current.nodos.some((n) => n.id === gid);
    if (!existe(conexion.origen) || !existe(conexion.destino)) return;
    marcarGuardando();
    try {
      const c = await api.post("/conexiones/", {
        version: verId, origen: conexion.origen, destino: conexion.destino,
        etiqueta: conexion.etiqueta, condicion: conexion.condicion,
      });
      setVersion((v) => ({ ...v, conexiones: [...v.conexiones, c] }));
      setSelConexion(c.id);
      marcarGuardado();
    } catch (e) { marcarError(e); }
  }

  /** ¿Esta conexión se lleva una regla puesta? Entonces se pregunta antes. */
  const conexionConRegla = (c) => {
    if (!c) return false;
    const { reglas } = condicionALista(c.condicion);
    return !!c.etiqueta || reglas.length > 0;
  };
  function pedirBorrarConexion(cid) {
    const c = versionRef.current.conexiones.find((x) => x.id === cid);
    if (conexionConRegla(c)) setAConfirmar({ tipo: "conexion", conexion: c });
    else borrarConexion(cid);
  }

  /**
   * Borrado de la selección, con confirmación cuando hay más de un nodo.
   *
   * Una rama de un flujo son cinco o seis nodos con formulario asignado, grupos
   * responsables, SLA, condiciones y pantalla de llamados. Se encierran con la
   * marquesina en un gesto y un Suprimir de más se los lleva puestos. De a uno no
   * se pregunta: eso ya es reversible con su «Deshacer» y confirmar cada nodo
   * sería un obstáculo en el trabajo normal de diseñar.
   */
  function pedirBorrarNodos(ids) {
    const v = versionRef.current;
    const nodos = v.nodos.filter((n) => ids.includes(n.id));
    if (!nodos.length) return;
    if (nodos.length === 1) return borrarNodos(ids);
    const conexiones = v.conexiones.filter((c) => ids.includes(c.origen) || ids.includes(c.destino));
    setAConfirmar({ tipo: "nodos", ids, nodos, conexiones });
  }

  async function aplicarConexion(cid, cambios) {
    const anterior = versionRef.current.conexiones.find((c) => c.id === cid);
    setVersion((v) => ({ ...v, conexiones: v.conexiones.map((x) => (x.id === cid ? { ...x, ...cambios } : x)) }));
    marcarGuardando();
    try {
      const c = await api.patch(`/conexiones/${cid}/`, cambios);
      setVersion((v) => ({ ...v, conexiones: v.conexiones.map((x) => (x.id === cid ? c : x)) }));
      marcarGuardado();
    } catch (e) {
      // Igual que en los nodos: se revierte SÓLO la conexión tocada.
      if (anterior) setVersion((v) => ({ ...v, conexiones: v.conexiones.map((x) => (x.id === cid ? anterior : x)) }));
      marcarError(e);
    }
  }

  async function actualizarConexion(cid, cambios) {
    const prev = version.conexiones.find((c) => c.id === cid);
    if (prev) {
      const inverso = {};
      for (const k of Object.keys(cambios)) inverso[k] = prev[k];
      registrarCambio(() => aplicarConexion(cid, inverso), () => aplicarConexion(cid, cambios));
    }
    await aplicarConexion(cid, cambios);
  }

  /*
   * El feedback del editor —validación, ensayo y el rechazo de un Publicar— se
   * dibujaba DENTRO del panel de propiedades, que se cerraba por el motivo más
   * razonable del mundo: ver el diagrama. Con el panel cerrado, «Validar» era un
   * botón que no hacía nada visible y un Publicar rechazado por errores no
   * dejaba rastro en ninguna parte: el configurador se iba convencido de que la
   * versión quedó publicada mientras en la institución seguía corriendo la
   * anterior. Ahora la validación tiene ventana propia y no depende de que haya
   * un panel abierto.
   */
  function mostrarProblemas(p) {
    setProblemas(p);
  }

  async function validar() {
    const revision = revisionValidacion.current;
    setValidando(true);
    try {
      const r = await api.get(`/versiones-flujo/${verId}/validar/`);
      if (revision === revisionValidacion.current) mostrarProblemas(r);
    } catch { mostrarToast({ tipo: "error", msg: "No se pudo validar el flujo." }); }
    finally { setValidando(false); }
  }
  async function publicar() {
    setPublicando(true);
    try {
      await api.post(`/versiones-flujo/${verId}/publicar/`, {});
      await cargarVersion(verId);
      const f = await api.get(`/flujos/${id}/`);
      setFlujo(f);
      mostrarProblemas({ problemas: [], errores: 0, avisos: 0, puede_publicar: false, publicado: true });
      mostrarToast({ tipo: "ok", msg: "Versión publicada ✓" });
    } catch (e) {
      if (e?.data?.problemas) {
        const errores = e.data.problemas.filter((p) => p.sev === "error").length;
        mostrarProblemas({ ...e.data, errores });
        // El toast además es independiente del panel: que «no se publicó» no
        // dependa de que la persona esté mirando la columna de la derecha.
        mostrarToast({
          tipo: "error",
          msg: `No se publicó: el flujo tiene ${errores === 1 ? "1 error" : `${errores} errores`}.`,
        });
      } else mostrarToast({ tipo: "error", msg: e?.data?.detail || "No se pudo publicar la versión." });
    } finally { setPublicando(false); }
  }

  /*
   * Sacar una versión nueva a partir de la publicada.
   *
   * Es la salida del callejón: el servidor no deja tocar una versión publicada y
   * el editor no ofrecía ninguna forma de seguir. El endpoint existía desde
   * siempre y ninguna pantalla lo usaba, así que la única manera de cambiar un
   * flujo publicado era desde la API.
   */
  async function sacarVersionNueva() {
    setCreandoVersion(true);
    try {
      const nueva = await api.post(`/versiones-flujo/${verId}/nueva-version/`, {});
      const f = await api.get(`/flujos/${id}/`);
      setFlujo(f);
      setVerId(nueva.id);
      await cargarVersion(nueva.id);
      mostrarToast({ tipo: "ok", msg: `Versión ${nueva.numero} creada como borrador` });
    } catch (e) {
      // Ya hay un borrador abierto: llevarlo ahí es más útil que un error, que
      // dejaría a la persona sin saber que su borrador existe.
      const yaHay = e?.status === 409 && e?.data?.borrador;
      if (yaHay) {
        setVerId(e.data.borrador);
        await cargarVersion(e.data.borrador);
        mostrarToast({ tipo: "ok", msg: "Ya había un borrador abierto: te llevé ahí" });
      } else {
        mostrarToast({ tipo: "error", msg: "No se pudo crear la versión nueva." });
      }
    } finally { setCreandoVersion(false); }
  }

  /* --- Modo Probar -----------------------------------------------------------
   *
   * Corre contra el MOTOR REAL (`POST /versiones-flujo/:id/ensayo/`), que ejecuta
   * el caso en una transacción y la deshace. Antes esto lo resolvía un simulador
   * propio en el navegador que espejaba a `motor.py`: 83 líneas contra 800, ya
   * divergidas —no sabía de grupos responsables, boxes, prioridad de triage,
   * estudios de ida y vuelta ni de la regla de firma médica—. O sea que el botón
   * mentía, en silencio, y cada vez que el motor creciera iba a mentir más.
   *
   * El ensayo es sin estado: se guardan los pasos dados y en cada avance se
   * reenvía la lista completa. Reproducible y sin sesión que se desincronice.
   */
  const [ensayando, setEnsayando] = useState(false);

  async function correrEnsayo(pasos) {
    setEnsayando(true);
    try {
      const r = await api.post(`/versiones-flujo/${version.id}/ensayo/`, { pasos });
      const estado = {
        pasos,
        camino: (r.camino || []).map((p) => p.nodo),
        current: r.parada?.nodo ?? null,
        acciones: r.parada?.acciones || [],
        fin: r.termino,
        // Sin parada, sin fin y sin error = el motor se quedó sin conexión.
        sinSalida: !r.termino && r.parada == null && !r.error,
        error: r.error,
        estado: r.estado,
        prioridad: r.prioridad,
      };
      // El ensayo deja el editor en modo prueba: sin el panel no hay formulario
      // que completar, ni botón para avanzar, ni forma de salir del modo.
      setSim(estado);
      return estado;
    } catch (e) {
      mostrarToast({ tipo: "error", msg: e?.data?.detail || "No se pudo probar el flujo." });
      return null;
    } finally {
      setEnsayando(false);
    }
  }

  function iniciarSim() {
    setProblemas(null); setSel(null); setRepro(null);
    correrEnsayo([]);
  }
  function avanzarSim(datos = {}) {
    correrEnsayo([...(sim?.pasos || []), datos]);
  }

  // --- Reproducir (animación del recorrido) -------------------------------
  // Anima el recorrido del último ensayo. Si no hay ninguno, corre uno: el camino
  // llega hasta la primera parada, que es hasta donde un caso avanza SOLO. Antes
  // se dibujaba un camino hasta el final atravesando formularios sin datos, que
  // es un recorrido que en la realidad no ocurre.
  async function reproducir() {
    setProblemas(null); setSel(null);
    const camino = sim?.camino?.length ? sim.camino : (await correrEnsayo([]))?.camino;
    if (!camino?.length) return;
    setRepro({ camino, idx: 0 });
  }
  useEffect(() => {
    if (!repro) return;
    // Seguir el token: mantener el nodo en foco siempre visible en el viewport.
    const nid = repro.camino[repro.idx];
    const el = canvasRef.current?.querySelector(`[data-nodo="${nid}"]`);
    el?.scrollIntoView({ behavior: "smooth", block: "center", inline: "center" });
    if (repro.idx >= repro.camino.length - 1) {
      const t = setTimeout(() => setRepro(null), 1200);
      return () => clearTimeout(t);
    }
    const t = setTimeout(() => setRepro((r) => (r ? { ...r, idx: r.idx + 1 } : r)), 750);
    return () => clearTimeout(t);
  }, [repro]);

  /* --- Copiar y pegar --------------------------------------------------------
   *
   * El portapapeles vive en memoria y no en el del sistema: lo que se copia son
   * nodos con su configuración y las conexiones ENTRE ellos, que no tienen
   * representación razonable como texto.
   *
   * Copiar un tramo y pegarlo es lo que convierte «rehacer un circuito parecido»
   * de veinte clics en dos. Las conexiones que salen o entran desde afuera del
   * grupo no se copian: apuntarían a nodos que el pegado no reprodujo.
   */
  // Ref y no estado: Ctrl+D copia y pega en el MISMO tick, y el estado de
  // React todavía no está actualizado cuando corre `pegar()` — con `useState`
  // el duplicado leía el portapapeles anterior (vacío) y no hacía nada.
  const portapapeles = useRef(null);

  function copiar() {
    const ids = new Set(seleccionRef.current);
    if (!ids.size) return;
    const v = versionRef.current;
    const nodos = v.nodos.filter((n) => ids.has(n.id));
    portapapeles.current = {
      // `grupos` viaja con el nodo. Un nodo sin grupos no es un nodo con un dato
      // faltante: es un paso ABIERTO A TODOS (`usuario_puede_tomar` da True si el
      // nodo no declara responsables), y en el lienzo no se nota. El tramo de
      // enfermería duplicado para el otro turno quedaba tomable por cualquiera.
      nodos: nodos.map((n) => ({
        tipo: n.tipo, titulo: n.titulo, descripcion: n.descripcion,
        x: n.x, y: n.y, config: n.config, formulario: n.formulario,
        grupos: n.grupos || [],
      })),
      // Índices dentro de `nodos`, no ids: al pegar los ids son otros.
      conexiones: v.conexiones
        .filter((c) => ids.has(c.origen) && ids.has(c.destino))
        .map((c) => ({
          origen: nodos.findIndex((n) => n.id === c.origen),
          destino: nodos.findIndex((n) => n.id === c.destino),
          etiqueta: c.etiqueta,
          condicion: c.condicion,
        })),
    };
    mostrarToast({ tipo: "ok", msg: `${nodos.length === 1 ? "Nodo copiado" : `${nodos.length} nodos copiados`}` });
  }

  async function pegar() {
    const pp = portapapeles.current;
    if (!pp?.nodos.length) return;
    marcarGuardando();
    try {
      // La copia baja un nodo entero: con un desplazamiento chico quedaba
      // encima del original tapándole el centro, y el original dejaba de poder
      // elegirse con el mouse — el clic se lo comía la copia.
      const DESP_X = GRID * 2;
      const DESP_Y = Math.ceil((NODO_H + GRID) / GRID) * GRID;
      const creados = [];
      for (const n of pp.nodos) {
        creados.push(await api.post("/nodos/", {
          version: verId, tipo: n.tipo, titulo: n.titulo, descripcion: n.descripcion || "",
          x: n.x + DESP_X, y: n.y + DESP_Y,
          config: n.config || {}, formulario: n.formulario || null,
          grupos: n.grupos || [],
        }));
      }
      const nuevasConex = [];
      for (const c of pp.conexiones) {
        nuevasConex.push(await api.post("/conexiones/", {
          version: verId,
          origen: creados[c.origen].id,
          destino: creados[c.destino].id,
          etiqueta: c.etiqueta || "",
          condicion: c.condicion || {},
        }));
      }
      setVersion((v) => ({
        ...v,
        nodos: [...v.nodos, ...creados],
        conexiones: [...v.conexiones, ...nuevasConex],
      }));
      // Lo pegado queda seleccionado: se puede mover en bloque enseguida.
      setSeleccion(new Set(creados.map((n) => n.id)));
      marcarGuardado();
    } catch {
      marcarError();
    }
  }

  /* --- Marquesina ------------------------------------------------------------
   *
   * Arrastrar sobre el lienzo vacío encierra nodos. Es la otra mitad de la
   * multi-selección: con shift+clic se juntan tres o cuatro, pero para agarrar
   * una rama entera hay que poder rodearla.
   */
  const [marquesina, setMarquesina] = useState(null); // {x1,y1,x2,y2} en coords del lienzo
  const marcaRef = useRef(null);
  const ignorarClick = useRef(false);

  function onLienzoPointerDown(e) {
    // Sólo el fondo, con el botón primario y sin estar tendiendo una conexión.
    if (e.target !== e.currentTarget || e.button !== 0 || conectarDesde) return;
    const rect = canvasRef.current.getBoundingClientRect();
    const z = zoomRef.current;
    const x = (e.clientX - rect.left) / z;
    const y = (e.clientY - rect.top) / z;
    marcaRef.current = { x1: x, y1: y, x2: x, y2: y, aditiva: e.shiftKey };
    setMarquesina(marcaRef.current);
  }

  useEffect(() => {
    function onMove(e) {
      if (!marcaRef.current) return;
      const rect = canvasRef.current?.getBoundingClientRect();
      if (!rect) return;
      const z = zoomRef.current;
      marcaRef.current = {
        ...marcaRef.current,
        x2: (e.clientX - rect.left) / z,
        y2: (e.clientY - rect.top) / z,
      };
      setMarquesina(marcaRef.current);
    }
    function onUp() {
      const m = marcaRef.current;
      marcaRef.current = null;
      setMarquesina(null);
      if (!m) return;
      const [ix, fx] = [Math.min(m.x1, m.x2), Math.max(m.x1, m.x2)];
      const [iy, fy] = [Math.min(m.y1, m.y2), Math.max(m.y1, m.y2)];
      // Un clic suelto no es una marquesina: limpia la selección y ya.
      if (fx - ix < 5 && fy - iy < 5) return;
      const dentro = (versionRef.current?.nodos || []).filter(
        (n) => n.x + NODO_W > ix && n.x < fx && n.y + NODO_H > iy && n.y < fy,
      );
      setSeleccion((prev) => {
        const s = m.aditiva ? new Set(prev) : new Set();
        dentro.forEach((n) => s.add(n.id));
        return s;
      });
      // Tras soltar, el navegador dispara un `click` sobre el lienzo, y ése
      // limpia la selección: se descarta el próximo para no borrar lo recién
      // encerrado.
      ignorarClick.current = true;
    }
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
  }, []);

  /* --- Minimapa --------------------------------------------------------------
   *
   * Da lo que el scroll solo no da: dónde estás parado dentro del flujo entero.
   * En un diagrama de 40 nodos, sin esto se navega a ciegas.
   *
   * El rectángulo de la vista se recalcula al scrollear y al hacer zoom. Se
   * agrupa con `requestAnimationFrame` porque el scroll dispara decenas de
   * eventos por segundo y re-renderizar en cada uno traba el arrastre.
   */
  const [vista, setVista] = useState(null); // {x, y, w, h} en coords del mundo

  useEffect(() => {
    const cont = scrollRef.current;
    if (!cont) return;
    let pendiente = false;
    const medir = () => {
      pendiente = false;
      const z = zoomRef.current;
      setVista({
        x: cont.scrollLeft / z,
        y: cont.scrollTop / z,
        w: cont.clientWidth / z,
        h: cont.clientHeight / z,
      });
    };
    const alScrollear = () => {
      if (pendiente) return;
      pendiente = true;
      requestAnimationFrame(medir);
    };
    medir();
    cont.addEventListener("scroll", alScrollear, { passive: true });
    window.addEventListener("resize", alScrollear);
    return () => {
      cont.removeEventListener("scroll", alScrollear);
      window.removeEventListener("resize", alScrollear);
    };
  }, [flujo, verId, zoom]);

  /** Centra la vista en un punto del mundo (lo usa el minimapa al hacer clic). */
  function centrarEn(x, y) {
    const cont = scrollRef.current;
    if (!cont) return;
    const z = zoomRef.current;
    cont.scrollTo({
      left: Math.max(0, x * z - cont.clientWidth / 2),
      top: Math.max(0, y * z - cont.clientHeight / 2),
    });
  }

  // --- Atajos de teclado ---------------------------------------------------
  useEffect(() => {
    function onKey(e) {
      const tag = e.target?.tagName;
      const editando = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || e.target?.isContentEditable;
      if (document.body.dataset.sesionBloqueada === "1") return;
      // Con un diálogo de confirmación abierto manda el diálogo: si no, Escape
      // limpiaría además la selección y Suprimir volvería a disparar el borrado.
      // Con la ficha de un nodo abierta, igual: los atajos del lienzo actúan
      // sobre el nodo que se está editando, y Suprimir lo borraría por debajo de
      // la ventana que lo muestra.
      if (aConfirmar || fichaId != null) return;
      if (e.key === "Escape") {
        if (conectarDesde) return setConectarDesde(null);
        if (sim) return setSim(null);
        if (problemas) return setProblemas(null);
        setSel(null); setSelConexion(null);
        return;
      }
      // Undo/redo (también dentro de inputs, como en cualquier editor).
      if ((e.ctrlKey || e.metaKey) && (e.key === "z" || e.key === "Z")) {
        e.preventDefault();
        if (e.shiftKey) rehacer(); else deshacer();
        return;
      }
      if ((e.ctrlKey || e.metaKey) && (e.key === "y" || e.key === "Y")) { e.preventDefault(); rehacer(); return; }
      if (editando) return;

      const k = e.key.toLowerCase();
      const meta = e.ctrlKey || e.metaKey;
      // Seleccionar todo, copiar, pegar y duplicar: los atajos de siempre.
      if (meta && k === "a") { e.preventDefault(); setSeleccion(new Set(version.nodos.map((n) => n.id))); return; }
      if (meta && k === "c") { e.preventDefault(); copiar(); return; }
      // Pegar, duplicar, borrar y mover escriben el grafo: en una versión
      // publicada el servidor los rechaza y acá sólo dejaban un error de red.
      if (soloLectura) return;
      if (meta && k === "v") { e.preventDefault(); pegar(); return; }
      if (meta && k === "d") { e.preventDefault(); copiar(); pegar(); return; }

      if (e.key === "Delete" || e.key === "Backspace") {
        if (seleccion.size) { e.preventDefault(); pedirBorrarNodos([...seleccion]); }
        else if (selConexion != null) { e.preventDefault(); pedirBorrarConexion(selConexion); }
        return;
      }
      // Mover la selección con las flechas (un paso de grilla).
      if (seleccion.size && e.key.startsWith("Arrow")) {
        e.preventDefault();
        let ddx = 0, ddy = 0;
        if (e.key === "ArrowUp") ddy = -GRID;
        else if (e.key === "ArrowDown") ddy = GRID;
        else if (e.key === "ArrowLeft") ddx = -GRID;
        else if (e.key === "ArrowRight") ddx = GRID;

        const antes = new Map(), despues = new Map();
        for (const id of seleccion) {
          const n = version.nodos.find((x) => x.id === id);
          if (!n) continue;
          antes.set(id, { x: n.x, y: n.y });
          despues.set(id, { x: Math.max(0, n.x + ddx), y: Math.max(0, n.y + ddy) });
        }
        if (!antes.size) return;
        const mover = (m) => Promise.all([...m].map(([id, p]) => aplicarPos(id, p.x, p.y)));
        registrarCambio(() => mover(antes), () => mover(despues));
        mover(despues);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [seleccion, selConexion, conectarDesde, sim, problemas, version, aConfirmar, fichaId]);

  if (cargando) return <Spinner label="Cargando flujo…" />;
  if (errorCarga)
    return (
      <div style={{ padding: 40, maxWidth: 460 }}>
        <div style={{ fontSize: "var(--text-lg)", fontWeight: 700, color: "var(--color-danger)", marginBottom: 6 }}>No se pudo cargar el flujo</div>
        <div style={{ fontSize: "var(--text-base)", color: "var(--color-texto-suave)", marginBottom: 16 }}>{errorCarga}</div>
        <div style={{ display: "flex", gap: 10 }}>
          <Button variant="secondary" onClick={cargarTodo}>Reintentar</Button>
          <Button variant="secondary" onClick={() => navigate("/flujos")}>← Flujos</Button>
        </div>
      </div>
    );
  if (!version) return <div style={{ padding: 32 }}>Este flujo no tiene versiones.</div>;

  const nodoSel = version.nodos.find((n) => n.id === sel);
  // El nodo cuya ficha está abierta. Si lo borraron (o cambió de versión), la
  // ventana se cierra sola en vez de quedar mostrando un nodo que ya no existe.
  const fichaNodo = fichaId == null ? null : version.nodos.find((n) => n.id === fichaId) || null;
  const estV = estadoVersion[version.estado];
  const nodoEnFoco = repro ? repro.camino[repro.idx] : sim ? sim.current : null;
  const reproNodo = repro ? version.nodos.find((n) => n.id === repro.camino[repro.idx]) : null;
  const flujoVacio = version.nodos.length <= 1;

  // Título del formulario asignado a un nodo (lo deduce de los campos cargados).
  const tituloForm = (fid) => campos.find((c) => c.formularioId === fid)?.formulario;

  // Subtítulo contextual de un nodo: resume su configuración para que el lienzo
  // se entienda sin abrir el panel de cada nodo.
  function subtituloNodo(n) {
    const cfg = n.config || {};
    if (n.tipo === "form") return n.formulario ? (tituloForm(n.formulario) || "Formulario asignado") : "Sin formulario";
    if (n.tipo === "decision") {
      const ramas = version.conexiones.filter((c) => c.origen === n.id).length;
      return ramas ? `${ramas} rama${ramas > 1 ? "s" : ""}` : "Sin ramas";
    }
    if (n.tipo === "derivar") return cfg.flujo_destino_id ? "Abre otro flujo" : cfg.area_destino_id ? "Cambia de área" : "Sin destino";
    if (n.tipo === "estado") return cfg.estado ? estadoCaso[cfg.estado]?.label || cfg.estado : "Sin estado";
    if (n.tipo === "atencion" && cfg.con_fila) return "Con fila de espera";
    if (n.tipo === "tiempo" && cfg.duracion) return `Pausa ${cfg.duracion}`;
    // El nodo con la dependencia externa más cara de auditar era el único sin
    // subtítulo: en el lienzo, uno que consulta un padrón y escribe sobre la
    // identidad del paciente se veía igual que un GET a un JSON cualquiera e
    // igual que uno sin configurar. «¿Qué de esto sale a internet y a dónde?»
    // se contestaba abriendo los quince nodos de a uno.
    if (n.tipo === "integracion") {
      if (!cfg.url) return "Sin URL";
      const host = hostDe(cfg.url);
      if (cfg.fhir) return host ? `Padrón FHIR · ${host}` : "Padrón FHIR";
      return `${cfg.metodo || "GET"} ${host || cfg.url}`;
    }
    return null;
  }

  // Etiqueta de una rama de Decisión: manual si existe, derivada de la condición
  // si no. La rama sin condición (else) se rotula "si no".
  function etiquetaRama(c, origen) {
    if (c.etiqueta) return c.etiqueta;
    if (origen?.tipo !== "decision") return null;
    const { op, reglas } = condicionALista(c.condicion);
    if (!reglas.length) return "si no";
    const texto = (r) => {
      const campo = campos.find((cc) => String(cc.id) === String(r.campo));
      const nombre = campo?.label || "campo";
      const oper = OPERADOR_LABEL[r.operador] || r.operador || "=";
      return SIN_VALOR.has(r.operador) ? `${nombre} ${oper}` : `${nombre} ${oper} ${r.valor ?? ""}`.trim();
    };
    // Con más de dos condiciones la etiqueta taparía el diagrama: se resume.
    if (reglas.length > 2) return `${texto(reglas[0])} ${op === "o" ? "o" : "y"} ${reglas.length - 1} más`;
    return reglas.map(texto).join(op === "o" ? "  o  " : "  y  ");
  }

  // Superficie del lienzo, derivada de dónde llegaron los nodos.
  const mundo = tamanoMundo(version.nodos);

  // Aristas que forman el recorrido activo (Probar / Reproducir) para resaltarlas.
  const edgesActivos = new Set();
  const caminoArr = repro ? repro.camino.slice(0, repro.idx + 1) : sim ? sim.camino : [];
  for (let i = 0; i < caminoArr.length - 1; i++) edgesActivos.add(`${caminoArr[i]}->${caminoArr[i + 1]}`);
  // Sin recorrido posible: deshabilita Probar/Reproducir y explica por qué.
  const sinRecorrido = version.nodos.length < 2 || version.conexiones.length === 0;

  // Ancho real del lienzo, para decidir si el minimapa orienta o sólo tapa.
  const anchoLienzo = vista ? vista.w * zoom : null;

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%" }}>
      {/* El nombre, la versión y Publicar encabezan el editor. Las herramientas
          frecuentes siguen visibles en una segunda fila sin competir con esa acción. */}
      <div style={{ flex: "none", borderBottom: `1px solid var(--color-borde)`, background: "var(--color-superficie)" }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "12px 24px", gap: 12, flexWrap: "wrap" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 12, minWidth: 0, flexWrap: "wrap" }}>
            <button onClick={() => navigate("/flujos")} title="Volver a Flujos" style={{ border: "none", background: "none", cursor: "pointer", fontSize: "var(--text-base)", color: "var(--color-texto-debil)", display: "flex", alignItems: "center", gap: 5, padding: 4, borderRadius: "var(--radius-sm)" }}>
              <Icon name="back" size={15} /> Salir del editor
            </button>
            <span aria-hidden="true" style={{ width: 1, height: 24, background: "var(--color-division)" }} />
            <div style={{ fontSize: "var(--text-xl)", fontWeight: 700, letterSpacing: "-.4px", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", maxWidth: "min(36vw, 24rem)" }}>{flujo.titulo}</div>
            <Badge tone={estV.tone}>{estV.label}</Badge>
            <Select size="sm" aria-label="Versión del flujo" value={verId} onChange={(e) => { setVerId(Number(e.target.value)); cargarVersion(Number(e.target.value)); }} style={{ width: "auto" }}>
              {flujo.versiones.map((v) => <option key={v.id} value={v.id}>{v.etiqueta}</option>)}
            </Select>
            {flujo.ambito_label && <span style={{ fontSize: "var(--text-sm)", color: "var(--color-texto-debil)" }}>· {flujo.ambito_label}</span>}
            <SaveStatus estado={guardado} />
          </div>
          <Button onClick={() => setAConfirmar({ tipo: "publicacion" })} disabled={version.estado === "publicada" || publicando || guardandoCircuito || guardado === "guardando"}>{publicando ? "Publicando…" : "Publicar"}</Button>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "8px 24px", borderTop: `1px solid var(--color-division)`, flexWrap: "wrap" }}>
          <Select size="sm" aria-label="Tipo de circuito de esta versión" value={version.tipo_circuito || "no_definido"} disabled={soloLectura || guardandoCircuito} onChange={(e) => cambiarTipoCircuito(e.target.value)} style={{ width: "auto" }}>
            <option value="no_definido">Circuito no definido</option>
            <option value="guardia">Guardia</option>
            <option value="programado">Atención programada</option>
          </Select>
          {version.tipo_circuito === "no_definido" && <span className="max-w-48 text-xs text-texto-debil">Sin tipo de circuito, las esperas automáticas de autorización no se aplican. Elegí Guardia o Atención programada si corresponde.</span>}
          <BuscarNodo nodos={version.nodos} onElegir={irAlNodo} />
          <div style={{ display: "flex", gap: 2 }}>
            <ZoomBtn title="Deshacer (Ctrl+Z)" onClick={deshacer} disabled={undoStack.current.length === 0}><Icon name="undo" size={16} /></ZoomBtn>
            <ZoomBtn title="Rehacer (Ctrl+Shift+Z)" onClick={rehacer} disabled={redoStack.current.length === 0}><Icon name="redo" size={16} /></ZoomBtn>
          </div>
          <div style={{ display: "flex", alignItems: "center", border: `1px solid var(--color-borde)`, borderRadius: "var(--radius-md)", overflow: "hidden", flexWrap: "wrap" }}>
            <Button variant="ghost" onClick={reproducir} disabled={sinRecorrido} title={sinRecorrido ? "Agregá y conectá nodos para reproducir el recorrido" : "Anima el recorrido del flujo"} className="rounded-none">
              <Icon name="play" size={13} /> Reproducir
            </Button>
            <Button variant="ghost" onClick={iniciarSim} disabled={sinRecorrido} title={sinRecorrido ? "Agregá y conectá nodos para probar el flujo" : "Simulá un caso paso a paso"} className="rounded-none">Probar</Button>
            <Button variant="ghost" onClick={validar} disabled={validando || guardado === "guardando"} title="Busca problemas en el flujo antes de publicarlo" className="rounded-none">{validando ? "Validando…" : "Validar"}</Button>
          </div>
        </div>
      </div>

      {soloLectura && (
        // Franja fina: el aviso se lee una vez y después sólo ocupa lienzo. El
        // porqué completo —los casos en curso están parados sobre estos nodos—
        // pasa al `title`, que sigue estando para quien lo busque.
        <div
          title="Los casos en curso están parados sobre estos nodos: cambiarlos movería casos reales de lugar."
          style={{
            display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap",
            padding: "5px 24px", borderBottom: `1px solid var(--color-borde)`,
            background: "var(--color-badge-amber-bg)", color: "var(--color-badge-amber-fg)",
            fontSize: "var(--text-sm)", flex: "none",
          }}
        >
          <Icon name="alert" size={14} />
          <span style={{ flex: 1, minWidth: 220 }}>
            Esta versión está <strong>{estV.label.toLowerCase()}</strong> y no se edita porque puede sostener casos en curso. Sacá una versión nueva para cambiar el circuito.
          </span>
          <Button size="sm" variant="secondary" onClick={sacarVersionNueva} disabled={creandoVersion}>
            {creandoVersion ? "Creando…" : "Sacar una versión nueva"}
          </Button>
        </div>
      )}

      <div style={{ display: "flex", flex: 1, minHeight: 0 }}>
        {/* Paleta (colapsable para pantallas chicas) */}
        {paletaAbierta ? (
        <div style={{ width: 188, borderRight: `1px solid var(--color-borde)`, background: "var(--color-superficie)", padding: 12, overflow: "auto", flex: "none" }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", margin: "4px 4px 4px" }}>
            <span style={{ fontSize: "var(--text-micro)", fontWeight: 700, letterSpacing: ".6px", color: "var(--color-texto-debil)" }}>NODOS</span>
            <button onClick={() => setPaletaAbierta(false)} title="Ocultar nodos" aria-label="Ocultar panel de nodos" style={{ border: "none", background: "none", cursor: "pointer", color: "var(--color-texto-tenue)", display: "flex", padding: 2, borderRadius: "var(--radius-sm)" }}><Icon name="back" size={14} /></button>
          </div>
          <div style={{ fontSize: "var(--text-xs)", color: "var(--color-texto-tenue)", margin: "0 4px 10px" }}>
            {soloLectura ? "Esta versión no se edita: sacá una versión nueva para agregar nodos." : "Hacé clic para agregar al lienzo"}
          </div>
          {/* Dos columnas: los trece tipos en una sola no entran en pantalla y la
              mitad de abajo («Notificación», «Integración», «Fin») sólo aparecía
              scrolleando una columna que no parece tener más. */}
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 6 }}>
            {PALETA.map((p) => (
              <button
                key={p.tipo}
                onClick={() => agregarNodo(p.tipo)}
                // La paleta seguía invitando a agregar nodos sobre una versión
                // congelada: cada clic era un 409 y un toast que hablaba de la red.
                disabled={soloLectura}
                title={`Agregar nodo «${p.name}»`}
                style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 5, padding: "9px 4px", border: `1px solid var(--color-borde)`, borderRadius: "var(--radius-md)", background: "var(--color-superficie)", cursor: soloLectura ? "not-allowed" : "pointer", opacity: soloLectura ? 0.5 : 1, transition: "background .12s, border-color .12s" }}
                onMouseEnter={(e) => { if (soloLectura) return; e.currentTarget.style.background = p.tint; e.currentTarget.style.borderColor = p.bd; }}
                onMouseLeave={(e) => { e.currentTarget.style.background = "var(--color-superficie)"; e.currentTarget.style.borderColor = "var(--color-borde)"; }}
              >
                <span style={{ width: 26, height: 26, borderRadius: "var(--radius-sm)", background: p.tint, border: `1px solid ${p.bd}`, color: p.sol, display: "flex", alignItems: "center", justifyContent: "center", flex: "none" }}>
                  <Icon name={p.icono} size={14} />
                </span>
                <span style={{ fontSize: "var(--text-xs)", fontWeight: 600, color: "var(--color-texto-medio)", textAlign: "center", lineHeight: 1.2 }}>{p.name}</span>
              </button>
            ))}
          </div>
        </div>
        ) : (
          <button onClick={() => setPaletaAbierta(true)} title="Mostrar nodos" aria-label="Mostrar panel de nodos" style={{ width: 34, flex: "none", borderRight: `1px solid var(--color-borde)`, background: "var(--color-superficie)", cursor: "pointer", color: "var(--color-texto-debil)", display: "flex", flexDirection: "column", alignItems: "center", paddingTop: 14, border: "none" }}>
            <Icon name="plus" size={16} />
          </button>
        )}

        {/* Canvas (viewport sin scroll → scrolleable → sizer a escala → capa escalada) */}
        <div style={{ flex: 1, position: "relative", minWidth: 0 }}>
          <div
            ref={montarScroll}
            onPointerDownCapture={onViewportPointerDown}
            style={{
              position: "absolute", inset: 0, overflow: "auto", background: "var(--color-fondo)",
              cursor: paneando ? "grabbing" : modoMano ? "grab" : "default",
            }}
          >
            <div style={{ width: mundo.w * zoom, height: mundo.h * zoom }}>
              <div
                ref={canvasRef}
                // Marca la capa escalada. La usa la suite para leer el zoom real
                // del DOM sin adivinarlo por el `style`, que es frágil.
                data-lienzo=""
                onPointerDown={onLienzoPointerDown}

                onClick={(e) => {
                  // Sólo el fondo limpia la selección; un clic sobre un nodo no
                  // debe llegar acá (los nodos ya cortan la propagación).
                  if (e.target !== e.currentTarget) return;
                  if (ignorarClick.current) { ignorarClick.current = false; return; }
                  setSel(null); setSelConexion(null); setConectarDesde(null);
                }}
                style={{
                  position: "relative",
                  width: mundo.w,
                  height: mundo.h,
                  transform: `scale(${zoom})`,
                  transformOrigin: "top left",
                  backgroundImage: "radial-gradient(circle, var(--color-borde) 1.1px, transparent 1.1px)",
                  backgroundSize: `${GRID}px ${GRID}px`,
                  // Con la mano activa el lienzo entero es superficie de
                  // arrastre: nodos y conexiones dejan de responder al puntero
                  // para que rozar uno no interrumpa el desplazamiento.
                  pointerEvents: modoMano ? "none" : "auto",
                }}
              >
            {/* Conexiones */}
            <svg style={{ position: "absolute", inset: 0, width: "100%", height: "100%", pointerEvents: "none" }}>
              <defs>
                <marker id="arrow" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto" markerUnits="strokeWidth">
                  <path d="M0,0 L8,3 L0,6 Z" fill="var(--color-texto-tenue)" />
                </marker>
                <marker id="arrow-activo" markerWidth="10" markerHeight="10" refX="8" refY="3" orient="auto" markerUnits="strokeWidth">
                  <path d="M0,0 L8,3 L0,6 Z" fill={"var(--color-accent)"} />
                </marker>
              </defs>
              {version.conexiones.map((c) => {
                const o = version.nodos.find((n) => n.id === c.origen);
                const d = version.nodos.find((n) => n.id === c.destino);
                if (!o || !d) return null;
                // La línea arranca y termina separada del nodo: pegada al borde,
                // la punta de la flecha se confundía con el marco del nodo y no
                // se veía de qué lado entra la conexión.
                const HUECO = 7;
                const x1 = o.x + NODO_W + HUECO, y1 = o.y + NODO_H / 2;
                const x2 = d.x - HUECO, y2 = d.y + NODO_H / 2;
                const mx = (x1 + x2) / 2, my = (y1 + y2) / 2;
                const activo = edgesActivos.has(`${c.origen}->${c.destino}`);
                const seleccionada = c.id === selConexion;
                const resaltada = seleccionada || activo || c.id === hoverConn;
                const stroke = seleccionada || activo ? "var(--color-accent)" : c.id === hoverConn ? "var(--color-texto-debil)" : "var(--color-texto-tenue)";
                // Con un nodo elegido, lo que no lo toca se atenúa: en un flujo
                // con ramas, seguir el camino de un nodo entre veinte líneas del
                // mismo gris es justo lo que no se podía hacer.
                const hayFoco = seleccion.size > 0;
                const suya = seleccion.has(c.origen) || seleccion.has(c.destino);
                const opacidad = !hayFoco || suya || resaltada ? 1 : 0.28;
                // Salidas y entradas horizontales: los tiradores de la curva se
                // separan con la distancia, así una conexión larga sale plana en
                // vez de con una ese pronunciada.
                const tira = Math.max(40, Math.min(160, Math.abs(x2 - x1) * 0.5));
                const path = `M ${x1} ${y1} C ${x1 + tira} ${y1}, ${x2 - tira} ${y2}, ${x2} ${y2}`;
                const etiqueta = etiquetaRama(c, o);
                return (
                  <g
                    key={c.id}
                    style={{ pointerEvents: "auto", cursor: "pointer", opacity: opacidad, transition: "opacity .18s" }}
                    onMouseEnter={() => setHoverConn(c.id)}
                    onMouseLeave={() => setHoverConn((h) => (h === c.id ? null : h))}
                    onClick={(e) => { e.stopPropagation(); setSelConexion(c.id); setSel(null); }}
                  >
                    {/* zona de impacto invisible más ancha para facilitar el clic/hover */}
                    <path d={path} stroke="transparent" strokeWidth="16" fill="none" />
                    <path d={path} stroke={stroke} strokeWidth={resaltada ? 2.6 : 1.6} fill="none" markerEnd={`url(#${seleccionada || activo ? "arrow-activo" : "arrow"})`} style={{ transition: "stroke .15s, stroke-width .15s" }} />
                    {etiqueta && (
                      <>
                        <rect x={mx - (etiqueta.length * 3.2 + 6)} y={my - 18} width={etiqueta.length * 6.4 + 12} height={16} rx={8} fill={"var(--color-fondo)"} stroke={"var(--color-division)"} />
                        <text x={mx} y={my - 6} fill={seleccionada || activo ? "var(--color-accent)" : "var(--color-texto-suave)"} fontSize="11" textAnchor="middle" style={{ fontWeight: 600 }}>{etiqueta}</text>
                      </>
                    )}
                    {seleccionada && !soloLectura && (
                      <g onClick={(e) => { e.stopPropagation(); pedirBorrarConexion(c.id); }} style={{ cursor: "pointer" }}>
                        <circle cx={mx} cy={my + 13} r="9" fill={"var(--color-danger)"} />
                        <path d={`M ${mx - 3} ${my + 10} L ${mx + 3} ${my + 16} M ${mx + 3} ${my + 10} L ${mx - 3} ${my + 16}`} stroke="#fff" strokeWidth="1.6" strokeLinecap="round" />
                      </g>
                    )}
                  </g>
                );
              })}
              {/* Línea-fantasma mientras se arrastra una conexión nueva */}
              {ghost && (
                <path
                  d={(() => {
                    const t = Math.max(40, Math.min(160, Math.abs(ghost.x2 - ghost.x1) * 0.5));
                    return `M ${ghost.x1} ${ghost.y1} C ${ghost.x1 + t} ${ghost.y1}, ${ghost.x2 - t} ${ghost.y2}, ${ghost.x2} ${ghost.y2}`;
                  })()}
                  stroke={"var(--color-accent)"} strokeWidth="2" strokeDasharray="5 4" fill="none" markerEnd="url(#arrow-activo)" style={{ pointerEvents: "none" }}
                />
              )}
            </svg>

            {/* Nodos */}
            {version.nodos.map((n) => {
              const cat = catDe(n.tipo);
              const seleccionado = seleccion.has(n.id);
              const esOrigenConexion = conectarDesde === n.id;
              const enFoco = n.id === nodoEnFoco;
              const arrastrando = dragId === n.id;
              const sub = subtituloNodo(n);
              const subFalta = sub && sub.startsWith("Sin ");
              return (
                <div
                  key={n.id}
                  data-nodo={n.id}
                  tabIndex={0}
                  role="button"
                  aria-label={soloLectura
                    ? `${cat.name}: ${n.titulo}. Versión publicada: sólo lectura.`
                    : `${cat.name}: ${n.titulo}. Flechas para mover, Suprimir para eliminar.`}
                  // El foco no pisa una selección múltiple: en un elemento con
                  // tabIndex el focus dispara junto con el pointerdown, así que
                  // sin esto un shift+clic quedaba reducido a un solo nodo.
                  onFocus={() => { if (!seleccion.has(n.id)) setSel(n.id); }}
                  onPointerEnter={() => setHoverNodo(n.id)}
                  onPointerLeave={() => setHoverNodo((h) => (h === n.id ? null : h))}
                  onPointerDown={(e) => onNodoPointerDown(e, n)}
                  onClick={(e) => { e.stopPropagation(); clickNodo(n, e); }}
                  // Un clic elige, dos configuran: con un solo clic la ventana
                  // se abría también cuando lo único que se quería era agarrar
                  // el nodo para moverlo o sumarlo a una selección.
                  onDoubleClick={(e) => { e.stopPropagation(); abrirFicha(n.id); }}
                  onKeyDown={(e) => {
                    if (e.key !== "Enter" || e.target !== e.currentTarget) return;
                    e.preventDefault();
                    abrirFicha(n.id);
                  }}
                  style={{
                    position: "absolute",
                    left: n.x,
                    top: n.y,
                    width: NODO_W,
                    height: NODO_H,
                    boxSizing: "border-box",
                    background: cat.tint,
                    border: `1.5px solid ${seleccionado || esOrigenConexion || enFoco ? cat.sol : cat.bd}`,
                    borderRadius: "var(--radius-lg)",
                    padding: "11px 13px",
                    cursor: soloLectura ? "default" : arrastrando ? "grabbing" : "grab",
                    touchAction: "none",
                    // Sin esto, shift+clic —el gesto para sumar nodos a la
                    // selección— pinta de azul el texto de los nodos que hay en
                    // el medio, como si se estuviera copiando un párrafo.
                    userSelect: "none",
                    boxShadow: enFoco ? `0 0 0 4px ${cat.sol}55, var(--shadow-float)` : arrastrando ? "var(--shadow-float)" : seleccionado ? `0 0 0 3px ${cat.sol}33` : "var(--shadow-card)",
                    transform: arrastrando ? "scale(1.02)" : "none",
                    transition: arrastrando ? "none" : "box-shadow .2s, border-color .2s, transform .12s",
                    zIndex: arrastrando ? 4 : 1,
                    display: "flex",
                    alignItems: "flex-start",
                    gap: 10,
                    overflow: "hidden",
                  }}
                >
                  {/* El icono dice el tipo sin gastar una línea de texto en
                      decirlo. Antes la fila «FORMULARIO» en mayúsculas se comía
                      el alto que necesitaba el título, y el título —que es el
                      único dato propio del nodo— quedaba cortado a media
                      palabra: «Admision administr…». */}
                  <span
                    title={cat.name}
                    style={{ width: 26, height: 26, borderRadius: "var(--radius-sm)", background: "var(--color-superficie)", border: `1px solid ${cat.bd}`, color: cat.sol, display: "flex", alignItems: "center", justifyContent: "center", flex: "none" }}
                  >
                    <Icon name={cat.icono} size={15} strokeWidth={2} />
                  </span>
                  <div style={{ minWidth: 0, flex: 1 }}>
                    {/* Hasta dos líneas: los títulos reales («Admisión administrativa»,
                        «Triage de enfermería») no entran en una sola y truncarlos deja
                        dos nodos distintos con el mismo texto en pantalla. */}
                    <div style={{ fontSize: "var(--text-base)", fontWeight: 600, color: "var(--color-texto-fuerte)", display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden", lineHeight: 1.25, wordBreak: "break-word" }}>{n.titulo}</div>
                    {/* Configuración y responsables en UNA línea: eran dos, y con
                        el título en dos el nodo pasaba a tener cuatro renglones de
                        texto de cuerpo diminuto, que a la distancia de trabajo es
                        una mancha gris. */}
                    {sub && (
                      <div style={{ fontSize: "var(--text-xs)", color: subFalta ? "var(--color-danger)" : "var(--color-texto-suave)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", marginTop: 2 }}>{sub}</div>
                    )}
                    {n.grupos_detalle?.length > 0 && (
                      <div title={`Responsable: ${n.grupos_detalle.map((g) => g.nombre).join(", ")}`} style={{ display: "flex", alignItems: "center", gap: 4, marginTop: 2, fontSize: "var(--text-xs)", color: "var(--color-texto-suave)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
                        <Icon name="users" size={11} />
                        {n.grupos_detalle.length === 1 ? n.grupos_detalle[0].nombre : `${n.grupos_detalle.length} grupos`}
                      </div>
                    )}
                  </div>
                  {/* Atajo visible a la ficha: sin él, «doble clic» es una
                      convención que hay que saber de antemano. Aparece con el
                      nodo elegido o bajo el mouse para no ensuciar el diagrama. */}
                  {(seleccionado || n.id === hoverNodo) && (
                    <button
                      onPointerDown={(e) => e.stopPropagation()}
                      onClick={(e) => { e.stopPropagation(); abrirFicha(n.id); }}
                      title="Configurar este nodo (doble clic)"
                      aria-label={`Configurar ${n.titulo}`}
                      style={{ position: "absolute", right: 6, top: 6, width: 22, height: 22, borderRadius: "var(--radius-sm)", border: `1px solid ${cat.bd}`, background: "var(--color-superficie)", color: "var(--color-texto-suave)", cursor: "pointer", display: "flex", alignItems: "center", justifyContent: "center", zIndex: 3 }}
                    >
                      <Icon name="edit" size={12} />
                    </button>
                  )}

                  {/* Handle de entrada (visual) */}
                  {n.tipo !== "inicio" && (
                    <span style={{ position: "absolute", left: -5, top: NODO_H / 2 - 4, width: 9, height: 9, borderRadius: "50%", background: "var(--color-superficie)", border: `2px solid ${cat.bd}`, pointerEvents: "none" }} />
                  )}
                  {/* Handle de salida: arrastrar desde acá para conectar */}
                  {/* El handle de salida se esconde en una versión publicada: es una
                      invitación a tender una conexión que el servidor rechaza. */}
                  {n.tipo !== "fin" && !soloLectura && (
                    <span
                      title="Arrastrá para conectar con otro nodo"
                      onPointerDown={(e) => onHandlePointerDown(e, n)}
                      onMouseDown={(e) => e.stopPropagation()}
                      onClick={(e) => e.stopPropagation()}
                      style={{ position: "absolute", right: -7, top: NODO_H / 2 - 6, width: 13, height: 13, borderRadius: "50%", background: "var(--color-superficie)", border: `2px solid ${cat.sol}`, cursor: "crosshair", touchAction: "none", zIndex: 3 }}
                    />
                  )}
                </div>
              );
            })}

            {/* Marquesina de selección */}
            {marquesina && (
              <div
                aria-hidden="true"
                style={{
                  position: "absolute",
                  left: Math.min(marquesina.x1, marquesina.x2),
                  top: Math.min(marquesina.y1, marquesina.y2),
                  width: Math.abs(marquesina.x2 - marquesina.x1),
                  height: Math.abs(marquesina.y2 - marquesina.y1),
                  border: `1px solid var(--color-accent)`,
                  background: `var(--color-accent)14`,
                  borderRadius: 3,
                  pointerEvents: "none",
                  zIndex: 4,
                }}
              />
            )}

            {/* Token de "Reproducir" viajando por el lienzo */}
            {reproNodo && (
              <div style={{ position: "absolute", left: reproNodo.x + NODO_W / 2 - 9, top: reproNodo.y + NODO_H / 2 - 9, width: 18, height: 18, borderRadius: "50%", background: "var(--color-accent)", border: "3px solid #fff", boxShadow: `0 0 0 4px var(--color-accent)55, 0 6px 16px rgba(16,24,40,.3)`, transition: "left .65s cubic-bezier(.5,0,.2,1), top .65s cubic-bezier(.5,0,.2,1)", pointerEvents: "none", zIndex: 5 }} />
            )}
              </div>
            </div>
          </div>

          {/* Controles de zoom (fijos sobre el viewport, no scrollean) */}
          <div style={{ position: "absolute", left: 14, bottom: 14, display: "flex", alignItems: "center", gap: 4, background: "var(--color-superficie)", border: `1px solid var(--color-borde)`, borderRadius: "var(--radius-md)", boxShadow: "var(--shadow-card)", padding: 3, zIndex: 7 }}>
            {/* Selección / Mano. El desplazamiento del lienzo tenía tres gestos y
                ninguno se veía: sin este par de botones, quien no probara la
                rueda del mouse o la barra espaciadora se quedaba encerrado en la
                porción visible del flujo. */}
            <ZoomBtn title="Seleccionar (V)" onClick={() => setHerramienta("sel")} activo={herramienta === "sel"}>
              <Icon name="cursor" size={15} />
            </ZoomBtn>
            <ZoomBtn title="Mano: arrastrar para desplazar (H · o espacio · o botón del medio)" onClick={() => setHerramienta("mano")} activo={herramienta === "mano"}>
              <Icon name="mano" size={15} />
            </ZoomBtn>
            <div style={{ width: 1, height: 18, background: "var(--color-division)", margin: "0 2px" }} />
            <ZoomBtn title="Alejar" onClick={() => zoomBoton(-0.1)}><Icon name="minus" size={15} /></ZoomBtn>
            <button onClick={() => setZoom(1)} title="Restablecer zoom (100%)" style={{ border: "none", background: "none", cursor: "pointer", fontSize: "var(--text-sm)", fontWeight: 600, color: "var(--color-texto-suave)", minWidth: 42, fontVariantNumeric: "tabular-nums" }}>{Math.round(zoom * 100)}%</button>
            <ZoomBtn title="Acercar" onClick={() => zoomBoton(0.1)}><Icon name="plus" size={15} /></ZoomBtn>
            <div style={{ width: 1, height: 18, background: "var(--color-division)", margin: "0 2px" }} />
            <ZoomBtn title="Ajustar al contenido" onClick={() => ajustar()}><Icon name="maximize" size={15} /></ZoomBtn>
            <ZoomBtn
              title="Ordenar el diagrama automáticamente (se puede deshacer)"
              onClick={ordenar}
              disabled={version.nodos.length < 2}
            >
              <Icon name="workflow" size={15} />
            </ZoomBtn>
          </div>

          {/* Minimapa (abajo a la derecha, del lado opuesto al zoom).
              En un lienzo angosto el mapa (168px) le tapa la mitad inferior y se
              encima con la barra de zoom: ahí deja de orientar y sólo estorba. */}
          {version.nodos.length > 3 && !sim && !problemas && (anchoLienzo == null || anchoLienzo >= LIENZO_MIN_MINIMAPA) && (
            <MiniMapa nodos={version.nodos} conexiones={version.conexiones} seleccion={seleccion} vista={vista} onIr={centrarEn} />
          )}

          {/* Onboarding del lienzo vacío */}
          {flujoVacio && (
            <div style={{ position: "absolute", top: 90, left: "50%", transform: "translateX(-50%)", width: 320, maxWidth: "80%", background: "var(--color-superficie)", border: `1px solid var(--color-borde)`, borderRadius: "var(--radius-lg)", boxShadow: "var(--shadow-dropdown)", padding: "18px 20px", animation: "fadeUp .2s ease", zIndex: 6 }}>
              <div style={{ fontSize: "var(--text-md)", fontWeight: 700, color: "var(--color-texto-fuerte)", marginBottom: 4 }}>Diseñá tu primer proceso</div>
              <div style={{ fontSize: "var(--text-sm)", color: "var(--color-texto-debil)", marginBottom: 12 }}>Tres pasos para armar un flujo:</div>
              {[
                ["1", "Agregá nodos", "Hacé clic en un tipo de la columna NODOS (izquierda)."],
                ["2", "Conectalos", "Arrastrá desde el punto del borde derecho de un nodo al siguiente."],
                ["3", "Probalo", "Usá «Probar» para recorrer el flujo como un caso real."],
              ].map(([n, t, d]) => (
                <div key={n} style={{ display: "flex", gap: 10, marginBottom: 10 }}>
                  <span style={{ flex: "none", width: 20, height: 20, borderRadius: "50%", background: "var(--color-accent-50)", color: "var(--color-accent)", fontSize: "var(--text-xs)", fontWeight: 700, display: "flex", alignItems: "center", justifyContent: "center" }}>{n}</span>
                  <div>
                    <div style={{ fontSize: "var(--text-base)", fontWeight: 600, color: "var(--color-texto-medio)" }}>{t}</div>
                    <div style={{ fontSize: "var(--text-xs)", color: "var(--color-texto-debil)" }}>{d}</div>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Ensayo y validación: ventana flotante SOBRE el lienzo, no un panel
              que lo angosta. Flotante y no modal a propósito: los dos hablan de
              nodos concretos —el paso actual del ensayo, el nodo con el problema—
              y con el lienzo tapado por una capa oscura no se ve de cuál hablan. */}
          {(sim || problemas) && (
            <div style={{ position: "absolute", right: 14, top: 12, width: 320, maxWidth: "calc(100% - 28px)", maxHeight: "calc(100% - 90px)", overflow: "auto", background: "var(--color-superficie)", border: `1px solid var(--color-borde)`, borderRadius: "var(--radius-lg)", boxShadow: "var(--shadow-dropdown)", zIndex: 8, animation: "fadeUp .16s ease" }}>
              {sim ? (
                <PanelSimulacion sim={sim} version={version} campos={campos} onAvanzar={avanzarSim} onReiniciar={iniciarSim} onCerrar={() => setSim(null)} />
              ) : (
                <PanelValidacion problemas={problemas} onCerrar={() => setProblemas(null)} onFocus={(nid) => { setSel(nid); setProblemas(null); abrirFicha(nid); }} />
              )}
            </div>
          )}

          {/* Varios nodos elegidos: barra al pie, no ventana. Con varios lo que
              se hace es moverlos y acomodarlos, y un diálogo encima del lienzo
              impediría justo eso. */}
          {seleccion.size > 1 && !sim && (
            <div style={{ position: "absolute", bottom: 14, left: "50%", transform: "translateX(-50%)", display: "flex", alignItems: "center", gap: 8, padding: "7px 10px", background: "var(--color-superficie)", border: `1px solid var(--color-borde)`, borderRadius: "var(--radius-pill)", boxShadow: "var(--shadow-dropdown)", zIndex: 8 }}>
              <span style={{ fontSize: "var(--text-sm)", fontWeight: 700, color: "var(--color-texto-fuerte)", padding: "0 4px" }}>{seleccion.size} nodos elegidos</span>
              <span style={{ width: 1, height: 18, background: "var(--color-division)" }} />
              {!soloLectura && (
                <>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => { copiar(); pegar(); }}
                    title="Se copian también las conexiones entre los nodos elegidos. Las que entran o salen del grupo no, porque apuntarían a nodos que la copia no reprodujo."
                  >
                    Duplicar (Ctrl+D)
                  </Button>
                  <Button size="sm" variant="danger" onClick={() => pedirBorrarNodos([...seleccion])}>Eliminar los {seleccion.size}</Button>
                </>
              )}
              <button onClick={() => setSeleccion(new Set())} aria-label="Quitar la selección" title="Quitar la selección" style={{ border: "none", background: "none", cursor: "pointer", color: "var(--color-texto-debil)", display: "flex", padding: 4 }}>
                <Icon name="x" size={16} />
              </button>
            </div>
          )}

          {conectarDesde && (
            <div style={{ position: "fixed", bottom: 24, left: "50%", transform: "translateX(-50%)", background: "var(--color-ink)", color: "var(--color-white)", padding: "8px 16px", borderRadius: "var(--radius-pill)", fontSize: "var(--text-sm)", boxShadow: "var(--shadow-dropdown)", zIndex: 40 }}>
              Hacé clic en el nodo destino · <span style={{ cursor: "pointer", textDecoration: "underline" }} onClick={() => setConectarDesde(null)}>cancelar</span>
            </div>
          )}
        </div>
      </div>

      {/* Ficha del nodo: ventana, no panel. Se abre con doble clic sobre el
          nodo, con Enter sobre el nodo elegido, con el botón de configuración
          que aparece al pasar el mouse, y sola al agregar un nodo nuevo. */}
      {fichaNodo && (
        <Modal title={fichaNodo.titulo || catDe(fichaNodo.tipo).name} width={620} onClose={() => setFichaId(null)}>
          <PanelNodo
            key={fichaNodo.id}
            nodo={fichaNodo}
            version={version}
            enVentana
            soloLectura={soloLectura}
            flujoInstId={flujo.institucion}
            flujoAreaId={flujo.area}
            campos={campos}
            onActualizar={actualizarNodo}
            onBorrar={(id) => { setFichaId(null); return borrarNodo(id); }}
            onConectar={() => { setFichaId(null); setConectarDesde(fichaNodo.id); }}
            onBorrarConexion={pedirBorrarConexion}
            onActualizarConexion={actualizarConexion}
          />
        </Modal>
      )}

      {aConfirmar?.tipo === "nodos" && (
        <ConfirmDialog
          title={`¿Eliminar ${aConfirmar.nodos.length} nodos?`}
          confirmar={`Eliminar ${aConfirmar.nodos.length} nodos`}
          peligroso
          onConfirmar={() => { const { ids } = aConfirmar; setAConfirmar(null); borrarNodos(ids); }}
          onClose={() => setAConfirmar(null)}
        >
          Se van con su formulario, sus grupos responsables, su SLA y sus condiciones
          {aConfirmar.conexiones.length > 0 && `, y también ${aConfirmar.conexiones.length} conexión${aConfirmar.conexiones.length > 1 ? "es" : ""}`}:
          <ul style={{ margin: "8px 0 0", paddingLeft: 18 }}>
            {aConfirmar.nodos.slice(0, 8).map((n) => (
              <li key={n.id}>{catDe(n.tipo).name}: <strong>{n.titulo}</strong></li>
            ))}
            {aConfirmar.nodos.length > 8 && <li>y {aConfirmar.nodos.length - 8} más</li>}
          </ul>
        </ConfirmDialog>
      )}

      {aConfirmar?.tipo === "conexion" && (
        <ConfirmDialog
          title="¿Quitar esta conexión?"
          confirmar="Quitar conexión"
          peligroso
          onConfirmar={() => { const { conexion } = aConfirmar; setAConfirmar(null); borrarConexion(conexion.id); }}
          onClose={() => setAConfirmar(null)}
        >
          {/* En un nodo Decisión la conexión ES la regla: sin ella, todos los
              casos caen por la rama por defecto y nadie se entera. */}
          Se pierde la regla de esta rama
          {aConfirmar.conexion.etiqueta ? ` («${aConfirmar.conexion.etiqueta}»)` : ""}: los casos
          que iban por acá van a seguir por la rama por defecto.
        </ConfirmDialog>
      )}

      {aConfirmar?.tipo === "publicacion" && (
        <ConfirmDialog
          title="¿Publicar esta versión del flujo?"
          confirmar="Publicar versión"
          onClose={() => setAConfirmar(null)}
          onConfirmar={() => { setAConfirmar(null); publicar(); }}
        >
          <p>Flujo: <strong>{flujo.titulo}</strong>. Versión <strong>{version.numero}</strong>{flujo.ambito_label ? ` · ${flujo.ambito_label}` : ""}.</p>
          <p className="mt-2">Se publicarán {version.nodos.length} nodos y {version.conexiones.length} conexiones. El servidor volverá a validar el flujo antes de activarlo para nuevos casos.</p>
          <p className="mt-2">Este resumen describe la versión actual; no existe una comparación automática con versiones anteriores.</p>
        </ConfirmDialog>
      )}

    </div>
  );
}

// Botón cuadrado e ícono (barra de zoom y deshacer/rehacer).
function ZoomBtn({ title, onClick, children, disabled, activo }) {
  // `activo` marca la herramienta en uso: sin ese estado los dos botones se ven
  // igual y no dicen en qué modo está el lienzo, que es justo lo que explica por
  // qué arrastrar selecciona o desplaza.
  const fondo = activo ? "var(--color-accent-50)" : "none";
  return (
    <button
      onClick={onClick}
      title={title}
      aria-label={title}
      aria-pressed={activo == null ? undefined : activo}
      disabled={disabled}
      style={{ width: 28, height: 28, borderRadius: "var(--radius-sm)", border: "none", background: fondo, color: disabled ? "var(--color-texto-tenue)" : activo ? "var(--color-accent)" : "var(--color-texto-suave)", opacity: disabled ? 0.45 : 1, cursor: disabled ? "default" : "pointer", display: "flex", alignItems: "center", justifyContent: "center" }}
      onMouseEnter={(e) => { if (!disabled && !activo) e.currentTarget.style.background = "var(--color-division)"; }}
      onMouseLeave={(e) => (e.currentTarget.style.background = fondo)}
    >
      {children}
    </button>
  );
}

// Indicador de autosave en la barra superior.
function SaveStatus({ estado }) {
  if (estado === "idle") return null;
  const map = {
    guardando: { txt: "Guardando…", col: "var(--color-texto-debil)" },
    guardado: { txt: "Guardado ✓", col: "var(--color-badge-green-fg)" },
    error: { txt: "Error al guardar", col: "var(--color-danger)" },
  };
  const s = map[estado] || map.guardando;
  return <span style={{ fontSize: "var(--text-sm)", fontWeight: 600, color: s.col, whiteSpace: "nowrap" }}>{s.txt}</span>;
}

// Toast efímero con acción opcional (p. ej. «Deshacer»).
// --------------------------------------------------------------------------- //
function PanelSimulacion({ sim, version, campos, onAvanzar, onReiniciar, onCerrar }) {
  const nodo = version.nodos.find((n) => n.id === sim.current);
  const cat = nodo ? catDe(nodo.tipo) : catDe("inicio");
  const [valores, setValores] = useState({});

  const camposForm = nodo?.tipo === "form" && nodo.formulario
    ? campos.filter((c) => c.formularioId === nodo.formulario)
    : [];

  // Qué admite esta parada lo dice el motor, no el editor: si acá se dedujera,
  // sería otra copia de la misma regla, que es justo el problema que se acaba
  // de eliminar.
  const toca = sim.acciones?.[0] || "avanzar";

  // Los datos van en el formato que espera el motor, sin traductor en el medio.
  function datosDelPaso() {
    if (toca === "llamar") return { accion: "llamar" };
    if (nodo?.tipo === "form") return { valores };
    if (nodo?.tipo === "atencion") {
      // `firmada: false` a propósito: firmar exige matrícula, y el ensayo no
      // debería fallar por eso cuando lo que se está probando es el recorrido.
      return { titulo: nodo.titulo, contenido: "Ensayo del diseñador", firmada: false };
    }
    return {};
  }

  function avanzar() {
    onAvanzar(datosDelPaso());
    setValores({});
  }

  return (
    <div style={{ padding: 20 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
        <div style={{ fontSize: "var(--text-md)", fontWeight: 700, display: "flex", alignItems: "center", gap: 7 }}>
          <span style={{ width: 8, height: 8, borderRadius: "50%", background: "var(--color-badge-green-fg)" }} /> Modo prueba
        </div>
        <button onClick={onCerrar} aria-label="Cerrar" style={{ border: "none", background: "none", cursor: "pointer", color: "var(--color-texto-debil)", display: "flex", padding: 4, borderRadius: "var(--radius-sm)" }}><Icon name="x" size={18} /></button>
      </div>
      <div style={{ fontSize: "var(--text-sm)", color: "var(--color-texto-debil)", marginBottom: 16 }}>
        Corre con el motor real y después se deshace: no queda nada en la base.
      </div>

      {sim.error ? (
        // El error del motor es el resultado del ensayo, no una falla: dice qué
        // impide que el caso siga y en qué nodo. Es justo lo que el simulador
        // viejo no podía saber.
        <div style={{ fontSize: "var(--text-base)", color: "var(--color-danger)", background: "var(--color-badge-error-bg)", padding: "10px 12px", borderRadius: "var(--radius-md)" }}>
          <div style={{ fontWeight: 700, marginBottom: 3 }}>
            Se detiene en «{sim.error.titulo}»
          </div>
          {sim.error.mensaje}
        </div>
      ) : sim.fin ? (
        <div style={{ background: "var(--color-badge-green-bg)", color: "var(--color-badge-green-fg)", padding: "14px 16px", borderRadius: "var(--radius-md)", fontSize: "var(--text-base)", fontWeight: 600 }}>
          ✓ Caso simulado {sim.sinSalida ? "detenido (nodo sin salida)" : "finalizado"}.
        </div>
      ) : nodo ? (
        <>
          <div style={{ border: `1px solid ${cat.bd}`, background: cat.tint, borderRadius: "var(--radius-md)", padding: 13, marginBottom: 14 }}>
            {/* La categoría va en un gris legible, NO en el color del nodo: esa
                paleta está pensada para bordes y rellenos, y como texto no llega
                a 4.5:1 («Decisión» daba 2.64:1). */}
            <div style={{ display: "flex", alignItems: "center", gap: 6, fontSize: "var(--text-micro)", fontWeight: 700, letterSpacing: ".4px", color: "var(--color-texto-suave)" }}>
              <Icon name={cat.icono} size={13} />
              {cat.name.toUpperCase()}
            </div>
            <div style={{ fontSize: "var(--text-md)", fontWeight: 700, color: "var(--color-texto-fuerte)", marginTop: 2 }}>{nodo.titulo}</div>
          </div>

          {nodo.tipo === "form" && (
            <div style={{ display: "flex", flexDirection: "column", gap: 12, marginBottom: 14 }}>
              {camposForm.length === 0 ? (
                <div style={{ fontSize: "var(--text-sm)", color: "var(--color-texto-debil)" }}>Este formulario no tiene campos (o no está asignado).</div>
              ) : camposForm.map((c) => (
                <div key={c.id}>
                  <div style={{ fontSize: "var(--text-sm)", fontWeight: 600, color: "var(--color-texto-suave)", marginBottom: 5 }}>{c.label}{c.requerido && <span style={{ color: "var(--color-danger)" }}> *</span>}</div>
                  {c.tipo === "seleccion_unica" ? (
                    <Select size="sm" value={valores[c.id] || ""} onChange={(e) => setValores((v) => ({ ...v, [c.id]: e.target.value }))}>
                      <option value="">Seleccionar…</option>
                      {(c.opciones || []).map((o) => <option key={o} value={o}>{o}</option>)}
                    </Select>
                  ) : c.tipo === "booleano" ? (
                    <Select size="sm" value={valores[c.id] === undefined ? "" : String(valores[c.id])}
                      onChange={(e) => setValores((v) => ({ ...v, [c.id]: e.target.value === "" ? "" : e.target.value === "true" }))}>
                      <option value="">Seleccionar…</option><option value="true">Sí</option><option value="false">No</option>
                    </Select>
                  ) : c.tipo === "seleccion_multiple" ? (
                    <div role="group" aria-label={c.label} style={{ display: "flex", flexDirection: "column", gap: 5 }}>
                      {(c.opciones || []).map((opcion) => <label key={opcion}>
                        <input type="checkbox" checked={(valores[c.id] || []).includes(opcion)}
                          onChange={(e) => setValores((v) => ({ ...v, [c.id]:
                            c.opciones.filter((item) => e.target.checked
                              ? item === opcion || (v[c.id] || []).includes(item)
                              : item !== opcion && (v[c.id] || []).includes(item)),
                          }))} /> {opcion}
                      </label>)}
                    </div>
                  ) : (
                    <Input
                      size="sm"
                      type={{ fecha: "date", numero: "number", hora: "time", email: "email", telefono: "tel" }[c.tipo] || "text"}
                      // El rango del campo también rige en el ensayo: el motor es
                      // el mismo y rechaza el valor que se salga de él.
                      step={c.tipo === "numero" ? "any" : undefined}
                      min={c.tipo === "numero" && c.minimo != null ? c.minimo : undefined}
                      max={c.tipo === "numero" && c.maximo != null ? c.maximo : undefined}
                      placeholder={c.tipo === "numero" && c.unidad ? c.unidad : undefined}
                      value={valores[c.id] ?? ""}
                      onChange={(e) => setValores((v) => ({ ...v, [c.id]: e.target.value }))}
                    />
                  )}
                </div>
              ))}
            </div>
          )}

          <Button onClick={avanzar} style={{ width: "100%" }}>
            {toca === "llamar"
              ? "Llamar al paciente"
              : nodo.tipo === "form" ? "Completar y avanzar"
              : nodo.tipo === "atencion" ? "Registrar y avanzar"
              : nodo.tipo === "tiempo" ? "Reactivar"
              : "Avanzar"}
          </Button>
        </>
      ) : (
        <div style={{ fontSize: "var(--text-base)", color: "var(--color-texto-debil)" }}>Sin nodo actual.</div>
      )}

      {/* Recorrido */}
      <div style={{ marginTop: 18, borderTop: `1px solid var(--color-division)`, paddingTop: 14 }}>
        <div style={{ fontSize: "var(--text-micro)", fontWeight: 700, letterSpacing: ".5px", color: "var(--color-texto-debil)", marginBottom: 8 }}>RECORRIDO</div>
        <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          {(sim.camino || []).map((nid, i) => {
            const n = version.nodos.find((x) => x.id === nid);
            if (!n) return null;
            const c = catDe(n.tipo);
            return (
              <div key={i} style={{ display: "flex", alignItems: "center", gap: 8, fontSize: "var(--text-sm)", color: nid === sim.current ? "var(--color-texto-fuerte)" : "var(--color-texto-debil)" }}>
                <span style={{ width: 8, height: 8, borderRadius: 2, background: c.sol, flex: "none" }} />
                {n.titulo}
              </div>
            );
          })}
        </div>
        <button onClick={onReiniciar} style={{ marginTop: 12, border: "none", background: "none", color: "var(--color-accent)", cursor: "pointer", fontSize: "var(--text-sm)", fontWeight: 600 }}>↻ Reiniciar prueba</button>
      </div>
    </div>
  );
}

// --------------------------------------------------------------------------- //
// Operadores válidos según el tipo del campo (>, < solo tienen sentido en
// números/fechas; el motor hace parseFloat y devuelve false para texto).
// Operadores que ofrece cada tipo de campo. Los de orden comparan como número y,
// si no se puede, como fecha ISO — por eso `fecha` los incluye.
const ORDEN = [">", "<", ">=", "<=", "entre"];
const PRESENCIA = ["vacio", "no_vacio"];
const OP_POR_TIPO = {
  numero: ["=", "!=", ...ORDEN, ...PRESENCIA],
  entero: ["=", "!=", ...ORDEN, ...PRESENCIA],
  decimal: ["=", "!=", ...ORDEN, ...PRESENCIA],
  fecha: ["=", "!=", ...ORDEN, ...PRESENCIA],
  seleccion_unica: ["=", "!=", "en", "no_en", ...PRESENCIA],
  booleano: ["=", "!=", ...PRESENCIA],
  seleccion_multiple: ["contiene", "no_contiene", ...PRESENCIA],
  hora: ["=", "!=", ...ORDEN, ...PRESENCIA],
  email: ["=", "!=", ...PRESENCIA],
  telefono: ["=", "!=", ...PRESENCIA],
};
const OP_TEXTO = ["=", "!=", "contiene", "no_contiene", "en", "no_en", ...PRESENCIA];

function operadoresDe(campo) {
  if (!campo) return OP_TEXTO;
  return OP_POR_TIPO[campo.tipo] || (campo.opciones?.length ? OP_POR_TIPO.seleccion_unica : OP_TEXTO);
}

/**
 * Minimapa del lienzo.
 *
 * Responde a «dónde estoy parado dentro del flujo entero», que el scroll solo no
 * contesta. Cada nodo es un rectángulo con el color de su categoría y el marco
 * claro es la porción visible; haciendo clic o arrastrando ahí, el lienzo salta.
 *
 * Mapea el mundo COMPLETO y no el rectángulo que ocupan los nodos: si se
 * ajustara al contenido, el mapa cambiaría de escala cada vez que alguien mueve
 * un nodo y dejaría de servir como referencia estable.
 *
 * Se oculta con flujos de pocos nodos: ahí no orienta, sólo tapa lienzo.
 */
const MAPA_W = 168;
// Alto máximo del mapa: más que esto y deja de ser una referencia al costado
// para pasar a tapar el lienzo que pretende resumir.
const MAPA_H_MAX = 132;

function MiniMapa({ nodos, conexiones, seleccion, vista, onIr }) {
  const ref = useRef(null);
  const arrastrando = useRef(false);

  /*
   * El mapa encuadra el CONTENIDO, no el mundo.
   *
   * El lienzo mide varios miles de píxeles para que siempre haya lugar donde
   * seguir armando, pero un flujo ocupa una fracción de eso: escalando el mundo
   * entero, el diagrama quedaba como un puñado de puntos de dos píxeles pegados
   * a un borde y el resto del recuadro era superficie blanca. Un mapa así no
   * orienta, que es lo único que tiene que hacer.
   *
   * Se encuadra la unión de los nodos con el rectángulo de la vista: si sólo se
   * tomaran los nodos, al alejarse la vista se saldría del mapa y el recuadro
   * quedaría recortado contra el borde sin decir hacia dónde.
   */
  const caja = (() => {
    const xs = [], ys = [], xf = [], yf = [];
    for (const n of nodos) { xs.push(n.x); ys.push(n.y); xf.push(n.x + NODO_W); yf.push(n.y + NODO_H); }
    if (vista) { xs.push(vista.x); ys.push(vista.y); xf.push(vista.x + vista.w); yf.push(vista.y + vista.h); }
    if (!xs.length) return { x: 0, y: 0, w: 1, h: 1 };
    const pad = 60;
    const x = Math.min(...xs) - pad, y = Math.min(...ys) - pad;
    return { x, y, w: Math.max(1, Math.max(...xf) + pad - x), h: Math.max(1, Math.max(...yf) + pad - y) };
  })();

  // Misma escala en los dos ejes (si no, el diagrama sale deformado y deja de
  // parecerse a lo que se ve en el lienzo) y alto acotado, para que un flujo
  // muy vertical no tape media pantalla.
  const k = Math.min(MAPA_W / caja.w, MAPA_H_MAX / caja.h);
  const ancho = Math.max(60, Math.round(caja.w * k));
  const alto = Math.max(48, Math.round(caja.h * k));
  const aMapa = (x, y) => ({ x: (x - caja.x) * k, y: (y - caja.y) * k });

  function irDesdeEvento(e) {
    const r = ref.current?.getBoundingClientRect();
    if (!r) return;
    onIr(caja.x + (e.clientX - r.left) / k, caja.y + (e.clientY - r.top) / k);
  }

  const vp = vista && aMapa(vista.x, vista.y);

  return (
    <div
      ref={ref}
      onPointerDown={(e) => {
        arrastrando.current = true;
        e.currentTarget.setPointerCapture(e.pointerId);
        irDesdeEvento(e);
      }}
      onPointerMove={(e) => arrastrando.current && irDesdeEvento(e)}
      onPointerUp={() => { arrastrando.current = false; }}
      title="Mapa del flujo · hacé clic o arrastrá para ir a esa zona"
      style={{
        position: "absolute", right: 14, bottom: 14, width: ancho, height: alto,
        background: "var(--color-superficie)", border: `1px solid var(--color-borde)`, borderRadius: "var(--radius-md)",
        boxShadow: "var(--shadow-card)", overflow: "hidden", cursor: "pointer", zIndex: 7,
        touchAction: "none",
      }}
    >
      {/* Las conexiones, en gris muy tenue: sin ellas el mapa es una nube de
          rectángulos sueltos y no se lee la forma del proceso, que es
          justamente lo que uno reconoce de un vistazo. */}
      <svg width={ancho} height={alto} style={{ position: "absolute", inset: 0, pointerEvents: "none" }}>
        {conexiones.map((c) => {
          const o = nodos.find((n) => n.id === c.origen);
          const d = nodos.find((n) => n.id === c.destino);
          if (!o || !d) return null;
          const a = aMapa(o.x + NODO_W, o.y + NODO_H / 2);
          const b = aMapa(d.x, d.y + NODO_H / 2);
          return <line key={c.id} x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke="var(--color-texto-tenue)" strokeWidth="1" />;
        })}
      </svg>
      {nodos.map((n) => {
        const p = aMapa(n.x, n.y);
        return (
          <span
            key={n.id}
            style={{
              position: "absolute",
              left: p.x,
              top: p.y,
              width: Math.max(4, NODO_W * k),
              height: Math.max(3, NODO_H * k),
              borderRadius: 2,
              background: catDe(n.tipo).sol,
              // Lo elegido se destaca: el minimapa también sirve para ubicar dónde
              // quedó lo que se acaba de seleccionar o pegar.
              outline: seleccion.has(n.id) ? `1.5px solid var(--color-accent)` : "none",
            }}
          />
        );
      })}

      {vp && (
        <span
          aria-hidden="true"
          style={{
            position: "absolute",
            left: vp.x,
            top: vp.y,
            width: Math.min(ancho, vista.w * k),
            height: Math.min(alto, vista.h * k),
            border: `1.5px solid var(--color-accent)`,
            background: `var(--color-accent)12`,
            borderRadius: 2,
            pointerEvents: "none",
          }}
        />
      )}
    </div>
  );
}

/**
 * Buscador de nodos del lienzo.
 *
 * Escribís, ves los que coinciden y al elegir uno el lienzo lo trae al centro.
 * Sin esto, en un flujo grande encontrar un nodo es arrastrar el scroll a ojo.
 * Se abre con Ctrl+F —el atajo que todo el mundo ya tiene en los dedos— y se
 * cierra con Escape.
 */
function BuscarNodo({ nodos, onElegir }) {
  const [texto, setTexto] = useState("");
  const [abierto, setAbierto] = useState(false);
  const ref = useRef(null);

  useEffect(() => {
    function alTeclado(e) {
      if (document.body.dataset.sesionBloqueada === "1") return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "f") {
        e.preventDefault();
        setAbierto(true);
        requestAnimationFrame(() => ref.current?.focus());
      }
    }
    document.addEventListener("keydown", alTeclado);
    return () => document.removeEventListener("keydown", alTeclado);
  }, []);

  const plano = (s) => (s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  const coincide = texto.trim()
    ? nodos.filter((n) => plano(n.titulo).includes(plano(texto))).slice(0, 8)
    : [];

  if (!abierto) {
    return (
      <ZoomBtn title="Buscar un nodo (Ctrl+F)" onClick={() => { setAbierto(true); requestAnimationFrame(() => ref.current?.focus()); }}>
        <Icon name="search" size={16} />
      </ZoomBtn>
    );
  }

  function cerrar() { setAbierto(false); setTexto(""); }

  return (
    <div style={{ position: "relative" }}>
      <Input
        ref={ref}
        size="sm"
        value={texto}
        onChange={(e) => setTexto(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Escape") cerrar();
          // Enter salta al primero: buscar y elegir sin soltar el teclado.
          if (e.key === "Enter" && coincide[0]) { onElegir(coincide[0].id); cerrar(); }
        }}
        onBlur={() => setTimeout(cerrar, 150)}
        placeholder="Buscar nodo…"
        aria-label="Buscar un nodo del flujo"
        style={{ width: 190 }}
      />
      {coincide.length > 0 && (
        <div style={{ position: "absolute", top: "100%", left: 0, marginTop: 4, width: 240, background: "var(--color-superficie)", border: `1px solid var(--color-borde)`, borderRadius: "var(--radius-md)", boxShadow: "var(--shadow-dropdown)", zIndex: 30, overflow: "hidden" }}>
          {coincide.map((n) => (
            <button
              key={n.id}
              onMouseDown={(e) => { e.preventDefault(); onElegir(n.id); cerrar(); }}
              style={{ display: "flex", alignItems: "center", gap: 8, width: "100%", padding: "8px 11px", border: "none", background: "none", cursor: "pointer", textAlign: "left", fontSize: "var(--text-base)" }}
            >
              <span style={{ width: 7, height: 7, borderRadius: 2, background: catDe(n.tipo).sol, flex: "none" }} />
              <span style={{ flex: 1, minWidth: 0, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{n.titulo}</span>
              <span style={{ fontSize: "var(--text-xs)", color: "var(--color-texto-tenue)" }}>{catDe(n.tipo).name}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function RuleBuilder({ conexion, campos, onActualizar }) {
  const { op, reglas } = condicionALista(conexion.condicion);
  const guardar = (nuevoOp, nuevasReglas) =>
    onActualizar(conexion.id, { condicion: listaACondicion(nuevoOp, nuevasReglas) });

  const cambiar = (i, cambios) =>
    guardar(op, reglas.map((r, j) => (j === i ? { ...r, ...cambios } : r)));
  const quitar = (i) => guardar(op, reglas.filter((_, j) => j !== i));
  const agregar = () => guardar(op, [...reglas, { campo: null, operador: "=", valor: "" }]);

  // Agrupar por formulario para desambiguar labels repetidos entre formularios.
  const porForm = campos.reduce((acc, c) => { (acc[c.formulario] = acc[c.formulario] || []).push(c); return acc; }, {});

  return (
    <div style={{ marginTop: 8, display: "flex", flexDirection: "column", gap: 8 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 7 }}>
        <span style={{ fontSize: "var(--text-micro)", fontWeight: 700, letterSpacing: ".4px", color: "var(--color-texto-debil)" }}>SI</span>
        {reglas.length > 1 && (
          <Select
            size="sm"
            style={{ width: 132 }}
            value={op}
            onChange={(e) => guardar(e.target.value, reglas)}
            aria-label="Cómo se combinan las condiciones"
          >
            <option value="y">se cumplen TODAS</option>
            <option value="o">se cumple ALGUNA</option>
          </Select>
        )}
      </div>

      {reglas.length === 0 && (
        <div style={{ fontSize: "var(--text-sm)", color: "var(--color-texto-debil)" }}>
          Sin condiciones: es la rama por defecto (si no).
        </div>
      )}

      {reglas.map((r, i) => {
        const campoSel = campos.find((c) => String(c.id) === String(r.campo));
        const ops = operadoresDe(campoSel);
        const operador = r.operador || "=";
        return (
          <div key={i} style={{ display: "flex", flexDirection: "column", gap: 5, borderLeft: `2px solid var(--color-division)`, paddingLeft: 9 }}>
            <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
              <Select
                size="sm"
                value={r.campo || ""}
                onChange={(e) => {
                  const elegido = campos.find((c) => String(c.id) === e.target.value);
                  cambiar(i, { campo: elegido ? Number(elegido.id) : null,
                    operador: elegido?.tipo === "seleccion_multiple" ? "contiene" : "=", valor: "" });
                }}
                aria-label={`Campo de la condición ${i + 1}`}
              >
                <option value="">elegí un campo…</option>
                {Object.entries(porForm).map(([form, cs]) => (
                  <optgroup key={form} label={form}>
                    {cs.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
                  </optgroup>
                ))}
              </Select>
              <button
                onClick={() => quitar(i)}
                title="Quitar esta condición"
                aria-label={`Quitar la condición ${i + 1}`}
                style={{ border: "none", background: "none", cursor: "pointer", color: "var(--color-texto-tenue)", display: "flex", padding: 3, flex: "none" }}
              >
                <Icon name="x" size={14} />
              </button>
            </div>

            {r.campo && (
              <div style={{ display: "flex", gap: 6 }}>
                <Select size="sm" style={{ width: 150 }} value={operador} onChange={(e) => cambiar(i, { operador: e.target.value })} aria-label={`Operador de la condición ${i + 1}`}>
                  {ops.map((o) => <option key={o} value={o}>{OPERADOR_LABEL[o] || o}</option>)}
                </Select>

                {/* «vacío» no lleva valor: pedirlo sería pedir un dato que no se usa. */}
                {SIN_VALOR.has(operador) ? null : campoSel?.tipo === "booleano" ? (
                  <Select size="sm" value={r.valor || ""} onChange={(e) => cambiar(i, { valor: e.target.value })} aria-label={`Valor de la condición ${i + 1}`}>
                    <option value="">valor…</option><option value="true">Sí</option><option value="false">No</option>
                  </Select>
                ) : campoSel?.opciones?.length && !CON_LISTA.has(operador) ? (
                  <Select size="sm" value={r.valor || ""} onChange={(e) => cambiar(i, { valor: e.target.value })} aria-label={`Valor de la condición ${i + 1}`}>
                    <option value="">valor…</option>
                    {campoSel.opciones.map((o) => <option key={o} value={o}>{o}</option>)}
                  </Select>
                ) : (
                  // key fuerza el refresh del defaultValue al cambiar de campo/operador.
                  <Input
                    key={`${r.campo}-${operador}`}
                    size="sm"
                    type={campoSel?.tipo === "hora" && operador !== "entre" ? "time" : campoSel?.tipo === "email" ? "email" : "text"}
                    placeholder={operador === "entre" ? "desde, hasta" : CON_LISTA.has(operador) ? "uno, otro, otro más" : "valor"}
                    defaultValue={r.valor || ""}
                    onBlur={(e) => e.target.value !== (r.valor || "") && cambiar(i, { valor: e.target.value })}
                    aria-label={`Valor de la condición ${i + 1}`}
                  />
                )}
              </div>
            )}
          </div>
        );
      })}

      <button
        onClick={agregar}
        style={{ alignSelf: "flex-start", border: "none", background: "none", cursor: "pointer", color: "var(--color-accent)", fontSize: "var(--text-sm)", fontWeight: 600, padding: 0 }}
      >
        + Agregar condición
      </button>
    </div>
  );
}

// Pasos donde una persona ejecuta el trabajo: ahí tiene sentido decir "quién lo hace".
const TIPOS_CON_RESPONSABLE = ["form", "atencion", "accion", "espera"];

// El `fieldset` es sólo el mecanismo para apagar todo de una: no tiene que
// aportar borde, relleno ni romper el apilado de los campos.
const CAJA_CAMPOS = {
  border: "none", margin: 0, padding: 0, minInlineSize: 0,
  display: "flex", flexDirection: "column", gap: 14,
};

/**
 * Campo de texto del panel que guarda al SALIR, no en cada tecla.
 *
 * `setConfig` hace un PATCH y una entrada de historial por llamada, y estos
 * campos lo llamaban en cada `onChange`. Escribir una URL de 40 caracteres
 * generaba 40 entradas de deshacer sobre un stack capado en 60: después de
 * escribirla, Ctrl+Z ya no alcanzaba para deshacer el movimiento o la edición de
 * antes, o sea que se perdía el historial real. Además las respuestas podían
 * llegar desordenadas y `aplicarNodo` reemplaza el nodo con lo que devolvió el
 * servidor: el texto saltaba hacia atrás mientras se escribía y podía quedar
 * guardado un prefijo de la URL, que después falla la lista blanca de
 * integraciones y se descubre recién al publicar.
 *
 * Es el mismo patrón que ya usaba el campo «Título» del nodo.
 */
function CampoDiferido({ valor, onGuardar, componente: Componente = Input, ...props }) {
  const [texto, setTexto] = useState(valor ?? "");
  // El nodo puede cambiar por debajo (deshacer, otra versión): se resincroniza.
  useEffect(() => { setTexto(valor ?? ""); }, [valor]);
  return (
    <Componente
      {...props}
      value={texto}
      onChange={(e) => setTexto(e.target.value)}
      onBlur={() => { if ((valor ?? "") !== texto) onGuardar(texto); }}
      // Enter guarda sin tener que salir del campo (en un textarea no aplica).
      onKeyDown={(e) => { if (e.key === "Enter" && Componente !== Textarea) e.currentTarget.blur(); }}
    />
  );
}

// Ayuda por tipo de nodo: para qué sirve y cómo se usa (helper del panel).
const AYUDA_NODO = {
  inicio: "Punto de arranque del flujo. Acá nace o entra el caso. Definí cómo entra: «Manual» (se crea desde Nuevo caso), «Solo por derivación» (lo manda otro flujo) o «Ambas».",
  form: "Muestra un formulario para cargar datos del caso. El caso se detiene hasta que alguien lo completa. Elegí qué formulario usar y, en «Responsable», qué grupos pueden completarlo.",
  decision: "Bifurca el camino según los datos ya cargados. En cada conexión de salida definí una o varias condiciones y decidí si tienen que cumplirse todas o alcanza con una; la salida sin condiciones es la rama por defecto (else).",
  accion: "Paso automático: ejecuta una acción del sistema y el flujo sigue solo (no se detiene). Útil para marcar un hito del proceso. (Ej.: «Solicitud de estudios» — en desarrollo.)",
  atencion: "Registra una atención profesional que queda en la historia clínica del paciente. Si activás «fila de espera», el paciente queda en cola y un médico lo llama desde un box antes de atenderlo.",
  derivar: "Envía el caso a otra área. Si además elegís un flujo de destino, abre un caso nuevo en ese flujo (ej.: ingreso → especialidad), vinculado al original. El caso de origen sigue hacia su cierre.",
  espera: "Fila de espera genérica: encola el caso (orden de llegada; urgentes primero) y, al llamarlo, avanza al SIGUIENTE paso. Si lo que sigue es atender al paciente, conviene usar el nodo «Atención» con la opción «fila de espera» (une espera + llamado + atención en un solo paso).",
  cama: "El caso espera una cama del sector y se detiene hasta que alguien se la asigna desde Internación. La cama la elige una persona a propósito: depende de aislamiento, del sexo de la sala y de la gravedad. Al dar el alta o cerrar el caso, la cama se libera sola y queda esperando higiene.",
  tiempo: "Pausa el caso durante el plazo que indiques y lo trae de vuelta solo al vencer, sin que nadie tenga que acordarse («observación 6 horas», «control a los 7 días»). Si el plazo queda vacío o no se entiende, el caso espera hasta que alguien lo reactive a mano.",
  estado: "Cambia el estado del caso (Recibido, En espera, Atendido, Cerrado…). Es automático: sirve para reflejar en qué etapa está el caso.",
  fin: "Cierra el caso: marca el estado como Cerrado y termina el recorrido. Un flujo puede tener varios nodos Fin.",
};

function PanelNodo({ nodo, version, soloLectura, enVentana, flujoInstId, flujoAreaId, campos, onActualizar, onBorrar, onConectar, onBorrarConexion, onActualizarConexion }) {
  const [titulo, setTitulo] = useState(nodo.titulo);
  // La preferencia de ayuda se recuerda entre nodos (localStorage) en vez de
  // resetearse cada vez que se selecciona otro nodo.
  const [ayuda, setAyuda] = useState(() => localStorage.getItem("salud.ayudaNodo") === "1");
  const [areas, setAreas] = useState([]);
  const [flujos, setFlujos] = useState([]);
  const [formularios, setFormularios] = useState([]);
  const [grupos, setGrupos] = useState([]);
  const [boxesArea, setBoxesArea] = useState([]);
  const [subareas, setSubareas] = useState([]);
  const cat = catDe(nodo.tipo);
  const salidas = version.conexiones.filter((c) => c.origen === nodo.id);
  const aplicaResponsable = TIPOS_CON_RESPONSABLE.includes(nodo.tipo);
  const conPantallaDeLlamados =
    (nodo.tipo === "atencion" && !!(nodo.config || {}).con_fila) || nodo.tipo === "espera";

  useEffect(() => {
    // Todos los catálogos van por `traerTodo`: con `d.results` la lista se
    // cortaba en 25 sin decir nada, y lo que queda afuera no se puede elegir.
    if (nodo.tipo === "derivar") {
      traerTodo(`/areas/?institucion=${flujoInstId}`).then(setAreas);
      traerTodo(`/flujos/?institucion=${flujoInstId}`).then(setFlujos);
    }
    if (nodo.tipo === "form") traerTodo(`/formularios/?institucion=${flujoInstId}`).then(setFormularios);
    if (aplicaResponsable) traerTodo(`/grupos/?area__institucion=${flujoInstId}&activo=true`).then(setGrupos);
    if ((nodo.tipo === "atencion" || nodo.tipo === "espera") && flujoAreaId)
      traerTodo(`/boxes/?area=${flujoAreaId}&activo=true`).then(setBoxesArea);
    // Sectores donde puede haber camas. Se piden de toda la institución y no
    // sólo del área del flujo: un flujo de guardia puede internar en el área de
    // internación, que es justamente lo que hace el escenario de demo.
    if (nodo.tipo === "cama")
      traerTodo(`/subareas/?area__institucion=${flujoInstId}&activa=true`).then(setSubareas);
  }, [nodo.tipo, flujoInstId, flujoAreaId, aplicaResponsable]);

  // Flujos de destino candidatos: los del área elegida, sin el flujo actual
  // (evita derivar a sí mismo) y que acepten derivación (no los "solo manual").
  const areaDestinoId = (nodo.config || {}).area_destino_id;
  const flujosDelArea = flujos.filter(
    (f) => f.area === areaDestinoId && f.id !== version.flujo && f.origen_inicio !== "manual"
  );
  const tienePublicada = (f) => (f.versiones || []).some((v) => v.estado === "publicada");

  const setConfig = (cambios) => onActualizar(nodo.id, { config: { ...(nodo.config || {}), ...cambios } });

  const asignados = new Set(nodo.grupos || []);
  const toggleGrupo = (gid) => {
    const next = asignados.has(gid) ? [...asignados].filter((x) => x !== gid) : [...asignados, gid];
    onActualizar(nodo.id, { grupos: next });
  };

  return (
    <div style={{ padding: enVentana ? 0 : 20 }}>
      <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 16 }}>
        <span style={{ width: 28, height: 28, borderRadius: 8, background: cat.tint, border: `1px solid ${cat.bd}`, color: cat.sol, display: "flex", alignItems: "center", justifyContent: "center", flex: "none" }}>
          <Icon name={cat.icono} size={15} />
        </span>
        <div style={{ flex: 1, fontSize: "var(--text-sm)", fontWeight: 700, letterSpacing: ".5px", color: cat.sol }}>{cat.name.toUpperCase()}</div>
        <button
          onClick={() => setAyuda((v) => { localStorage.setItem("salud.ayudaNodo", v ? "0" : "1"); return !v; })}
          title="¿Qué hace este nodo?"
          aria-label="¿Qué hace este nodo?"
          style={{ width: 28, height: 28, borderRadius: "var(--radius-sm)", border: `1px solid ${ayuda ? "var(--color-accent)" : "var(--color-campo-borde)"}`, background: ayuda ? "var(--color-accent-50)" : "var(--color-superficie)", color: ayuda ? "var(--color-accent)" : "var(--color-texto-debil)", cursor: "pointer", display: "flex", alignItems: "center", justifyContent: "center", flex: "none" }}
        >
          <Icon name="help" size={15} />
        </button>
      </div>

      {ayuda && (
        <div style={{ display: "flex", gap: 9, background: "var(--color-accent-50)", border: `1px solid var(--color-accent-100)`, borderRadius: 10, padding: "11px 12px", marginBottom: 16 }}>
          <Icon name="help" size={15} style={{ color: "var(--color-accent)", marginTop: 1 }} />
          <div style={{ fontSize: 12.5, lineHeight: 1.5, color: "var(--color-texto-medio)" }}>
            {AYUDA_NODO[nodo.tipo] || "Nodo del flujo."}
          </div>
        </div>
      )}

      {soloLectura && (
        <div style={{ fontSize: "var(--text-xs)", color: "var(--color-texto-debil)", background: "var(--color-superficie-2)", borderRadius: "var(--radius-md)", padding: "8px 10px", marginBottom: 14 }}>
          Ficha de sólo lectura: esta versión ya está publicada.
        </div>
      )}

      {/*
        Un `fieldset` deshabilitado apaga TODOS los controles de adentro, que es
        exactamente lo que hacía falta: hasta acá el panel se editaba igual sobre
        una versión publicada y cada cambio volvía 409 disfrazado de falla de red.
        La pantalla de llamados queda AFUERA a propósito: generar el token no toca
        el grafo, el servidor lo permite sobre una versión publicada, y es
        justamente cuando el flujo está en producción que hace falta el televisor
        de la sala.
      */}
      <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <fieldset disabled={soloLectura} style={CAJA_CAMPOS}>
        <Field label="Título">
          <Input value={titulo} onChange={(e) => setTitulo(e.target.value)} onBlur={() => titulo !== nodo.titulo && onActualizar(nodo.id, { titulo })} />
        </Field>

        {nodo.tipo === "inicio" && (
          <Field label="¿Cómo entran los casos a este flujo?">
            <Select value={(nodo.config || {}).origen || "ambos"} onChange={(e) => setConfig({ origen: e.target.value })}>
              <option value="manual">Manual — se crea desde «Nuevo caso»</option>
              <option value="derivado">Solo por derivación — no se crea a mano</option>
              <option value="ambos">Ambas</option>
            </Select>
            <div style={{ marginTop: 6, fontSize: 11, color: "var(--color-texto-tenue)" }}>
              Define si el flujo aparece en «Nuevo caso» y/o si puede ser destino de una derivación.
            </div>
          </Field>
        )}

        {nodo.tipo === "form" && (
          <Field label="Formulario">
            {/* `aria-label` propio: el `<label>` del Field envuelve al select, y
                el nombre accesible calculado arrastraba el texto de TODAS las
                opciones («Formulario— Elegir —Admisión…»). */}
            <Select aria-label="Formulario del paso" value={nodo.formulario || ""} onChange={(e) => onActualizar(nodo.id, { formulario: e.target.value || null })}>
              <option value="">— Elegir —</option>
              {formularios.map((f) => <option key={f.id} value={f.id}>{f.titulo}</option>)}
            </Select>
            {!nodo.formulario && <AvisoFalta texto="Elegí qué formulario se completa en este paso." />}
          </Field>
        )}

        {nodo.tipo === "form" && <PrioridadDesdeFormulario nodo={nodo} campos={campos} setConfig={setConfig} />}

        {nodo.tipo === "atencion" && (
          <Field label="Fila de espera">
            <label style={{ display: "flex", alignItems: "center", gap: 9, fontSize: 13.5, cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={!!(nodo.config || {}).con_fila}
                onChange={(e) => setConfig({ con_fila: e.target.checked })}
              />
              El paciente espera y se lo llama desde un box
            </label>
            {(nodo.config || {}).con_fila && (
              <div style={{ marginTop: 8, fontSize: 11.5, color: "var(--color-texto-debil)" }}>
                {!flujoAreaId
                  ? "Este flujo no tiene área: configurá un área para usar boxes."
                  : boxesArea.length === 0
                    ? "El área no tiene boxes. Cargalos en Estructura → área → Boxes."
                    : <>Se llama desde los boxes de <strong>{boxesArea[0].area_nombre}</strong>: {boxesArea.map((b) => b.nombre).join(", ")}.</>}
              </div>
            )}
          </Field>
        )}

        {nodo.tipo === "atencion" && (
          <div className="space-y-2">
            <p className="text-base font-semibold text-texto-suave">Autorización del financiador</p>
            <Checkbox label="Esperar autorización antes de registrar la atención" checked={!!nodo.config?.esperar_autorizacion} disabled={version.tipo_circuito !== "programado" && !nodo.config?.esperar_autorizacion} onChange={(e) => setConfig({ esperar_autorizacion: e.target.checked })} />
            <Checkbox label="Exigir que el paciente haya aceptado el importe a su cargo" checked={!!nodo.config?.exigir_aceptacion_paciente} disabled={version.tipo_circuito !== "programado" && !nodo.config?.exigir_aceptacion_paciente} onChange={(e) => setConfig({ exigir_aceptacion_paciente: e.target.checked })} />
            <p className="text-sm text-texto-debil">Sólo una atención programada configurada expresamente espera. Guardia y casos urgentes mantienen continuidad clínica; aprobar no registra la prestación como realizada.</p>
            <p className="text-sm text-texto-debil">La exigencia de aceptación pide que la responsabilidad del copago esté asumida, no que el dinero esté cobrado. No aplica a prestaciones que el hospital no cobra ni a casos urgentes, y se levanta con una continuación supervisada con motivo.</p>
          </div>
        )}

        {nodo.tipo === "espera" && (
          <div style={{ fontSize: 12, color: "var(--color-texto-debil)" }}>
            Los casos esperan en una fila (FIFO + urgentes primero) y se los llama desde un box para que avancen al siguiente paso.
          </div>
        )}
      </fieldset>

      {/* La pantalla de llamados vive FUERA del fieldset: generar su token no
          toca el grafo y el servidor lo permite sobre una versión publicada, que
          es justo cuando hace falta el televisor de la sala de espera. */}
      {conPantallaDeLlamados && <PantallaUrl nodo={nodo} />}

      <fieldset disabled={soloLectura} style={CAJA_CAMPOS}>
        {nodo.tipo === "cama" && (
          <>
            <Field label="Sector de internación">
              {/* Sin sector se ofrecen todas las camas del área del flujo.
                  Declararlo evita que a alguien de clínica le ofrezcan una
                  cama de UTI. */}
              <Select
                value={(nodo.config || {}).sector || ""}
                onChange={(e) => setConfig({ sector: e.target.value ? Number(e.target.value) : null })}
              >
                <option value="">Todo el área del flujo</option>
                {subareas.map((s) => <option key={s.id} value={s.id}>{s.nombre}</option>)}
              </Select>
            </Field>
            <div style={{ fontSize: 12, color: "var(--color-texto-debil)" }}>
              El caso espera acá hasta que alguien le asigne una cama libre del sector.
            </div>
          </>
        )}

        {nodo.tipo === "derivar" && (
          <>
            <Field label="Área de destino">
              {/* Cambiar de área limpia el flujo elegido (puede no pertenecer a la nueva área). */}
              <Select
                value={areaDestinoId || ""}
                onChange={(e) => setConfig({ area_destino_id: e.target.value ? Number(e.target.value) : null, flujo_destino_id: null })}
              >
                <option value="">— Elegir —</option>
                {areas.map((a) => <option key={a.id} value={a.id}>{a.nombre}</option>)}
              </Select>
              {!areaDestinoId && <AvisoFalta texto="Elegí a qué área se deriva el caso." />}
            </Field>

            {areaDestinoId && (
              <Field label="Flujo de destino">
                <Select
                  value={(nodo.config || {}).flujo_destino_id || ""}
                  onChange={(e) => setConfig({ flujo_destino_id: e.target.value ? Number(e.target.value) : null })}
                >
                  <option value="">— Solo cambiar de área (sin abrir un flujo) —</option>
                  {flujosDelArea.map((f) => (
                    <option key={f.id} value={f.id} disabled={!tienePublicada(f)}>
                      {f.titulo}{tienePublicada(f) ? "" : " (sin publicar)"}
                    </option>
                  ))}
                </Select>
                <div style={{ marginTop: 6, fontSize: 11, color: "var(--color-texto-tenue)" }}>
                  {flujosDelArea.length === 0
                    ? "El área no tiene flujos que acepten derivación. Se derivará solo cambiando el área."
                    : (nodo.config || {}).flujo_destino_id
                      ? "Al derivar se abre un caso nuevo en este flujo (debe estar publicado)."
                      : "Sin flujo: la derivación solo cambia el área del caso."}
                </div>
              </Field>
            )}
          </>
        )}

        {nodo.tipo === "estado" && (
          <Field label="Estado a aplicar">
            <Select value={(nodo.config || {}).estado || ""} onChange={(e) => setConfig({ estado: e.target.value })}>
              <option value="">— Elegir —</option>
              {["recibido", "en_evaluacion", "en_espera", "derivado", "atendido", "cerrado"].map((s) => <option key={s} value={s}>{estadoCaso[s]?.label || s}</option>)}
            </Select>
            {!(nodo.config || {}).estado && <AvisoFalta texto="Elegí qué estado aplica este nodo." />}
          </Field>
        )}

        {nodo.tipo === "tiempo" && (
          <Field
            label="Duración de la espera"
            hint="El caso vuelve solo al vencer. Se entiende «6 horas», «2 días», «1 mes»."
          >
            <CampoDiferido valor={(nodo.config || {}).duracion || ""} onGuardar={(v) => setConfig({ duracion: v })} placeholder="6 horas" />
            {!(nodo.config || {}).duracion && (
              <AvisoFalta texto="Sin duración, el caso queda esperando hasta que alguien lo reactive a mano." />
            )}
          </Field>
        )}

        {/* Quién firma. Sólo en Atención: es el nodo que produce un acto
            registrable en la historia clínica. */}
        {nodo.tipo === "atencion" && (
          <div style={{ borderTop: `1px solid var(--color-division)`, paddingTop: 14, marginTop: 4 }}>
            <div style={{ fontSize: "var(--text-micro)", fontWeight: 700, letterSpacing: ".5px", color: "var(--color-texto-debil)", marginBottom: 10 }}>
              QUIÉN REGISTRA LA ATENCIÓN
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 7, marginBottom: 10 }}>
              {ROLES_FIRMA.map((r) => {
                const actuales = (nodo.config || {}).firma_roles || ["medico"];
                const marcado = actuales.includes(r.value);
                return (
                  <Checkbox
                    key={r.value}
                    checked={marcado}
                    onChange={() => {
                      const siguiente = marcado
                        ? actuales.filter((x) => x !== r.value)
                        : [...actuales, r.value];
                      // Vacío vuelve al default (médico): dejarlo sin roles no
                      // abriría el paso a cualquiera, pero confunde al leerlo.
                      setConfig({ firma_roles: siguiente.length ? siguiente : ["medico"] });
                    }}
                    label={r.label}
                  />
                );
              })}
            </div>
            <Checkbox
              checked={(nodo.config || {}).firma_matricula !== false}
              onChange={(e) => setConfig({ firma_matricula: e.target.checked })}
              label="Exigir matrícula para firmar"
            />
            <div style={{ fontSize: "var(--text-xs)", color: "var(--color-texto-debil)", lineHeight: 1.5, marginTop: 6 }}>
              Destildalo en pasos que registra alguien sin matrícula, como una admisión
              administrativa. La matrícula es lo que convierte a la firma en un acto
              profesional registrable.
            </div>
          </div>
        )}

        {/* SLA: sólo tiene sentido donde el caso ESPERA a una persona. */}
        {["form", "atencion", "espera"].includes(nodo.tipo) && (
          <div style={{ borderTop: `1px solid var(--color-division)`, paddingTop: 14, marginTop: 4 }}>
            <div style={{ fontSize: "var(--text-micro)", fontWeight: 700, letterSpacing: ".5px", color: "var(--color-texto-debil)", marginBottom: 10 }}>
              TIEMPO MÁXIMO EN ESTE PASO
            </div>
            <Field label="Avisar si tarda más de (minutos)" hint="Vacío = sin control de demora.">
              <Input
                type="number"
                min="1"
                value={(nodo.config || {}).sla_minutos ?? ""}
                onChange={(e) => setConfig({ sla_minutos: e.target.value ? Number(e.target.value) : null })}
                placeholder="30"
              />
            </Field>
            {(nodo.config || {}).sla_minutos ? (
              <Field label="Qué hacer al pasarse">
                <Select value={(nodo.config || {}).sla_accion || "avisar"} onChange={(e) => setConfig({ sla_accion: e.target.value })}>
                  <option value="avisar">Avisar al equipo responsable</option>
                  <option value="escalar">Avisar también al jefe del área</option>
                </Select>
              </Field>
            ) : null}
          </div>
        )}

        {nodo.tipo === "notificar" && (
          <>
            <Field label="Título del aviso">
              <CampoDiferido
                valor={(nodo.config || {}).titulo || ""}
                onGuardar={(v) => setConfig({ titulo: v })}
                placeholder="Paciente en espera prolongada"
              />
            </Field>
            <Field label="Detalle" hint="Podés usar {paciente} y se reemplaza por su nombre.">
              <CampoDiferido
                componente={Textarea}
                valor={(nodo.config || {}).detalle || ""}
                onGuardar={(v) => setConfig({ detalle: v })}
                placeholder="{paciente} lleva más de 2 horas esperando."
              />
            </Field>
            <Field label="¿A quién le llega?">
              <Select value={(nodo.config || {}).a || "grupos"} onChange={(e) => setConfig({ a: e.target.value })}>
                <option value="grupos">A los grupos responsables de este nodo</option>
                <option value="asignado">A quien tenga el caso</option>
              </Select>
            </Field>
          </>
        )}

        {nodo.tipo === "integracion" && (
          <>
            {/* El modo va PRIMERO: cambia lo que significan los campos de abajo.
                Debajo de la URL se leería como un detalle y alguien terminaría
                configurando una ruta JSON para un padrón FHIR. */}
            <Field label="Tipo de servicio">
              <Select
                value={(nodo.config || {}).fhir ? "fhir" : "generico"}
                onChange={(e) =>
                  setConfig(
                    e.target.value === "fhir"
                      // Se limpia lo del otro modo: un `ruta` que quedó de antes
                      // no hace nada y confunde al que lo lea después.
                      ? { fhir: "Patient", metodo: null, guardar_en: null, ruta: null }
                      : { fhir: null, sistema: null }
                  )
                }
              >
                <option value="generico">Servicio genérico (JSON)</option>
                <option value="fhir">Padrón FHIR — completar los datos del paciente</option>
              </Select>
            </Field>

            <Field
              label={(nodo.config || {}).fhir ? "Dirección del padrón" : "URL del servicio"}
              hint={
                (nodo.config || {}).fhir
                  // Poner acá la URL de búsqueda completa es el error más común:
                  // El sistema le agrega `/Patient?identifier=…` por su cuenta.
                  ? "La base del servidor FHIR, sin /Patient: Salud arma la búsqueda."
                  : undefined
              }
            >
              <CampoDiferido
                valor={(nodo.config || {}).url || ""}
                onGuardar={(v) => setConfig({ url: v })}
                placeholder={
                  (nodo.config || {}).fhir
                    ? "https://padron.gob.ar/fhir"
                    : "https://padron.gob.ar/api/afiliado"
                }
              />
              {!(nodo.config || {}).url && <AvisoFalta texto="Sin URL, este paso no hace nada." />}
            </Field>

            {(nodo.config || {}).fhir ? (
              <>
                <Field
                  label="Sistema del documento"
                  hint="Opcional. Lo pide el padrón cuando maneja más de un tipo de identificación."
                >
                  <CampoDiferido
                    valor={(nodo.config || {}).sistema || ""}
                    onGuardar={(v) => setConfig({ sistema: v })}
                    placeholder="http://www.renaper.gob.ar/dni"
                  />
                  {/* Un espacio de más al pegar la URL del RENAPER hace que el
                      padrón no encuentre a nadie en TODOS los ingresos de esta
                      guardia, y el error que se ve no menciona este campo. */}
                  {/\s/.test((nodo.config || {}).sistema || "") && (
                    <AvisoFalta texto="El sistema tiene espacios: el padrón no va a encontrar a nadie." />
                  )}
                </Field>
                <div style={{ fontSize: "var(--text-xs)", color: "var(--color-texto-debil)", lineHeight: 1.5 }}>
                  Busca al paciente del caso por su documento y completa los campos que
                  estén <strong>vacíos</strong>: nombre, apellido, fecha de nacimiento y
                  domicilio.
                  <br /><br />
                  {/* Quien configura esto necesita saber que NO corrige datos
                      equivocados, o va a creer que el padrón los arregla solo. */}
                  Nunca pisa un dato ya cargado: lo que una persona dijo en el mostrador
                  vale más que un padrón desactualizado. Si el padrón devuelve más de una
                  persona con ese documento, no completa nada.
                </div>
              </>
            ) : (
              <>
                <Field label="Método">
                  <Select value={(nodo.config || {}).metodo || "GET"} onChange={(e) => {
                    const metodo = e.target.value;
                    // POST no espera ni guarda la respuesta: se limpian las opciones que no aplican.
                    setConfig(metodo === "POST"
                      ? { metodo, guardar_en: null, ruta: null, obligatorio: false }
                      : { metodo });
                  }}>
                    <option value="GET">GET (consultar)</option>
                    <option value="POST">POST (enviar)</option>
                  </Select>
                </Field>
                {((nodo.config || {}).metodo || "GET") === "POST" ? (
                  <div style={{ fontSize: "var(--text-xs)", color: "var(--color-texto-debil)", lineHeight: 1.5 }}>
                    El envío sale después de guardar el paso, con una clave que evita duplicados.
                    El caso no espera la respuesta.
                  </div>
                ) : (
                  <>
                  <Field label="Guardar la respuesta en" hint="El dato queda cargado en el caso y se puede usar en una Decisión.">
                    <Select value={(nodo.config || {}).guardar_en || ""} onChange={(e) => setConfig({ guardar_en: e.target.value ? Number(e.target.value) : null })}>
                      <option value="">— No guardar nada —</option>
                      {campos.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
                    </Select>
                  </Field>
                  {(nodo.config || {}).guardar_en && (
                    <Field label="Qué parte de la respuesta" hint="Ruta dentro del JSON, por ejemplo: afiliado.plan">
                      <CampoDiferido
                        valor={(nodo.config || {}).ruta || ""}
                        onGuardar={(v) => setConfig({ ruta: v })}
                        placeholder="afiliado.plan"
                      />
                    </Field>
                  )}
                  </>
                )}
              </>
            )}
            {((nodo.config || {}).fhir || ((nodo.config || {}).metodo || "GET") !== "POST") && (
              <Checkbox
                checked={!!(nodo.config || {}).obligatorio}
                onChange={(e) => setConfig({ obligatorio: e.target.checked })}
                label={
                  (nodo.config || {}).fhir
                    ? "Detener el caso si este paso no completa los datos"
                    : "Detener el caso si el servicio no responde"
                }
              />
            )}
            <div style={{ fontSize: "var(--text-xs)", color: "var(--color-texto-debil)", lineHeight: 1.5, marginTop: 4 }}>
              {(nodo.config || {}).fhir ? (
                <>
                  {/* La etiqueta anterior decía «si el servicio no responde» y esa
                      casilla gobierna además tres salidas que no son del servicio.
                      Quien la tildaba para que un padrón caído no metiera pacientes
                      sin identificar compraba sin saberlo que ningún NN, ningún
                      recién nacido, ningún extranjero y ningún indigente sin DNI
                      pueda ser admitido: una persona parada frente al mostrador y un
                      caso que no avanza. Acá se enumera qué detiene de verdad. */}
                  <strong>Tildada, el caso se detiene en los cuatro casos</strong>: el padrón
                  no responde, el paciente no tiene documento cargado, el padrón no encuentra
                  a nadie con ese documento y el padrón devuelve más de una persona. Los tres
                  últimos <strong>no</strong> son fallas del servicio: en una guardia son el
                  NN, el recién nacido, el extranjero y quien no figura en el padrón
                  provincial. Ninguno de ellos podría ser admitido por este flujo.
                  <br /><br />
                  Sin tildar, cualquiera de las cuatro se anota en el historial y el caso
                  sigue con los datos que haya: es lo que corresponde en un ingreso, donde
                  frenar a la persona cuesta más que completar la ficha a mano después.
                </>
              ) : (
                <>
                  Sin tildar, si el servicio falla se anota en el historial y el caso sigue: un
                  padrón caído no debería dejar a un paciente trabado.
                </>
              )}
              <br /><br />
              El destino tiene que estar habilitado por un administrador del sistema. Es a
              propósito: que alguien pueda elegir a qué servidor llama la aplicación es una
              decisión de infraestructura, no del diseño del flujo.
            </div>
          </>
        )}

        {/* Quién hace este paso: grupos responsables. */}
        {aplicaResponsable && (
          <Field label="Responsable — ¿quién lo hace?">
            {grupos.length === 0 ? (
              <div style={{ fontSize: 12, color: "var(--color-texto-tenue)" }}>
                No hay grupos en la institución. Crealos en Estructura → área → Grupos.
              </div>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 2, maxHeight: 190, overflow: "auto", border: `1px solid var(--color-campo-borde)`, borderRadius: 9, padding: 6 }}>
                {grupos.map((g) => {
                  const on = asignados.has(g.id);
                  return (
                    <label key={g.id} style={{ display: "flex", alignItems: "center", gap: 9, padding: "6px 7px", borderRadius: 7, cursor: "pointer", background: on ? "var(--color-accent-50)" : "transparent" }}>
                      <input type="checkbox" checked={on} onChange={() => toggleGrupo(g.id)} />
                      <span style={{ minWidth: 0 }}>
                        <span style={{ display: "block", fontSize: 12.5, fontWeight: 600, color: "var(--color-texto-medio)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{g.nombre}</span>
                        <span style={{ fontSize: 10.5, color: "var(--color-texto-tenue)" }}>{g.area_nombre}</span>
                      </span>
                    </label>
                  );
                })}
              </div>
            )}
            {grupos.length > 0 && asignados.size === 0 && (
              <AvisoFalta texto="Sin grupo asignado: nadie podrá tomar este paso." />
            )}
            {asignados.size > 0 && (
              <div style={{ marginTop: 6, fontSize: "var(--text-xs)", color: "var(--color-texto-debil)" }}>
                Cualquier integrante de {asignados.size === 1 ? "el grupo asignado" : `los ${asignados.size} grupos asignados`} podrá tomar este paso.
              </div>
            )}
          </Field>
        )}

        {/* Conexiones salientes */}
        <div style={{ borderTop: `1px solid var(--color-division)`, paddingTop: 14 }}>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 8 }}>
            <div style={{ fontSize: 12.5, fontWeight: 700, color: "var(--color-texto-medio)" }}>Conexiones</div>
            <button onClick={onConectar} style={{ border: "none", background: "none", color: "var(--color-accent)", cursor: "pointer", fontSize: 12.5, fontWeight: 600 }}>+ conectar</button>
          </div>
          {salidas.length === 0 ? (
            <div style={{ fontSize: 12.5, color: "var(--color-texto-tenue)" }}>Sin salidas.</div>
          ) : (
            salidas.map((c) => {
              const destino = version.nodos.find((n) => n.id === c.destino);
              return (
                <div key={c.id} style={{ border: `1px solid var(--color-division)`, borderRadius: 9, padding: 10, marginBottom: 8 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 6 }}>
                    <span style={{ fontSize: "var(--text-sm)", fontWeight: 600 }}>→ {destino?.titulo || "?"}</span>
                    <button onClick={() => onBorrarConexion(c.id)} style={{ border: "none", background: "none", color: "var(--color-danger)", cursor: "pointer", fontSize: "var(--text-xs)", padding: "4px 6px", borderRadius: "var(--radius-sm)" }}>quitar</button>
                  </div>
                  {nodo.tipo === "decision" && (
                    <>
                      <Input
                        style={{ height: 32, fontSize: 12.5 }}
                        placeholder="Etiqueta de la rama"
                        defaultValue={c.etiqueta}
                        onBlur={(e) => e.target.value !== c.etiqueta && onActualizarConexion(c.id, { etiqueta: e.target.value })}
                      />
                      <RuleBuilder conexion={c} campos={campos} onActualizar={onActualizarConexion} />
                    </>
                  )}
                </div>
              );
            })
          )}
        </div>

        {/* En una versión publicada ni se muestra: el botón rojo invitaba a un
            borrado que el servidor rechaza y que además se llevaría la fila de
            espera de los casos que están parados ahí. */}
        {!soloLectura && (
          <button onClick={() => onBorrar(nodo.id)} style={{ marginTop: 6, border: "none", background: "var(--color-badge-error-bg)", color: "var(--color-danger)", padding: "9px 0", borderRadius: "var(--radius-md)", cursor: "pointer", fontSize: "var(--text-base)", fontWeight: 600, display: "flex", alignItems: "center", justifyContent: "center", gap: 7 }}>
            <Icon name="trash" size={15} /> Eliminar nodo
          </button>
        )}
      </fieldset>
      </div>
    </div>
  );
}

// Prioridades del caso, en el mismo orden que las ofrece la ficha del caso.
const PRIORIDADES = [
  { value: "normal", label: "Normal" },
  { value: "alta", label: "Alta" },
  { value: "urgente", label: "Urgente" },
];

/**
 * «Este campo define la prioridad del caso» — el triage, configurable.
 *
 * El motor ya sabía hacerlo (`prioridad_campo` + `prioridad_mapa` en la config
 * del nodo Formulario: repriorizan el caso y reordenan la fila), pero el único
 * flujo que tenía esa config era el de la demo, escrita a mano en Python. Sin
 * este control, una guardia que diseña su propio circuito de triage queda en
 * FIFO puro: la enfermera carga «Rojo - Emergencia» y el paciente igual espera
 * detrás de los quince esguinces que llegaron antes. La única salida era que
 * alguien se acordara de abrir la ficha del caso y cambiar la prioridad a mano —
 * el mismo dato cargado dos veces, y el olvido no deja rastro en ningún lado.
 */
function PrioridadDesdeFormulario({ nodo, campos, setConfig }) {
  const cfg = nodo.config || {};
  // Sólo sirven los de selección única: el mapa es valor→prioridad y hay que
  // poder enumerar los valores posibles.
  const candidatos = campos.filter(
    (c) => c.formularioId === nodo.formulario && c.tipo === "seleccion_unica" && (c.opciones || []).length > 0,
  );
  if (!nodo.formulario || candidatos.length === 0) return null;

  const elegido = candidatos.find((c) => String(c.id) === String(cfg.prioridad_campo));
  const mapa = cfg.prioridad_mapa || {};

  return (
    <div style={{ borderTop: `1px solid var(--color-division)`, paddingTop: 14, marginTop: 4 }}>
      <div style={{ fontSize: "var(--text-micro)", fontWeight: 700, letterSpacing: ".5px", color: "var(--color-texto-debil)", marginBottom: 10 }}>
        PRIORIDAD DEL CASO
      </div>
      <Field
        label="Este campo define la prioridad del caso"
        hint="La prioridad ordena todas las filas (los urgentes primero) y dispara el aviso «Caso urgente» al equipo responsable."
      >
        <Select
          value={elegido ? String(elegido.id) : ""}
          onChange={(e) => setConfig(
            e.target.value
              ? { prioridad_campo: Number(e.target.value), prioridad_mapa: {} }
              // Se limpia el mapa junto con el campo: un mapa huérfano con los
              // valores del campo anterior no se aplica y confunde al leerlo.
              : { prioridad_campo: null, prioridad_mapa: null },
          )}
        >
          <option value="">— Ninguno: la prioridad no cambia acá —</option>
          {candidatos.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
        </Select>
      </Field>

      {elegido && (
        <div style={{ marginTop: 10, display: "flex", flexDirection: "column", gap: 6 }}>
          {(elegido.opciones || []).map((op) => (
            <label key={op} style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <span style={{ flex: 1, minWidth: 0, fontSize: 12.5, color: "var(--color-texto-medio)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }} title={op}>{op}</span>
              <Select
                size="sm"
                aria-label={`Prioridad para «${op}»`}
                style={{ width: 122, flex: "none" }}
                value={mapa[op] || ""}
                onChange={(e) => setConfig({
                  prioridad_mapa: { ...mapa, [op]: e.target.value || undefined },
                })}
              >
                <option value="">— sin cambio —</option>
                {PRIORIDADES.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
              </Select>
            </label>
          ))}
          <div style={{ fontSize: "var(--text-xs)", color: "var(--color-texto-debil)", lineHeight: 1.5, marginTop: 2 }}>
            Al completarse el formulario, el caso pasa a la prioridad del valor cargado y
            la fila se reordena sola. Los valores sin prioridad dejan el caso como está.
          </div>
        </div>
      )}
    </div>
  );
}

// Pantalla de llamados del nodo: genera/muestra la URL pública (TV de sala de
// espera). El token se crea bajo demanda contra POST /nodos/<id>/pantalla/.
function PantallaUrl({ nodo }) {
  const [token, setToken] = useState(nodo.pantalla_token || "");
  const [cargando, setCargando] = useState(false);
  const [copiado, setCopiado] = useState(false);
  const url = token ? `${window.location.origin}/pantalla/${token}` : "";

  async function generar(rotar = false) {
    setCargando(true);
    try {
      const d = await api.post(`/nodos/${nodo.id}/pantalla/`, rotar ? { rotar: true } : {});
      setToken(d.token);
      nodo.pantalla_token = d.token; // refleja en el nodo cargado en memoria
    } finally {
      setCargando(false);
    }
  }

  async function copiar() {
    try {
      await navigator.clipboard.writeText(url);
      setCopiado(true);
      setTimeout(() => setCopiado(false), 1500);
    } catch { /* sin portapapeles: el usuario copia a mano */ }
  }

  return (
    <Field label="Pantalla de llamados">
      {!token ? (
        <>
          <button onClick={() => generar(false)} disabled={cargando}
            style={{ height: 36, padding: "0 14px", borderRadius: 9, background: "var(--color-accent-fuerte)", color: "var(--color-sobre-accent)", border: "none", cursor: "pointer", fontSize: 13, fontWeight: 600 }}>
            {cargando ? "Generando…" : "Generar URL de pantalla"}
          </button>
          <div style={{ marginTop: 6, fontSize: 11, color: "var(--color-texto-tenue)" }}>
            Una pantalla pública (TV de sala de espera) que muestra a quién se llama y desde qué box.
          </div>
        </>
      ) : (
        <>
          <div style={{ display: "flex", gap: 6 }}>
            <Input readOnly value={url} onFocus={(e) => e.target.select()} style={{ fontSize: 12, fontFamily: "monospace" }} />
            <button onClick={copiar} title="Copiar enlace"
              style={{ flex: "none", height: 38, padding: "0 12px", borderRadius: 9, background: copiado ? "var(--color-badge-green-bg)" : "var(--color-badge-neutral-bg)", color: copiado ? "var(--color-badge-green-fg)" : "var(--color-texto-suave)", border: "none", cursor: "pointer", fontSize: 12.5, fontWeight: 600 }}>
              {copiado ? "✓" : "Copiar"}
            </button>
          </div>
          <div style={{ display: "flex", gap: 14, marginTop: 8, alignItems: "center" }}>
            <a href={url} target="_blank" rel="noreferrer" style={{ fontSize: "var(--text-sm)", fontWeight: 600, color: "var(--color-accent)", textDecoration: "none" }}>
              Abrir pantalla ↗
            </a>
            <button onClick={() => { if (window.confirm("¿Regenerar el enlace? La pantalla abierta actualmente dejará de funcionar.")) generar(true); }} disabled={cargando}
              style={{ border: "none", background: "none", color: "var(--color-texto-debil)", cursor: "pointer", fontSize: "var(--text-xs)" }}>
              {cargando ? "…" : "Regenerar enlace"}
            </button>
          </div>
          <div style={{ marginTop: 6, fontSize: "var(--text-xs)", color: "var(--color-texto-debil)" }}>
            Abrila en el televisor de la sala. Al regenerar, el enlace anterior deja de funcionar.
          </div>
        </>
      )}
    </Field>
  );
}

function PanelValidacion({ problemas, onCerrar, onFocus }) {
  const sevColor = { error: "var(--color-danger)", aviso: "var(--color-badge-amber-fg)" };
  const sevBg = { error: "var(--color-badge-error-bg)", aviso: "var(--color-badge-amber-bg)" };
  return (
    <div style={{ padding: 20 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
        <div style={{ fontSize: "var(--text-md)", fontWeight: 700 }}>Validación</div>
        <button onClick={onCerrar} aria-label="Cerrar" style={{ border: "none", background: "none", cursor: "pointer", color: "var(--color-texto-debil)", display: "flex", padding: 4, borderRadius: "var(--radius-sm)" }}><Icon name="x" size={18} /></button>
      </div>
      {problemas.publicado && (
        <div style={{ fontSize: "var(--text-base)", background: "var(--color-badge-green-bg)", color: "var(--color-badge-green-fg)", padding: "10px 12px", borderRadius: "var(--radius-md)", marginBottom: 12, fontWeight: 600 }}>✓ Versión publicada</div>
      )}
      {problemas.desactualizado && <p role="status" style={{ marginBottom: 12, color: "var(--color-badge-amber-fg)" }}>
        Cambios pendientes de validar. Ejecutá la validación otra vez antes de publicar.
      </p>}
      {!problemas.desactualizado && <>
      <div style={{ display: "flex", gap: 8, marginBottom: 14 }}>
        <Badge tone={problemas.errores ? "error" : "green"}>{problemas.errores} errores</Badge>
        <Badge tone="amber">{problemas.avisos} avisos</Badge>
      </div>
      {problemas.problemas.length === 0 ? (
        <div style={{ fontSize: "var(--text-base)", color: "var(--color-texto-debil)" }}>Sin problemas. {problemas.puede_publicar ? "Lista para publicar." : ""}</div>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          {problemas.problemas.map((p, i) => (
            <div
              key={i}
              role={p.nodo_id ? "button" : undefined}
              tabIndex={p.nodo_id ? 0 : undefined}
              onClick={() => p.nodo_id && onFocus(p.nodo_id)}
              onKeyDown={(e) => { if (p.nodo_id && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); onFocus(p.nodo_id); } }}
              style={{ border: `1px solid var(--color-division)`, borderRadius: "var(--radius-md)", padding: 12, cursor: p.nodo_id ? "pointer" : "default" }}
            >
              <span style={{ display: "inline-block", fontSize: "var(--text-micro)", fontWeight: 700, letterSpacing: ".4px", background: sevBg[p.sev], color: sevColor[p.sev], padding: "2px 7px", borderRadius: "var(--radius-sm)", marginBottom: 6 }}>
                {p.sev === "error" ? "ERROR" : "AVISO"}
              </span>
              <div style={{ fontSize: "var(--text-base)", fontWeight: 600 }}>{p.titulo}</div>
              <div style={{ fontSize: "var(--text-sm)", color: "var(--color-texto-debil)", marginTop: 2 }}>{p.detalle}</div>
            </div>
          ))}
        </div>
      )}
      </>}
    </div>
  );
}

// Aviso inline ámbar para configuraciones incompletas de un nodo.
function AvisoFalta({ texto }) {
  return (
    <div style={{ marginTop: 6, display: "flex", alignItems: "center", gap: 6, fontSize: "var(--text-xs)", color: "var(--color-badge-amber-fg)", background: "var(--color-badge-amber-bg)", padding: "5px 8px", borderRadius: "var(--radius-sm)" }}>
      <span style={{ fontWeight: 800 }}>!</span> {texto}
    </div>
  );
}
