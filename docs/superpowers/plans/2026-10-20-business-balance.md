# business_balance — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Módulo Odoo 18 `business_balance` (prefijo `bbl.`): registro de gastos, ingresos manuales, retiros, ajustes de caja y transferencias entre cuentas de dinero, más un dashboard de ganancia neta que junta lo manual con las ventas POS, facturas, cobros de cuenta corriente y compras.

**Architecture:** Modelos propios sin asientos contables. Toda la lectura de fuentes automáticas vive en un `AbstractModel` `bbl.report`, que leen tanto el saldo de las cuentas (`bbl.account.balance`, no almacenado) como el controller del dashboard. Las fuentes se leen en vivo con `sudo()`, filtradas por compañía y por los switches de Ajustes. Los módulos `purchase`, `customer_checking_account` y `checking_account_withdrawals` son opcionales y se detectan por `'<modelo>' in self.env`.

**Tech Stack:** Odoo 18 Community (Python 3.12, XML, OWL, Chart.js), PostgreSQL. Tests con `TransactionCase` en el contenedor local `odoo-odoo-1`, base `test`.

**Spec:** `docs/superpowers/specs/2026-10-20-business-balance-design.md`

## Global Constraints

- Ruta: `/home/alexis/Documents/Github/prometeo-odoo-modules/business_balance/`. Rama `feat/business-balance`, creada desde `main`.
- Antes de empezar, cargar el skill `odoo-prometeo-modules` (convenciones del repo). En la Task 9, además, `odoo-metrics-dashboard`.
- Manifest: `"name": "Balance del Negocio"`, `"version": "18.0.1.0.0"`, `"category": "Accounting"`, `author` `"Alexis Medina"`, `website` `"alexis.medn@gmail.com"`, `license` `"LGPL-3"`, `application: True`.
- `depends`: `["base", "mail", "web", "point_of_sale"]`. **No** depender de `purchase`, `customer_checking_account` ni `checking_account_withdrawals`.
- Prefijos: modelos `bbl.`, campos en modelos heredados `bbl_`, xmlids `bbl_`. Grupo único: `business_balance.group_bbl_user` ("Balance").
- No crear `account.move` ni `account.payment` desde el módulo.
- Docstring en español en cada método. `_("texto %s", arg)`, nunca `%` sobre el string traducible.
- Tipos de movimiento: `income` (Ingreso), `expense` (Gasto), `withdrawal` (Retiro), `adjustment` (Ajuste de caja), `transfer` (Transferencia). Estados: `posted` (Publicado), `cancel` (Anulado).
- Tipos de cuenta: `cash` (Efectivo), `bank` (Banco), `wallet` (Billetera virtual), `other` (Otro). Tipos de categoría: `income` (Ingreso), `expense` (Gasto).
- Medios de pago de cuenta corriente mapeables: `cash`, `transfer`, `card`, `check`, `other`. `payroll_deduction` (solo `caw`) queda sin mapear.
- Timezone para cortes de día: `self.env.user.tz or "America/Argentina/Buenos_Aires"`.
- Comando de tests (todas las tareas):
  ```bash
  docker exec odoo-odoo-1 odoo -c /etc/odoo/odoo.conf -d test -i business_balance,purchase,customer_checking_account,checking_account_withdrawals -u business_balance --test-enable --test-tags /business_balance --stop-after-init --http-port 8079 --workers 0 2>&1 | grep -E "ERROR|FAIL|Ran |tests? |Error" | tail -30
  ```
  PASS = ninguna línea `ERROR`/`FAIL` del módulo y `0 failed, 0 error(s)`. Si Docker no está levantado: `systemctl --user start docker-desktop` y esperar a que `docker ps` muestre `odoo-odoo-1`.
- Commits terminan con:
  ```
  Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_014rTJ8sksid4AGdK4mvZwBQ
  ```
  No se pushea ni se abre PR sin pedido explícito.

## Review Focus

1. **Venta POS a las 22:00 del último día del mes** (en UTC ya es el mes siguiente): tiene que contar en el mes local. Lo cubre `test_pos_late_night_counts_in_local_day` (Task 5).
2. **Devolución POS** (orden negativa): resta de ingresos y su `pos.payment` negativo baja el saldo de la cuenta. Lo cubre `test_pos_refund_subtracts` (Task 5).
3. **Movimiento con fecha anterior a la apertura de la cuenta**: cuenta para la ganancia de su período pero no mueve el saldo. Lo cubre `test_move_before_opening_not_in_balance` (Task 2).
4. **Usuario sin email edita un movimiento** (gotcha de `message_post` en Odoo 18): no tiene que fallar y el cambio queda en el historial. Lo cubre `test_edit_by_user_without_email` (Task 2).
5. **Datos de otra compañía**: movimientos y ventas de otra compañía no aparecen en el resumen filtrado. Lo cubre `test_summary_ignores_other_company` (Task 8).

---

## File Structure

```
business_balance/
  __init__.py                      # models, wizards, controllers
  __manifest__.py
  data/
    ir_sequence.xml                # secuencia de bbl.move (Task 2)
    bbl_category_data.xml          # categorías iniciales, noupdate (Task 1)
  models/
    __init__.py
    bbl_account.py                 # cuenta de dinero y su saldo (Tasks 1, 2, 5)
    bbl_category.py                # categoría ingreso/gasto (Task 1)
    bbl_move.py                    # movimiento manual (Task 2)
    bbl_report.py                  # AbstractModel: fuentes automáticas + resumen (Tasks 5-8)
    res_company.py                 # switches y mapeos (Task 4)
    res_config_settings.py         # (Task 4)
    pos_payment_method.py          # bbl_account_id (Task 4)
    account_journal.py             # bbl_account_id (Task 4)
  wizards/
    __init__.py
    bbl_adjust_wizard.py           # "Ajustar saldo" (Task 3)
  controllers/
    __init__.py
    dashboard_controller.py        # /business_balance/filters y /business_balance/dashboard (Task 9)
  security/
    security.xml                   # grupo + ir.rule por compañía (Task 1)
    ir.model.access.csv
  views/
    bbl_account_views.xml          # (Task 10)
    bbl_category_views.xml         # (Task 10)
    bbl_move_views.xml             # (Task 10)
    bbl_adjust_wizard_views.xml    # (Task 3)
    res_config_settings_views.xml  # (Task 4)
    pos_payment_method_views.xml   # (Task 4)
    account_journal_views.xml      # (Task 4)
    dashboard_views.xml            # ir.actions.client (Task 9)
    menu_views.xml                 # (Task 10)
  static/
    description/icon.png           # (Task 11)
    src/js/dashboard.js            # (Task 9)
    src/xml/dashboard.xml
    src/css/dashboard.css
  tests/
    __init__.py
    common.py                      # BblCommon (Task 1)
    test_install.py                # (Task 1)
    test_move.py                   # (Task 2)
    test_adjust.py                 # (Task 3)
    test_settings.py               # (Task 4)
    test_source_pos.py             # (Task 5)
    test_source_invoices.py        # (Task 6)
    test_source_checking.py        # (Task 7)
    test_summary.py                # (Task 8)
    test_dashboard_controller.py   # (Task 9)
```

---

### Task 0: Rama

- [ ] **Step 1:** `git checkout main && git pull --ff-only && git checkout -b feat/business-balance`
- [ ] **Step 2:** Commitear spec y plan: `git add docs/superpowers/specs/2026-10-20-business-balance-design.md docs/superpowers/plans/2026-10-20-business-balance.md && git commit -m "docs(bbl): diseño y plan de business_balance"` (con las líneas de atribución).

---

### Task 1: Esqueleto, cuentas, categorías y seguridad

**Files:**
- Create: `__init__.py`, `__manifest__.py`, `models/__init__.py`, `models/bbl_account.py`, `models/bbl_category.py`, `security/security.xml`, `security/ir.model.access.csv`, `data/bbl_category_data.xml`, `tests/__init__.py`, `tests/common.py`, `tests/test_install.py`

**Interfaces:**
- Produces:
  - `bbl.account`: `name` (Char, req), `account_type` (Selection, req, default `cash`), `company_id` (req, default compañía actual), `currency_id` (related `company_id.currency_id`), `opening_balance` (Monetary, default 0), `opening_date` (Date, req, default hoy), `active`, `balance` (Monetary, compute `_compute_balance`, **no store**). `_inherit = ["mail.thread"]`, `tracking=True` en todo lo editable. En esta task `balance = opening_balance`.
  - `bbl.category`: `name` (req), `category_type` (Selection, req), `company_id` (default compañía actual, puede quedar vacío = compartida), `active`, `mail.thread` con tracking.
  - Grupo `business_balance.group_bbl_user` con `base.user_admin` incluido. `ir.rule` global `[('company_id', 'in', company_ids)]` en `bbl.account`; en `bbl.category` `['|', ('company_id', '=', False), ('company_id', 'in', company_ids)]`.
  - `tests/common.py` → `BblCommon(AccountTestInvoicingCommon)` (de `odoo.addons.account.tests.common`), `@tagged("post_install", "-at_install")`. Expone `cls.company = cls.company_data["company"]`, agrega el grupo al usuario, `cls.cash` (Caja, `cash`, apertura 1000 el 2026-01-01), `cls.bank` (Banco, `bank`, apertura 0 el 2026-01-01), `cls.cat_rent` (Alquiler, gasto), `cls.cat_salary` (Sueldos, gasto), `cls.cat_other_income` (Otros ingresos, ingreso), `cls.bbl_user` (`new_test_user` con `base.group_user,business_balance.group_bbl_user`, sin `base.group_system`, con acceso a `cls.company`), y helpers `_move(move_type, amount, account=None, date="2026-10-10", **vals) -> bbl.move` y `_summary(date_from="2026-10-01", date_to="2026-10-31") -> dict` (llama a `bbl.report.get_summary`; se usa desde la Task 8).
- Categorías iniciales (`noupdate="1"`, sin compañía): gastos Alquiler, Sueldos, Servicios, Impuestos, Otros gastos; ingreso Otros ingresos.

- [ ] **Step 1: Test que falla** en `tests/test_install.py`:

```python
def test_models_and_group(self):
    self.assertIn("bbl.account", self.env)
    self.assertTrue(self.env.user.has_group("business_balance.group_bbl_user"))

def test_seed_categories(self):
    names = self.env["bbl.category"].search([("category_type", "=", "expense")]).mapped("name")
    for name in ["Alquiler", "Sueldos", "Servicios", "Impuestos", "Otros gastos"]:
        self.assertIn(name, names)

def test_new_account_balance_is_opening(self):
    self.assertEqual(self.cash.balance, 1000)
```

- [ ] **Step 2:** Correr el comando de tests. Expected: falla la instalación (módulo inexistente).
- [ ] **Step 3:** Implementar los archivos listados.
- [ ] **Step 4:** Correr el comando de tests. Expected: PASS.
- [ ] **Step 5:** Commit `feat(bbl): esqueleto, cuentas, categorías y seguridad`.

---

### Task 2: Movimientos manuales

**Files:**
- Create: `models/bbl_move.py`, `data/ir_sequence.xml`, `tests/test_move.py`
- Modify: `models/bbl_account.py` (`_compute_balance`), `security/*` (acceso + `ir.rule` de `bbl.move`), `__manifest__.py`

**Interfaces:**
- Produces:
  - `bbl.move` (`mail.thread`, `_order = "date desc, id desc"`): `name` (secuencia `bbl.move`, prefijo `MOV/%(year)s/`), `date` (req, default hoy), `move_type` (req), `account_id` (req), `dest_account_id`, `category_id`, `amount` (Monetary, req), `note`, `user_id` (default usuario actual), `company_id` (related `account_id.company_id`, store), `currency_id`, `state` (default `posted`). Tracking en `date`, `move_type`, `account_id`, `dest_account_id`, `category_id`, `amount`, `note`, `state`.
  - `bbl.move.action_cancel()` → `state = "cancel"`.
  - `bbl.move._bbl_signed_flows() -> dict[int, float]`: por `account_id`, el efecto en saldo de los movimientos publicados del recordset (ingreso +, gasto −, retiro −, ajuste ±amount, transferencia −origen/+destino).
  - `bbl.account._compute_balance`: `opening_balance` + `_bbl_signed_flows()` de los movimientos publicados de la cuenta (como origen o destino) con `date >= opening_date`.
- Reglas (`@api.constrains`, `ValidationError`):
  - `amount > 0`, salvo `adjustment`, que solo exige `amount != 0`.
  - `transfer` exige `dest_account_id` distinto de `account_id`. Otros tipos no llevan `dest_account_id`.
  - `income`/`expense` exigen `category_id` con `category_type` igual al tipo del movimiento. `withdrawal`/`adjustment`/`transfer` no llevan categoría.
- `write` sobre un movimiento `cancel` → `UserError("Un movimiento anulado no se puede editar.")`. No se puede volver a publicar: se carga uno nuevo.
- `unlink` → `UserError("Los movimientos no se borran: anulalos.")` salvo `self.env.user.has_group("base.group_system")`.

- [ ] **Step 1: Tests que fallan** en `tests/test_move.py`:

```python
def test_balance_by_type(self):
    self._move("income", 500, category_id=self.cat_other_income.id)
    self._move("expense", 200, category_id=self.cat_rent.id)
    self._move("withdrawal", 100)
    self._move("transfer", 300, dest_account_id=self.bank.id)
    self._move("adjustment", -50)
    self.assertEqual(self.cash.balance, 1000 + 500 - 200 - 100 - 300 - 50)
    self.assertEqual(self.bank.balance, 300)

def test_cancel_excluded_and_locked(self):
    move = self._move("expense", 200, category_id=self.cat_rent.id)
    move.action_cancel()
    self.assertEqual(self.cash.balance, 1000)
    with self.assertRaises(UserError):
        move.amount = 10

def test_unlink_blocked(self):
    move = self._move("withdrawal", 100)
    with self.assertRaises(UserError):
        move.with_user(self.bbl_user).unlink()

def test_constraints(self):
    with self.assertRaises(ValidationError):
        self._move("expense", 0, category_id=self.cat_rent.id)
    with self.assertRaises(ValidationError):
        self._move("transfer", 10, dest_account_id=self.cash.id)
    with self.assertRaises(ValidationError):
        self._move("expense", 10, category_id=self.cat_other_income.id)
    with self.assertRaises(ValidationError):
        self._move("income", 10)  # sin categoría

def test_move_before_opening_not_in_balance(self):
    self._move("expense", 200, category_id=self.cat_rent.id, date="2025-12-31")
    self.assertEqual(self.cash.balance, 1000)

def test_edit_by_user_without_email(self):
    user = new_test_user(self.env, login="bbl_noemail", groups="base.group_user,business_balance.group_bbl_user",
                         company_id=self.company.id, company_ids=[self.company.id])
    user.partner_id.email = False
    move = self._move("expense", 200, category_id=self.cat_rent.id)
    move.with_user(user).amount = 250
    self.assertEqual(self.cash.balance, 750)
    self.assertTrue(move.message_ids.tracking_value_ids.filtered(lambda t: t.field_id.name == "amount"))
```

- [ ] **Step 2:** Correr el comando de tests. Expected: FAIL (`bbl.move` no existe).
- [ ] **Step 3:** Implementar. Si `test_edit_by_user_without_email` falla por email, aplicar el patrón de `cvi.audit.mixin` (`collections_from_vendors_installments`): post con `sudo()` y `author_id` explícito.
- [ ] **Step 4:** Correr el comando de tests. Expected: PASS.
- [ ] **Step 5:** Commit `feat(bbl): movimientos manuales con historial y saldo`.

---

### Task 3: Asistente "Ajustar saldo"

**Files:**
- Create: `wizards/__init__.py`, `wizards/bbl_adjust_wizard.py`, `views/bbl_adjust_wizard_views.xml`, `tests/test_adjust.py`
- Modify: `__init__.py`, `security/ir.model.access.csv`, `__manifest__.py`, `models/bbl_account.py`

**Interfaces:**
- Consumes: `bbl.account.balance`, `bbl.move` (Task 2).
- Produces:
  - `bbl.adjust.wizard` (Transient): `account_id` (req), `current_balance` (related `account_id.balance`), `real_amount` (Monetary, req), `date` (default hoy), `note`.
  - `bbl.adjust.wizard.action_confirm()`: crea `bbl.move` `adjustment` con `amount = real_amount - account_id.balance`. Si la diferencia es 0 → `UserError("El saldo ya coincide con el monto contado.")`. Devuelve `{"type": "ir.actions.act_window_close"}`.
  - `bbl.account.action_open_adjust()`: abre el asistente con `default_account_id`.

- [ ] **Step 1: Tests que fallan:**

```python
def test_adjust_down_and_up(self):
    wiz = self.env["bbl.adjust.wizard"].create({"account_id": self.cash.id, "real_amount": 940})
    wiz.action_confirm()
    move = self.env["bbl.move"].search([("move_type", "=", "adjustment"), ("account_id", "=", self.cash.id)])
    self.assertEqual(move.amount, -60)
    self.assertEqual(self.cash.balance, 940)

def test_adjust_no_difference(self):
    wiz = self.env["bbl.adjust.wizard"].create({"account_id": self.cash.id, "real_amount": 1000})
    with self.assertRaises(UserError):
        wiz.action_confirm()
```

- [ ] **Step 2:** Correr. Expected: FAIL.
- [ ] **Step 3:** Implementar (vista: formulario con saldo actual de solo lectura, monto real, fecha, nota, botones Confirmar/Cancelar).
- [ ] **Step 4:** Correr. Expected: PASS.
- [ ] **Step 5:** Commit `feat(bbl): asistente de ajuste de saldo`.

---

### Task 4: Ajustes y mapeos de cuentas

**Files:**
- Create: `models/res_company.py`, `models/res_config_settings.py`, `models/pos_payment_method.py`, `models/account_journal.py`, `views/res_config_settings_views.xml`, `views/pos_payment_method_views.xml`, `views/account_journal_views.xml`, `tests/test_settings.py`
- Modify: `models/__init__.py`, `__manifest__.py`

**Interfaces:**
- Produces:
  - `res.company`: `bbl_include_pos`, `bbl_include_invoices`, `bbl_include_checking`, `bbl_purchases_subtract` (Boolean, default `True`); `bbl_method_cash_account_id`, `bbl_method_transfer_account_id`, `bbl_method_card_account_id`, `bbl_method_check_account_id`, `bbl_method_other_account_id` (Many2one `bbl.account`, dominio por compañía).
  - `res.company._bbl_method_account(payment_method: str) -> bbl.account` (vacío si no hay mapeo o es `payroll_deduction`).
  - `res.config.settings`: los mismos campos como `related="company_id.<campo>", readonly=False`, más `bbl_has_checking` y `bbl_has_purchase` (Boolean compute: `'cca.payment' in self.env or 'caw.payment' in self.env` / `'purchase.order' in self.env`) para ocultar sus bloques.
  - `pos.payment.method.bbl_account_id` y `account.journal.bbl_account_id` (Many2one `bbl.account`), visibles en sus formularios solo para `group_bbl_user`.
- Vista de Ajustes: bloque "Balance" (`<app>` propia) con: Incluir ventas POS · Incluir facturas fuera del POS · Incluir cobros de cuenta corriente + mapeo por medio de pago (invisible si `not bbl_has_checking`) · **Las compras de inventario restan del balance** (invisible si `not bbl_has_purchase`).

- [ ] **Step 1: Tests que fallan:**

```python
def test_defaults_on(self):
    for field in ["bbl_include_pos", "bbl_include_invoices", "bbl_include_checking", "bbl_purchases_subtract"]:
        self.assertTrue(self.company[field])

def test_method_account(self):
    self.company.bbl_method_transfer_account_id = self.bank
    self.assertEqual(self.company._bbl_method_account("transfer"), self.bank)
    self.assertFalse(self.company._bbl_method_account("payroll_deduction"))

def test_settings_related(self):
    settings = self.env["res.config.settings"].with_company(self.company).create({"bbl_purchases_subtract": False})
    settings.execute()
    self.assertFalse(self.company.bbl_purchases_subtract)
```

- [ ] **Step 2:** Correr. Expected: FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Correr. Expected: PASS.
- [ ] **Step 5:** Commit `feat(bbl): ajustes y mapeo de medios de pago a cuentas`.

---

### Task 5: `bbl.report` — ventas POS

**Files:**
- Create: `models/bbl_report.py`, `tests/test_source_pos.py`
- Modify: `models/__init__.py`, `models/bbl_account.py` (`_compute_balance` suma `bbl.report._bbl_account_inflows`)

**Interfaces:**
- Consumes: switches y `bbl_account_id` de la Task 4.
- Produces (`bbl.report`, `AbstractModel`; todos los métodos leen con `sudo()`):
  - `_bbl_bounds(date_from: date, date_to: date) -> tuple[datetime, datetime]`: `[date_from 00:00 local, date_to+1 00:00 local)` convertidos a UTC naive.
  - `_bbl_companies(company_ids: list[int], flag: str) -> list[int]`: las compañías de la lista con `flag` activo.
  - `_bbl_income_sources(date_from, date_to, company_ids) -> list[dict]`: `[{"key": "pos", "label": "Ventas POS", "amount": float}, ...]`. En esta task solo `pos`: suma de `pos.order.amount_total` con `state in ("paid", "done", "invoiced")` y `date_order` en los bounds, para compañías con `bbl_include_pos`. Si es 0, no se incluye la clave.
  - `_bbl_account_inflows(accounts: bbl.account) -> dict[int, float]`: cobros automáticos por cuenta con fecha ≥ `opening_date` de cada cuenta. En esta task: `pos.payment.amount` agrupado por `payment_method_id.bbl_account_id`, con la orden en los estados de arriba y `payment_date >= opening_date` local.
  - `_bbl_unmapped(date_from, date_to, company_ids) -> float`: cobros del período cuyo medio no tiene cuenta. En esta task: `pos.payment` con `payment_method_id.bbl_account_id` vacío.
- Fixture POS dentro del test: `pos.payment.method` (efectivo, `journal_id = cls.company_data["default_journal_cash"]`, `bbl_account_id = cls.cash`), otro sin cuenta (tarjeta, diario banco), `pos.config` con ambos, `pos.session` abierta. Helper `_pos_order(amount, method, date_order)` que crea `pos.order` con `state="paid"`, `amount_total = amount_paid = amount`, `amount_tax = amount_return = 0`, y su `pos.payment`. No pasar por el flujo de pago del POS: si `create` pide más campos obligatorios, completarlos.

- [ ] **Step 1: Tests que fallan:**

```python
def test_pos_income_and_balance(self):
    self._pos_order(800, self.pm_cash, "2026-10-05 15:00:00")
    self._pos_order(200, self.pm_card, "2026-10-06 15:00:00")
    sources = {s["key"]: s["amount"] for s in self.env["bbl.report"]._bbl_income_sources(date(2026, 10, 1), date(2026, 10, 31), [self.company.id])}
    self.assertEqual(sources["pos"], 1000)
    self.assertEqual(self.cash.balance, 1000 + 800)
    self.assertEqual(self.env["bbl.report"]._bbl_unmapped(date(2026, 10, 1), date(2026, 10, 31), [self.company.id]), 200)

def test_pos_switch_off(self):
    self.company.bbl_include_pos = False
    self._pos_order(800, self.pm_cash, "2026-10-05 15:00:00")
    sources = self.env["bbl.report"]._bbl_income_sources(date(2026, 10, 1), date(2026, 10, 31), [self.company.id])
    self.assertFalse([s for s in sources if s["key"] == "pos"])

def test_pos_late_night_counts_in_local_day(self):
    self.env.user.tz = "America/Argentina/Buenos_Aires"
    self._pos_order(500, self.pm_cash, "2026-11-01 01:00:00")  # 31/10 22:00 local
    sources = {s["key"]: s["amount"] for s in self.env["bbl.report"]._bbl_income_sources(date(2026, 10, 1), date(2026, 10, 31), [self.company.id])}
    self.assertEqual(sources["pos"], 500)

def test_pos_refund_subtracts(self):
    self._pos_order(800, self.pm_cash, "2026-10-05 15:00:00")
    self._pos_order(-300, self.pm_cash, "2026-10-07 15:00:00")
    sources = {s["key"]: s["amount"] for s in self.env["bbl.report"]._bbl_income_sources(date(2026, 10, 1), date(2026, 10, 31), [self.company.id])}
    self.assertEqual(sources["pos"], 500)
    self.assertEqual(self.cash.balance, 1500)

def test_pos_before_opening_not_in_balance(self):
    self._pos_order(800, self.pm_cash, "2025-12-15 15:00:00")
    self.assertEqual(self.cash.balance, 1000)
```

- [ ] **Step 2:** Correr. Expected: FAIL.
- [ ] **Step 3:** Implementar. Agrupar con `_read_group`; no iterar órdenes una por una.
- [ ] **Step 4:** Correr. Expected: PASS.
- [ ] **Step 5:** Commit `feat(bbl): ventas POS como fuente automática`.

---

### Task 6: `bbl.report` — facturas fuera del POS

**Files:**
- Create: `tests/test_source_invoices.py`
- Modify: `models/bbl_report.py`

**Interfaces:**
- Consumes: `_bbl_bounds`, `_bbl_companies`, `_bbl_income_sources`, `_bbl_account_inflows`, `_bbl_unmapped` (Task 5).
- Produces (extiende los mismos métodos):
  - Fuente `{"key": "invoices", "label": "Facturas"}`: `account.move` con `move_type in ("out_invoice", "out_refund")`, `state = "posted"`, `pos_order_ids` vacío, `invoice_date` en rango (Date, sin bounds de hora), suma de `amount_total_signed`. Solo compañías con `bbl_include_invoices`.
  - Inflows: `account.payment` con `payment_type = "inbound"`, `partner_type = "customer"`, `state in ("in_process", "paid")`, `pos_session_id` vacío, agrupado por `journal_id.bbl_account_id`, `date >= opening_date`. Pagos sin cuenta mapeada en el período van a `_bbl_unmapped`.

- [ ] **Step 1: Tests que fallan:**

```python
def test_invoice_income(self):
    inv = self.init_invoice("out_invoice", amounts=[1000], invoice_date="2026-10-10", post=True)
    refund = self.init_invoice("out_refund", amounts=[200], invoice_date="2026-10-11", post=True)
    sources = {s["key"]: s["amount"] for s in self._sources()}
    self.assertEqual(sources["invoices"], inv.amount_total_signed + refund.amount_total_signed)

def test_pos_invoice_excluded(self):
    inv = self.init_invoice("out_invoice", amounts=[1000], invoice_date="2026-10-10", post=True)
    inv.pos_order_ids = [(4, self._pos_order(1000, self.pm_cash, "2026-10-10 15:00:00").id)]  # helper de Task 5, movido a common.py
    self.assertFalse([s for s in self._sources() if s["key"] == "invoices"])

def test_customer_payment_moves_balance(self):
    self.company_data["default_journal_bank"].bbl_account_id = self.bank
    self._customer_payment(500, self.company_data["default_journal_bank"], "2026-10-12")
    self._customer_payment(70, self.company_data["default_journal_cash"], "2026-10-12")  # diario sin mapear
    self.assertEqual(self.bank.balance, 500)
    self.assertEqual(self.env["bbl.report"]._bbl_unmapped(date(2026, 10, 1), date(2026, 10, 31), [self.company.id]), 70)
```

  `_sources()` y `_customer_payment(amount, journal, date)` (crea y publica un `account.payment` entrante de cliente) son helpers de este archivo. Mover `_pos_order` y la fixture POS de la Task 5 a `common.py` en este step.
- [ ] **Step 2:** Correr. Expected: FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Correr. Expected: PASS (incluidos los de la Task 5).
- [ ] **Step 5:** Commit `feat(bbl): facturas fuera del POS y cobros de clientes`.

---

### Task 7: `bbl.report` — cobros de cuenta corriente (opcional)

**Files:**
- Create: `tests/test_source_checking.py`
- Modify: `models/bbl_report.py`

**Interfaces:**
- Consumes: `res.company._bbl_method_account` (Task 4), métodos de la Task 5.
- Produces:
  - Fuente `{"key": "checking", "label": "Cuenta corriente"}`: suma de `cca.payment.amount` + `caw.payment.amount` con `state = "posted"` y `date` en rango, cada modelo solo si `'<modelo>' in self.env`. Solo compañías con `bbl_include_checking`.
  - Inflows: por `payment_method` → `company._bbl_method_account(method)`, `date >= opening_date`. Medio sin mapeo → `_bbl_unmapped`.
- Cada test arranca con `if "cca.payment" not in self.env: self.skipTest("customer_checking_account no instalado")` (ídem `caw`).

- [ ] **Step 1: Tests que fallan:**

```python
def test_cca_payment_income_and_balance(self):
    self.company.bbl_method_cash_account_id = self.cash
    self._cca_payment(300, "cash", "2026-10-15")
    self._cca_payment(50, "card", "2026-10-15")
    sources = {s["key"]: s["amount"] for s in self._sources()}
    self.assertEqual(sources["checking"], 350)
    self.assertEqual(self.cash.balance, 1300)
    self.assertEqual(self._unmapped(), 50)

def test_caw_payment_counts(self):
    self._caw_payment(400, "transfer", "2026-10-15")
    sources = {s["key"]: s["amount"] for s in self._sources()}
    self.assertEqual(sources["checking"], 400)

def test_checking_switch_off(self):
    self.company.bbl_include_checking = False
    self._cca_payment(300, "cash", "2026-10-15")
    self.assertFalse([s for s in self._sources() if s["key"] == "checking"])
```

  `_cca_payment` crea la cuenta con `env["cca.account"]._get_or_create(partner, company)` (partner con `vat`) y un `cca.payment` (queda `posted` al crearse). `_caw_payment` habilita el partner (`caw_enabled = True`), crea el `caw.payment` y llama `action_post()`. Leer el modelo de cada módulo si algún campo obligatorio falta.
- [ ] **Step 2:** Correr. Expected: FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Correr. Expected: PASS.
- [ ] **Step 5:** Commit `feat(bbl): cobros de cuenta corriente como fuente opcional`.

---

### Task 8: `bbl.report` — compras y resumen

**Files:**
- Create: `tests/test_summary.py`
- Modify: `models/bbl_report.py`

**Interfaces:**
- Consumes: todo lo anterior.
- Produces:
  - `_bbl_purchases(date_from, date_to, company_ids) -> float`: suma de `purchase.order.amount_total` con `state in ("purchase", "done")` y `date_approve` en los bounds, solo si `'purchase.order' in self.env` y para compañías con `bbl_purchases_subtract`.
  - `get_summary(date_from: date, date_to: date, company_ids: list[int]) -> dict`:
    ```
    {
      "income": float, "expense": float, "net": float,
      "withdrawals": float, "adjustments": float, "kept": float,
      "income_by_origin": [{"key", "label", "amount"}],     # fuentes automáticas + una entrada por categoría de ingreso manual (key "cat_<id>")
      "expense_by_category": [{"key", "label", "amount"}],  # "purchases" ("Compras de inventario") si > 0 + una por categoría de gasto
      "unmapped": float,
      "accounts": [{"id", "name", "account_type", "balance"}],  # cuentas activas de las compañías
    }
    ```
    `net = income − expense`; `kept = net − withdrawals`; `adjustments` = suma con signo de los ajustes del período. Solo movimientos `posted`. Listas ordenadas por `amount` desc.
  - `get_dashboard(date_from: date, date_to: date, company_ids: list[int]) -> dict`: `{"current": get_summary(...), "previous": {"income", "expense", "net"}, "variation": {"income", "expense", "net"}}`. Período anterior: mismo largo en días, terminando el día antes de `date_from`. Variación = `(actual − anterior) / abs(anterior) * 100`, redondeada a 1 decimal; `None` si el anterior es 0.

- [ ] **Step 1: Tests que fallan:**

```python
def test_net_formula(self):
    self._move("income", 500, category_id=self.cat_other_income.id)
    self._move("expense", 900, category_id=self.cat_rent.id)
    self._move("withdrawal", 100)
    self._move("adjustment", -40)
    self._move("transfer", 50, dest_account_id=self.bank.id)
    self._pos_order(2000, self.pm_cash, "2026-10-05 15:00:00")
    s = self._summary()
    self.assertEqual((s["income"], s["expense"], s["net"]), (2500, 900, 1600))
    self.assertEqual((s["withdrawals"], s["kept"], s["adjustments"]), (100, 1500, -40))

def test_purchases_switch(self):
    po = self._confirmed_po(600, "2026-10-08 15:00:00")  # escribe date_approve después de button_confirm
    self.assertEqual(self._summary()["expense"], po.amount_total)
    self.assertEqual(self.cash.balance, 1000)  # las compras no mueven saldos
    self.company.bbl_purchases_subtract = False
    self.assertEqual(self._summary()["expense"], 0)

def test_cancelled_move_not_in_summary(self):
    self._move("expense", 900, category_id=self.cat_rent.id).action_cancel()
    self.assertEqual(self._summary()["expense"], 0)

def test_previous_period_variation(self):
    self._move("income", 1000, category_id=self.cat_other_income.id, date="2026-09-10")
    self._move("income", 1500, category_id=self.cat_other_income.id, date="2026-10-10")
    d = self.env["bbl.report"].get_dashboard(date(2026, 10, 1), date(2026, 10, 31), [self.company.id])
    self.assertEqual(d["previous"]["income"], 1000)  # 31 días: 2026-08-31 a 2026-09-30
    self.assertEqual(d["variation"]["income"], 50.0)
    self.assertIsNone(d["variation"]["expense"])

def test_summary_ignores_other_company(self):
    other = self.company_data_2["company"]  # AccountTestInvoicingCommon trae una segunda compañía
    acc = self.env["bbl.account"].create({"name": "Caja 2", "company_id": other.id, "opening_date": "2026-01-01"})
    self.env["bbl.move"].create({"move_type": "expense", "amount": 999, "account_id": acc.id,
                                 "category_id": self.cat_rent.id, "date": "2026-10-10"})
    self.assertEqual(self._summary()["expense"], 0)
```

  Si `company_data_2` no existe en esta versión de `AccountTestInvoicingCommon`, crear la segunda compañía con `cls.setup_other_company()`.
- [ ] **Step 2:** Correr. Expected: FAIL.
- [ ] **Step 3:** Implementar.
- [ ] **Step 4:** Correr. Expected: PASS.
- [ ] **Step 5:** Commit `feat(bbl): compras y resumen de ganancia`.

---

### Task 9: Dashboard (controller + OWL)

Cargar el skill `odoo-metrics-dashboard` antes de escribir el frontend. Tomar como base la estructura de `customer_checking_account/static/src/` (es el dashboard más chico del repo).

**Files:**
- Create: `controllers/__init__.py`, `controllers/dashboard_controller.py`, `views/dashboard_views.xml`, `static/src/js/dashboard.js`, `static/src/xml/dashboard.xml`, `static/src/css/dashboard.css`, `tests/test_dashboard_controller.py`
- Modify: `__init__.py`, `__manifest__.py` (`assets` → `web.assets_backend` con los tres archivos)

**Interfaces:**
- Consumes: `bbl.report.get_dashboard` (Task 8).
- Produces:
  - `BblDashboardController._check_access(env)`: `AccessError` si el usuario no tiene `business_balance.group_bbl_user`.
  - `BblDashboardController._bbl_company_ids(env, company) -> list[int]`: `env.companies.ids` si `company` es `"all"`/vacío; si no, `[int(company)]` validando que esté en `env.companies`.
  - `POST /business_balance/filters` (json, `auth="user"`): `{"companies": [{"id", "name"}]}`.
  - `POST /business_balance/dashboard` (json, `auth="user"`, params `start_date`, `end_date` como `YYYY-MM-DD`, `company`): devuelve `get_dashboard(...)` y además `currency_symbol`.
  - Client action tag `business_balance.dashboard` (`ir.actions.client` `action_bbl_dashboard`).
- Pantalla (layout A aprobado):
  1. Filtros: rango de fechas (default: mes actual, calculado en hora local) y empresa.
  2. Tres tarjetas: **Ingresos**, **Gastos**, **Ganancia neta** (verde si ≥ 0, rojo si < 0), cada una con "% vs período anterior" o "—" si la variación es `None`.
  3. Franja: Ganancia neta · Retiros · **Quedó en el negocio** · Diferencias de caja.
  4. Si `unmapped > 0`: aviso "Hay $X en cobros sin cuenta asignada", con la indicación "Asigná una cuenta en el medio de pago o en Ajustes › Balance".
  5. Dos gráficos de barras horizontales (Chart.js): **Ingresos por origen** y **Gastos por categoría**.
  6. **Saldos por cuenta**: una tarjeta por cuenta con nombre, tipo y saldo.

- [ ] **Step 1: Tests que fallan** (llamando a los helpers del controller con `self.env`, como en `customer_checking_account/tests/test_dashboard_controller.py`):

```python
def test_access_denied_without_group(self):
    user = new_test_user(self.env, login="bbl_nogroup", groups="base.group_user")
    with self.assertRaises(AccessError):
        self._controller()._check_access(self.env(user=user))

def test_company_ids(self):
    ctrl = self._controller()
    self.assertEqual(ctrl._bbl_company_ids(self.env, str(self.company.id)), [self.company.id])
    with self.assertRaises(AccessError):
        ctrl._bbl_company_ids(self.env, "999999")
```

- [ ] **Step 2:** Correr. Expected: FAIL.
- [ ] **Step 3:** Implementar controller, acción y frontend.
- [ ] **Step 4:** Correr. Expected: PASS.
- [ ] **Step 5: Verificación manual en el navegador.** `docker restart odoo-odoo-1`, actualizar el módulo en la base local de desarrollo, abrir Balance › Dashboard. Comprobar: carga sin errores en consola, las tarjetas coinciden con `get_dashboard` para el mismo rango, el cambio de empresa refresca, scroll en ancho de celular (DevTools 390 px) y tema claro.
- [ ] **Step 6:** Commit `feat(bbl): dashboard de ganancia`.

---

### Task 10: Vistas y menú

**Files:**
- Create: `views/bbl_account_views.xml`, `views/bbl_category_views.xml`, `views/bbl_move_views.xml`, `views/menu_views.xml`
- Modify: `models/bbl_move.py` (`action_new_move`), `__manifest__.py`, `tests/test_move.py`

**Interfaces:**
- Consumes: modelos de las Tasks 1-3, acción del dashboard (Task 9).
- Produces:
  - `bbl.move.action_new_move()` (`@api.model`): lee `self.env.context["bbl_move_type"]` y devuelve un `act_window` al formulario de `bbl.move` con `default_move_type`.
- Menú raíz **Balance** (`application`, `groups="business_balance.group_bbl_user"`):
  1. **Dashboard** (secuencia 1, acción por defecto del menú raíz).
  2. **Movimientos**: lista (fecha, número, tipo, cuenta, destino, categoría, monto con suma, usuario, estado; anulados en gris). Botones de cabecera `display="always"`: Gasto, Ingreso, Retiro, Transferencia (llaman `action_new_move` con `context="{'bbl_move_type': '...'}"`). Filtros por tipo, "Este mes", "Anulados"; agrupar por tipo, cuenta y categoría.
  3. **Cuentas**: lista con saldo; formulario con botón **Ajustar saldo** y smart button a sus movimientos.
  4. **Configuración › Categorías**.
- Formulario de movimiento: `dest_account_id` visible solo en `transfer`; `category_id` visible y obligatorio solo en `income`/`expense`, con dominio por `category_type`; botón **Anular** visible si `state == 'posted'`; todo `readonly` si `state == 'cancel'`; chatter.

- [ ] **Step 1: Test que falla:**

```python
def test_action_new_move(self):
    action = self.env["bbl.move"].with_context(bbl_move_type="expense").action_new_move()
    self.assertEqual(action["context"]["default_move_type"], "expense")
    self.assertEqual(action["res_model"], "bbl.move")
```

- [ ] **Step 2:** Correr. Expected: FAIL.
- [ ] **Step 3:** Implementar vistas y menú.
- [ ] **Step 4:** Correr. Expected: PASS (la instalación valida el XML de todas las vistas).
- [ ] **Step 5: Verificación manual:** cargar un gasto desde el botón de la lista y comprobar que tarda menos de un minuto; editar el monto y ver el cambio en el chatter; anular y ver que queda gris y bloqueado.
- [ ] **Step 6:** Commit `feat(bbl): vistas y menú`.

---

### Task 11: Icono y verificación final

- [ ] **Step 1:** Generar `static/description/icon.png` con el pipeline del skill `odoo-prometeo-modules` (plantilla SVG Cyber-Glassmorphic). Motivo: balanza o gráfico de barras con signo $.
- [ ] **Step 2:** Correr el comando de tests completo. Expected: PASS.
- [ ] **Step 3:** Instalar en una base local limpia **sin** `purchase` ni cuenta corriente: `docker exec odoo-odoo-1 odoo -c /etc/odoo/odoo.conf -d bbl_min -i business_balance --stop-after-init --http-port 8079 --workers 0`. Expected: instala sin errores; en Ajustes › Balance no aparecen los bloques de compras ni de cuenta corriente; el dashboard carga.
- [ ] **Step 4:** Commit `feat(bbl): icono del módulo`.
