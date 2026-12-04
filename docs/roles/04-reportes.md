# Rol: Reportes / solo lectura

> Pensado para consulta pasiva de indicadores agregados no nominales.
> **Hoy casi no tiene dónde usarse.**
> Técnicamente: membresía con rol `reportes`.

**Usuario de demo:** `reportes@salud.local` / `demo1234`

---

## 1. En una frase

Es el rol para que alguien de gestión sanitaria pueda mirar cómo va la red sin
acceder a datos de pacientes ni operar procesos.

## 2. Estado real

**La capacidad existe; las pantallas, no.** Entrar con este usuario muestra una
aplicación prácticamente vacía. No es un defecto de configuración: todavía no se
construyeron las pantallas de indicadores agregados que justifican el rol.

Conviene saberlo antes de mostrarlo en una demo.

## 3. Qué habilita hoy

- La capacidad `reportes`, que los recursos pueden exigir para una lectura agregada.
- Los turnos de su institución **sin datos del paciente** (#172, decisión del dueño:
  «Restringir a datos sin identificar al paciente»). `GET /api/turnos/`, su detalle,
  su CSV y las grillas `GET /api/agendas/{id}/dia/` y `/semana/` devuelven fecha,
  agenda, área, profesional, estado y modalidad, con `ciudadano`, `paciente`,
  `documento`, `caso`, `motivo`, `motivo_registro`, `observaciones` y `enlace`
  vacíos y `identifica_paciente: false`. No puede buscar ni filtrar turnos por
  paciente (`?search=`, `?ciudadano=`): esas filas no entran. Se evalúa por
  institución: con otro rol en la misma institución (o en otra, para los turnos de
  esa otra) ve el turno completo. La pantalla «Turnos» sigue sin aparecerle.
- Traslados, camas y estadías de cama de su institución **sin datos del paciente**
  (tramo 4b, AUD-039 P1, decisión del dueño: «Ocultar datos del paciente a
  reportes, como en turnos»). `GET /api/traslados/` y su detalle salen con
  `ciudadano`, `ciudadano_destino`, `paciente`, `documento`, `caso_origen` y
  `caso_destino` en `null`, `detalle` y `respuesta` vacíos e
  `identifica_paciente: false`; buscar por paciente (`?search=`) no devuelve
  esas filas. `GET /api/camas/` (y su CSV) sale con `paciente`, `caso` y `caso_id`
  en `null` y `motivo` vacío; `GET /api/estadias-cama/` con `caso` en `null` (el
  parámetro `?caso=` no filtra: no sirve para sondear casos). Se ve el estado, la
  ocupación, los lados del traslado y los tiempos. Un traslado se ve completo si
  en alguno de sus dos lados tiene otro rol.
- Los tableros de la institución y del área (`/api/instituciones/{id}/tablero/`,
  `/api/areas/{id}/tablero/`) cuentan las demoras y los casos activos sin
  identificarlos: `top_demoras[].paciente` y `.caso_id`, y `casos[].paciente` e
  `.id`, en `null`, con `identifica_paciente: false`. El Dashboard muestra
  «Paciente no visible» y esas filas no se abren.
- La cola (`/api/items-fila/`) y los movimientos de farmacia
  (`/api/movimientos-stock/`, también en CSV) salen con `persona`/`paciente` y
  `caso` en `null` (y el `motivo` de un consumo vacío); filtrar por `?caso=` o
  buscar no devuelve filas de esa institución, y `trazar-lote` cuenta los
  consumos sin nombrar al paciente. Una barrida de todas las rutas GET de la API
  lo fija en `test_reportes_sin_paciente_tramo4b`.
- Nada más. No ve Estructura, Administración, Flujos, Casos, Padrón, Historia
  clínica, Internación, Farmacia, Red ni el Registro de accesos.

## 4. Permisos

| Acción | Reportes |
|---|---|
| Consultar reportes agregados no nominales, cuando existan | ✅ |
| Leer turnos de su institución sin datos del paciente (API) | ✅ |
| Leer traslados, camas y estadías sin datos del paciente (API) | ✅ |
| Leer el padrón de usuarios (`/api/usuarios/`): solo su propia ficha | ✅ |
| Leer `/api/estado/` (procesos periódicos) | ❌ |
| Operar casos, turnos, filas, internación, farmacia, red | ❌ |
| Ver historia clínica o padrón | ❌ |
| Auditar accesos clínicos | ❌ |
| Administrar instituciones, usuarios o estructura | ❌ |

Capacidad exacta: sólo `reportes`.

## 5. La regla que hay que respetar al construirle pantallas

**Un reporte que muestre pacientes, historia o profesionales identificables necesita
una capacidad más específica.** `reportes` habilita agregados, no datos nominales.
Si una pantalla futura necesita mostrar nombres, no alcanza con este rol.

## 6. Qué falta

- Pantallas de indicadores por establecimiento, región sanitaria y provincia.
- Definir qué indicadores exige el reporte estatal.

Está listado como pendiente en [`ESTADO-DEL-PROYECTO.md`](../ESTADO-DEL-PROYECTO.md) §5.
