# Internaciones y auditoría de terreno

La ficha vincula el ingreso y las prórrogas con solicitudes del circuito existente. El informe tiene dos vistas: la ficha médica y la consulta administrativa de Liquidaciones.

| Área | Acción |
| --- | --- |
| Auditoría Administrativa | En **Autorizaciones → Internaciones**, registra el ingreso, vincula solicitudes de prórroga y registra el alta. Para escribir necesita permiso de resolver. |
| Auditoría Médica | Marca que requiere auditoría de terreno. En **Pendientes de auditoría de terreno**, carga fecha, observaciones y días reconocidos. Se registra el usuario que guarda el informe. La ficha queda fuera de la bandeja pendiente. |
| Liquidaciones | En **Autorizaciones emitidas → Informes de auditoría de terreno**, consulta la existencia del informe, fecha, auditor y días reconocidos. El acceso de lectura es el de Autorizaciones emitidas dentro del mismo financiador. |

## Datos y límites

- El prestador y el afiliado provienen de la solicitud de ingreso. La ficha calcula la edad a la fecha de ingreso, si el padrón tiene fecha de nacimiento. La solicitud de prórroga debe corresponder al mismo financiador, afiliado e institución.
- Un ingreso digital reutiliza una solicitud de internación de Mesa de Entradas y su rechazo conformado si lo tiene. En una internación manual capitada se puede adjuntar la constancia desde la ficha; el archivo se guarda en el almacenamiento privado de prescripciones. Registrar la constancia en la ficha no modifica por sí solo la regla de Gerencia ni aprueba una autorización.
- La proyección de Liquidaciones no consulta ni serializa las observaciones. La lectura clínica exige Auditoría Médica explícita y se audita; tener otras designaciones no la sustituye.
- El alta no reemplaza el cierre de la autorización ni significa que exista factura o pago. No hay ingestión electrónica directa desde prestadores.

## Verificación y reversión

Ejecutar con configuración de prueba aislada:

```sh
python manage.py test apps.financiadores.test_internaciones --settings=config.settings_financiadores_test
```

Recorrido sintético: registrar ingreso, marcar auditoría, revisar pendientes, cargar informe y verificar que ya no esté pendiente. Entrar con una cuenta de solo lectura del mismo financiador y comprobar que ve los días reconocidos pero no las observaciones. Probar también una cuenta de otro financiador y la carga y descarga privada de la constancia manual.

Las migraciones crean tablas. Para retirar temporalmente la funcionalidad, revertir las rutas y los controles de interfaz sin borrar tablas ni adjuntos; no ejecutar una reversión destructiva de migraciones sobre fichas ya registradas.
