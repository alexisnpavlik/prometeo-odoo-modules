# stock_expiry_control — App "Vencimientos"

Fecha: 2026-11-25
Estado: aprobado (2026-11-25)

## Problema

Hoy no hay registro de cuándo vence la mercadería. Un producto vencido se
descubre cuando alguien lo ve en la góndola (o cuando lo ve un cliente). En
`prod` ningún producto usa seguimiento por lote, así que el módulo nativo
`product_expiry` (vencimiento por lote) no sirve sin activar lotes, y activar
lotes obliga a elegir el lote en cada venta del POS.

## Objetivo

Avisar con anticipación qué productos están por vencer en cada sucursal, para
que alguien **vaya a la góndola a revisar** y deje registrado qué hizo.

- Al cargar una orden de compra, por cada línea se pueden cargar una o más
  **fechas de vencimiento con su cantidad** (opcional).
- Una app propia **Vencimientos** (ícono propio, menú principal) con
  calendario, lista con colores y los botones de revisión.
- Una alerta diaria en forma de **actividad de Odoo** para los usuarios
  responsables de cada sucursal.

## No-objetivos (v1)

- Lotes / números de serie reales y cualquier cambio en el POS (v2).
- Mover stock: "Retirado" **no** genera desecho (`stock.scrap`) ni ajuste (v2).
- Pasar productos a oferta / integración con `pos_promotions` (v2).
- Aviso por WhatsApp (OpenWA) (v2).
- Días de anticipación por categoría de producto (v2; en v1 hay un valor por empresa).
- Saber exactamente cuántas unidades quedan de cada fecha: la cantidad
  restante es la que la persona informa al revisar, no se descuenta con ventas.

## Anti-objetivos (fallaría aunque "funcione")

- Que el módulo toque el POS, el stock o la valuación.
- Que cargar vencimientos sea obligatorio o frene la confirmación/recepción de
  una compra.
- Que una sucursal vea o reciba alertas de otra.
- Spam: la misma fecha generando una actividad nueva cada día.

## Enfoques considerados

| | Enfoque | Trade-off | Decisión |
|---|---|---|---|
| 1 | Registro propio + **vistas nativas** (calendario, lista, pivot) + actividades diarias | Barato (~6–8 h), anda en celular, tablas simples | **Elegido por Alexis** |
| 2 | Registro propio + dashboard OWL propio (estilo `inventory_dashboard_metrics`) | 2–3 días, calendario hecho a mano | Descartado: esfuerzo en algo que lo nativo ya da |
| 3 | Enfoque 1 + resumen diario por WhatsApp | Depende del gateway OpenWA, que se cae | Pasa a v2 |
| — | `product_expiry` nativo con lotes | Requiere elegir lote en cada venta del POS | Descartado para v1 por Alexis |

## Diseño

### Datos

**`stock.expiry.entry`** — una fecha de vencimiento de un producto en una sucursal.

| Campo | Tipo | Notas |
|---|---|---|
| `product_id` | m2o `product.product` | requerido |
| `company_id` | m2o `res.company` | requerido; = empresa de la OC, o la activa si se crea a mano. v1 asume que la empresa que compra es la que tiene la góndola; el Administrador puede cambiar la empresa de una entrada (ej. mercadería trasladada). Copiar entradas en traslados queda para v2 |
| `purchase_line_id` | m2o `purchase.order.line` | opcional (vacío si se carga a mano) |
| `purchase_id` | related `purchase_line_id.order_id`, stored | |
| `partner_id` | related proveedor de la OC, stored | |
| `expiry_date` | date | requerido |
| `qty_initial` | float | cantidad con esa fecha al recibir |
| `qty_remaining` | float | última cantidad informada; arranca = `qty_initial` |
| `state` | selection `open` / `removed` / `sold_out` | `open` por defecto |
| `alert_date` | date, stored | día desde el que la entrada está "pendiente de revisar" |
| `is_pending` | bool computado + `search` | `state == open and alert_date <= hoy` |
| `review_ids` | o2m `stock.expiry.review` | historial |

`alert_date` inicial = `expiry_date − días de anticipación de la empresa`.

**`stock.expiry.review`** — cada revisión (historial y base para medir mermas).

| Campo | Notas |
|---|---|
| `entry_id`, `company_id` (related stored), `product_id` (related stored) | |
| `user_id`, `date` (datetime) | quién y cuándo |
| `action` | `remaining` / `removed` / `sold_out` |
| `qty` | unidades que quedan (`remaining`) o que se retiraron (`removed`); 0 en `sold_out` |

### Los tres botones de revisión

En el formulario y en la lista de la entrada, abren un mini-wizard con la cantidad:

| Botón | Carga | Efecto |
|---|---|---|
| **Quedan unidades** | cuántas quedan | `qty_remaining = qty`; sigue `open`; `alert_date = expiry_date` (vuelve a aparecer el día que vence) |
| **Retirado** | cuántas se retiraron | si retira todo lo que queda: `state = removed`; si retira parte (ej. 3 de 10 dañadas): sigue `open` con `qty_remaining − qty`. No toca stock |
| **No queda nada** | — | `state = sold_out`; `qty_remaining = 0` |

- Toda revisión crea un `stock.expiry.review` y **marca como hechas** las
  actividades abiertas de esa entrada.
- Si la entrada **ya venció** (`expiry_date <= hoy`), "Quedan unidades" no se
  muestra: un producto vencido en góndola se retira o se informa agotado.

### Carga desde la orden de compra

- En cada línea de la OC (pestaña Productos), un botón ícono **"Vencimientos"**
  que abre un popup con una lista editable de `fecha + cantidad` para ese producto.
- La línea muestra un indicador si ya tiene fechas cargadas.
- Disponible en todo estado de la OC salvo `cancel` (las fechas se suelen
  conocer al recibir, después de confirmar).
- Si la suma de cantidades supera `product_qty` de la línea: **aviso, no bloqueo**.
- Solo para productos almacenables.
- **Solo alertan entradas de mercadería recibida**: `is_pending` exige que la
  línea tenga `qty_received > 0` (o que la entrada sea manual, sin OC). Se
  pueden cargar antes, pero no molestan hasta que llega.
- **OC cancelada o línea borrada**: se borran sus entradas sin revisiones (la
  mercadería nunca llegó); las que ya tienen revisiones se conservan.

### Carga manual

Desde la app se puede crear una entrada sin OC (para cargar lo que ya está en
góndola el día que se instala el módulo, o mercadería que no entró por compra).

### App "Vencimientos"

Menú raíz propio con ícono (estilo Cyber-Glassmorphic del repo).

- **Por revisar** (acción por defecto): lista de `is_pending`, ordenada por `expiry_date`.
- **Calendario**: vista `calendar` nativa sobre `expiry_date`, color por estado.
- **Todos**: lista con filtros Vencidos / Vence esta semana / Vence este mes /
  Abiertos / Cerrados, agrupar por sucursal, producto, proveedor.
- Colores de la lista: rojo = vencido, naranja = vence en ≤ 7 días,
  amarillo = vence dentro de la anticipación configurada.
- **Retiros**: lista + pivot de `stock.expiry.review` con `action = removed`
  (unidades retiradas por producto / mes / sucursal = mermas).
- **Contador en el ícono de la app** con la cantidad de entradas pendientes de
  las sucursales del usuario, reusando el patrón de
  `stock_branch_transfer` (`transfer_badge_service.js`).

### Alertas (cron diario)

- Corre una vez por día a la mañana (hora Argentina).
- Para cada entrada `is_pending` **sin actividades abiertas**, crea una
  actividad "Revisar vencimiento" (vence hoy) para cada **responsable de
  vencimientos** de esa empresa (lista de usuarios por empresa en Ajustes).
  Si la lista está vacía, no se crean actividades: queda la lista de la app y
  el contador del ícono. Motivo: "todos los del grupo con acceso a la empresa"
  incluye gerentes con 15 empresas, que recibirían actividades de todas.
- No vuelve a crear actividades mientras haya una abierta → sin spam.
- Al revisar la entrada se cierran todas sus actividades.

### Ajustes

Bloque propio **Vencimientos** en la barra lateral de Ajustes (convención del
repo: app propia en Ajustes), por empresa:

- `expiry_alert_days` (en `res.company`, default 15).
- `expiry_responsible_ids` (m2m `res.users` en `res.company`): quiénes reciben
  las actividades de esa sucursal.
- Cambiar el valor recalcula `alert_date` de las entradas `open` que todavía
  no tuvieron revisión `remaining`.

### Seguridad

- Grupo **Vencimientos / Usuario**: ve la app, revisa, crea a mano, recibe actividades.
- Grupo **Vencimientos / Administrador** (implica Usuario): edita/borra entradas y ajustes.
- Usuarios de Compras pueden crear/editar entradas **desde la OC** sin estar en
  el grupo (permisos de create/write sobre `stock.expiry.entry` para
  `purchase.group_purchase_user`).
- `ir.rule` multiempresa por `company_id in company_ids` en los dos modelos.
- `stock.expiry.review` no se edita ni se borra salvo Administrador.

## Dependencias

`purchase_stock`, `mail`.

## Lo que queda al builder

- Nombre exacto de vistas, xmlids y textos.
- Implementación del contador del ícono (copiar/adaptar el de `stock_branch_transfer`).
- Forma del popup en la línea de OC (wizard o `o2m` en form de la línea).
- Tests: seguir el estilo del repo (base de pruebas descartable).

## v2 (anotado, fuera de alcance)

Lotes reales con `product_expiry` + POS, "Retirado" como desecho de stock,
pasar a oferta con `pos_promotions`, resumen por WhatsApp, anticipación por categoría.

## Cambios posteriores (2026-11-30, pedidos por Alexis)

- La OC tiene el interruptor **Incluye vencimientos** (debajo de Proveedor); apagado por defecto.
- Sin popup: la columna **Vencimiento** de la línea es un campo fecha. Elegir la fecha crea una
  única entrada con la cantidad de la línea; cambiarla la mueve, borrarla la elimina, y si cambia
  la cantidad de la línea la entrada la acompaña. Con más de una fecha (cargadas desde la app) la
  celda queda de solo lectura y muestra la más próxima.
- Campo opcional **Lote / serie** (texto de referencia, no son lotes de Odoo) en la app.
