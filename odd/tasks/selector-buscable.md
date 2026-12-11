# Selector buscable en todos los desplegables

Objetivo: reemplazar todos los `<select>` nativos del frontend por un combobox con buscador en el mismo campo.
Rama: `juanikitro/selector-buscable` (base `origin/qa` 876a47cc). Entrega: un solo PR a `qa`, que se mergea (pedido explícito).
Tests: `node --test` (lógica pura en `src/lib/*.test.mjs`), Playwright (`e2e/`, configs en CI: `e2e-ui.yml`, `e2e-guardia.yml`, `e2e-portal.yml`), `npm run build`, `npm run auditar`.

## Specs

- S1. Pedido del usuario, textual: «Arregla este input de selector multiple (y todos los que hayan del mismo estilo) ya que es feo y poco practico, debe de funcionar con un buscador en el mismo input que al escribir filtre las opciones y al clickearlas ya las deje seleccionadas y te deje buscar otras (estimo que hay inputs asi en plexo)».
  - Hecho verificado: el campo de la imagen es un `<select>` nativo de selección única. La lista abierta de la captura la generó el script de captura, no la app.
  - Alcance confirmado por el usuario: «todos, en un solo pr».
- S2. `Select` (`frontend/src/components/ui.jsx`) pasa a ser un combobox buscable. Mantiene la API del `<select>` nativo, así las ~150 pantallas que lo usan no cambian:
  - hijos `<option>`/`<optgroup>`, que pueden venir en arrays, fragments o `.map`;
  - `value`/`defaultValue`, y `onChange(evento)` con `evento.target.value`;
  - además: `disabled`, `required`, `name`, `id`, `aria-label`, `className`, `size`, `style`, `title`.
  - Comportamiento:
    - al escribir en el mismo campo se filtran las opciones (sin distinguir mayúsculas ni acentos);
    - al hacer clic en una opción queda seleccionada, y se puede volver a escribir para buscar otra;
    - funciona con teclado: flechas, Enter, Escape y Tab.
- S3. Los `<select>` nativos que no usan `Select` pasan a usarlo: PadronTabla, SimulacionPerfil, ui/filtros, ui/tabla, Dashboard, Farmacia, Fila, PortalFinanciadores, HistoriaDetalle. Al final no queda ningún `<select` nativo en `src/`, salvo el que use el propio componente, si lo hay.
- S4. Los tests e2e que hoy usan `selectOption` o `toHaveValue` sobre desplegables pasan por un helper común con el contrato DOM de S2. Las suites de CI quedan en verde.
- S5. Pedido del usuario, textual: «Cuando lo hagas, mergealo a qa […] y mandame screenshot». Se entrega el PR mergeado a `qa` y capturas de las pantallas tocadas, en desktop y mobile.

### Contrato DOM de S2 (lo comparten U1 y U2)

- Campo visible: `<input role="combobox">`.
  - Atributos: `aria-expanded`, `aria-controls=<id listbox>`, `aria-autocomplete="list"`, `autocomplete="off"`.
  - Recibe `id`, `aria-label`, `aria-labelledby`, `title` y `disabled` del consumidor.
  - Con la lista cerrada muestra la etiqueta de la opción elegida. Si la opción elegida tiene valor `""`, el campo queda vacío y su etiqueta se usa como `placeholder`.
  - Expone siempre `data-value=<valor actual>`.
- Lista: `role="listbox"` con `id` estable. Se renderiza en un portal a `document.body` solo mientras está abierta. El z-index queda por encima de `Modal`.
- Cada opción: `role="option"`, con `data-value`, `aria-selected` y `aria-disabled` cuando corresponde. El nombre accesible es el texto de la opción.
- Cada `optgroup`: `role="group"` con `aria-label`.
- Con `name`, el componente agrega `<input type="hidden" name value>`.

## Tasks

| ID | Specs | Ruta | Estado | Commit |
|---|---|---|---|---|
| U1 | S2, S3 | delegada (writer sonnet; motivo: unidades paralelas) | pendiente | |
| U2 | S4 | delegada (writer sonnet; motivo: unidades paralelas) | pendiente | |
| U3 | S5 | inline (coordinador) | pendiente | |

## Log

- L1 (2026-12-10) Pedido original: «Arregla este input de selector multiple (y todos los que hayan del mismo estilo) ya que es feo y poco practico, debe de funcionar con un buscador en el mismo input que al escribir filtre las opciones y al clickearlas ya las deje seleccionadas y te deje buscar otras (estimo que hay inputs asi en plexo) [Image #1] Cuando lo hagas, mergealo a qa, carga el diccionario y la rehomologacion en qa y mandame screenshot ademas, cuando cerraste la tarea se movio a "done" y deberia moverse a "in qa", arregla eso». La carga en QA y el tablero ya quedaron resueltos (registrado en el log de #318).
- L2 (2026-12-10) El usuario aclaró: «todos, en un solo pr».
- L3 Relevamiento:
  - 142 usos de `<Select` y 10 `<select` nativos en 51 archivos. No hay ningún `<select multiple>`.
  - Props usadas: `onChange`, `value`, `aria-label`, `disabled`, `className`, `size`, `style`, `id` y spread.
  - e2e: 150 `selectOption` en 28 specs y alrededor de 101 `toHaveValue` posibles.
  - Decisión: el combobox visible es el control accesible. No conserva un `<select>` oculto, porque duplicaría los nombres accesibles. Los tests se migran a un helper.
