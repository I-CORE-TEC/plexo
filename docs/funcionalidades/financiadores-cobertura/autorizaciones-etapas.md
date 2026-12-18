# Autorizaciones: etapas y circuito entre áreas (#383)

Cada solicitud de autorización muestra en qué área está (`etapa`) y pasa entre Auditoría Administrativa, Médica, Odontológica, Servicio Social y Gerencia. Auditoría Administrativa la deriva y la cierra. La aprobación (estado `aprobada`) ocurre **sólo al cerrar**, nunca al dictaminar. Los estados existentes no cambian: la etapa dice dónde está y el estado dice cómo terminó.

Base funcional: documento v2 de la épica #382 (F2, P1, R9–R14, R19, R22, D12).

## Recorrido típico

1. La solicitud nace en **Auditoría Administrativa** (`etapa=administrativa`) con plazo del área.
2. Administrativa **deriva** a un área (Médica, Odontológica, Servicio Social o Gerencia) con motivo.
3. El área profesional **dictamina**: autorizar (cantidad y vigencia), observar, rechazar con motivo de lista, derivar a Gerencia o, sólo Servicio Social, derivar a Integración.
4. Si hay derivación, **Gerencia** autoriza o rechaza con motivo.
5. Autorizar, rechazar o integración dejan la solicitud **«En cierre»** (`etapa=cierre`, estado `pendiente`).
6. Administrativa **cierra**: se aplica el último dictamen.

| Último dictamen | Resultado al cerrar |
|---|---|
| Autorizar | `aprobada`, con cantidad y vigencia del dictamen. `cierre=autorizada` o `autorizada_parcial` si la cantidad es menor a la pedida |
| Rechazar | `rechazada`, `cierre=rechazada` |
| Integración | `anulada`, `cierre=derivada_integracion` (texto «Derivada a Integración») |
| Anulación por quien pidió | `anulada`, etapa `cierre`, sin plazo, `cierre` vacío |

**Observada:** queda `observada` y recuerda el área en `etapa_observo`. Al reenviarse vuelve a esa misma área con plazo nuevo.

**Resolución en un paso** (`resolver`, el circuito anterior): sigue funcionando sólo mientras la solicitud está en `ingresada` o `administrativa` (R10: Administrativa resuelve sola lo que no requiere dictamen). Si la solicitud ya entró al circuito, responde 400 y `motivo_sin_acciones="en_circuito"`.

**Circuito en uso:** un financiador usa el circuito desde que designa al menos una persona activa en Auditoría Administrativa. Desde ese momento, la resolución en un paso exige esa designación (403 para el resto, `motivo_sin_acciones="sin_permiso"`). Los financiadores que no designan Administrativa conservan el comportamiento anterior.

## Permisos

| Acción | Requiere |
|---|---|
| Derivar, cerrar | `auditoria_administrativa` + `resuelve_autorizaciones` |
| Dictaminar | Designación del área actual (`auditoria_medica`, `auditoria_odontologica`, `auditoria_servicio_social`) + `resuelve_autorizaciones` |
| Resolver en un paso (circuito en uso) | `auditoria_administrativa` + `resuelve_autorizaciones` (salvo productos de Compras). El circuito está en uso cuando hay al menos una membresía activa de un usuario activo con Auditoría Administrativa. |
| Resolver Gerencia | `auditoria_gerencia` + `resuelve_autorizaciones`, y **no** ser quien derivó a Gerencia (`derivo_gerencia_por`) |
| Ver la bandeja de un área | Designación de esa área. Administrativa ve todas |
| Leer la prescripción (lectura clínica) | Médica, Odontológica o Servicio Social. Administrativa y Gerencia no la dan |

Las designaciones son por persona en `MembresiaFinanciador` y las otorga un administrador real del financiador desde el portal (usuarios). Plataforma no las recibe.

## Bandeja por área (P1)

`GET /api/autorizaciones-cobertura/?financiador=ID&area=<etapa>` lista las solicitudes abiertas del área. Orden: primero las que tienen alerta (amparo y urgencia), después por plazo del área. Filtros adicionales: `tipo=practica|medicamento|protesis|ortesis` y `mias=true` (solicitudes con algún evento del usuario). Cada fila trae `situacion`, `alerta` y `plazo_texto` como texto.

## Plazo de respuesta por área (D12)

Sale de `ParametrosAuditoria.plazo_respuesta_areas` (#385, pantalla «Parámetros de auditoría»). Si el financiador no lo guardó, rigen 2 días hábiles. Se cuentan días de lunes a viernes con `auditoria_parametros.sumar_dias_habiles`. Ingresada y En cierre no tienen parámetro propio y usan 2 días.

## Contrato para los tickets siguientes (#384–#391)

| Elemento | Uso previsto |
|---|---|
| `SolicitudAutorizacion.etapa` (`EtapaAutorizacion`) | `ingresada` queda reservada para Mesa de Entradas (#384). Usar `etapas.entrar_etapa(obj, etapa)` para mover la solicitud y recalcular el plazo |
| `etapa_desde`, `plazo_etapa`, `etapa_observo`, `derivo_gerencia_por`, `cierre` | Reportes de demora por área (#391), vencimientos (#390) |
| `DictamenAutorizacion` (append-only) | Prestador elegido y comprobante (#387), pase a Compras al cerrar (#389) |
| `EventoAutorizacion.etapa_anterior` / `etapa` | Historial por área (reportes #391) |
| `circuito_autorizaciones.derivar / dictaminar / resolver_gerencia / cerrar` | Servicios con revisión, clave de reintento y bloqueo. Endpoints `derivar/`, `dictaminar/`, `resolver-gerencia/`, `cerrar/` |
| `GET circuito/` | Áreas, bandejas visibles, motivos de rechazo y plazos para el usuario |
| `etapas.motivos_rechazo(financiador_id)` | Motivos de rechazo de `ParametrosAuditoria.motivos["rechazo"]` (#385). El dictamen guarda el texto elegido, así que editar la lista no cambia dictámenes anteriores |
| `permisos.puede_actuar_area` / `puede_ver_bandeja_area` | Reutilizar en las pantallas nuevas |

## Límites conocidos

- Medicamentos, prótesis y órtesis **no se autorizan por el circuito** todavía: el dictamen «autorizar» los rechaza con un mensaje claro. Siguen con la resolución en un paso hasta que #389 implemente el pase a Compras al cerrar.
- Medicamentos, prótesis y órtesis siguen aprobándose en un paso por quien tiene lectura clínica y resuelve autorizaciones, aunque el circuito esté en uso (excepción hasta #389).
- Los feriados no se descuentan del plazo del área.
- «Sólo mías» significa «en las que intervine». Todavía no existe la asignación nominal.
- El listado general (sin `area`) mantiene la visibilidad anterior para todo miembro del financiador. La separación por área aplica a las bandejas por área.

## Verificación

- `apps.financiadores.test_circuito_autorizaciones`: recorrido Administrativa → Médica → Gerencia → cierre con historial, dictamen sin aprobación, observada que vuelve al área, separación de funciones, bandejas separadas, orden y filtros, integración, rechazo con motivo de lista, permisos, reintento, plazo en días hábiles, lectura clínica y designaciones.
- Siguen pasando `test_autorizaciones`, `test_esperas`, `test_uso_autorizaciones`, `test_autorizaciones_bandeja`, `test_auditoria_medica` y `test_prescripciones_autorizacion`.

## Capturas

Recorrido con datos sintéticos, en `capturas/issue-383/`:

| Archivo | Qué muestra |
|---|---|
| `383-01-bandeja-medica-administrativa-desktop.png` | Bandeja de Auditoría Médica vista por Administrativa: la urgente primero y el resumen del área |
| `383-02-detalle-en-cierre-cerrar-desktop.png` | Formulario de cierre de una solicitud «En cierre» |
| `383-03-dictamen-medica-autorizar-desktop.png` | Dictamen «autorizar» de Auditoría Médica (antes de quitar la insignia Urgente duplicada) |
| `383-04-bandeja-servicio-social-areas-desktop.png` | Servicio Social sólo ve su área en el selector |
| `383-05-portal-designaciones-desktop.png` | Las cuatro designaciones nuevas en el portal de usuarios |
| `383-06-bandeja-en-cierre-mobile.png` | Bandeja en móvil (390 px) |
| `383-07-detalle-en-cierre-mobile.png` | Detalle «En cierre» en móvil |
