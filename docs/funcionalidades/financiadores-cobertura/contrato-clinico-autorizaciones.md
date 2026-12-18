# Contrato clínico de las autorizaciones (#215)

Issue: #215. Fuente: la configuración y el comportamiento vigentes del circuito de
autorizaciones (`backend/apps/financiadores/autorizaciones.py`, `esperas.py`,
`uso_autorizaciones.py`, `prescripciones_autorizacion.py`).

## Decisión interna en nombre de OSTEL

Fecha: 03/12/2026. Regla aplicada: **«Aceptación interna alcanza»**.

OSTEL no entregó su contrato clínico. En su nombre, el equipo interno adopta como
contrato clínico **el circuito de autorizaciones tal como hoy funciona**. No se
infiere ningún criterio médico que no esté configurado. Esta decisión **no es una
aceptación de OSTEL** ni un dictamen médico; se revisa si OSTEL aporta criterios.

1. **Catálogo PMO:** no se aplica ninguno y no se infiere nada. Las reglas de
   cobertura (`ReglaCobertura`) son reglas técnicas, no PMO homologado.
2. **Prescripción:** sigue siendo opcional según la política actual.
3. **Vigencia, renovación y cantidades:** son las que el auditor del financiador
   carga al aprobar (`cantidad_aprobada`, `vigencia_desde`, `vigencia_hasta`).
4. **Observación y reenvío:** una corrección sólo se hace reenviando con una nueva
   revisión; no hay reemplazo ni borrado implícito de adjuntos.
5. **Autorización no es atención, factura ni pago.**

## Matriz regla → configuración o brecha → caso esperado → evidencia

Los tests están en `backend/apps/financiadores/`. `AutorizacionApiTests` es la clase
de `test_autorizaciones.py`; `EsperasAutorizacionTests`, la de `test_esperas.py`;
`UsoAutorizacionTests`, la de `test_uso_autorizaciones.py`.

| Regla | Configuración o brecha | Caso esperado | Evidencia |
|---|---|---|---|
| Catálogo PMO | Nomenclador importable con vista previa y equivalencias (#385, [`parametros-auditoria.md`](parametros-auditoria.md)); la regla marca `requiere_autorizacion`, `sin_dictamen` y `area_dictamen`. Correspondencia PMO clínica: **brecha** | La regla pide autorización; no se deduce necesidad clínica | `test_auditoria_parametros.py::NomencladorTests`, `ReglaDictamenTests`. Regla técnica: `AutorizacionApiTests.test_no_solicita_sin_regla_configurada_o_con_cantidad_invalida` |
| Prescripción opcional | La solicitud no exige archivo; si el hospital lo presenta queda protegido | Se puede solicitar y aprobar sin prescripción | `AutorizacionApiTests.test_crear_observar_reenviar_aprobar_conserva_paso_y_no_emite_cargos`; con prescripción: `test_prescripciones_autorizacion.py::PrescripcionAutorizacionTests.test_observacion_reenvio_y_aprobacion_conservan_prescripcion_y_plazo` |
| Vigencia, renovación y cantidades cargadas por el auditor | Se cargan al aprobar; cantidad entre 1 y la solicitada, vigencia no vencida, evidencia obligatoria. Sin fechas, rige el parámetro del financiador desde la solicitud (#385, R15) | Un dato inválido se rechaza sin tocar la solicitud; una aprobación con vigencia futura no habilita antes de tiempo | `AutorizacionApiTests.test_validacion_cantidad_vigencia_y_evidencia_no_modifica_solicitud`; `EsperasAutorizacionTests.test_aprobacion_con_vigencia_futura_no_habilita_antes_de_tiempo`; parámetro: `VigenciaAutorizacionTests.test_cambiar_la_vigencia_a_45_dias_afecta_solo_las_nuevas`. Renovación como acción propia: **brecha** (hoy es una solicitud nueva enlazada: `AutorizacionApiTests.test_nueva_solicitud_enlaza_ultima_terminal_sin_reabrir_ni_duplicar`) |
| Observación y reenvío con nueva revisión; sin reemplazo ni borrado de adjuntos | Cada decisión incrementa la revisión; el reintento con la misma clave no duplica ni reemplaza el archivo | Observada, reenviada y aprobada conserva el historial; un adjunto distinto con la misma clave se rechaza | `AutorizacionApiTests.test_crear_observar_reenviar_aprobar_conserva_paso_y_no_emite_cargos`; `AutorizacionApiTests.test_revision_vieja_y_terminal_no_se_reabren`; `test_prescripciones_autorizacion.py::PrescripcionAutorizacionTests.test_reintento_mismos_bytes_y_clave_no_duplica_y_no_reemplaza` |
| Urgentes no se frenan | La espera sólo rige en atención programada y normal | Guardia, circuito no definido y urgencia avanzan; subir a urgente no salta la salida con motivo | `EsperasAutorizacionTests.test_guardia_no_definido_y_urgente_original_no_esperan`; `EsperasAutorizacionTests.test_subir_a_urgente_no_completa_ni_salta_salida_con_motivo` |
| Rechazo y vencimiento | El plazo del convenio vence la solicitud; rechazada o vencida no libera el paso | La espera se conserva; una aprobada vencida no se usa; el rechazo no pasa deuda al paciente | `EsperasAutorizacionTests.test_observada_rechazada_y_vencida_conservan_espera`; `EsperasAutorizacionTests.test_fallo_notificacion_no_revierte_decision_y_aprobada_vencida_no_se_usa`; `UsoAutorizacionTests.test_rechazo_conserva_importes_y_no_transfiere_deuda_al_paciente` |
| Uso parcial | El cupo autorizado se compromete por reserva y se consume al realizar | Aprobadas 3, comprometida 1, disponibles 2; liberar restituye sólo lo autorizado | `UsoAutorizacionTests.test_aprobacion_no_gasta_cupo_ni_crea_hecho_y_uso_tiene_traza_por_reserva`; `UsoAutorizacionTests.test_liberar_requiere_no_realizada_y_restituye_solo_cantidad_autorizada` |
| Autorización ≠ atención, factura ni pago | Aprobar no registra la atención ni emite cargos | El caso no avanza ni se crean hechos u obligaciones | `EsperasAutorizacionTests.test_programado_solicita_y_aprueba_sin_realizar_ni_mover_nodo`; `UsoAutorizacionTests.test_realizar_sin_aprobar_conserva_copago_aceptado_y_pendiente_del_pagador`. Traza sin importes (#15): `test_traza_sin_importes.py` |

Pruebas de interfaz relacionadas, en `frontend/e2e/autorizaciones-ui.spec.js`:
«aprobar exige evidencia, conserva clave al reintentar y no realiza la prestación»,
«observación se responde en el ámbito del hospital sin conceder aprobación» y
«levantar espera exige permiso explícito y motivo sin avanzar clínicamente».

## Brechas abiertas

- Correspondencia PMO y criterios clínicos automáticos: no existen; esperan a OSTEL. El catálogo del Nomenclador ya se importa (#385).
- Renovación como acción propia: hoy es una solicitud nueva enlazada.
- Reemplazo o corrección de adjuntos: no existe; sólo reenvío con nueva revisión.
