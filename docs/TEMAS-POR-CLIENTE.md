# Temas por cliente

Un mismo frontend puede salir con la identidad de un cliente distinto: el build
elige un **perfil** con `VITE_CLIENTE`, y el perfil trae tema, fuentes, logos,
favicon, nombre y el indicador de carga. Hoy hay dos perfiles: `plexo` (el de
siempre) y `ostel`. Sin la variable, Plexo queda **exactamente igual que antes**.

## Qué es y qué cambia por cliente

| Cambia por cliente | No cambia |
|---|---|
| Tokens de color, tipografía, radios, sombras, movimiento, degradados y foco (claro y oscuro) | Pantallas, layouts y componentes: eso es el #327 |
| Fuentes (el `<link>` se inyecta en build) | La **landing comercial** (`Presentacion.jsx`): nunca cambia, con cualquier perfil |
| Logos, isotipo y favicon | Los nombres de los tokens y de las clases |
| Nombre del sistema | |
| `<ostel-dial>` como indicador de carga (sólo perfiles con `dial`) | |

## Cómo se elige

`VITE_CLIENTE` se lee **al construir** (Vite lo incrusta), igual que
`VITE_NOMBRE_SISTEMA`. Cambiarla exige reconstruir el frontend.

| Dónde | Cómo |
|---|---|
| `frontend/Dockerfile` | `ARG VITE_CLIENTE=""` |
| `docker-compose.yml` | variable `CLIENTE` del `.env` de la raíz (`CLIENTE=ostel`), que pasa como `VITE_CLIENTE` |
| Railway | variable de **build** del servicio web (`plexo-agc-web`) |
| Desarrollo local | `frontend/.env`: `VITE_CLIENTE=ostel` |

- **Vacía o ausente:** perfil `plexo`, sin cambios.
- **Valor desconocido:** el build falla, no cae en otro tema. El mensaje es:
  `VITE_CLIENTE="acme" no corresponde a ningún perfil de cliente. Perfiles disponibles: plexo, ostel.`
- **`VITE_NOMBRE_SISTEMA`** sigue siendo un override explícito: si está definida, gana
  sobre el nombre del perfil. En Docker ahora vale **vacía por defecto** (antes
  `PLEXO`) para que gane el nombre del perfil. El nombre del backend
  (`NOMBRE_SISTEMA`) no cambia: ver [`NOMBRE-DEL-SISTEMA.md`](NOMBRE-DEL-SISTEMA.md).

## Cómo funciona

```mermaid
flowchart LR
  V[VITE_CLIENTE] --> P[clientes/perfiles.js]
  P --> VC[vite.config.js]
  VC -->|title, favicon, link de fuentes| H[index.html]
  VC -->|data-tema en html| CSS[styles/temas/tema.css]
  P --> M[lib/marca.js: PERFIL, NOMBRE_SISTEMA]
  P --> I[clientes/identidad.js]
  I --> L[Logo.jsx: crearLogos]
  P --> S[Spinner: ostel-dial]
```

1. `src/clientes/perfiles.js` declara los perfiles (módulo de datos puro) y
   `resolverPerfil` valida el valor.
2. `vite.config.js` resuelve el perfil y fija `<title>`, favicon, el `<link>` de
   fuentes y `data-tema="<tema>"` en `<html>`.
3. `src/styles/temas/<tema>.css` reasigna los tokens de Plexo con selectores
   `:root[data-tema="ostel"]:not(:has(.landing))` (claro), la misma con `.dark` y
   `:root[data-tema="ostel"] .portal-paciente`. Se importa sin capa desde
   `index.css`, justo después de `tokens.css`, para ganarle a `.dark` y a
   `.portal-paciente`. El portal del paciente es siempre claro y deriva su paleta del
   tema.
4. En la app: `lib/marca.js` expone `PERFIL` y `NOMBRE_SISTEMA`;
   `clientes/identidad.js` entrega los assets del perfil; `Logo.jsx` arma los logos
   con `crearLogos`; `Spinner` usa `<ostel-dial>` cuando el perfil lo pide.
5. **La landing** no cambia: en build, los imports de `@/lib/marca` y
   `@/components/Logo` hechos desde `Presentacion.jsx` se redirigen a `marcaBase.js` y
   `LogoBase.jsx` (identidad base), y las fuentes base (Inter) se cargan siempre,
   junto con las del tema.

## Tokens semánticos nuevos de Plexo

Se agregaron a `tokens.css` (en `:root`, sin generar utilidades). El valor base
reproduce el tema de siempre.

| Token | Para qué | Valor base | Valor OSTEL (claro / oscuro) |
|---|---|---|---|
| `--color-foco` | Color del anillo de foco | `var(--color-accent)` | magenta-600 / magenta-400 |
| `--foco-ancho` | Grosor del anillo | `2px` | sin cambio (2px) |
| `--foco-separacion` | Separación del anillo | `2px` | sin cambio (2px) |
| `--radius-foco` | Radio del anillo | `3px` | `4px` |
| `--gradient-login` | Fondo de la pantalla de login | radial con acento al 9 % | plano: `var(--color-fondo)` |
| `--radius-login-tarjeta` | Tarjeta del login | `15px` | `4px` |
| `--radius-portal-tarjeta`, `-hoja`, `-marco`, `-selector`, `-pestana` | Radios del portal del paciente (`RADIO` en `pages/portal/ui.jsx`) | `16px`, `24px`, `28px`, `10px`, `8px` | `4px` |
| `--radius-portal-asa` | Asa de la hoja inferior del portal | `2px` | `2px` (radius-xxs del kit) |

Los radios del login y del portal eran valores sueltos en las clases
(`rounded-[15px]`…). Ahora las clases leen el token (`rounded-[var(--radius-…)]`) con
el mismo valor de antes como base, así que en Plexo no cambia nada.

## Tabla de mapeo OSTEL → Plexo

Fuente: `frontend/src/styles/temas/ostel.css` (kit `ostel-dev-kit` 2026-12-05,
Figma OSTEL-DS). «Token OSTEL» es el token semántico del kit (nombre Flowbite) que
origina el valor. «Igual» en oscuro = no se redefine y rige el valor claro.

### Marca

| Token Plexo | Token OSTEL (kit) | Claro | Oscuro | Nota |
|---|---|---|---|---|
| `--color-accent` | fg-brand | magenta-600 | magenta-400 | |
| `--color-accent-hover` | bg-brand-strong / fg-brand-strong | magenta-700 | magenta-300 | |
| `--color-accent-50` | bg-brand-softer | magenta-50 | magenta-950 | |
| `--color-accent-100` | bg-brand-soft / bg-brand-medium | magenta-100 | magenta-900 | |
| `--color-accent-fuerte` | bg-brand | magenta-600 | magenta-500 | |
| `--color-sobre-accent` | text-white | blanco | igual | |
| `--color-brand-teal` | secundario: grafito | grafito-700 | grafito-400 | El nombre es heredado; ya no es teal |
| `--color-acento-aqua` | fg-info | info-texto | info-texto-oscuro | |

### Neutros (alias heredados)

| Token Plexo | Token OSTEL (kit) | Claro | Oscuro | Nota |
|---|---|---|---|---|
| `--color-ink` | heading | grafito-900 | grafito-900 | Sigue oscuro en ambos modos, como en el tema base |
| `--color-slate-900` | heading | grafito-900 | grafito-50 | |
| `--color-slate-700` | body | grafito-700 | grafito-400 | |
| `--color-slate-600` | body (AA) / body-subtle | grafito-700 | grafito-400 | Desvío de AA, ver abajo |
| `--color-slate-500` | body (AA) / body-subtle | grafito-700 | grafito-400 | Desvío de AA, ver abajo |
| `--color-slate-400` | body (AA) / body-subtle | grafito-700 | grafito-400 | Desvío de AA, ver abajo |
| `--color-border`, `--color-divider` | border-default | grafito-200 | grafito-800 | |
| `--color-canvas` | bg-neutral-secondary | grafito-50 | grafito-950 | |
| `--color-subtle` | bg-neutral-secondary / bg-neutral-primary | grafito-50 | grafito-900 | |
| `--color-white` | bg-neutral-primary | blanco | igual | |
| `--color-input-border` | border-default-medium | grafito-500 | grafito-600 | |
| `--color-danger` | fg-danger | error-solido | error-texto-oscuro | |

### Semánticos

| Token Plexo | Token OSTEL (kit) | Claro | Oscuro | Nota |
|---|---|---|---|---|
| `--color-fondo` | bg-neutral-secondary | grafito-50 | grafito-950 | |
| `--color-superficie` | bg-neutral-primary | blanco | grafito-900 | |
| `--color-velo` | grafito-950 al 60 % | velo | velo-oscuro (negro al 60 %) | |
| `--color-modal-superficie` | bg-neutral-primary / -medium | blanco | grafito-800 | |
| `--color-superficie-2` | bg-neutral-secondary | grafito-50 | grafito-950 | |
| `--color-borde`, `--color-division` | border-default | grafito-200 | grafito-800 | |
| `--color-campo-borde` | border-default-medium | grafito-500 | grafito-600 | |
| `--color-secundario` | bg-neutral-secondary / -tertiary | grafito-50 | grafito-800 | |
| `--color-secundario-hover` | bg-neutral-tertiary / bg-quaternary-medium | grafito-100 | grafito-700 | |
| `--color-secundario-borde` | border-default / border-secondary | grafito-200 | grafito-700 | |
| `--color-danger-fuerte` | bg-danger | error-solido | igual | |
| `--color-sobre-danger` | text-white | blanco | igual | |
| `--color-texto`, `--color-texto-fuerte` | heading | grafito-900 | grafito-50 | |
| `--color-texto-medio` | body | grafito-700 | grafito-400 | |
| `--color-texto-suave`, `--color-texto-debil`, `--color-texto-tenue` | body (AA) / body-subtle | grafito-700 | grafito-400 | Desvío de AA, ver abajo |

**Desvío respecto del kit:** el texto secundario en claro usa **grafito-700** y no
grafito-600 (`body-subtle` del kit), porque grafito-600 da 4,34:1 sobre grafito-50 y
no llega a AA (4,5:1). Se verifica en `frontend/e2e/tema.spec.js`. Pendiente de
confirmar con diseño.

### Badges

| Token Plexo | Token OSTEL (kit) | Claro | Oscuro | Nota |
|---|---|---|---|---|
| `--color-badge-neutral-bg` | bg-neutral-tertiary | grafito-100 | grafito-800 | |
| `--color-badge-neutral-fg` | fg-secondary | grafito-800 | grafito-200 | |
| `--color-badge-info-bg` | bg-info-soft | info-suave | info-suave-oscuro | |
| `--color-badge-info-fg` | fg-info | info-texto | info-texto-oscuro | |
| `--color-badge-amber-bg` | bg-warning-soft | advertencia-suave | advertencia-suave-oscuro | |
| `--color-badge-amber-fg` | fg-warning | advertencia-texto | advertencia-texto-oscuro | |
| `--color-badge-green-bg` | bg-success-soft | exito-suave | exito-suave-oscuro | |
| `--color-badge-green-fg` | fg-success | exito-texto | exito-texto-oscuro | |
| `--color-badge-gray-bg` | bg-neutral-tertiary | grafito-100 | grafito-800 | |
| `--color-badge-gray-fg` | body | grafito-700 | grafito-400 | |
| `--color-badge-error-bg` | bg-danger-soft | error-suave | error-suave-oscuro | |
| `--color-badge-error-fg` | fg-danger-strong / fg-danger | error-texto | error-texto-oscuro | |

### Avatares

Paleta rotativa sobre primitivos del kit, con texto blanco a 4,5:1 o más. No hay
token equivalente en el kit: es una **decisión técnica, a validar por diseño**. Igual
en claro y oscuro.

| Token Plexo | Primitivo |
|---|---|
| `--color-avatar-1` | magenta-600 |
| `--color-avatar-2` | grafito-700 |
| `--color-avatar-3` | info-solido |
| `--color-avatar-4` | exito-solido |
| `--color-avatar-5` | advertencia-solido |
| `--color-avatar-6` | magenta-800 |

### Tipografía, radios, elevación, movimiento, degradados y foco

| Token Plexo | Token OSTEL (kit) | Claro | Oscuro | Nota |
|---|---|---|---|---|
| `--font-sans`, `--font-display` | IBM Plex Sans | `"IBM Plex Sans", ui-sans-serif, system-ui, sans-serif` | igual | Se cargan pesos 400/500/600/700 |
| `--font-mono` | IBM Plex Mono | `"IBM Plex Mono", ui-monospace, monospace` | igual | Pesos 400/500 |
| `--radius-sm`, `--radius-md`, `--radius-lg` | radio del kit | 4px | igual | |
| `--shadow-card` | superficies planas | none | igual | |
| `--shadow-float`, `--shadow-dropdown` | overlay-sm | `0 4px 12px rgba(15,14,19,.12)` | `0 4px 12px rgba(0,0,0,.45)` | |
| `--shadow-modal` | overlay-lg | `0 12px 32px rgba(15,14,19,.18)` | `0 12px 32px rgba(0,0,0,.55)` | |
| `--ease-salida` | ease del kit | `cubic-bezier(0, 0, 0.2, 1)` | igual | Las duraciones (120/160/200 ms) ya coinciden |
| `--gradient-action`, `--gradient-action-hover`, `--gradient-brand` | el kit no usa degradados | planos: accent-fuerte / accent-hover | igual (siguen los tokens) | |
| `--gradient-login` | fondo plano | `var(--color-fondo)` | igual | |
| `--color-foco` | focus-ring | magenta-600 | magenta-400 | |
| `--radius-foco` | focus-ring | 4px | igual | |

## Sin equivalente o pendiente de diseño

- **`--color-nodo-*`** (categorías del diseñador de flujos): el kit no tiene paleta
  categórica; quedan con los valores base.
- **`--radius-pill`**: sin cambio. Lo usan personas y círculos de marca, pero también
  chips y badges con `rounded-pill`; no se distinguen sin tocar pantallas. Decisión
  de diseño, o #327.
- **`radius-xxs`** (2px) del kit: sin token propio en Plexo; su valor coincide con el
  asa del portal (`--radius-portal-asa`).
- **Otros radios sueltos fuera del alcance** (`rounded-[5px]` en Agenda,
  `rounded-[2px]` en el editor de formularios): no se tokenizaron; en OSTEL quedan
  con 5 px y 2 px.
- **Bordes sutiles de estado** (`border-*-subtle`): el kit los marca como fuera de
  paleta; no se usan.
- **Avatares**: mapeados a primitivos del kit (decisión técnica, a validar por diseño).
- **Plex Sans 700**: se carga además de 400/500/600 porque las pantallas de Plexo usan
  `font-bold`; sin ese peso el navegador sintetizaría la negrita.

## Cómo agregar un cliente nuevo

1. Agregar el perfil en `frontend/src/clientes/perfiles.js` (`id`, `nombre`, `tema`,
   `fuentes`, `favicon`, `dial`).
2. Poner sus assets (logos, isotipo, favicon, y lo que traiga) en
   `frontend/src/clientes/<id>/`. Todo se versiona en el repo.
3. Registrar los assets en `frontend/src/clientes/identidad.js`.
4. Crear `frontend/src/styles/temas/<tema>.css` con los selectores
   `:root[data-tema="<tema>"]:not(:has(.landing))` (claro y `.dark`) y
   `.portal-paciente`, y agregar su `@import` en `frontend/src/index.css` después de
   `tokens.css`.
5. Agregar los casos a los tests de perfiles (`perfiles.test.mjs`).
6. Verificar el contraste AA en claro y oscuro con `frontend/e2e/tema.spec.js`.
7. Documentar su tabla de mapeo en este archivo.
8. Definir `VITE_CLIENTE=<id>` como variable de build del servicio web del entorno.

## Cómo se verificó

Verificación local del 09/12/2026, con datos sintéticos de la demo
(`seed_entorno_demo`) en un compose aislado:

1. **Tres builds de la imagen de producción** (`frontend/Dockerfile`): *antes*
   (`qa` sin este cambio), *base* (sin `VITE_CLIENTE`) y *ostel*
   (`VITE_CLIENTE=ostel`). Con `VITE_CLIENTE=acme` el build falla con el mensaje
   de arriba.
2. **Sin variable, nada cambia.** Capturas de antes y base comparadas píxel a píxel
   (Pillow): **0 píxeles distintos** en landing, login (claro/oscuro,
   escritorio/móvil), inicio, filas y casos (claro/oscuro) y el portal del paciente.
   El `index.html` generado sólo difiere en comentarios y en que el `<link>` de
   fuentes quedó en una línea.
3. **La landing no cambia con OSTEL:** sus capturas con el build ostel también dan
   0 píxeles distintos contra antes, en claro y en oscuro.
4. **Contraste AA:** `e2e/tema.spec.js` (41 pruebas) contra base y contra ostel: 36
   pasan en los dos. Las mismas 5 fallan en los dos y no son del tema: el botón
   «Registrar atención» de la historia clínica (1,19:1 en base, 1,48:1 en ostel), el
   detalle de formulario (el click no encuentra fila con estos datos) y la prueba del
   login, que espera que el login sea siempre claro, cosa que ya no es así en `qa`.
5. **Foco visible:** navegando con Tab, el control enfocado muestra contorno sólido
   de 2px magenta (`#B50763`) separado 2px.
6. **`<ostel-dial>`:** registrado sólo en el build ostel (`customElements.get`), con
   el texto del indicador visible. Reducir movimiento: verificado por lectura del
   CSS (sin animación, primer punto encendido), no emulado en el navegador.
7. Tests unitarios: `node --test src/clientes/perfiles.test.mjs
   src/clientes/indexHtml.test.mjs src/clientes/ostel/ostel-dial.test.mjs` (14/14), y
   `npm run auditar` sin clases huérfanas en el build ostel.

Falta la aprobación de diseño contra Figma (OSTEL_plexo) antes de promover a AGC.

## Limitaciones

- El perfil se fija al construir: un build sirve a un solo cliente.
- Cambia la identidad, no la estructura: pantallas y componentes por cliente son el
  #327.
- Hay que revisar con diseño los puntos de «Sin equivalente o pendiente de diseño» y
  el desvío de contraste del texto secundario.
- Los valores del kit están copiados en el tema; si el kit cambia, se actualizan los
  primitivos a mano.
- Las fuentes se piden a Google Fonts: sin red, el navegador usa la fuente de
  respaldo.
