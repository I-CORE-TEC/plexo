Objective: apply the product owner decisions for tramo 1 (#185, #272, #14) on top of the OSTEL circuit.
Branch: juanikitro/t1-ostel (from origin/main 941afaa). Delivery: PR(s) to main, merge, promote main -> qa.
Test runner: Django `manage.py test` on PostgreSQL (Docker stack `salud-t1ostel`), Playwright 1.62.1 in container.

## Specs

- S1 (#185) Patient portal: "Autorizaciones y copago". The portal "Mi cobertura" (backend/apps/portal, frontend /mi/cobertura) shows only financiador, plan, number, state. Show the patient's own authorizations (state, prestación, vigencia, resolution reason if rejected) and copagos (reserved/accepted amounts), only their own data, no clinical detail beyond what the portal already exposes; reuse existing financiadores services/serializers.
- S2 (#185) "Cambiar a 409 Conflict": OSTEL padrón row correction with a stale revision returns 400 "La fila cambió o ya fue aplicada. Recargá el lote." -> 409. Sibling stale-revision checks in the same OSTEL import/authorization flows ("La solicitud cambió…") become 409 too; frontend handling and tests updated.
- S3 (#185) "Agregar ese escenario al seed y validarlo": the OSTEL demo seed gets a finalized affiliate with a plan and a valid reingreso file (FECING after the baja, not future); the reingreso is validated through the UI.
- S4 (#272) "El orden manual puede cruzar nodos del área (una sola fila)": «Adelantar un lugar» in Filas uses one area-wide manual order. Toast/history only report a change when the order changed. Concurrency-aware (risk item 4).
- S5 (#14) "Reescribirlos según el modelo actual (afiliación por caso)": rewrite acceptance criteria 3-5 of #14 for the current model (Afiliado per financiador + VinculoCiudadano, AfiliacionCaso chosen per case at admission, legado.py read-only diagnosis), then validate them as a real user; a failing criterion is fixed test-first.
- Context: "Aceptación interna alcanza: pasar a Done tras QA" — "OSTEL no esta dando mucha respuesta, asi que tenemos que empezar a pensar nosotros como si fuesemos ostel y resolver para no quedarnos trabados". Recorded in #185.

## Tasks

- T1 S2+S3 — delegated writer A; finished by planner after host restart — done (UI: 409 + reload, reingreso applied)
- T2 S1 — delegated writer B — done (RED 8/10 -> GREEN; UI validated)
- T3 S4 — delegated writer C + independent verifier; deadlock blocker fixed inline by planner — done
- T4 S5 — planner inline: #14 body rewritten; criterion 3 failed (selection motivo overwritten by 'vigente') -> fixed test-first in cobertura.py — done
- T5 real-user validation, screenshots, delivery, issue comments — planner — pending

## Log

- L1 (2026-12-02) Request: tramo 1 product owner decisions S1-S5 as listed above (verbatim answers quoted in Specs).
- L2 Docker Desktop bind mounts fail on this host ("mkdir /run/desktop/mnt/host/c/Users/Juanito/Repos: file exists"); the stack receives sources through `docker exec … tar` sync instead.
- L3 Route: three disjoint units (A, B, C) each several files and >100 lines -> parallel writers (Writer trigger a).
- L4 S4 verifier: deadlock avanzar (Caso->Area) vs mover_en_fila (Area->Caso). RED 'deadlock detected' in test_fila_area.AvanzarYAdelantarMismoCasoTests; fix: mover_en_fila locks Caso first. GREEN 12 tests; apps.casos/instituciones/agenda/flujos 652 OK.
- L5 S5 real-user validation found seleccionar_afiliacion shadowing `motivo` with tiene_cobertura()'s state; RED test_la_seleccion_entre_dos_afiliaciones_conserva_el_motivo_escrito, GREEN test_cobertura+test_clinica 91 OK.
- L6 Playwright (container): financiadores-ui autorizaciones+financiadores specs 103 passed; portal config 60 passed; npm run build OK.
