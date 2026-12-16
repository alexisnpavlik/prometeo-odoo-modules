# business_balance — Diseño

**Fecha:** 2026-10-20
**Base destino:** `kiosco` (Odoo 18 Community)
**Rama:** `feat/business-balance` (desde `main`)

## Objetivo

Hoy la ganancia del negocio se estima con las Métricas Gerenciales (`pos_management_metrics`), pero eso muestra ventas, no ganancia: los gastos del negocio (alquiler, sueldos, servicios) no están en Odoo.

Este módulo tiene dos partes:

1. **Registro:** cargar gastos, ingresos manuales, retiros del dueño, ajustes de caja y transferencias entre cuentas de dinero.
2. **Dashboard:** mostrar la ganancia neta del período, juntando lo cargado a mano con lo que Odoo ya sabe (ventas POS, facturas, cobros de cuenta corriente, compras).

Es un **control de gestión propio**: no genera asientos contables ni toca lo que ve el contador. Mismo enfoque que `checking_account_withdrawals` y `customer_checking_account`.

## Decisiones cerradas

Las marcadas *(criterio)* las tomé yo durante el diseño; el resto las definió Alexis.

| Tema | Resolución |
|---|---|
| Contabilidad | Standalone. Modelos propios, prefijo `bbl.` *(nombre: criterio)*. No crea `account.move` ni `account.payment` |
| Cuentas de dinero | Sí: caja efectivo, banco, Mercado Pago, etc., cada una con saldo |
| Categorías | Sí: de gasto (alquiler, sueldos, servicios…) y de ingreso, configurables |
| Historial | Toda edición queda registrada: quién, cuándo, valor anterior y nuevo |
| Ventas automáticas | Todas: POS + facturas fuera del POS + cobros de cuenta corriente si el módulo está instalado |
| Compras de inventario | Restan al **confirmarse la orden de compra**, por su total. Switch en Ajustes para activarlo o no |
| Compras y saldos | Las compras restan de la ganancia pero **no mueven el saldo** de ninguna cuenta, para no descontar dos veces si el pago se carga a mano *(criterio)* |
| Retiros del dueño | No restan de la ganancia. Bajan el saldo de la cuenta y se muestran aparte |
| Dashboard | Layout "tarjetas + barras" (opción A del mockup), como los otros dashboards |
| Acceso | Un único grupo; en `kiosco` lo opera una sola persona *(criterio)* |
| Reportes exportables | Para después. Fuera de esta entrega |

## Objetivos, no objetivos y anti-objetivos

**Objetivos**
- Ver la ganancia neta del mes en un solo lugar.
- Saber cuánta plata hay en cada cuenta.
- Que cargar un gasto lleve menos de un minuto.

**No objetivos (esta entrega)**
- Reportes PDF/Excel (pedido explícito: para después).
- Gastos recurrentes automáticos (alquiler/sueldos que se generen solos cada mes) *(criterio: v2 si hace falta)*.
- Presupuestos, proyecciones, multi-moneda.

**Anti-objetivos (sería un fracaso aunque funcione)**
- Contar dos veces la misma venta (ej. una factura generada por el POS).
- Perder el rastro de un movimiento editado o anulado.
- Tocar la contabilidad fiscal o lo que ve el contador.
- Que haya que leer el código para entender de dónde sale un número.

## Parte 1 — Registro

### Modelos

Todos con `company_id`, `ir.rule` multi-company y `mail.thread` con `tracking=True` en los campos editables (eso da el historial).

**`bbl.account`**: cuenta de dinero.
- `name`, `account_type` (Selection: efectivo / banco / billetera virtual / otro), `currency_id` (de la compañía), `active`.
- `opening_balance` (Monetary) y `opening_date` (Date): saldo con el que arranca y desde cuándo.
- `balance` (computado): `opening_balance` + entradas − salidas desde `opening_date` (ver "Saldo de cuentas").

**`bbl.category`**: categoría.
- `name`, `category_type` (ingreso / gasto), `active`.
- Datos iniciales *(criterio)*: gastos: Alquiler, Sueldos, Servicios, Impuestos, Otros gastos. Ingresos: Otros ingresos.

**`bbl.move`**: movimiento manual.
- `name` por `ir.sequence`, `date`, `move_type`: `income` / `expense` / `withdrawal` / `adjustment` / `transfer`.
- `account_id` (obligatorio), `dest_account_id` (solo en `transfer`), `category_id` (obligatorio en `income`/`expense`, filtrado por tipo).
- `amount` (Monetary, > 0, salvo en `adjustment`, que puede ser negativo), `note`, `user_id` (default: usuario actual).
- `state`: `posted` / `cancel`. **No se borra** *(criterio)*: se anula y queda en el historial. `unlink` bloqueado salvo para el admin técnico.

### Tipos de movimiento

| Tipo | Saldo de cuenta | Ganancia |
|---|---|---|
| Ingreso manual | + en `account_id` | Suma a ingresos, en su categoría |
| Gasto | − en `account_id` | Suma a gastos, en su categoría |
| Retiro | − en `account_id` | No afecta. Se muestra aparte |
| Transferencia | − origen, + destino | No afecta |
| Ajuste de caja | ± diferencia | No afecta. Se muestra aparte como "Diferencias de caja" *(criterio)* |

**Ajuste de caja:** botón "Ajustar saldo" en la cuenta. Abre un asistente donde se ingresa el monto real contado; crea un `bbl.move` de tipo `adjustment` con `amount = real − balance`.

### Fuentes automáticas

Se leen **en vivo** desde los modelos de origen al consultar, sin copiar registros *(criterio: así una corrección en el origen se refleja sola y no hay sincronización que se rompa)*. Cada fuente tiene su switch en Ajustes.

| Fuente | Qué cuenta | Fecha | Cuenta de dinero |
|---|---|---|---|
| Ventas POS | `pos.order` en `paid`/`done`/`invoiced`, `amount_total`. Las devoluciones restan solas | `date_order` | Por `pos.payment`: cada `pos.payment.method` tiene un campo nuevo `bbl_account_id` |
| Facturas fuera del POS | `account.move` `out_invoice`/`out_refund` publicadas **sin** `pos_order_ids`, `amount_total_signed` | `invoice_date` | Por los pagos (`account.payment` entrantes de cliente publicados, excluyendo los generados por sesiones POS): cada `account.journal` tiene un campo nuevo `bbl_account_id`. Los pagos salientes se ignoran |
| Cuenta corriente clientes | `cca.payment` en `posted`, solo si el modelo existe. Ídem `caw.payment` si está `checking_account_withdrawals` | `date` | Por `payment_method` del pago: mapeo en Ajustes con la unión de ambos módulos (efectivo / transferencia / tarjeta / cheque / otro → cuenta) |
| Compras de inventario | `purchase.order` en `purchase`/`done`, `amount_total`. Solo si `purchase` está instalado y el switch activo | `date_approve` | Ninguna (no mueve saldos) |

- El ingreso de cuenta corriente entra **cuando el cliente paga**, no cuando retira.
- Montos con impuestos incluidos: lo que pagó el cliente o lo que se pagó al proveedor *(criterio)*.
- Si un medio de pago no tiene cuenta asignada, la venta suma igual a la ganancia pero no mueve ningún saldo. El dashboard lo avisa: "Hay $X en cobros sin cuenta asignada".
- Los módulos de cuenta corriente son **opcionales**: se detectan con `'cca.payment' in self.env` y no son dependencia del manifest.

### Saldo de cuentas

`balance = opening_balance + cobros automáticos mapeados a la cuenta + movimientos manuales publicados`, todo con fecha ≥ `opening_date`. Así las ventas anteriores a la instalación no inflan el saldo.

### Pantallas

Menú raíz **Balance** (`application: True`):
- **Dashboard** (primero).
- **Movimientos:** una lista con filtros por tipo, cuenta, categoría y fecha. Botones rápidos: Gasto, Ingreso, Retiro, Transferencia *(criterio: una sola lista en lugar de un menú por tipo)*.
- **Cuentas:** lista con saldo; formulario con el botón "Ajustar saldo" y un smart button a sus movimientos.
- **Configuración › Categorías.**

## Parte 2 — Dashboard

OWL + Chart.js con endpoints JSON en un controller, mismo patrón que `pos_management_metrics`. Usar el skill `odoo-metrics-dashboard`, que tiene los fixes conocidos (scroll en celular, tema claro en ejes, presets de fecha de noche).

**Filtros:** rango de fechas (default: mes actual) y empresa.

**Contenido, de arriba hacia abajo:**
1. **Tres tarjetas:** Ingresos, Gastos y **Ganancia neta**, con variación % contra el período anterior de igual largo.
2. **Franja:** Ganancia neta · Retiros · **Quedó en el negocio** (= ganancia − retiros) · Diferencias de caja.
3. **Dos gráficos de barras:**
   - Ingresos por origen: Ventas POS, Facturas, Cuenta corriente y cada categoría de ingreso manual.
   - Gastos por categoría: Compras de inventario (si está activo) y cada categoría de gasto.
4. **Saldos por cuenta:** saldo actual de cada `bbl.account`, más el aviso de cobros sin cuenta asignada si los hay.

**Fórmula:**
`Ganancia neta = (fuentes automáticas de ingreso activas + ingresos manuales) − (gastos manuales + compras si el switch está activo)`.
Los movimientos anulados no cuentan.

## Ajustes

Sección **Balance** en Ajustes, con campos en `res.company` expuestos vía `res.config.settings` (mismo patrón que `checking_account_withdrawals`):
- Incluir ventas POS (default: sí).
- Incluir facturas fuera del POS (default: **no**). En `kiosco` hay facturas hechas a mano de ventas ya cobradas en el POS, sin vínculo con la orden: sumarlas duplica ingresos (decisión de Alexis, 2026-10-20).
- Incluir cobros de cuenta corriente (default: sí; visible solo si el módulo está instalado), con el mapeo medio de pago → cuenta.
- **Las compras de inventario restan del balance** (default: sí; visible solo si `purchase` está instalado).

## Seguridad

- Grupo `business_balance.group_bbl_user` ("Balance") con CRUD sobre `bbl.*`. Menú y dashboard visibles solo para ese grupo.
- El controller lee `pos.order`, `account.move`, `purchase.order` y `cca.payment` con `sudo()` y filtra por las compañías permitidas del usuario, para que no haga falta darle grupos de POS/compras/contabilidad.

## Dependencias

`base`, `mail`, `web`, `point_of_sale` (que ya trae `account`).

`purchase`, `customer_checking_account` y `checking_account_withdrawals` son **opcionales** *(criterio: no sé si `kiosco` tiene Compras instalado, y declararlo como dependencia lo instalaría)*. Se detectan con `'<modelo>' in self.env`; si falta, su fuente y su switch no aparecen.

## Gotcha conocido

En Odoo 18, `message_post` levanta `UserError` si el partner del usuario no tiene email (ver `cvi.audit.mixin` en `collections_from_vendors_installments`). El builder debe verificar que el tracking y cualquier mensaje del chatter no fallen con un usuario sin email.

## Queda para el builder

- Estructura de archivos, vistas, iconos y colores de los gráficos.
- SQL o ORM en el controller.
- Tests (mínimo: fórmula de ganancia, saldo de cuenta, exclusión de facturas del POS, switch de compras).
- Nombre visible exacto de menús y campos.
