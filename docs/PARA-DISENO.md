# PLEXO para quien lo diseña

> Qué pantallas existen, dónde vive la marca, qué reglas hay que respetar y qué
> está sin resolver. Estructura verificada el **22/09/2026**; diseño de marca vigente
> (archivo de Figma «HEN») incorporado para el issue #67. El nombre visible sale de
> `NOMBRE_SISTEMA` ([`NOMBRE-DEL-SISTEMA.md`](NOMBRE-DEL-SISTEMA.md)).

---

## 1. La regla que ordena todo el diseño

El sistema tiene **dos modos visuales que no deben parecerse**:

| | Qué es | Cómo se ve |
|---|---|---|
| **Diseño** | Donde se dibuja el circuito | Lienzo tipo diagrama: canvas con grilla de puntos, nodos arrastrables, flechas, zoom y paneo |
| **Ejecución** | Donde se atiende al paciente | Software de gestión serio: formularios prolijos, tablas, badges de estado, pasos de progreso. **Sin lienzo ni grilla** |

> Si la pantalla de ejecución parece un diagrama, está mal. Si el editor parece un
> formulario lineal, está mal.

Es la decisión de diseño más vieja del producto y sigue vigente.

## 2. Dónde vive la marca

| Qué | Dónde | Se edita |
|---|---|---|
| Diseño vigente: pantallas, componentes y marca | [Figma HEN](https://www.figma.com/design/BR2ExsfHBsYcar7fLWcOmn/HEN?node-id=8-2) y adjuntos del issue #67 | En Figma |
| **Los tokens que usa la aplicación** | `frontend/src/styles/tokens.css` | **Sí, es la fuente única** |
| Escalas derivadas | `frontend/src/styles/escalas.js` | No, se genera con `npm run escalas` |
| Prototipo y documentación visual anterior | [`diseño/`](../diseño/README.md) | Archivo histórico; no usar para nueva marca |

**Cuidado con una instrucción vieja:** hubo un `theme.js` del que se generaba
`tokens.css`. Ese archivo se borró y ahora es al revés: `tokens.css` es el original
y se edita a mano. Si encontrás un `npm run tokens`, ya no existe.

### Los dos niveles de token, y cuál usar

- **Literales** (`slate-600`, `canvas`, `white`): escalas base. Algunos alias
  heredados cambian con el tema para conservar contraste en pantallas existentes.
- **Semánticos** (`superficie`, `fondo`, `borde`, `texto-suave`…): dicen **qué papel
  cumple** el color, no cómo se ve. Son los que debe usar toda pantalla nueva.

Tres tokens se desdoblan a propósito, porque cumplen papeles contradictorios: como
**texto** sobre fondo oscuro tienen que ser claros, y como **relleno** detrás de texto
blanco tienen que ser oscuros.

| Para | Token |
|---|---|
| Texto, íconos, bordes | `text-accent`, `text-danger` |
| Relleno de un botón o píldora | `bg-accent-fuerte` + `text-sobre-accent` |

Con un token solo, el número de la fila destacada quedaba en 2,7:1 en tema oscuro.

Si trabajás con el tema de un cliente (OSTEL), la tabla de mapeo token OSTEL → token
Plexo está en [`TEMAS-POR-CLIENTE.md`](TEMAS-POR-CLIENTE.md): ahí se audita qué valor
del kit toma cada token y qué quedó pendiente de diseño.

## 3. Las capturas: cuál es cuál

Hay tres carpetas y sirven para cosas distintas. Es la confusión más común.

| Carpeta | Qué es | Vigencia |
|---|---|---|
| [`captures-app/`](../diseño/docs/captures-app/) | **29 capturas de la aplicación real**, generadas automáticamente | Registro del 20/08/2026; anterior al diseño vigente |
| [`captures/`](../diseño/docs/captures/) | 17 capturas del **prototipo** original | Junio 2026. Sirve como intención de diseño, no como estado |
| [`captures-manual/`](../diseño/docs/captures-manual/) | 24 capturas tomadas a mano, para material de capacitación | Agosto 2026 |

**Las de `captures-app/` se pueden regenerar.** Están definidas en
`frontend/e2e/capturas.spec.js` y salen de recorrer la aplicación con el navegador.
Si cambiás algo visual, se actualizan corriendo esa suite: no hay que volver a
sacarlas a mano.

### Seis pantallas no tienen captura

El recorrido de capturas se escribió antes de que existieran, y **no las incluye**:

- Padrón de pacientes y su ficha
- Finanzas y costos
- Coberturas y copagos
- Portal de financiadores
- Activación de cuenta de un financiador

Agregarlas a `capturas.spec.js` es la forma de que entren al circuito automático.

## 4. Las pantallas que existen hoy

Son 39 rutas. Agrupadas por dónde aparecen en el menú:

### Fuera de la sesión
- **Login** · **Presentación** · **Portal del paciente** (`/mi/*`: crear cuenta, ingresar, recuperar la contraseña, validar la identidad; después inicio, turnos, estudios, cobertura, sala de espera y mi cuenta, con datos reales de toda la red) · **Pantalla pública de llamados** (la TV de la sala de espera, entra por token, sin login) · **Activación de cuenta de financiador**

### Entrada
- **Directorio de instituciones** (sólo para plataforma; el resto entra directo a la suya) · **Inicio / Mi trabajo** · **Notificaciones**

### Trabajo
- **Casos** y **Detalle del caso** — la pantalla central del producto · **Bandeja** · **Filas** · **Puesto de atención** · **Tablero** · **Supervisión** · **Turnos programados** · **Internación** · **Farmacia e insumos** · **Red y traslados**

### Registros
- **Padrón de pacientes** y su **ficha administrativa** · **Historia clínica** y su **detalle** · **Legajo profesional** · **Registro de accesos**

### Dinero
- **Finanzas y costos** (siete pestañas: resumen, gastos, gastos mensuales, repartos, costos por atención, pagos y cobros, reportes) · **Coberturas y copagos** (cuatro pestañas)

### Diseño de procesos
- **Flujos** · **Editor de flujos** (la pantalla estrella) · **Mapa de flujos** · **Formularios** y su **constructor**

### Configuración
- **Estructura organizativa** — el área tiene seis secciones, y cada una es una página propia: datos, staff, grupos, boxes, agendas, sub-áreas · **Administración de usuarios**

### Portal del financiador
- Diez secciones: planes, cobertura, aranceles, padrón, consumos externos, autorizaciones, actividad, convenios, usuarios, catálogo común

> **Ojo con `diseño/docs/04-pantallas.md`.** Describe estas pantallas, pero según el
> prototipo de junio: habla de 10 tipos de nodo (hoy son 13), de una navegación
> anterior a la agrupación actual y de un panel lateral para la ficha del área (hoy
> cada sección es una página). Úsalo como intención original, no como especificación.

## 5. Quién ve qué

El menú cambia según el rol, y eso afecta cualquier diseño de navegación. La tabla
completa —diez roles contra cada ítem del menú— está en
[`docs/roles/README.md`](roles/README.md), y cada rol tiene su ficha con qué ve al
entrar y qué hace.

Lo mínimo que conviene tener presente:

- **Bandeja** aparece en Operación y reúne casos propios y casos para tomar.
  **Filas** conserva una ruta propia, pero no una entrada fija en el menú.
  «Casos» aparece en Seguimiento para buscar un caso fuera de la tarea inmediata.
- El **administrativo no ve Historia clínica**. Ve el Padrón, que es la ficha
  administrativa. Son dos permisos distintos y la diferencia es deliberada.
- **Finanzas no aparece por rol**, sino por permisos que se otorgan de a uno.

## 6. Reglas que no son negociables

- **Responsive.** Las listas financieras no deben requerir desplazamiento
  horizontal: el texto se acomoda en varias líneas y, cuando falta ancho, cada
  registro se presenta verticalmente conservando toda la información.
- **Tema oscuro.** Todo lo nuevo usa tokens semánticos, que son los que cambian.
- **Contraste AA**, medido en claro y en oscuro. Hay una verificación automática.
- **Movimiento reducido.** Las animaciones se omiten si el dispositivo lo pide.
- **El color nunca es el único portador de información.** En los gráficos
  financieros, la leyenda y los importes acompañan siempre. Rojo no significa error.
- **No inventar colores.** Las escalas de Tailwind están reemplazadas por las de la
  marca: `bg-red-500` directamente no existe. La regla vive en la herramienta.
- **Las variantes usan mapas de clases completas, nunca interpolación.** Tailwind
  escanea el código como texto, así que `` `bg-badge-${tono}` `` no genera nada.
- **Todo listado nuevo pagina de a 10**, no de a 25. La fila de estas pantallas es
  alta —importes, estados, badges, botones— y con veinticinco hay que barrer la
  pantalla entera para encontrar una. Con diez entra sin scrollear y el paginador se
  usa de verdad. Quien necesite más lo elige en «filas por página», y la elección
  viaja en la URL. Hoy lo cumplen finanzas y financiadores; las pantallas anteriores
  siguen en 25 hasta que les toque.

## 7. Qué está sin resolver

Deuda visual conocida, por si aparece en una revisión:

- **Modo oscuro:** la paleta base ya está adaptada en la aplicación, pero
  falta contrastarla pantalla por pantalla cuando el diseño final esté listo.
- **Portal del paciente (`/mi`):** sigue el Figma «05 · App clínica (MVP)» (nodo
  61-132): sin barra ni pestañas, «‹ título» en cada pantalla, filas sin íconos,
  llamado a pantalla completa y cancelar en una hoja. Colores y sombras son
  tokens del DS. La escala de texto de celular de Figma (13, 15, 16, 17 y 22 px) y
  sus radios (8, 10, 16, 24 y 28 px) no están en el DS: viven en `TAMANO` y `RADIO`
  de `pages/portal/ui.jsx`. Diferencias a propósito: el gris secundario de Figma
  (`#766E94`) es el token `texto-tenue`, para cumplir AA sobre el fondo lila, y los
  rojos y verdes son los del DS, no los de la librería de Figma. La foto de la
  bienvenida es la de Figma, marcada «reemplazar»: pesa 2 MB y conviene
  reemplazarla por una versión liviana (WebP) cuando se elija la definitiva. El nombre y la marca del portal siguen sin
  acordar (#59): hoy dice «Mi portal de salud» con un isotipo neutro.
- **El buscador de pacientes se esconde en pantalla angosta**, porque compite con el
  título y la campana. Queda accesible desde Historia clínica, pero la solución buena
  es que se expanda desde un ícono.
- **`diseño/` describe el prototipo anterior**, no la marca ni las capturas
  vigentes. La referencia actual está en Figma y en los tokens de la app.

## 8. Si querés ver el sistema funcionando

Hay dos entornos locales preparados, con datos ficticios:
[`docs/entornos/README.md`](entornos/README.md). El de demo (puerto 8082) tiene tres
instituciones y 757 casos cargados, así que las pantallas se ven con contenido real
y no vacías.

Para recorrerlo con sentido, el [guion de demo](entornos/guia-demo-comercial.md) pasa
por las pantallas principales en orden.
