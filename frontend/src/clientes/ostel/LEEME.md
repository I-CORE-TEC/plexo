# Kit OSTEL (versión 2026-12-05)

Archivos copiados del kit tal cual: `logo-horizontal-claro.svg`, `logo-horizontal-oscuro.svg`,
`isotipo-magenta.svg`, `isotipo-oscuro-magenta400.svg`, `favicon.svg`.

Adaptados:

- `ostel-dial.js`: ahora es un módulo ES con `registrarOstelDial()` (idempotente, no se registra al
  importar, para no tocar el build base). La geometría quedó en `puntosDial()` (probada en
  `ostel-dial.test.mjs`). El `label` ya no se interpola como HTML: el kit permitía inyección.
- `ostel-dial.css`: las variables `--ostel-*` se reemplazaron por tokens de Plexo
  (`--color-division`, `--color-accent-fuerte`, `--color-texto-debil`, `--font-sans`); el tema
  `ostel` les da los valores del kit. Se conservan el ciclo de 1,2 s y `prefers-reduced-motion`.

La fuente de verdad del diseño es el kit y Figma (OSTEL-DS). Los archivos se versionan acá para que
el build no dependa de nada externo.
