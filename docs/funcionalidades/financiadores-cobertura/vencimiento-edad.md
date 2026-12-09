# Vencimiento por edad del padrón

## Qué hace
Muestra «Próximo a vencer por edad» o «Vencido por edad» en el listado y en la ficha del padrón. **No da de baja sola**: la baja sigue saliendo del archivo del financiador. No escribe nada ni crea eventos.

## Por qué
OSTEL (04/12/2026): el parentesco define cuántos años dura la cobertura (`PARIENTE.VENCE`: 21 años, motivo 06; 26 si estudia, motivo 16). Issue #320, spec S5.

## Cómo funciona
- `backend/apps/financiadores/vencimiento_edad.py`: `vencimiento = fecha_nacimiento + VENCE años`.
  - `vencido`: hoy ≥ vencimiento. `proximo`: faltan 60 días o menos. `vigente`: el resto.
  - `sin_dato`: sin fecha de nacimiento, sin CODPAR o sin `VENCE` numérico en la fila PARIENTE.
  - Un 29 de febrero vence el 28 de febrero en años no bisiestos.
- El CODPAR sale de `SaludPadron.codpar_ostel`; `VENCE` y `MOTIVO` de `CodigoFinanciador(tabla="parentescos")`.
- El campo `vencimiento_edad` (`estado`, `vence`, `edad_limite`, `motivo`) viaja en `AfiliadoSerializer`: listado y ficha. Sin designación de acceso al bloque salud (`puede_padron_protegido(..., "salud")`, sin request incluido) el campo viaja reducido a `estado` y `vence`, porque `edad_limite` y `motivo` salen del bloque protegido. El listado carga los parentescos una vez por página y trae `salud_padron` con `select_related`.
- Frontend: `vencimientoEdad.js` arma el aviso; se ve como insignia junto al nombre en el listado y como aviso en la ficha. Siempre con texto, no sólo color. No es una columna del catálogo: no se ordena, filtra ni exporta.

## Verificación
`test_vencimiento_edad.py` (cálculo, API de listado y ficha, sin baja automática, consultas acotadas) y `vencimientoEdad.test.mjs`.

## Límites (supuestos A3 y A4)
- «Estudia» es el CODPAR cuya fila PARIENTE trae VENCE 26 / MOTIVO 16; no hay un indicador aparte de estudiante.
- «Próximo» = 60 días; es un supuesto, no una regla de OSTEL.
- Sin diccionario cargado o sin CODPAR, no hay veredicto.
- No se exporta a XLSX ni se puede filtrar por este estado.

## Vencimiento por cambio de titular
Caso puntual (S6, supuesto A6): cuando la ficha cambia el titular de una persona que ya tenía otro, `Afiliado.vence_cambio_titular` queda en hoy + 3 meses para el grupo familiar nuevo. Viaja de sólo lectura en `AfiliadoSerializer` (listado y ficha); ningún endpoint de edición lo acepta del cliente. El listado y la ficha muestran «Vence por cambio de titular: DD/MM/AAAA» o «Vencido por cambio de titular», con texto (no sólo color). Es un aviso: no da de baja la afiliación. Tests: `test_cambio_titular.py` y `vencimientoEdad.test.mjs`.
