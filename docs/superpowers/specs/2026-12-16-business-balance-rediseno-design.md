# business_balance — Rediseño (Rentabilidad)

**Fecha:** 2026-12-16
**Reemplaza a:** `2026-10-20-business-balance-design.md`
**Rama / PR:** `feat/business-balance` / #168 (sin mergear: se rehace encima)
**Odoo:** 18 Community

## Intención

Que el dueño de un negocio abra **una pantalla** y entienda en segundos si el negocio es rentable. Toma lo que Odoo ya sabe (ventas y compras) y lo que se carga a mano (gastos: alquiler, sueldos, servicios, varios) y muestra la ganancia.

Lo más importante es que sea **intuitivo**: el usuario es un comerciante, no un contador ni alguien que sabe usar Odoo.

La versión del 20/10 era una caja con cuentas de dinero, transferencias y ajustes. Eso responde "¿cuánta plata hay en cada lado?" y no "¿soy rentable?". Por eso se rehace.

## Objetivos, no objetivos y anti-objetivos

**Objetivos**
- Ver la ganancia del mes en una sola cifra grande.
- Cargar, editar y anular gastos sin salir de esa pantalla.
- Gastos fijos que se repiten solos todos los meses.
- Comparar meses: los últimos 6 meses en un gráfico.
- Varias empresas: ver una o todas juntas.

**No objetivos**
- Contabilidad formal: no genera `account.move` ni `account.payment` y no toca lo que ve el contador.
- Saldos de cuentas de dinero, transferencias, ajustes de caja y retiros del dueño (se eliminan).
- Costo de lo vendido producto por producto (ver Decisiones).
- Reportes exportables (Excel/PDF): quedan para después.

**Anti-objetivos** (aunque funcione, sería un fracaso si…)
- El usuario necesita entrar a menús, filtros o formularios estándar de Odoo para el uso diario.
- La ganancia sale inflada porque un gasto fijo no se cargó a tiempo.
- La misma venta se cuenta dos veces.

## Decisiones

| Tema | Resolución | De quién |
|---|---|---|
| Fórmula | **Ganancia = Ventas − Compras del mes − Gastos** | Alexis |
| Compras | Las órdenes de compra confirmadas cuentan por su total en el mes de confirmación (`date_approve`). No se usa el costo de lo vendido: en `prod` solo el 5,9 % de las líneas de POS tienen costo cargado | Alexis |
| Pantalla | Opción 1 del mockup: **una sola pantalla**, con el resultado arriba y los gastos abajo, que se editan ahí mismo | Alexis |
| Gastos recurrentes | Sí | Alexis |
| Gastos editables | Sí, desde la misma pantalla | Alexis |
| Multiempresa | Sí | Alexis |
| Ventas | POS (`pos.order` en `paid/done/invoiced`) + facturas de cliente fuera del POS (`out_invoice − out_refund`, `posted`, sin `pos_order_ids`). Facturas con interruptor por empresa, apagado por defecto | criterio |
| IVA | **Selector Sin/Con IVA** en la pantalla, solo para empresas Responsable Inscripto (ver sección IVA). Por defecto: Sin IVA | Alexis (selector, solo RI); criterio (default, detección) |
| Cuenta corriente | **Fuera.** Esas ventas ya se contaron al venderse; sumar los cobros las duplicaría | criterio |
| Recurrencia | Mensual. El día 1 se crea el gasto con el monto del último del mismo fijo, en estado **"a confirmar"**. Ya cuenta en el resultado (evita ganancia inflada) | criterio |
| Ingresos manuales | Fuera. Solo gastos | criterio |
| Sueldo del dueño | Se carga como un gasto más (categoría "Sueldos") | criterio |
| Categorías | Se mantienen las 5 de gasto. Se crean nuevas desde el mismo campo al cargar un gasto | criterio |
| Historial | `mail.thread` + `tracking` en monto, fecha, categoría y descripción. Se ve en el formulario completo, no en la pantalla principal | criterio |
| Borrado | Los gastos se **anulan** (no cuentan, quedan en el historial). Borrado real solo para `base.group_system` | criterio |
| Acceso | Un grupo, `group_bbl_user` (se mantiene) | criterio |

## Multiempresa

- **Selector en la pantalla**: lista las empresas a las que el usuario tiene acceso (`env.user.company_ids`), con la opción **"Todas"** (suma consolidada). Por defecto muestra la empresa activa.
- **Gotcha:** en `prod` está instalado `web_single_company_select`, así que `env.companies` tiene **una sola** empresa. "Todas" no puede depender de `env.companies`: el controlador valida contra `env.user.company_ids` y lee con `sudo()` filtrando por esas empresas.
- Cada gasto y cada gasto fijo pertenece a **una** empresa. Un gasto compartido no se reparte: se carga en una empresa. Con "Todas" seleccionado, el formulario de "Agregar gasto" pide la empresa.
- Los interruptores (incluir facturas, restar compras) son por empresa, en Ajustes (app propia "Rentabilidad" en la barra lateral de Ajustes, un bloque por sección).
- `ir.rule` por empresa en los dos modelos, sobre `company_ids` del usuario.
- Moneda: todas las empresas usan ARS. Si alguna tiene otra moneda, "Todas" muestra un aviso y no suma (no se convierte).

## IVA

El IVA solo importa para Responsable Inscripto: lo cobra y después lo paga a AFIP, así que contarlo infla la ganancia. Monotributo no discrimina IVA.

- **Detección**: empresa RI = `company.partner_id.l10n_ar_afip_responsibility_type_id.code == '1'`. Sin `l10n_ar` instalado, toda empresa se trata como RI (el selector aparece).
- **El selector Sin/Con IVA aparece** si la empresa elegida es RI, o si con "Todas" hay al menos una RI. Si no, no se muestra.
- **Sin IVA** (por defecto): ventas POS = `amount_total − amount_tax`; facturas = `amount_untaxed_signed`; compras = `amount_untaxed`. **Con IVA**: los totales.
- El selector afecta **solo a empresas RI**. Las Monotributo se cuentan siempre por el total (es su costo real: el IVA que pagan en compras no lo recuperan).
- La elección se recuerda en el navegador (`localStorage`), como el tema.
- Los gastos manuales no tienen IVA: se cuentan por el monto cargado.

## La pantalla

```
Rentabilidad          [Sin IVA | Con IVA]  [Empresa ▾]   ◀ Noviembre 2026 ▶
┌─────────────────────────────────────────────────────────────┐
│              Este mes ganaste   $ 1.240.000                 │
│                 ▲ 18 % vs octubre                           │
└─────────────────────────────────────────────────────────────┘
 Ventas $ 8.500.000 │ Compras $ 5.360.000 (63 % de ventas) │ Gastos $ 1.900.000
 [ gráfico de barras: ganancia de los últimos 6 meses, el actual resaltado ]

 ⚠ 2 gastos fijos a confirmar          [Confirmar todos]

 Gastos del mes                                   [+ Agregar gasto]
 🔁 Alquiler        Alquiler    $ 900.000   ✓ confirmado      ⋯
 🔁 Luz             Servicios   $ 185.000   a confirmar [✓]   ⋯
    Arreglo heladera Otros      $ 115.000   12/11             ⋯

 Gastos fijos (se repiten cada mes)               [+ Nuevo fijo]
 Alquiler · $ 900.000 · día 1        Luz · ~$ 185.000 · día 1  ⋯
```

- **Período**: navegación por mes con ◀ ▶. Es la unidad natural ("¿cómo me fue en noviembre?"). No hay rangos libres en esta versión.
- **Cifra principal**: verde si gana, roja si pierde ("Este mes perdiste $ X").
- **Variación** contra el mes anterior.
- **Compras / ventas %** debajo de Compras.
- **Gráfico**: barras de ganancia de los 6 meses que terminan en el mes elegido. Clic en una barra = ir a ese mes.
- **Agregar gasto**: diálogo chico con descripción, monto, categoría (con creación en el lugar), fecha (por defecto hoy, o el último día del mes si se mira un mes pasado), empresa (solo si "Todas") y la casilla "Se repite todos los meses" (crea también el gasto fijo).
- **Editar**: clic en el monto o la descripción edita en la fila; Enter guarda. El menú `⋯` tiene Editar (diálogo completo), Anular y Ver historial (abre el formulario de Odoo).
- **Confirmar**: el ✓ en la fila, o "Confirmar todos".
- **Gastos fijos**: tarjetas compactas; `⋯` tiene Editar, Pausar y Eliminar. Editar el monto de un fijo cambia los meses que vienen, no los ya creados.
- **Vacío**: si no hay gastos, un texto que invite a cargar el primero, con el botón al lado.
- **Celular**: una columna; la tabla pasa a tarjetas. La usan comerciantes desde el teléfono.
- Tema claro/oscuro como los demás dashboards.

## Modelo de datos

**`bbl.expense`** (reemplaza a `bbl.move`)
- `name` (descripción), `date`, `amount` (> 0), `category_id`, `company_id`, `currency_id`
- `recurring_id` (Many2one a `bbl.recurring`, opcional)
- `state`: `to_confirm` / `confirmed` / `cancel`. Los manuales nacen `confirmed`; los generados, `to_confirm`.
- `mail.thread`, `tracking` en los campos editables.

**`bbl.recurring`** (nuevo)
- `name`, `amount`, `category_id`, `company_id`, `day` (1–28, por defecto 1), `active`, `last_generated_month` (fecha del día 1 del último mes generado).
- El monto que se usa al generar es el del **último gasto confirmado** de ese fijo, o `amount` si no hay ninguno.

**`bbl.category`**: se mantiene, sin el tipo ingreso/gasto (todas son de gasto).

**Se eliminan**: `bbl.account`, `bbl.move`, el asistente de ajuste, el mapeo de medios de pago (`pos_payment_method`, `account_journal`, los `bbl_method_*` en `res.company`) y el interruptor de cuenta corriente.

## Generación de recurrentes

- **Cron diario**: para cada fijo activo, si el mes actual no está generado y hoy ≥ `day`, crea el gasto (`to_confirm`, fecha = `day` del mes) y actualiza `last_generated_month`.
- **También al abrir la pantalla** (misma función, idempotente): si el cron no corrió, la pantalla no muestra un mes incompleto.
- **Idempotencia**: no se crea un segundo gasto del mismo fijo en el mismo mes (chequeo por `recurring_id` + mes, no solo por `last_generated_month`).
- **No hay relleno hacia atrás**: un fijo creado en diciembre no genera meses anteriores.
- Al crear un fijo desde "Agregar gasto" con la casilla marcada, el gasto de ese mes es el que se cargó (confirmado) y el fijo queda marcado como generado en ese mes.

## Qué se reusa

- `bbl.report`: el cálculo de ventas POS, facturas y compras, recortado a lo que sigue en uso, más una función de serie mensual (6 meses).
- La estructura OWL del dashboard (tema, carga, Chart.js), rehecha para la nueva pantalla.
- Categorías por defecto, secuencia (si aplica) y seguridad base.

## Migración

El módulo no está en ninguna base salvo `prod` local, sin datos (0 movimientos, 0 cuentas). Se **desinstala** de `prod` local antes de instalar la versión nueva, sin script de migración.

## Casos borde (criterio)

- **Sin `purchase` instalado**: la línea de Compras y el % no se muestran; la fórmula queda Ventas − Gastos.
- **Orden de compra cancelada** después de confirmada: deja de contar (solo `purchase`/`done`).
- **Meses futuros**: ▶ se deshabilita en el mes actual.
- **Fijo pausado**: no genera; los gastos ya creados quedan.
- **Fijo eliminado**: se archiva (`active = False`); sus gastos quedan con el vínculo.

## Lo que queda al builder

- La estructura de archivos del OWL y del controlador.
- Cómo se edita en la fila (componente propio o `Field` de Odoo), siempre que Enter guarde y Escape cancele.
- Los textos finales de la interfaz, con un tono simple, sin jerga contable.
- Los tests: cálculo del mes, multiempresa ("Todas" con una sola empresa activa), idempotencia de recurrentes y anulación.
