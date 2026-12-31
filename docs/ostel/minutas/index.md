---
hide:
  - navigation
---

# :material-note-multiple-outline: Minutas de reunión

!!! abstract "Trazabilidad de acuerdos"
    En esta sección se publican las minutas formales del proyecto: participantes, decisiones tomadas, dependencias detectadas y próximos pasos acordados entre ICORE y OSTEL.

---

## :material-timeline-text-outline: Registro publicado

| Fecha | Reunión | Estado | Documento |
|---|---|---|---|
| 24/11/2026 | Kick off ICORE / OSTEL | :material-circle:{ style="color: #f59e0b" } Publicada — confirmación de OSTEL pendiente | [Ver minuta](2026-11-24-kickoff.md) |
| 11/12/2026 | Ticketera (Mesa de Entradas) y Compras y Recupero SURGE | :material-circle:{ style="color: #f59e0b" } Realizada — minuta pendiente de publicación | — |
| 15/12/2026 | Seguimiento de Compras y Suministros | :material-circle:{ style="color: #f59e0b" } Realizada — minuta pendiente de publicación | — |
| 22/12/2026 | Reintegros | :material-circle:{ style="color: #f59e0b" } Realizada — minuta pendiente de publicación | — |

---

## :material-email-check-outline: Cómo se confirma una minuta

```mermaid
flowchart LR
    R[Reunión] --> M[ICORE redacta<br/>la minuta]
    M --> P[Se publica en<br/>este sitio]
    P --> E[Se envía por email<br/>a los participantes]
    E --> C{¿OSTEL confirma<br/>por email?}
    C -- Sí --> OK([Acuerdos firmes])
    C -- Corrige --> M

    classDef step fill:#eef2ff,stroke:#4f46e5,color:#1e1b4b
    classDef gate fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef ok fill:#dcfce7,stroke:#16a34a,color:#14532d
    class R,M,P,E step
    class C gate
    class OK ok
```

---

## :material-clipboard-check-outline: Criterio de publicación

- Toda minuta deja explícitos los **acuerdos, responsables, fechas y pendientes**.
- Se publica dentro de las **24 horas hábiles** posteriores a la reunión y se envía por email con asunto `[OSTEL] Minuta — <reunión>`.
- Los acuerdos se consideran firmes recién cuando OSTEL **confirma la minuta por email**.
- Si un dato no fue confirmado en la reunión, se publica como pendiente y se suma a [Pendientes de OSTEL](../pendientes.md); no se inventa.
- Las minutas no incluyen datos personales de afiliados.
- Se agregan en orden cronológico y siguen la [plantilla de minuta](../plantillas/minuta-reunion.md).
