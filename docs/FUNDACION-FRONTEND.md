# Fundación del frontend

> Cómo está construido el frontend y las reglas que hay que respetar al tocarlo.
> Documento vivo. Creado: **2026-08-01** · Fase 1 cerrada: **2026-08-02**.

Contexto y hoja de ruta en [`PLAN-DESARROLLO.md`](historico/PLAN-DESARROLLO.md).

## El estado

**Todas** las pantallas están migradas, incluido el editor de flujos.

| | Antes | Ahora |
|---|---|---|
| Estilos | `style={{}}` inline leyendo `theme.js` | clases y variables sobre tokens |
| Datos | `fetch` a mano en cada pantalla | TanStack Query (`useLista`, `useAccion`) |
| Paginación | ninguna (mostraba los primeros 25 y descartaba el resto) | `TablaRecurso` |
| Filtros y búsqueda | `.filter()` sobre lo ya traído | parámetros al servidor |
| Tema oscuro | no | sí |
| Responsive | no | sí |
| Contraste AA | sin verificar | medido en 12 pantallas × 2 temas |

`theme.js` **ya no existe**: se borró al migrar el editor de flujos en la Fase 2A,
que era su último consumidor. La única fuente del sistema de diseño es ahora
[`tokens.css`](../frontend/src/styles/tokens.css), y de ahí se deriva `escalas.js`
con `npm run escalas`.

El vocabulario del negocio (estados, nombres de nodo) se había separado antes a
[`lib/dominio.js`](../frontend/src/lib/dominio.js), y eso es lo que permitió
borrar `theme.js` sin llevárselo puesto: sobrevive al sistema de diseño.

La excepción deliberada sigue siendo la pantalla de llamados (ver más abajo).

---

## Tokens

`src/styles/tokens.css` **es la fuente única y se edita a mano.** De ahí se deriva
`src/styles/escalas.js` con `npm run escalas`; ese sí se genera y no se toca.

> Hasta la Fase 2A era al revés: `tokens.css` se generaba desde `theme.js` con un
> `npm run tokens` que ya no existe. Al borrarse `theme.js`, `tokens.css` pasó a ser
> el original. Si alguna instrucción vieja dice que no se edita a mano, es de antes.

Hay dos niveles y hay que usar el correcto:

- **Literales** (`slate-600`, `canvas`, `white`): la escala de la marca. **No
  cambian con el tema.** Los usan los estilos inline que faltan migrar.
- **Semánticos** (`superficie`, `fondo`, `borde`, `texto-suave`…): dicen qué papel
  cumple el color, no cómo se ve. **Son los únicos que cambian con el tema.**
  Todo código nuevo usa estos.

```jsx
<div className="bg-superficie border-borde text-texto-suave">  {/* sí */}
<div className="bg-white border-border text-slate-600">        {/* no */}
```

### Temas por cliente

Un build puede elegir un perfil de cliente (`VITE_CLIENTE`) cuyo tema, en
`src/styles/temas/`, reasigna estos mismos tokens sin cambiar sus nombres ni las
clases de las pantallas. Sin la variable, rige el tema de Plexo. Ver
[`TEMAS-POR-CLIENTE.md`](TEMAS-POR-CLIENTE.md).

### Los tres tokens que se desdoblan

`accent`, `danger` y el texto encima de ellos cumplen papeles contradictorios: como
**texto** sobre una superficie oscura tienen que ser claros, y como **relleno**
detrás de texto blanco tienen que ser oscuros. Por eso:

| Para | Token |
|---|---|
| Texto, iconos, bordes | `text-accent`, `text-danger` |
| Relleno de un botón o píldora | `bg-accent-fuerte` + `text-sobre-accent` |

Con un solo token, el número de la fila destacada quedaba en 2,7:1 en oscuro.

---

## Reglas que ya costaron un bug

1. **Las variantes usan mapas de clases completas, nunca interpolación.** Tailwind
   escanea el código como texto: `` `bg-badge-${tono}-bg` `` no genera nada. Ver
   `BADGE_TONO` en [`ui.jsx`](../frontend/src/components/ui.jsx).
2. **El preflight de Tailwind está activo desde el cierre de la Fase 1.** Durante
   la migración estuvo apagado a propósito —con ~1.100 estilos inline asumiendo el
   reset propio, encenderlo antes habría cambiado las 30 pantallas de golpe y sin
   red— y lo suplía un *mini-preflight* con las dos reglas que habían causado bugs
   reales: las viñetas de `<ul>` y el fondo nativo `buttonface` de los `<button>`
   (que en tema oscuro pintaba cajas grises). Ese parche ya se borró. Lo único que
   se conserva encima del preflight es `cursor: pointer` en los botones: el
   preflight sigue el default del navegador, y acá hay filas y tarjetas enteras
   que son botones.
3. **El estado de una vista va en la URL; las preferencias en localStorage.**
   Página, orden y filtros en la URL, para que una vista filtrada se pueda
   compartir por link y sobreviva un F5. La densidad y el tema en localStorage:
   son de la persona, no de la vista.
4. **Toda lista pagina, y filtra en el SERVIDOR.** Nunca `api.get()` directo a un
   listado: `useLista` o `TablaRecurso`. Y nunca `.filter()` sobre lo que trajo la
   consulta: con la API paginando de a 25, filtrar en el cliente busca dentro de
   esas 25 y el resto no existe. Ya apareció en cinco pantallas —Casos,
   Supervisión, Bandejas, Directorio y la Fila—, cada una necesitó abrir el filtro
   en el backend. Si falta el parámetro, se agrega a `filter_fields`; no se
   compensa en el cliente.
5. **La paleta de nodos (`nodo-*`) es para bordes y rellenos, nunca para texto.**
   No llega al contraste AA como texto y ya rompió tres veces. Como fondo con su
   `tint` y como ícono con su `sol`, funciona y además tiene variante oscura
   resuelta con `color-mix`.
6. **Antes de dar por buena una clase, correr el auditor.** Las escalas de color,
   tipografía, radio y sombra están reemplazadas (`*: initial`), así que un nombre
   que no exista es un no-op **silencioso**: no rompe el build ni avisa. Pasó con
   `text-2xl` y `text-3xl`, y cinco pantallas mostraron sus cifras al tamaño de una
   etiqueta durante días.

   ```bash
   npm run build && npm run auditar
   ```

7. **Los anchos y altos van con valor explícito: `max-w-[28rem]`, nunca `max-w-md`.**
   Los tokens de espaciado se llaman `xs/sm/md/lg/xl/xxl` y esos mismos nombres
   existen en la escala de contenedores de Tailwind. En `max-w-md` gana el de
   espaciado: la clase significa **12px**, no 448px.

   Es peor que una clase huérfana porque genera CSS perfectamente válido —
   revisar «¿existe la clase?» no lo detecta. Estuvo en el panel del login y en
   **todos** los estados vacíos y de error de la app, con el texto de detalle en
   una columna de 12px, y sobrevivió a varias revisiones visuales. El auditor
   ahora lo marca aparte, como COLISIONES.

   Para espaciado (`p-lg`, `gap-md`, `px-xl`) los nombres se usan igual: ahí no
   hay con qué colisionar.
8. **Todo listado nuevo pagina de a 10: `POR_PAGINA` de `api/queries.js`.** Nunca
   el número suelto en la pantalla.

   ```jsx
   import { POR_PAGINA } from "@/api/queries";

   const tabla = useTablaUrl("cobros", { tamanoInicial: POR_PAGINA });   // con DataTable
   query.set("page_size", POR_PAGINA);                                   // paginando a mano
   ```

   El default de DRF son 25 y a nadie le sirven: la fila de estas pantallas es
   alta —importes, estados, badges, botones— y veinticinco obligan a barrer la
   pantalla entera para encontrar una. Con diez entra el listado completo sin
   scrollear y el paginador se usa de verdad. Quien necesite más lo elige en
   «filas por página»; la elección viaja en la URL, así que se comparte y
   sobrevive al F5.

   Vale para pantallas **nuevas**. Las anteriores a esta convención siguen en 25
   hasta que les toque: bajarlas de golpe cambia listados que nadie pidió revisar
   y rompe los tests que cuentan filas. Cuando se migre una, se cambia también su
   aserción de e2e.

   Hoy la cumplen finanzas y financiadores.

---

## Piezas disponibles

| Pieza | Para qué |
|---|---|
| `api/queries.js` | `useLista` (listas paginadas), `useDetalle`, `useAccion` (mutación que invalida las listas), `POR_PAGINA` (filas por página de un listado nuevo: 10) |
| `components/ui/tabla.jsx` | `TablaRecurso` (tabla conectada a un recurso) y `DataTable` (presentacional) |
| `components/ui/SelectorBuscable.jsx` | Selección única con búsqueda, resultados flotantes y navegación por teclado |
| `components/ui/filtros.jsx` | `Buscador` (con retardo), `FiltroSelect`, `LimpiarFiltros`, `useFiltroUrl` |
| `components/ui/estados.jsx` | `Skeleton`, `SkeletonTabla`, `EstadoVacio`, `EstadoError` |
| `components/ui/toast.jsx` | `useToast()` → `.ok()`, `.error()`, `.deError(e)` |
| `lib/cn.js` | Combina clases resolviendo conflictos de Tailwind |
| `lib/media.js` | `useEsEscritorio()` para cuando el ancho cambia la *estructura*, no el estilo |
| `lib/tema.js` | `useTema()` |

---

## Selección con búsqueda

Para elegir una entidad de un catálogo, usar `SelectorBuscable`: un único campo,
no un buscador seguido de un `<select>`. `Buscador` sigue siendo el patrón para
filtrar un listado sin seleccionar una entidad.

- El consumidor entrega `value` (`{ id, label }` o `null`), `options`, `search`,
  `onChange` y `onSearchChange`. Conserva el alcance de permisos, la consulta
  remota y su retardo; el selector no conoce endpoints ni interpreta IDs.
- Los resultados son una capa flotante en portal, con posición fija y `z-index`
  superior al modal. Se ajustan al viewport y al scroll; no desplazan campos.
- Al elegir, queda sólo la etiqueta elegida y se cierra la lista. Escribir de
  nuevo invalida la selección anterior. Texto libre nunca equivale a un ID válido.
- Carga, vacío y error se muestran dentro de la capa. El formulario permanece
  montado. No mostrar opciones antiguas mientras cambia el término de consulta.
- Flechas y Enter seleccionan; Escape cierra primero los resultados; Tab cierra
  la lista y continúa el formulario. Avance/retroceso de página permiten paginar;
  ante un error, Enter reintenta. El foco permanece en el campo.
- Para catálogos paginados, pasar `page`, `hasNext` y `onPageChange`; no descargar
  todo el catálogo ni navegar directamente a un enlace `next` del servidor.
- Ejemplo integrado: `pages/financiadores/ConsultaPrestacionModal.jsx`, con retardo
  de 350 ms y opciones etiquetadas por prestación, hospital y código.

En cambios nuevos o al modificar un selector existente, reutilizar este patrón.
No implica migrar controles especializados que no forman parte de la tarea.
Verificar en escritorio y móvil: posición de los campos invariable, teclado,
reintento, selección obligatoria y cierre sin enviar el formulario.

---

## `Select`: desplegable con buscador

Todo desplegable de opciones fijas usa `Select` (`components/ui.jsx`); no quedan
`<select>` nativos en `src/`. Es un combobox: se escribe en el mismo campo para
filtrar y al hacer clic en una opción queda elegida. Mantiene la API del select
nativo, así que las pantallas no cambian:

- Hijos `<option>`/`<optgroup>` (arrays, fragments, `.map`, condicionales), `value`
  o `defaultValue`, `onChange(e)` con `e.target.value` (siempre texto), `disabled`,
  `required`, `name`, `id`, `aria-label`/`aria-labelledby`, `size` ("sm"/"md"),
  `title`, `onBlur`, `autoFocus` y `ref` (al campo). `style` y las clases de ancho o
  margen de `className` van al contenedor; el resto, al campo.
- `onChange` se dispara sólo si el valor cambia. El texto tipeado nunca es un valor:
  al salir del campo se restaura la etiqueta elegida.
- Filtra sin distinguir mayúsculas ni acentos; sin coincidencias muestra «Sin resultados».
- Teclado: flechas abren y mueven la opción activa, Enter elige, Escape cierra sólo
  la lista (sin cerrar el modal que la contiene) y Tab cierra y sigue.
- `required` se aplica al campo sólo mientras no haya un valor no vacío elegido.
- La lógica pura (aplanar hijos, normalizar, filtrar) está en `lib/opcionesSelect.js`.

Contrato DOM (lo usan los tests e2e):

- Campo: `<input role="combobox">` con `aria-expanded`, `aria-controls`,
  `aria-autocomplete="list"`, `autocomplete="off"` y `data-value` (valor actual).
  Cerrado, muestra la etiqueta elegida; si el valor elegido es `""`, queda vacío y
  la etiqueta pasa a `placeholder`.
- Lista: `role="listbox"` en un portal a `document.body`, sólo mientras está abierta,
  con `z-index` sobre `Modal`. Cada opción es `role="option"` con `data-value`,
  `aria-selected` y `aria-disabled`; cada `optgroup`, `role="group"` con `aria-label`.
- Con `name`, se agrega `<input type="hidden" name value>`.
- La posición de la lista se calcula con `components/ui/usePosicionPanel.js`,
  compartido con `SelectorBuscable`.

---

## Cómo migrar una pantalla

1. Cambiar el `fetch` a mano por `useLista` / `useDetalle`; las acciones por `useAccion`.
2. Si lista datos, usar `TablaRecurso`. Sin excepciones: la paginación no es
   opcional, y va de a `POR_PAGINA` (regla 8). Migrar una pantalla es bajarla de
   25 a 10: ajustar de paso la aserción de e2e que cuente filas.
3. Reemplazar los `style={{}}` por clases con tokens **semánticos**.
4. Estados de carga, vacío y error con los componentes de `estados.jsx` (nunca un
   spinner que borra la pantalla, nunca un error sin reintento).
5. Que funcione a 1440, 1024 y 390 sin desborde horizontal.
6. Feedback de las acciones con `useToast`.
7. **Agregar la ruta a `PANTALLAS` en [`e2e/tema.spec.js`](../frontend/e2e/tema.spec.js)**
   — es lo que la pone bajo control de contraste. Sin ese paso la pantalla no está
   terminada.

---

## La suite end-to-end

Es la red que hace que migrar 27 pantallas no sea a ciegas.

```bash
# 1. Datos y servidores
cd backend  && python manage.py seed_volumen --rehacer && python manage.py runserver
cd frontend && npm run dev

# 2. La suite (66 tests)
cd frontend && npm run e2e        # npm run e2e:ui para verla correr
```

`e2e/setup.js` chequea antes de empezar que los dos servidores respondan, que la
demo tenga volumen y que quede cola para llamar; si no, falla con el comando de
siembra que corresponda. Sin eso, un backend caído se manifiesta como veinte tests
rojos por «timeout esperando un selector».

| Archivo | Cubre |
|---|---|
| `tabla.spec.js` | Paginación real, orden, filtros, búsqueda, densidad, sin desborde |
| `fila.spec.js` | El recorrido operativo de la guardia: la cola ordena urgentes primero y llamar saca al paciente de la fila |
| `shell.spec.js` | Colapso en escritorio, cajón en móvil (abrir, Escape, cierre al navegar) |
| `tema.spec.js` | Conmutador, persistencia sin destello y **contraste AA medido** en ambos temas |
| `sesion.spec.js` | Que un tropiezo del servidor no cierre la sesión, y un solo refresh ante varios 401 a la vez |
| `directorio.spec.js` | Directorio de plataforma: búsqueda contra el servidor, total real, vista en la URL |

**Los tests corren en serie** (`workers: 1`): operan sobre la misma base y llamar a
un paciente cambia la fila que ve otro test.

**La suite no es idempotente.** `fila.spec.js` llama pacientes de verdad contra el
motor real, así que cada corrida completa gasta un lugar de la fila (una siembra
fresca deja 7). Es deliberado —simular el llamado no probaría nada—, y por eso el
chequeo previo mide la cola y avisa cuándo hay que volver a sembrar.

### Esperar por señales, no por reloj

Nada de `waitForTimeout` antes de mirar o medir una pantalla: alcanza en una
máquina descansada y no alcanza bajo carga, y entonces el test falla por algo que
no tiene que ver con lo que prueba. Costó media jornada de diagnóstico: el test de
contraste medía la pantalla de login y reportaba 67 fallos inexistentes, en rutas
distintas cada corrida. Se usa `esperarPantalla(page)` de `apoyo.js`, que espera la
barra lateral y que no quede ningún `role="status"` cargando.

Y si un estado depende de los datos —«no hay nadie llamado», por ejemplo—, se
**fuerza** con `page.route` en vez de esperar a que la siembra caiga de ese lado.
Ese estado de la pantalla de llamados tenía dos textos por debajo del contraste
mínimo y el test sólo los veía cuando la fila quedaba casualmente vacía.

El contraste se **mide** —se recorre todo el texto visible y se calcula la razón
real contra su fondo efectivo— en vez de revisarse en capturas. Es requisito de
pliego en licitación pública: conviene que sea un test que falla y no algo que
alguien tiene que acordarse de mirar.

---

## La única excepción: la pantalla de llamados

[`PantallaLlamados.jsx`](../frontend/src/pages/PantallaLlamados.jsx) **no** usa
Tailwind ni los tokens, y es deliberado:

- **No participa del tema.** Es un cartel público en una sala de espera, con
  identidad propia de turnero. Que cambie a oscuro porque un administrativo tocó
  un botón en otra pantalla sería un error.
- **Su tipografía se mide en `vw`/`vh`**, para leerse igual en un monitor de 24"
  y en una TV de 55". Eso no son breakpoints: es escalado continuo, y escribirlo
  con clases arbitrarias (`text-[4.4vw]`) sería el mismo estilo inline con más
  ruido.
- **No comparte un solo componente** con el resto de la app.

Lo que sí sigue las reglas: la capa de datos, la accesibilidad y **el contraste**,
que se mide igual —es la pantalla que más lejos se lee, así que es donde menos se
puede fallar.

Ojo con el escalado en `vw`: un texto de `1.4vw` mide 27px en una TV de 1920 y 19px
en un monitor de 1366. Cruzando los 24px deja de contar como «texto grande» para
WCAG y el mínimo salta de 3:1 a 4.5:1. Los colores de esta pantalla tienen que
cumplir **4.5:1**, no el mínimo del televisor más grande.

## Armazón y componentes compartidos (auditoría #325)

Reglas que salieron de la auditoría del módulo Financiador y valen para toda la app.

- **Deshabilitado atenuado, no relleno.** Tokens `bg-deshabilitado` (`#F0ECF9`) y
  `text-sobre-deshabilitado` (`#9E95BD`), con valores propios en tema oscuro. `Button`
  ya los usa; cualquier control inactivo nuevo debe usarlos y no `bg-division`.
  El texto queda por debajo de 4,5:1 a propósito (WCAG exime a los controles
  inactivos). Si `npm run escalas` no se corre tras agregar tokens, `cn()` no los
  deduplica en los overrides por `className`.
- **Un solo h1 por página y la miga no es título.** La miga de la barra superior
  es `<nav aria-label="Migas de pan">`; el h1 es el de la página (en la ficha, el
  nombre del afiliado). Si una pantalla no define h1, el `Shell` agrega uno oculto con
  el título de la sección.
- **Título de pestaña `Sección · <NOMBRE_SISTEMA>`**, aplicado una vez por el
  `Shell` con `lib/tituloDocumento.js`; las páginas no tocan `document.title`. El
  portal del paciente no usa `Shell` y fija el suyo.
- **Esqueleto mientras carga la sesión.** `EsqueletoArmazon` reemplaza al spinner
  suelto y `<Shell cargando>` lo muestra mientras no se sabe la organización: nada de
  menú reducido ni «Sin organización asignada» que después cambia.
- **`Ayuda` tiene área de toque de 24 × 24 px** con el círculo visible de 16 px
  (margen negativo para no mover la línea).
- **«Mi cuenta» va dentro del `Shell`**, con un único nombre en menú, título y miga.
  El campo «Nuevo email» no se autocompleta (`autoComplete="off"`) y los dos
  formularios llevan un `username` oculto con el email actual.
- **Íconos distintos por ítem de menú** (hay un test en `menuFinanciador.test.js`) y
  rótulos de grupo a 14 px.
- **`Paginacion`** (`components/ui/paginacion.jsx`) es la única paginación de los
  listados: `{ pagina, total, tamanio, onCambiar, etiqueta, totalPaginas?, cargando? }`.
  Siempre muestra «Mostrando X–Y de N …» (`lib/paginacion.js`), también sin resultados.
  `onCambiar(pagina)` sirve con `setPagina` o con `irA` de `useTablaUrl`.
- **`MenuAcciones`** (`components/ui/menuAcciones.jsx`): una acción principal visible
  (`principal`) y el resto en «Más acciones» (`items`); las `peligroso` van al final y
  en rojo. Teclado: flechas, Home/End, Esc devuelve el foco al botón.

Pendiente de la diseñadora (no implementado): **P3** degradado del botón primario vs.
color plano y **P4** color de peligro. Hasta entonces se mantiene el degradado y el
token `danger-fuerte` actuales.

## Deuda conocida

- **`slate400` de la marca no llega a AA** (2,63:1 sobre blanco) y con ese gris
  están los rótulos y subtítulos de las pantallas sin migrar. Se corrigió en el
  token semántico `texto-tenue`, así que las migradas cumplen; el resto converge a
  medida que se migran. Cambiar la escala literal es una decisión de marca.
- **Las categorías de nodo no tienen paleta oscura.** Ese lienzo se rehace entero
  en la Fase 2 y elegir ahora 30 colores que van a cambiar es trabajo tirado.
- **El buscador de pacientes se esconde en pantalla angosta.** Compite con el
  título y la campana. Queda accesible desde Historia clínica, pero la solución
  buena es que se expanda desde un icono.
