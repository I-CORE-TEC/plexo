# Datos legacy y despliegue rolling antes de un deploy (#172, AUD-035)

Dos controles de **solo lectura** para correr antes de migrar un entorno con datos existentes:

1. `diagnosticar_datos_legacy`: datos que las invariantes nuevas rechazarían.
2. Compatibilidad rolling de migraciones: qué migraciones pendientes rompen al código de la versión anterior.

Ninguno modifica datos. Nada de esto reemplaza el ensayo sobre una copia del entorno real.

## Cómo correrlo (operador)

Con la **imagen nueva** apuntando a la base que se va a migrar, **antes** de `migrate`
(con `EJECUTAR_MIGRACIONES=0` para que el entrypoint no migre):

```bash
python manage.py diagnosticar_datos_legacy --rolling            # texto
python manage.py diagnosticar_datos_legacy --rolling --json     # automatizable
python manage.py diagnosticar_datos_legacy --muestra 50         # más ids de ejemplo
```

- Código de salida **0**: sin hallazgos bloqueantes. Distinto de 0: hay hallazgos; no se tocó nada.
- Imprime conteos e identificadores, nunca contenido clínico ni rutas de archivos.
- Si el esquema aún no tiene una tabla o columna necesaria, esa revisión sale como `[OMITIDO]` (esquema sin migrar); no falla.

### Qué informa

| Hallazgo | Origen | Qué hacer |
| --- | --- | --- |
| `duplicados_<modelo>_<restricción>` | Filas que violarían un `UniqueConstraint`/`unique_together` ya declarado y aún no creado en la base (p. ej. stock sin lote, AUD-013) | Resolver a mano con autorización; la migración 0004 de farmacia se detiene sin tocar stock si hay duplicados |
| `estudios_sin_dueno`, `archivos_sin_dueno` | Adjuntos de estudio sin paciente/recurso autoritativo (AUD-050) | Revisión manual; no se infiere dueño por nombre. El portal no los publica |
| `historias_con_sello_roto` | Entradas firmadas cuyo sello no verifica (integridad de historia) | Investigar antes de migrar; no se resella |
| `formularios_congelados_sin_marca` (AVISO) | Formularios publicados o con valores sin marca `congelado_at` (AUD-011/012) | Informativo: se marcan al primer uso y desde entonces rechazan edición directa |
| `migraciones_pendientes_no_aditivas` (con `--rolling`) | Migraciones pendientes que quitan/renombran o agregan columnas NOT NULL sin `db_default` | Ver abajo |

El orden de locks (AUD-012) y la edición/publicación (AUD-011) son reglas de código, no de datos: no tienen diagnóstico de filas.

## Garantía de solo lectura

`apps/auditoria/diagnostico_legacy.py::solo_lectura` abre una transacción `READ ONLY` en PostgreSQL
(cuando no hay otra abierta) y, además, instala un guardia que rechaza toda sentencia que no sea lectura
(`EscrituraProhibida`). Probado en `test_solo_lectura_aud035.py` y `test_diagnostico_legacy_aud035.py`.

## Compatibilidad rolling

Durante el deploy el código viejo sigue escribiendo contra el esquema nuevo. Una migración es segura si es
aditiva. `apps/auditoria/migraciones_rolling.py` marca: `RemoveField`, `DeleteModel`, `RenameField`,
`RenameModel`, `AddField` NOT NULL sin `db_default`, `AlterField` a NOT NULL sin `db_default` y `RunSQL` con
`DROP`/`RENAME`/`ALTER ... TYPE`.

- El árbol actual tiene una **línea base** de migraciones ya desplegadas con estas operaciones (`LINEA_BASE`).
  Una prueba falla si una migración **nueva** introduce una operación no aditiva: hay que hacerla en dos
  releases (expand/contract) o justificar la excepción en el PR.
- **No detecta** (revisión manual): constraints/índices únicos nuevos que el código viejo pueda violar,
  `RunPython` con efectos sobre datos y bloqueos largos de tabla.

## Ensayo con volumen en PostgreSQL (procedimiento)

Siempre sobre una base descartable, nunca una real:

1. `docker compose -p ens -f docker-compose.yml up -d db`.
2. Migrar y sembrar la demo: `migrate`, y `SEED_DEMO=True python manage.py seed_entorno_demo`.
3. `diagnosticar_datos_legacy --rolling`: debe salir 0.
4. Simular esquema viejo: `migrate farmacia 0003`, e insertar por SQL dos filas de `farmacia_existencia` con el
   mismo depósito/insumo y `lote_id` NULL (dato sintético).
5. `diagnosticar_datos_legacy`: debe salir distinto de 0 e informar el duplicado.
6. `migrate farmacia`: debe detenerse con «AUD-013: existen existencias duplicadas», sin modificar stock.
7. Limpiar: `docker compose -p ens -f docker-compose.yml down -v --remove-orphans`.

Corrida del 2026-12-03 (PostgreSQL 16 en Docker, demo `seed_entorno_demo --dias 60 --casos 200`, base descartable):
- paso 3: «Sin hallazgos», salida 0;
- paso 5: `[HALLAZGO] Filas duplicadas que violan farmacia_existencia_unica_sin_lote: 1` (`deposito_id=1,insumo_id=1 filas=2`), salida 1;
- paso 6: `RuntimeError: AUD-013: existen existencias duplicadas. Migración detenida sin modificar stock`.

Límite: la demo no contiene datos legacy reales de ninguna institución; el ensayo con una copia del entorno
real sigue siendo responsabilidad del operador y de la decisión de infraestructura (#188).
