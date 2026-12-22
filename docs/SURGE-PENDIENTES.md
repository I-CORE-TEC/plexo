# SURGE · Pendientes para cerrar la épica

Estado al 22 de diciembre de 2026. El circuito local incluido en la
[épica #403] cubre configuración, presentación del afiliado, auditoría,
observaciones, apelaciones, expedientes vinculados y alertas. La
implementación está en la rama local `docs/issue-404-surge-estados`,
con base en `qa`. La implementación del circuito local se presenta para revisión en QA.
Las definiciones externas quedan abiertas en sus issues.

## Lo que falta confirmar con Belén y OSTEL

| Issue | Pendiente | Criterio para cerrar |
| --- | --- | --- |
| [#404], [#411], [#415] | Confirmar el estado de una autorización parcial y qué ocurre si vence el plazo para responder una observación, confirmar o apelar. | Registrar la decisión de OSTEL, actualizar las transiciones y verificar los casos afectados. El comportamiento local conserva el estado cuando vence el plazo y usa **Esperando confirmación** para una autorización parcial. |
| [#404], [#405], [#410] | Confirmar las prestaciones iniciales, los plazos y cuántas apelaciones corresponden por ítem. | Cargar y probar el catálogo y los valores aprobados para OSTEL. Los valores usados en pruebas son sintéticos. |
| [#404], [#413], [#416] | Confirmar si el límite por RNP o CUD aplica a todas las prestaciones o solo a discapacidad. | Ajustar y probar la vigencia y las alertas según la definición de OSTEL. El comportamiento local toma el fin del año y el vencimiento más próximo de los certificados presentados. |
| [#411], [#412] | Acordar el contenido del correo de autorización parcial. | Alinear ambos criterios y comprobar el mensaje. El correo local muestra el estado y un enlace al expediente. El afiliado ve las cantidades autorizadas al abrirlo. |

Los supuestos y el [diagrama de estados](SURGE-MAQUINA-DE-ESTADOS.md)
quedan disponibles para la revisión funcional.

## Lo que falta confirmar con la Superintendencia

| Issue | Pendiente | Criterio para cerrar |
| --- | --- | --- |
| [#417] | OSTEL debe cursar la consulta y solicitar el acceso. Confirmar formato, canal habilitado, requisitos de firma, acuses y ambiente de pruebas. | Documentar la respuesta oficial y el acceso solicitado. El [relevamiento y borrador de consulta](SURGE-INTEGRACION-SUPERINTENDENCIA.md) ya están listos. |
| [#418] | Completar la presentación desde el legajo existente, registrar el resultado, corregir y reenviar rechazos, y seguir expediente y pago por GDE. | Verificar en el canal autorizado una presentación, una respuesta y una corrección con reenvío. |
| [#412], [#418] | Completar el recupero mensual de crónicos y validar la relación con el empadronamiento aprobado. | Verificar empadronamiento, carga de un reintegro mensual y renovación. El vínculo local con un empadronamiento aprobado y la tarea de aviso de vencimiento ya están implementados. |

## Verificación y publicación en QA

- [ ] Ejecutar un recorrido de navegador sobre la revisión final, que
  incluya sesiones extra, renovación de un certificado y vinculación
  del empadronamiento.
- [ ] Confirmar la configuración de OSTEL en QA y programar
  `avisar_renovaciones_surge` en el planificador de ese entorno.
- [ ] Abrir el PR hacia `qa`, verificar los controles de GitHub y
  realizar el merge del alcance local cuando terminen las verificaciones de QA. Mantener abiertos los issues de integración hasta contar con la respuesta oficial.
- [ ] Enlazar desde el [#411] el
  [documento de estados](SURGE-MAQUINA-DE-ESTADOS.md) publicado.
- [ ] Registrar en la descripción del PR el alcance con respecto al
  Atlas F1/F4. El flujo nuevo conecta al afiliado con el financiador.

La última validación local pasó 34 pruebas de backend, 15 pruebas del
menú, 4 pruebas del Atlas, la compilación del frontend y la comprobación
de migraciones. Chrome verificó el recorrido principal y, en una
prueba posterior, parámetros, requisitos en borrador y selección de
tipo de trámite.

[épica #403]: https://github.com/I-CORE-TEC/plexo/issues/403
[#404]: https://github.com/I-CORE-TEC/plexo/issues/404
[#405]: https://github.com/I-CORE-TEC/plexo/issues/405
[#410]: https://github.com/I-CORE-TEC/plexo/issues/410
[#411]: https://github.com/I-CORE-TEC/plexo/issues/411
[#412]: https://github.com/I-CORE-TEC/plexo/issues/412
[#413]: https://github.com/I-CORE-TEC/plexo/issues/413
[#415]: https://github.com/I-CORE-TEC/plexo/issues/415
[#416]: https://github.com/I-CORE-TEC/plexo/issues/416
[#417]: https://github.com/I-CORE-TEC/plexo/issues/417
[#418]: https://github.com/I-CORE-TEC/plexo/issues/418
