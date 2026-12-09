# Temas por cliente vía VITE_CLIENTE + design system OSTEL (issue #326)
Objetivo: elegir en build un perfil de cliente (`VITE_CLIENTE`) que aplique tema, fuentes, logos, favicon, nombre y `<ostel-dial>`; sin la variable, Plexo queda igual. Rama: `juanikitro/ostel-design-system-plexo` (worktree `turban`), base `qa` @ `4d42225`. Estrategia: work-unit commits locales, sin push. Runners: `node --test` (unitarios), Playwright (`e2e/tema.spec.js` mide contraste AA), build Vite.

## Specs

Fuente: issue I-CORE-TEC/plexo#326 (L1). Citas textuales.

- S1 — Selección en build: «`VITE_CLIENTE` se lee en build, igual que `VITE_NOMBRE_SISTEMA` (`frontend/src/lib/marca.js`, `frontend/Dockerfile`)». «`VITE_CLIENTE=ostel` apunta al perfil `ostel` del repo, que usa el tema `ostel`. Sin la variable, Plexo queda **exactamente igual que hoy**. `VITE_NOMBRE_SISTEMA` sigue funcionando como override explícito.»
- S2 — Valor desconocido: «Un valor de `VITE_CLIENTE` desconocido falla de forma visible en el build, no cae silenciosamente en otro tema.»
- S3 — Tokens: «Plexo mantiene sus nombres (`--color-accent`, `--color-fondo`, `--color-borde`, `--color-badge-*`…, en `frontend/src/styles/tokens.css`). Un archivo de tema (por ejemplo `frontend/src/styles/temas/ostel.css`) les asigna los valores de OSTEL. **No** se reescriben las clases de las pantallas a los nombres Flowbite del kit». «Lo que no tenga equivalente (foco de 2 px magenta con 2 px de separación, radio de 4 px, etc.) se agrega como token semántico nuevo de Plexo, con valor por defecto para el tema base.»
- S4 — Superficies: «app interna, login y portal del paciente (su paleta propia `.portal-paciente` pasa a derivarse del tema). **La landing comercial (`Presentacion.jsx`) no se toca.**» Criterio: «La landing comercial no cambia.»
- S5 — Fuentes: «cada tema declara sus fuentes; OSTEL usa IBM Plex Sans / IBM Plex Mono. El `<link>` correcto se inyecta en build».
- S6 — Modo oscuro: «Solo hay que proveer los valores oscuros del tema.»
- S7 — Identidad: «logos, isotipo, favicon, nombre del sistema y el componente `<ostel-dial>`». Criterio: «`<ostel-dial>` reemplaza al indicador de carga cuando el perfil es `ostel`.»
- S8 — Documentación: «La tabla de mapeo token OSTEL → token Plexo está documentada en `docs/`, junto con cómo agregar un cliente nuevo.»
- S9 — Reglas del kit: «Se cumplen las reglas no negociables del kit (contraste AA, foco visible, reducir movimiento) en las pantallas del alcance.» «Los archivos que se usen se versionan dentro del repo; no se referencian desde fuera.»
- S10 — Validación: «Build local con `VITE_CLIENTE=ostel`.» «Capturas de las pantallas clave en claro y oscuro, desktop y mobile». «Capturas del tema por defecto para comprobar que no cambió.» Criterio: «Sin `VITE_CLIENTE`, el frontend se ve igual que antes del cambio (verificado con capturas comparativas).»
- Fuera de alcance: «Pantallas, layouts o componentes distintos por cliente» (#327); entorno de preview OSTEL en Railway; configurar la variable en Railway (se hace al promover).

## Tasks

- T0 | S9 | inline (copia trivial) | HECHO: assets y `<ostel-dial>` del kit 2026-12-05 copiados a `frontend/src/clientes/ostel/` | commit con T3.
- T1 | S1,S2,S4,S5,S7 | delegated (writer sonnet; paralelo) | HECHO: `815c4d6` + fix del planner `b43be71` (redirect de la landing no actuaba tras el alias @) | 14/14 node --test; build desconocido falla visible.
- T2 | S3,S4,S6,S9 | delegated (writer sonnet; paralelo) | HECHO: `f766d8c`; radios fijos de login/portal tokenizados inline por el planner `df98541` | contraste calculado por el writer; e2e tema.spec en curso.
- T3 | S7,S9 | delegated (writer sonnet; paralelo) | HECHO: en `815c4d6` | dial 5/5 node --test.
- T4 | S8 | delegated (writer sonnet) | HECHO (sin commit aún): docs/TEMAS-POR-CLIENTE.md + 5 docs ajustados.
- T5 | S9,S10 | inline (planner) | EN CURSO: capturas en scratchpad/issue326; antes=base 0 px de diferencia en landing, login, inicio, filas, casos, portal.

## Log

- L1 (2026-12-09) Pedido original: cuerpo completo del issue #326 (I-CORE-TEC/plexo), «[TASK][UI][OSTEL] Temas por cliente vía VITE_CLIENTE + design system OSTEL en AGC». Ver `gh issue view 326 -R I-CORE-TEC/plexo`. Decisiones del issue: cerradas.
- L2 Diseño del planner: tema aplicado con `data-tema` en `<html>` inyectado en build; selectores `:root[data-tema="ostel"]:not(:has(.landing))` para que la landing conserve tokens base sin tocar `Presentacion.jsx`; los imports `@/lib/marca` y `@/components/Logo` desde `Presentacion.jsx` se resuelven en build a variantes base (`marcaBase.js`, `LogoBase.jsx`) para que nombre y logo de la landing no cambien. Fuentes: en un build con tema se cargan las del tema más las base (la landing usa Inter). Categorías de nodo del diseñador (`--color-nodo-*`): sin equivalente en el kit → quedan con valores base, pendiente de diseño.
- L3 Rama: el worktree está en `juanikitro/ostel-design-system-plexo` (no `juanikitro/turban`); se avanzó en fast-forward a `origin/qa` (`4d42225`) antes de empezar.
- L4 Verificación: imágenes Docker antes (qa 4d42225) / base / ostel servidas contra backend demo aislado (compose -p issue326). Comparación pixel a pixel con Pillow: 0 px distintos entre antes y base en todas las capturas; landing ostel idéntica a antes. Hallazgo y fix: alias @ de Vite resuelve antes que el plugin (b43be71).
