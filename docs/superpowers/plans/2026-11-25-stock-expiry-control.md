# stock_expiry_control Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** App "Vencimientos": fechas de vencimiento cargadas desde la OC, alertas diarias por sucursal y revisión en góndola con tres botones.

**Architecture:** Dos modelos propios (`stock.expiry.entry` con `mail.thread`/`mail.activity.mixin`, `stock.expiry.review`), un wizard transitorio de revisión, herencia de `purchase.order.line`/`purchase.order`/`res.company`/`res.config.settings`, vistas nativas (list/form/calendar/pivot/search), un cron diario y un servicio JS para el contador del ícono.

**Tech Stack:** Odoo 18, Python, XML, OWL service (JS), SCSS.

**Spec:** `docs/superpowers/specs/2026-11-25-stock-expiry-control-design.md`

## Global Constraints

- Módulo `stock_expiry_control`, versión `18.0.1.0.0`, `depends: ["purchase_stock", "mail"]`, licencia LGPL-3, autor "Alexis Medina", `application: True`.
- No tocar POS, stock ni valuación. Cargar vencimientos nunca es obligatorio.
- Multiempresa: `ir.rule` global `company_id in company_ids` en entry y review.
- Anticipación por defecto: 15 días (`res.company.expiry_alert_days`).
- Ajustes en `<app name="stock_expiry_control" string="Vencimientos">` propio.
- Textos de UI en español; `_("texto %s", arg)`.

## Review Focus

1. Entrada cargada en una OC confirmada pero no recibida → no debe alertar (test en Task 1 `test_pending_requires_received`).
2. Cron corrido dos veces el mismo día → no duplica actividades (Task 3 `test_cron_no_duplicates`).
3. Responsable con acceso a varias empresas → solo recibe actividades de las empresas donde figura como responsable (Task 3 `test_cron_only_listed_responsibles`).
4. Retiro parcial en una entrada ya vencida → sigue pendiente (Task 1 `test_partial_removal_expired_stays_pending`).
5. Cambiar la anticipación de la empresa → recalcula `alert_date` solo de entradas sin revisión (Task 1 `test_alert_days_change_recomputes`).

---

### Task 1: Modelos, reglas de revisión y seguridad

**Files:**
- Create: `stock_expiry_control/__init__.py`, `__manifest__.py`, `models/__init__.py`, `models/stock_expiry_entry.py`, `models/stock_expiry_review.py`, `models/res_company.py`, `security/security.xml`, `security/ir.model.access.csv`, `tests/__init__.py`, `tests/common.py`, `tests/test_expiry_entry.py`

**Interfaces:**
- Produces:
  - `stock.expiry.entry` campos: `product_id`, `company_id`, `purchase_line_id`, `purchase_id`, `partner_id`, `expiry_date`, `qty_initial`, `qty_remaining`, `state` (`open`/`removed`/`sold_out`), `alert_reset` (bool), `alert_date` (stored compute: `expiry_date` si `alert_reset`, si no `expiry_date - company_id.expiry_alert_days`), `is_pending` (compute + `_search_is_pending`), `is_expired` (compute, no stored), `review_ids`.
  - `stock.expiry.entry.register_review(action: str, qty: float) -> stock.expiry.review`
  - `stock.expiry.entry._pending_domain() -> list` (domain usado por `is_pending`, cron y contador)
  - `stock.expiry.review` campos: `entry_id`, `company_id`, `product_id`, `user_id`, `date`, `action`, `qty`.
  - Grupos `stock_expiry_control.group_expiry_user`, `group_expiry_manager` (implica user).
  - `res.company.expiry_alert_days` (int, default 15), `res.company.expiry_responsible_ids` (m2m `res.users`).

`_pending_domain()`:
```python
[("state", "=", "open"), ("alert_date", "<=", fields.Date.context_today(self)),
 "|", ("purchase_line_id", "=", False), ("purchase_line_id.qty_received", ">", 0)]
```

`register_review` reglas:
- `remaining`: UserError si `is_expired`; `qty_remaining = qty`; `alert_reset = True`.
- `removed`: si `qty >= qty_remaining` → `state = removed`, `qty_remaining = 0`; si no → `qty_remaining -= qty`, `alert_reset = True`.
- `sold_out`: `state = sold_out`, `qty_remaining = 0`.
- `qty < 0` → UserError; `removed` con `qty == 0` → UserError.
- Crea el review y marca hechas las actividades abiertas (`activity_ids.action_feedback()`).
- `create`: si viene `purchase_line_id`, completa `product_id` y `company_id` desde la línea; `qty_remaining = qty_initial` si no viene.
- `unlink`: UserError si hay `review_ids` y el usuario no es manager.

Seguridad: user = r/w/c entry + r/c review; manager = todo; `purchase.group_purchase_user` = r/w/c/u entry (sin reviews). Reglas globales multiempresa.

- [ ] **Step 1: Tests** en `tests/test_expiry_entry.py` (clase `TestExpiryEntry(ExpiryCommon)`; `ExpiryCommon` crea empresa nueva con `expiry_alert_days=15`, producto almacenable, proveedor y una OC confirmada y recibida con 10 u. y helper `_entry(days_to_expiry, qty=10, line=True)`):
  - `test_alert_date_default`: vence hoy+20 → `alert_date == hoy+5`.
  - `test_pending_window`: vence hoy+10 → pendiente; hoy+30 → no.
  - `test_pending_requires_received`: OC confirmada sin recibir, vence hoy+3 → `is_pending` False; entrada manual (sin línea) igual fecha → True.
  - `test_review_remaining_resets_alert`: hoy+10, `remaining` 4 → `qty_remaining == 4`, `alert_date == expiry_date`, no pendiente.
  - `test_review_remaining_expired_raises`: hoy-1 → `remaining` lanza UserError.
  - `test_review_removed_all_closes`: `removed` 10 → `state == "removed"`.
  - `test_partial_removal_expired_stays_pending`: hoy-1, `removed` 3 → `state == "open"`, `qty_remaining == 7`, `is_pending` True.
  - `test_sold_out`: → `state == "sold_out"`, `qty_remaining == 0`.
  - `test_review_closes_activities`: actividad abierta → tras review `activity_ids` vacío.
  - `test_alert_days_change_recomputes`: dos entradas hoy+20, una con `remaining`; `expiry_alert_days = 30` → la sin revisión `alert_date == hoy-10`, la otra sigue en `expiry_date`.
  - `test_multicompany_rule`: usuario del grupo solo en empresa B no ve entradas de empresa A.
- [ ] **Step 2:** instalar en base nueva `expiry_test` y ver fallar (módulo incompleto).
- [ ] **Step 3:** implementar modelos, seguridad y manifest (sin vistas todavía salvo las que exijan los tests).
- [ ] **Step 4:** `docker exec odoo-odoo-1 odoo -d expiry_test -u stock_expiry_control --test-enable --test-tags /stock_expiry_control --stop-after-init --no-http` → 0 failed.
- [ ] **Step 5:** commit `feat(stock_expiry_control): modelos y reglas de revisión`.

### Task 2: Integración con la orden de compra

**Files:**
- Create: `models/purchase_order_line.py`, `models/purchase_order.py`, `views/purchase_order_views.xml`, `tests/test_purchase.py`

**Interfaces:**
- Consumes: `stock.expiry.entry` (Task 1).
- Produces: `purchase.order.line.expiry_entry_ids` (o2m), `expiry_count` (int compute), `expiry_allowed` (bool compute: `product_id.type == "consu" and product_id.is_storable`), `action_open_expiry_entries() -> dict` (act_window `target="new"` sobre la línea con vista `purchase_order_line_view_form_expiry`), onchange de `expiry_entry_ids` que devuelve `warning` si la suma de `qty_initial` > `product_qty`.

- [ ] **Step 1: Tests** `tests/test_purchase.py`:
  - `test_entry_from_line_inherits_product_company`: crear entry con solo `purchase_line_id`, `expiry_date`, `qty_initial` → `product_id`/`company_id` de la línea, `qty_remaining == qty_initial`.
  - `test_cancel_po_deletes_unreviewed`: dos entradas en OC no recibida, una con review → `button_cancel()` → solo queda la revisada.
  - `test_unlink_line_deletes_unreviewed`: OC borrador, borrar línea → entradas sin revisión borradas.
  - `test_qty_warning`: onchange con suma 12 sobre línea de 10 → devuelve `warning`.
  - `test_purchase_user_can_create_entry`: usuario solo `purchase.group_purchase_user` crea entrada vía `with_user`.
- [ ] **Step 2:** correr y ver fallar.
- [ ] **Step 3:** implementar. `purchase.order.button_cancel` → super y luego `order_line.expiry_entry_ids.filtered(lambda e: not e.review_ids).sudo().unlink()`; `purchase.order.line.unlink` igual antes de super. Vista: en la lista `order_line` del form de OC, dos botones (`fa-calendar-plus-o` si `expiry_count == 0`, `fa-calendar-check-o text-success` si no), invisibles si `not expiry_allowed or parent.state == 'cancel'`; form de línea con el o2m editable (`expiry_date`, `qty_initial`) y footer Guardar/Cancelar.
- [ ] **Step 4:** tests verdes (todo el módulo).
- [ ] **Step 5:** commit `feat(stock_expiry_control): carga desde la orden de compra`.

### Task 3: Cron de alertas

**Files:**
- Create: `data/mail_activity_type.xml`, `data/ir_cron.xml`, `tests/test_cron.py`
- Modify: `models/stock_expiry_entry.py` (método `_cron_schedule_expiry_activities()`)

**Interfaces:**
- Consumes: `_pending_domain()`, `res.company.expiry_responsible_ids`.
- Produces: `stock.expiry.entry._cron_schedule_expiry_activities() -> None`; activity type `stock_expiry_control.mail_activity_type_expiry_review` ("Revisar vencimiento").

Por cada entrada pendiente sin `activity_ids`: una actividad (vence hoy) por usuario de `company_id.expiry_responsible_ids` que esté activo, tenga el grupo `group_expiry_user` y tenga `company_id` en `company_ids`. Cron diario `nextcall` 08:00 hora Argentina (11:00 UTC).

- [ ] **Step 1: Tests** `tests/test_cron.py`:
  - `test_cron_creates_one_per_responsible`: 2 responsables → 2 actividades en la entrada pendiente; ninguna en la no pendiente.
  - `test_cron_no_duplicates`: correr dos veces → sigue en 2.
  - `test_cron_only_listed_responsibles`: usuario con acceso a A y B, responsable solo en B → no recibe actividades de A.
  - `test_cron_no_responsibles_no_activities`: lista vacía → 0 actividades, sin error.
- [ ] **Step 2:** fallar. **Step 3:** implementar. **Step 4:** verde.
- [ ] **Step 5:** commit `feat(stock_expiry_control): cron de alertas`.

### Task 4: App, vistas, wizard y Ajustes

**Files:**
- Create: `wizard/__init__.py`, `wizard/stock_expiry_review_wizard.py`, `wizard/stock_expiry_review_wizard_views.xml`, `views/stock_expiry_entry_views.xml`, `views/stock_expiry_review_views.xml`, `views/menu_views.xml`, `models/res_config_settings.py`, `views/res_config_settings_views.xml`, `tests/test_wizard.py`

**Interfaces:**
- Consumes: `register_review` (Task 1).
- Produces: `stock.expiry.review.wizard` (`entry_id`, `action`, `qty`, `action_confirm()`); `stock.expiry.entry.action_review_remaining/_removed/_sold_out()` abren el wizard con `default_action` (sold_out confirma directo sin wizard); menú raíz `stock_expiry_control.menu_expiry_root` (web_icon del módulo) con submenús Por revisar (acción por defecto, `is_pending`), Calendario, Todos, Retiros (list + pivot de reviews `action = removed`), Configuración → Ajustes (manager).

Lista: `decoration-danger="is_expired"`, `decoration-warning="expiry_date <= (context_today() + relativedelta(days=7)).strftime('%Y-%m-%d')"`, `decoration-info` resto pendiente. Botones de revisión en form y en fila (solo `state == 'open'`; "Quedan unidades" invisible si `is_expired`). Filtros: Vencidos, Esta semana, Este mes, Abiertos, Cerrados, Por revisar; agrupar por empresa/producto/proveedor. Calendario `date_start="expiry_date"`, `color="state"`, `mode="month"`. Ajustes: `expiry_alert_days` y `expiry_responsible_ids` (related a `company_id`, `readonly=False`, dominio usuarios con el grupo).

- [ ] **Step 1: Tests** `tests/test_wizard.py`: `test_wizard_remaining` y `test_wizard_removed` crean el wizard y confirman → mismo efecto que `register_review`; `test_settings_write_company`: setear `expiry_alert_days=7` vía `res.config.settings` → `company.expiry_alert_days == 7`.
- [ ] **Step 2:** fallar. **Step 3:** implementar. **Step 4:** verde + `-u` sin warnings de vistas en el log.
- [ ] **Step 5:** commit `feat(stock_expiry_control): app Vencimientos y Ajustes`.

### Task 5: Contador del ícono, ícono y verificación en `pruebas`

**Files:**
- Create: `static/src/js/expiry_badge_service.js`, `static/src/scss/expiry_badge.scss`, `static/description/icon.png` (desde SVG del skill, glyph "V")
- Modify: `models/stock_expiry_entry.py` (`get_pending_count() -> int`), `__manifest__.py` (assets `web.assets_backend`)

**Interfaces:**
- Produces: `stock.expiry.entry.get_pending_count()` → `search_count(_pending_domain() + [("company_id","in", env.companies.ids)])`, 0 si el usuario no tiene `group_expiry_user`.

Servicio JS adaptado de `stock_branch_transfer/static/src/js/transfer_badge_service.js`: un solo menú (`stock_expiry_control.menu_expiry_root`), refresca cada 60 s, al cambiar de acción y tras RPCs de escritura sobre `stock.expiry.entry`/`stock.expiry.review.wizard`.

- [ ] **Step 1: Test** `test_pending_count` en `tests/test_expiry_entry.py`: 2 pendientes en la empresa activa + 1 en otra → 2; usuario sin grupo → 0.
- [ ] **Step 2:** fallar. **Step 3:** implementar + ícono. **Step 4:** verde.
- [ ] **Step 5:** symlink `.superpowers/overrides/stock_expiry_control`, `-i` en `pruebas`, `docker restart odoo-odoo-1`, verificar en navegador: app con ícono y contador, botón en línea de OC, popup, lista con colores, wizard, Ajustes.
- [ ] **Step 6:** commit `feat(stock_expiry_control): contador del ícono e ícono`.
