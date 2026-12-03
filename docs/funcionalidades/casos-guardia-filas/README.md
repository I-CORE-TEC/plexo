# Casos, guardia y filas

## Proposito

Gestionar la atencion de pacientes como casos trazables. El caso concentra estado, prioridad, nodo actual, area, asignacion, valores completados, fila, llamados, eventos y relacion con historia clinica.

## Actores

- Administrativo de admision.
- Enfermeria.
- Medico.
- Jefe de area.
- Paciente visible en pantalla publica de llamado.

## Alcance implementado

- Creacion e inicio de caso.
- Toma de caso por usuario habilitado.
- Llamado, rellamado, devolucion a cola y ausente.
- Avance por motor de flujo.
- Reasignacion, priorizacion y cancelacion por supervisor.
- Registro de eventos del caso.
- Filas con orden, urgencia, box, llamados y ausencias.
- Pantalla publica por token.

## Estados principales

- `recibido`
- `en_evaluacion`
- `en_espera`
- `derivado`
- `atendido`
- `cerrado`
- `cancelado`

## Reglas de negocio

- El caso debe asegurar historia clinica al crearse.
- Tomar, llamar, rellamar, devolver, marcar ausente y avanzar respetan grupos responsables del paso.
- Priorizar como urgente tambien impacta la fila si el caso esta esperando.
- Cancelar caso es accion de supervision del area.
- Llamar ocupa box; ausente libera box.
- Orden manual de la fila (#272): es UNO SOLO por area y cruza los nodos. «Adelantar un lugar» usa la posicion dentro de la lista del area que muestra la pantalla (los que esperan, sin box, ordenados por urgencia y luego orden manual) y renumera `orden` 0..n en toda el area; asi el orden de cada nodo (por ejemplo «Mi trabajo») es la subsecuencia del orden del area. Si el flujo no tiene area, la fila es la del nodo. Los urgentes siguen yendo primero.
- Quien llega a la fila (o reaparece tras ser dado por ausente) queda al final del orden del AREA, no solo de su nodo.
- Mover a la posicion en la que ya esta no cambia nada: no renumera, no registra el evento «Cambio de lugar en la cola» y la API responde `movido: false`; la pantalla avisa «El orden no cambio» en vez de «se adelanto un lugar».
- Concurrencia: mover y encolar toman primero el candado de la fila del Area y despues las filas de items, siempre en ese orden. Dos «Adelantar» simultaneos en la misma area, o un «Adelantar» y una llegada, se serializan y dejan siempre una secuencia 0..n-1 sin repetidos ni deadlock (cubierto por `apps/casos/test_fila_area.py`, sobre PostgreSQL).
- La linea de tiempo del caso es evidencia funcional y clinica.

## Pantallas y rutas

- `/bandeja`
- `/filas`
- `/puesto/:id`
- `/casos`
- `/casos/:id`
- `/pantalla/:token`

## Entidades y endpoints

- `casos`, `valores-campo`, `items-fila`, `eventos-caso`
- Acciones funcionales: `tomar`, `llamar`, `rellamar`, `devolver`, `ausente`, `asignar`, `priorizar`, `cancelar`, `iniciar`, `avanzar`, `eventos`.

## Integraciones

- Flujos: define el paso actual y acciones.
- Estructura: area, grupos y boxes.
- Registros clinicos: historia, estudios y recetas.
- Internacion: asignacion y egreso de cama.
- Farmacia: consumo imputado a caso.
- Red: solicitud de traslado.

## Referencias

- `docs/ESCENARIO-GUARDIA.md`
- `docs/NOTIFICACIONES.md`
- `diseño/docs/captures-manual/`

## Puntos a validar

- Indicadores minimos para guardia: espera por prioridad, ausentismo, tiempos por nodo y saturacion por area.
- Politica de reapertura de casos cerrados si el circuito asistencial lo requiere.
