# Ticketera para instituciones (#367)

Objetivo: ofrecer la Ticketera («Mesa de entradas») a las instituciones con la misma base que usa el financiador. Rama `juanikitro/issue-367-ticketera-instituciones` contra `qa`. Entrega: `single-pr`. Tests: `python manage.py test apps.ticketera` (backend) y `node --test` (frontend).

## Specs

- S1 (issue, literal). “Permisos por `Membresia` de la institución: definir qué roles cargan, operan un área, marcan prioridad y configuran el catálogo (equivalente a la matriz del financiador).”
  - Decisión (reversible, a validar): el rol de la membresía activa en la institución se traduce a un nivel de la ticketera. `admin` → admin. `auditor` y `reportes` → auditor (solo mira). `configurador`, `jefe_area`, `administrativo`, `enfermeria` y `medico` → operador. Con varias membresías en la misma institución gana el nivel más alto (admin > operador > auditor). Superusuario → admin en cualquier institución activa. Las membresías globales (`plataforma`, auditor estatal, sin institución) no dan acceso. Institución inactiva (`estado=inactiva`) o dada de baja (`activa=False`) → 403; «En configuración» sí usa la ticketera. Después de traducir, la matriz rol × acción es la misma que la del financiador.
- S2 (issue, literal). “API `/api/ticketera/` aceptando `institucion=ID` además de `financiador=ID`.”
  - Listados, alta, contexto y configuración reciben exactamente uno de `financiador` o `institucion`. Ninguno → 400 «Indicá el financiador o la institución.»; ambos → 400 «Indicá una sola organización.». `contexto.organizacion.tipo` vale `institucion`. Las rutas de detalle resuelven la organización desde el objeto. Nunca se cruzan organizaciones: un financiador y una institución con el mismo id son organizaciones distintas.
  - `usuarios/` lista los miembros activos de la institución con su nivel de ticketera (`admin`, `operador`, `auditor`) en `rol`.
  - Los adjuntos de la institución se guardan bajo `uploads/ticketera/institucion-<id>/`.
  - La alerta de ticket sin tomar también corre para instituciones; sin coordinador avisa a los `admin` de la institución; el enlace es `/mesa-de-entradas/<id>?institucion=<id>`.
- S3 (issue, literal). “Sección «Mesa de entradas» en el portal de la institución, reutilizando las pantallas existentes.”
  - Rutas `/mesa-de-entradas` y `/mesa-de-entradas/:ticket`, ítem «Mesa de entradas» en OPERACIÓN del menú lateral, visible para todo miembro de la institución actual. Mismas pantallas (Mis tickets, Bandeja, Configuración, Nuevo ticket, Detalle) parametrizadas por organización `{tipo, id}`.
- S4 (issue, literal). “Catálogo inicial propio de la institución (áreas y motivos): hay que definirlo; el del financiador no aplica tal cual.”
  - Decisión (tentativa, editable desde Configuración sin deploy): áreas Mesa de entradas, Administración, Facturación, Compras, Farmacia, Mantenimiento, Recursos humanos, Informática y Soporte PLEXO; motivos en `catalogo.py` (`MOTIVOS_INSTITUCION`).
- S5 (issue, literal). “Relación con `instituciones.Area`: decidir si las áreas de la ticketera se vinculan con las áreas existentes de la institución o siguen separadas.”
  - Decisión: siguen separadas. `instituciones.Area` ordena el trabajo asistencial y el alcance clínico de la membresía; mezclarla daría acceso a tickets a quien tenga el área clínica y acoplaría la configuración de la mesa de entradas a la estructura asistencial. Se puede vincular después sin migrar tickets.
- S6 (fuera de alcance, literal). “Tickets entre organizaciones (de una institución a un financiador o al revés).” y “Portal del paciente (#358).”
- S7 (repositorio). Sin regresión para el financiador: la suite `apps.ticketera`, la matriz de permisos y OpenAPI (`spectacular --fail-on-warn`) siguen verdes; `makemigrations --check` limpio. Documentación en `docs/funcionalidades/ticketera/README.md`.

## Tasks

| ID | Specs | Ruta | Estado | Evidencia |
|---|---|---|---|---|
| T1 backend | S1, S2, S4, S5, S7 | inline (coordinador, alto riesgo ítem 2: permisos) | hecho | `apps.ticketera` 296 OK (SQLite); matriz/admin/esquema 43 OK; mutaciones de `es_duena` y del mapa de roles detectadas |
| T2 frontend | S3 | delegado (writer sonnet, paralelo con T1: superficie disjunta) | hecho | node --test 55/55, build, auditar; recorrido real en Orca (capturas) |
| T3 docs + verificación + PR | S7 | inline | en curso | |

## Log

- L1 (18/12/2026, usuario, literal). “/issue-solver I-CORE-TEC/plexo#367”.
- L2. Hechos: el modelo ya tiene `financiador` XOR `institucion` (`DeOrganizacion`) y únicos por dueño; `Membresia` admite varios roles por institución (`unique_together` usuario, institución, rol); `admin_alcance.py` ya mapea los modelos de la ticketera a `institucion`; la descarga clínica rechaza `uploads/ticketera/...` porque el segundo segmento no es numérico. RDD apagado (global).
- L3. Las decisiones S1, S4 y S5 son valores por defecto reversibles tomados por el agente; se informan en el PR y en el issue para validar con el PM.
- L4. Backend inline (permisos = ítem 2): `organizacion.py` concentra lo que cambia entre financiador e institución; `permisos`, `motor`, `catalogo`, `views`, `alertas` y `adjuntos` trabajan con `Organizacion`. Migración `0005_bandeja_institucion` (solo índice). El test de mensajes de `ParametroFinanciadorTests` se actualizó al contrato nuevo (S2). TDD parcial: el código del backend se escribió antes que `test_institucion.py`; se compensó con pruebas de mutación (aislamiento por tipo y mapa de roles), que fallan con la mutación y pasan con el código.
- L5. Frontend delegado (writer sonnet): `organizacion = {tipo, id}` en API y pantallas; `MesaEntradasInstitucion.jsx`; rutas y menú. En la revisión: `App.jsx` había perdido CRLF (restaurado) y en el navegador faltaban margen de página y título de la barra (corregidos inline).
- L6. Recorrido real (Postgres + runserver + Vite, datos sintéticos `seed_guardia`/`seed_roles`): admin del hospital ve el catálogo del hospital y agrega integrante con teclado; médico solo ve «Mis tickets» y motivos de personal interno, crea T-00001; enfermera lo ve en la bandeja y lo toma; vista móvil de bandeja y detalle; financiador con el mismo id (1) ve su bandeja vacía. Recursos temporales cerrados.
