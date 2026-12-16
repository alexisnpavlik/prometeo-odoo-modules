# business_balance — Rediseño a Rentabilidad: plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Convertir `business_balance` en una pantalla única de rentabilidad (Ventas − Compras − Gastos) con gastos editables en el lugar, gastos fijos que se repiten solos, selector Sin/Con IVA y multiempresa.

**Architecture:** Dos modelos nuevos (`bbl.expense`, `bbl.recurring`) reemplazan a `bbl.account`/`bbl.move`. `bbl.report` se recorta a ventas, compras y gastos por mes, con IVA por empresa. Una acción OWL (`business_balance.profit_screen`) lee por un controlador JSON y escribe por el servicio `orm`.

**Tech Stack:** Odoo 18 Community, Python, OWL 2, Chart.js (`web.chartjs_lib`).

**Spec:** `docs/superpowers/specs/2026-12-16-business-balance-rediseno-design.md`

## Global Constraints

- Prefijo de modelos `bbl.`; grupo único `business_balance.group_bbl_user`.
- No crear `account.move` ni `account.payment`.
- Textos de la interfaz en español rioplatense, sin jerga contable ("Este mes ganaste", "Este mes perdiste", "a confirmar").
- Moneda: no se convierte. Si "Todas" mezcla monedas, se muestra aviso y no se suma.
- `depends` no suma `purchase`: se detecta con `"purchase.order" in self.env`.
- Ajustes como `<app string="Rentabilidad" name="business_balance">` con un `<block>` por sección.
- Docstring en toda función Python. Sin comentarios obvios.
- Commits sin línea `Co-Authored-By`.
- Comando de tests (PASS = `0 failed, 0 error(s)` y ninguna línea `ERROR`/`FAIL` del módulo):
  ```bash
  docker exec odoo-odoo-1 odoo -c /etc/odoo/odoo.conf -d test -i business_balance,purchase -u business_balance --test-enable --test-tags /business_balance --stop-after-init --http-port 8079 --workers 0 --logfile=/dev/stdout 2>&1 | grep -E "ERROR|FAIL|Ran |tests? |Error" | tail -30
  ```
  El módulo se carga de `/mnt/local-addons/business_balance`, symlink a este worktree. Si Docker no responde: `systemctl --user start docker-desktop`.

## Review Focus

1. **Mes sin ventas**: `purchases_pct` no divide por cero → `None`, la pantalla muestra "—". Test en Task 4.
2. **Venta a las 23:30 del último día del mes** (hora Argentina) cuenta en ese mes, no en el siguiente. Test en Task 4.
3. **Cron y pantalla generan el mismo fijo a la vez**: nunca dos gastos del mismo fijo en el mismo mes (restricción SQL). Test en Task 3.
4. **"Todas" con una sola empresa activa** (`web_single_company_select`): suma todas las empresas del usuario y permite editar un gasto de otra empresa. Tests en Task 5 y verificación en Task 7.
5. **Usuario con acceso a una sola empresa** que pide otra por id → `AccessError`; con "Todas" solo ve las suyas. Test en Task 5.

---

### Task 1: Sacar cuentas de dinero y dejar el módulo instalable

Elimina todo lo que no es rentabilidad. Al terminar, el módulo instala vacío (sin pantalla nueva todavía).

**Files:**
- Delete: `models/bbl_account.py`, `models/bbl_move.py`, `models/account_journal.py`, `models/pos_payment_method.py`, `wizards/` (carpeta), `views/bbl_account_views.xml`, `views/bbl_move_views.xml`, `views/bbl_adjust_wizard_views.xml`, `views/account_journal_views.xml`, `views/pos_payment_method_views.xml`, `data/ir_sequence.xml`, `tests/test_adjust.py`, `tests/test_move.py`, `tests/test_source_checking.py`, `tests/test_source_pos.py`, `tests/test_source_invoices.py`, `tests/test_summary.py`, `tests/test_dashboard_controller.py`, `tests/test_settings.py`
- Modify: `__init__.py`, `models/__init__.py`, `models/bbl_category.py`, `models/res_company.py`, `models/res_config_settings.py`, `views/res_config_settings_views.xml`, `views/bbl_category_views.xml`, `views/menu_views.xml`, `data/bbl_category_data.xml`, `security/security.xml`, `security/ir.model.access.csv`, `__manifest__.py`, `tests/__init__.py`, `tests/common.py`, `models/bbl_report.py` (vaciar a un esqueleto con los helpers `_bbl_utc`, `_bbl_bounds`, `_bbl_sum`, `_bbl_previous_range`)
- Test: `tests/test_install.py`

**Interfaces:**
- Produces: `res.company.bbl_include_invoices` (Boolean, default False), `res.company.bbl_purchases_subtract` (Boolean, default True), `res.company._bbl_is_vat_registered() -> bool`. `bbl.category` sin `category_type`. `BblCommon` con `cls.company`, `cls.company_b` (segunda empresa), `cls.cat_rent`, `cls.cat_services`, `cls.bbl_user`.

- [ ] **Step 1: Reescribir `tests/test_install.py`**

```python
def test_default_categories(self):
    names = self.env["bbl.category"].search([]).mapped("name")
    for name in ("Alquiler", "Sueldos", "Servicios", "Impuestos", "Otros gastos"):
        self.assertIn(name, names)
    self.assertNotIn("Otros ingresos", names)
    self.assertNotIn("category_type", self.env["bbl.category"]._fields)

def test_removed_models(self):
    for model in ("bbl.account", "bbl.move", "bbl.adjust.wizard"):
        self.assertNotIn(model, self.env)

def test_vat_registered_without_l10n_ar(self):
    # Sin l10n_ar instalado toda empresa cuenta como Responsable Inscripto.
    self.assertTrue(self.company._bbl_is_vat_registered())
```

- [ ] **Step 2: Correr los tests y ver que fallan** (Expected: FAIL, `bbl.account` existe / `_bbl_is_vat_registered` no existe)

- [ ] **Step 3: Hacer la limpieza**
  - `bbl.category`: quitar `category_type`; `_order = "name"`; descripción "Categoría de gasto".
  - `res.company`: dejar solo `bbl_include_invoices` y `bbl_purchases_subtract`; agregar `_bbl_is_vat_registered(self) -> bool`: `True` si el partner no tiene el campo `l10n_ar_afip_responsibility_type_id` o si está vacío *(criterio: ante la duda, mostrar el selector)*; si no, `code == "1"`.
  - `res.config.settings`: solo los dos related + `bbl_has_purchase`. Vista: `<app string="Rentabilidad" name="business_balance">`, bloque "Ventas" (facturas fuera del POS) y bloque "Compras" (restar compras, invisible sin `purchase`).
  - Datos: quitar "Otros ingresos" y `category_type` de las categorías.
  - Seguridad: quitar reglas y accesos de los modelos borrados.
  - Menú: raíz "Rentabilidad" (sin acción todavía apuntando a la nueva; dejar `action_bbl_dashboard` sin tocar hasta Task 6) y Configuración › Categorías.
  - Manifest: `"name": "Rentabilidad"`, `"version": "18.0.2.0.0"`, summary "Rentabilidad del negocio: ventas, compras y gastos en una pantalla", descripción acorde, quitar archivos borrados de `data`.
  - `tests/common.py`: sacar cuentas, POS y movimientos; agregar `cls.company_b = cls.setup_other_company()["company"]`, categorías `cat_rent` y `cat_services` (sin `company_id`, compartidas) y `bbl_user` con acceso a las dos empresas.

- [ ] **Step 4: Correr los tests** (Expected: PASS)

- [ ] **Step 5: Commit** — `refactor(bbl): sacar cuentas de dinero, movimientos y mapeo de medios de pago`

---

### Task 2: Modelo `bbl.expense`

**Files:**
- Create: `models/bbl_expense.py`, `views/bbl_expense_views.xml`, `tests/test_expense.py`
- Modify: `models/__init__.py`, `security/security.xml`, `security/ir.model.access.csv`, `__manifest__.py`, `tests/__init__.py`, `tests/common.py`

**Interfaces:**
- Consumes: `bbl.category`, `BblCommon` (Task 1).
- Produces:
  - `bbl.expense` con `name` (Char, requerido), `date` (Date, requerido, default hoy), `amount` (Monetary > 0), `category_id` (requerido), `company_id` (requerido, default `env.company`), `currency_id` (related), `recurring_id` (Many2one `bbl.recurring`, `ondelete="set null"`; el modelo lo crea Task 3, declarar el campo en Task 3), `period` (Date, stored, compute = primer día del mes de `date`), `state` (`to_confirm`/`confirmed`/`cancel`, default `confirmed`). `_inherit = ["mail.thread"]`, `tracking=True` en `name`, `date`, `amount`, `category_id`, `state`.
  - `action_confirm()`, `action_cancel()`.
  - Vista form (solo para historial: chatter) `bbl_expense_view_form` y acción `action_bbl_expense_form`.
  - En `BblCommon`: `_expense(amount, date="2026-11-10", company=None, **vals) -> bbl.expense`.

- [ ] **Step 1: Escribir `tests/test_expense.py`**

```python
def test_manual_expense_is_confirmed(self):
    exp = self._expense(1000)
    self.assertEqual(exp.state, "confirmed")
    self.assertEqual(exp.period, date(2026, 11, 1))

def test_amount_must_be_positive(self):
    with self.assertRaises(ValidationError):
        self._expense(0)

def test_confirm_and_cancel(self):
    exp = self._expense(500, state="to_confirm")
    exp.action_confirm()
    self.assertEqual(exp.state, "confirmed")
    exp.action_cancel()
    self.assertEqual(exp.state, "cancel")

def test_cancelled_is_read_only(self):
    exp = self._expense(500)
    exp.action_cancel()
    with self.assertRaises(UserError):
        exp.amount = 600

def test_only_system_can_delete(self):
    exp = self._expense(500).with_user(self.bbl_user)
    with self.assertRaises(UserError):
        exp.unlink()

def test_amount_change_is_tracked(self):
    exp = self._expense(500)
    exp.amount = 650
    self.assertTrue(exp.message_ids.tracking_value_ids.filtered(lambda t: t.field_id.name == "amount"))

def test_company_rule(self):
    other = self._expense(500, company=self.company_b)
    only_a = new_test_user(self.env, login="only_a", groups="base.group_user,business_balance.group_bbl_user",
                           company_id=self.company.id, company_ids=[self.company.id])
    self.assertFalse(self.env["bbl.expense"].with_user(only_a).search([("id", "=", other.id)]))
```

- [ ] **Step 2: Correr y ver que fallan** (Expected: FAIL, `bbl.expense` no existe)
- [ ] **Step 3: Implementar el modelo, la regla `[('company_id', 'in', company_ids)]`, el acceso y la vista form** (form: `name`, `amount`, `category_id`, `date`, `company_id` con `groups="base.group_multi_company"`, `state` como statusbar, chatter). `write()` bloquea si algún registro está `cancel`, salvo que el único campo sea `state`. `unlink()` solo `base.group_system`.
- [ ] **Step 4: Correr los tests** (Expected: PASS)
- [ ] **Step 5: Commit** — `feat(bbl): gastos con estado a confirmar y historial`

---

### Task 3: Gastos fijos `bbl.recurring` y generación mensual

**Files:**
- Create: `models/bbl_recurring.py`, `data/ir_cron.xml`, `tests/test_recurring.py`
- Modify: `models/bbl_expense.py` (campo `recurring_id`, restricción SQL, `bbl_add_expense`), `models/__init__.py`, `security/*`, `__manifest__.py`, `tests/__init__.py`

**Interfaces:**
- Consumes: `bbl.expense` (Task 2).
- Produces:
  - `bbl.recurring`: `name`, `amount` (> 0), `category_id`, `company_id`, `day` (Integer 1–28, default 1, constraint), `paused` (Boolean), `active` (Boolean), `last_generated_period` (Date), `expense_ids` (One2many). `_inherit = ["mail.thread"]`.
  - `bbl.recurring._bbl_generate(today: date | None = None, company_ids: list[int] | None = None) -> bbl.expense` — crea los gastos que falten del mes de `today` y devuelve los creados.
  - `bbl.recurring._bbl_next_amount() -> float` — monto del último gasto `confirmed` del fijo (por `date` desc), o `amount`.
  - `bbl.recurring.action_toggle_pause()`, `action_archive()` (estándar).
  - `bbl.expense.bbl_add_expense(vals: dict, make_recurring: bool = False) -> int` (`@api.model`) — crea el gasto confirmado; con `make_recurring`, crea también el fijo (mismo nombre, monto, categoría, empresa, `day` = día de la fecha, tope 28), lo vincula y marca `last_generated_period` = período del gasto.
  - Restricción SQL en `bbl.expense`: `unique(recurring_id, period)` (NULL no choca).
  - Cron diario `ir_cron_bbl_generate_recurring` → `model._bbl_generate()`.

- [ ] **Step 1: Escribir `tests/test_recurring.py`**

```python
def _recurring(self, **vals):
    return self.env["bbl.recurring"].create({"name": "Alquiler", "amount": 900000,
        "category_id": self.cat_rent.id, "company_id": self.company.id, **vals})

def test_generates_to_confirm_on_day(self):
    rec = self._recurring(day=5)
    created = self.env["bbl.recurring"]._bbl_generate(today=date(2026, 11, 5))
    self.assertEqual(len(created), 1)
    self.assertEqual((created.state, created.date, created.amount), ("to_confirm", date(2026, 11, 5), 900000))
    self.assertEqual(rec.last_generated_period, date(2026, 11, 1))

def test_not_before_day(self):
    self._recurring(day=10)
    self.assertFalse(self.env["bbl.recurring"]._bbl_generate(today=date(2026, 11, 9)))

def test_idempotent(self):
    self._recurring()
    Rec = self.env["bbl.recurring"]
    Rec._bbl_generate(today=date(2026, 11, 1))
    self.assertFalse(Rec._bbl_generate(today=date(2026, 11, 20)))

def test_unique_per_month_even_if_marker_is_stale(self):
    rec = self._recurring()
    self.env["bbl.recurring"]._bbl_generate(today=date(2026, 11, 1))
    rec.last_generated_period = False
    self.assertFalse(self.env["bbl.recurring"]._bbl_generate(today=date(2026, 11, 2)))

def test_uses_last_confirmed_amount(self):
    rec = self._recurring()
    first = self.env["bbl.recurring"]._bbl_generate(today=date(2026, 11, 1))
    first.write({"amount": 950000})
    first.action_confirm()
    second = self.env["bbl.recurring"]._bbl_generate(today=date(2026, 12, 1))
    self.assertEqual(second.amount, 950000)

def test_paused_does_not_generate(self):
    self._recurring(paused=True)
    self.assertFalse(self.env["bbl.recurring"]._bbl_generate(today=date(2026, 11, 1)))

def test_no_backfill(self):
    self._recurring()
    self.env["bbl.recurring"]._bbl_generate(today=date(2026, 12, 3))
    self.assertFalse(self.env["bbl.expense"].search([("period", "=", date(2026, 11, 1))]))

def test_day_range(self):
    with self.assertRaises(ValidationError):
        self._recurring(day=31)

def test_add_expense_with_recurring_does_not_duplicate(self):
    exp_id = self.env["bbl.expense"].bbl_add_expense({"name": "Luz", "amount": 185000,
        "category_id": self.cat_services.id, "company_id": self.company.id, "date": "2026-11-07"}, make_recurring=True)
    exp = self.env["bbl.expense"].browse(exp_id)
    self.assertEqual(exp.state, "confirmed")
    self.assertEqual(exp.recurring_id.day, 7)
    self.assertFalse(self.env["bbl.recurring"]._bbl_generate(today=date(2026, 11, 30)))
```

- [ ] **Step 2: Correr y ver que fallan** (Expected: FAIL, `bbl.recurring` no existe)
- [ ] **Step 3: Implementar.** `_bbl_generate`: período = `today.replace(day=1)`; recorre fijos `active`, no `paused`, `day <= today.day`, de `company_ids` si viene; salta los que ya tienen gasto con ese `period` (búsqueda, no solo el marcador); crea con `sudo()`. Envolver cada `create` en `with self.env.cr.savepoint():` y atrapar `psycopg2.IntegrityError` para tolerar la carrera con el cron.
- [ ] **Step 4: Correr los tests** (Expected: PASS)
- [ ] **Step 5: Commit** — `feat(bbl): gastos fijos que se generan cada mes`

---

### Task 4: Cálculo del mes (`bbl.report`)

**Files:**
- Modify: `models/bbl_report.py`
- Create: `tests/test_report.py`
- Modify: `tests/common.py` (helpers `_pos_order(amount, tax, when, company=None)`, `_invoice(amount, tax, day, company=None)`, `_purchase(amount, tax, when, company=None)`; los dos últimos con `with_company`)

**Interfaces:**
- Consumes: `bbl.expense`, `bbl.recurring._bbl_generate`, `res.company._bbl_is_vat_registered` (Tasks 1–3).
- Produces:
  - `bbl.report._bbl_sales(date_from, date_to, company_ids, with_vat) -> float`
  - `bbl.report._bbl_purchases(date_from, date_to, company_ids, with_vat) -> float`
  - `bbl.report._bbl_expenses(date_from, date_to, company_ids) -> float` (estados `to_confirm` + `confirmed`)
  - `bbl.report._bbl_profit_for(date_from, date_to, company_ids, with_vat) -> dict` → `{"sales", "purchases", "expenses", "profit", "purchases_pct"}` (`purchases_pct` = `None` si `sales == 0`, si no `round(purchases / sales * 100)`)
  - `bbl.report.get_month(period: date, company_ids: list[int], with_vat: bool, today: date | None = None) -> dict` → lo de `_bbl_profit_for` del mes completo, más `period` (ISO), `prev_profit`, `variation_pct` (contra el mes anterior, mismos días transcurridos con `_bbl_previous_range`; `None` si `prev_profit == 0`), `series` (6 dicts `{"period", "label", "profit"}` que terminan en `period`; label "nov", "dic"…), `has_purchase`, `show_vat_selector` (alguna empresa de `company_ids` es RI), `mixed_currency` (bool). Antes de calcular llama `bbl.recurring._bbl_generate(today, company_ids)` si `period` es el mes de `today`.

Regla de IVA por empresa: si `with_vat` es False **y** la empresa es RI, se usa el neto; en cualquier otro caso, el total. POS neto = `amount_total − amount_tax` (estados `paid/done/invoiced`, `date_order` en límites locales con `_bbl_bounds`). Facturas: solo si `bbl_include_invoices`; `out_invoice`/`out_refund` `posted` sin `pos_order_ids`; neto `amount_untaxed_signed`, total `amount_total_signed`. Compras: solo si `purchase` está y `bbl_purchases_subtract`; `purchase`/`done` por `date_approve`; neto `amount_untaxed`, total `amount_total`. Sumar por empresa (agrupando por `company_id`) para aplicar la regla.

- [ ] **Step 1: Escribir `tests/test_report.py`**

```python
NOV = (date(2026, 11, 1), date(2026, 11, 30))

def test_profit_formula(self):
    self._pos_order(1210, 210, "2026-11-10 15:00:00")
    self._purchase(605, 105, "2026-11-11 12:00:00")
    self._expense(100)
    r = self.env["bbl.report"]._bbl_profit_for(*NOV, [self.company.id], with_vat=False)
    self.assertEqual((r["sales"], r["purchases"], r["expenses"], r["profit"]), (1000, 500, 100, 400))
    self.assertEqual(r["purchases_pct"], 50)

def test_with_vat_uses_totals(self):
    self._pos_order(1210, 210, "2026-11-10 15:00:00")
    r = self.env["bbl.report"]._bbl_profit_for(*NOV, [self.company.id], with_vat=True)
    self.assertEqual(r["sales"], 1210)

def test_monotributo_ignores_selector(self):
    self._pos_order(1210, 210, "2026-11-10 15:00:00")
    with patch.object(type(self.env["res.company"]), "_bbl_is_vat_registered", lambda self: False):
        r = self.env["bbl.report"]._bbl_profit_for(*NOV, [self.company.id], with_vat=False)
    self.assertEqual(r["sales"], 1210)

def test_to_confirm_counts_cancel_does_not(self):
    self._expense(300, state="to_confirm")
    self._expense(999).action_cancel()
    self.assertEqual(self.env["bbl.report"]._bbl_expenses(*NOV, [self.company.id]), 300)

def test_no_sales_pct_is_none(self):
    self._purchase(100, 0, "2026-11-11 12:00:00")
    self.assertIsNone(self.env["bbl.report"]._bbl_profit_for(*NOV, [self.company.id], False)["purchases_pct"])

def test_late_night_sale_stays_in_month(self):
    # 30/11 23:30 en Buenos Aires = 01/12 02:30 UTC
    self._pos_order(500, 0, "2026-12-01 02:30:00")
    self.assertEqual(self.env["bbl.report"]._bbl_sales(*NOV, [self.company.id], True), 500)

def test_invoices_switch(self):
    self._invoice(1000, 0, "2026-11-12")
    self.assertEqual(self.env["bbl.report"]._bbl_sales(*NOV, [self.company.id], True), 0)
    self.company.bbl_include_invoices = True
    self.assertEqual(self.env["bbl.report"]._bbl_sales(*NOV, [self.company.id], True), 1000)

def test_purchases_switch_off(self):
    self._purchase(100, 0, "2026-11-11 12:00:00")
    self.company.bbl_purchases_subtract = False
    self.assertEqual(self.env["bbl.report"]._bbl_purchases(*NOV, [self.company.id], True), 0)

def test_all_companies_sum(self):
    self._expense(100)
    self._expense(50, company=self.company_b)
    self.assertEqual(self.env["bbl.report"]._bbl_expenses(*NOV, [self.company.id, self.company_b.id]), 150)

def test_get_month_series_and_variation(self):
    self._expense(100, date="2026-10-10")
    self._expense(200, date="2026-11-10")
    m = self.env["bbl.report"].get_month(date(2026, 11, 1), [self.company.id], False, today=date(2026, 12, 5))
    self.assertEqual([s["period"] for s in m["series"]][-1], "2026-11-01")
    self.assertEqual(len(m["series"]), 6)
    self.assertEqual((m["profit"], m["prev_profit"]), (-200, -100))
    self.assertTrue(m["show_vat_selector"])

def test_get_month_generates_recurring_for_current_month(self):
    self.env["bbl.recurring"].create({"name": "Alquiler", "amount": 900, "category_id": self.cat_rent.id, "company_id": self.company.id})
    m = self.env["bbl.report"].get_month(date(2026, 12, 1), [self.company.id], False, today=date(2026, 12, 2))
    self.assertEqual(m["expenses"], 900)
```

- [ ] **Step 2: Correr y ver que fallan**
- [ ] **Step 3: Implementar las funciones** (todo con `sudo()`, filtrando por `company_ids`)
- [ ] **Step 4: Correr los tests** (Expected: PASS)
- [ ] **Step 5: Commit** — `feat(bbl): cálculo mensual de rentabilidad con IVA por empresa`

---

### Task 5: Controlador JSON

**Files:**
- Modify: `controllers/dashboard_controller.py` (reescribir)
- Create: `tests/test_controller.py`

**Interfaces:**
- Consumes: `bbl.report.get_month` (Task 4).
- Produces (rutas `type="json"`, `auth="user"`, validan grupo):
  - `/business_balance/filters` → `{"companies": [{"id", "name", "vat_registered"}], "default_company": env.company.id, "categories": [{"id", "name"}]}`. Empresas = `env.user.company_ids` (**no** `env.companies`).
  - `/business_balance/month` (`period: "YYYY-MM-01"`, `company: "all" | int`, `with_vat: bool`) → lo de `get_month` + `expenses` (lista `{"id", "name", "amount", "date", "state", "category_id", "category_name", "recurring": bool, "company_id", "company_name"}`, estados no `cancel`, orden: `to_confirm` primero, después `date` desc) + `pending_count` + `recurrings` (`{"id", "name", "amount", "next_amount", "day", "paused", "category_name", "company_name"}`, activos) + `currency_symbol`.
  - Método del controlador `_bbl_company_ids(env, company) -> list[int]` reutilizado por las dos rutas.

- [ ] **Step 1: Escribir `tests/test_controller.py`** (llamar los métodos del controlador directo con un `env` de usuario, como hacía el test viejo)

```python
def test_all_uses_user_companies_not_active_ones(self):
    env = self.env(user=self.bbl_user, context={"allowed_company_ids": [self.company.id]})
    self.assertEqual(set(BblDashboardController()._bbl_company_ids(env, "all")), {self.company.id, self.company_b.id})

def test_foreign_company_rejected(self):
    only_a = new_test_user(self.env, login="only_a2", groups="base.group_user,business_balance.group_bbl_user",
                           company_id=self.company.id, company_ids=[self.company.id])
    with self.assertRaises(AccessError):
        BblDashboardController()._bbl_company_ids(self.env(user=only_a), str(self.company_b.id))

def test_month_payload_orders_pending_first(self):
    self._expense(100, date="2026-11-20")
    self._expense(200, date="2026-11-02", state="to_confirm")
    data = BblDashboardController()._bbl_month(self.env(user=self.bbl_user), "2026-11-01", "all", False)
    self.assertEqual([e["amount"] for e in data["expenses"]], [200, 100])
    self.assertEqual(data["pending_count"], 1)

def test_group_required(self):
    plain = new_test_user(self.env, login="plain", groups="base.group_user")
    with self.assertRaises(AccessError):
        BblDashboardController()._bbl_month(self.env(user=plain), "2026-11-01", "all", False)
```

- [ ] **Step 2: Correr y ver que fallan**
- [ ] **Step 3: Implementar** `_bbl_month(env, period, company, with_vat) -> dict` y las dos rutas que lo envuelven.
- [ ] **Step 4: Correr los tests** (Expected: PASS)
- [ ] **Step 5: Commit** — `feat(bbl): controlador de la pantalla de rentabilidad`

---

### Task 6: Pantalla OWL — lectura

Reemplaza el dashboard viejo. Al terminar se ve todo, sin editar todavía.

**Files:**
- Delete: `static/src/js/dashboard.js`, `static/src/xml/dashboard.xml`, `static/src/css/dashboard.css`, `views/dashboard_views.xml`
- Create: `static/src/profit_screen/profit_screen.js`, `profit_screen.xml`, `profit_screen.scss`, `views/profit_screen_views.xml` (acción client `action_bbl_profit_screen`, tag `business_balance.profit_screen`)
- Modify: `views/menu_views.xml` (raíz → `action_bbl_profit_screen`), `__manifest__.py` (assets `business_balance/static/src/profit_screen/*`)

**Interfaces:**
- Consumes: rutas de Task 5.
- Produces: componente `ProfitScreen` con `state = {period, company, withVat, theme, filters, data, loading}` y método `load()`; Task 7 agrega las acciones.

- [ ] **Step 1: Implementar la pantalla según el boceto del spec ("La pantalla")**: encabezado (título, selector Sin/Con IVA solo si `data.show_vat_selector`, selector de empresa solo si hay más de una, ◀ mes ▶ con ▶ deshabilitado en el mes actual, tema); cifra principal ("Este mes ganaste" / "Este mes perdiste" / "En {mes} ganaste" para meses pasados; verde/rojo); variación ("▲ 18 % vs octubre", oculta si `null`); fila Ventas / Compras (con "63 % de ventas" o "—") / Gastos, Compras oculta si `!has_purchase`; gráfico de barras de `series` con la barra del mes elegido resaltada y clic que navega; aviso "⚠ N gastos fijos a confirmar" si `pending_count`; lista "Gastos del mes" (🔁 si `recurring`, etiqueta "a confirmar" en ámbar, empresa visible solo con "Todas"); sección "Gastos fijos" en tarjetas; estado vacío "Todavía no cargaste gastos este mes" con botón; aviso de moneda si `mixed_currency`. `withVat` y `theme` en `localStorage` (`bbl_with_vat`, `bbl_theme`). Debajo de 768 px: una columna y las filas pasan a tarjetas. Chart.js con `loadBundle("web.chartjs_lib")` y `try/catch` como el dashboard viejo.
- [ ] **Step 2: Upgrade y restart**: `docker exec odoo-odoo-1 odoo -c /etc/odoo/odoo.conf -d test -u business_balance --stop-after-init --no-http` y `docker restart odoo-odoo-1`. Expected: sin `ERROR`.
- [ ] **Step 3: Verificar en el navegador** (Claude in Chrome, base `test` o `pruebas` con datos de ejemplo): carga sin errores en consola, cambia de mes, de empresa y de IVA, gráfico visible en claro y oscuro, 390 px de ancho sin scroll horizontal.
- [ ] **Step 4: Commit** — `feat(bbl): pantalla de rentabilidad`

---

### Task 7: Pantalla OWL — cargar y editar

**Files:**
- Create: `static/src/profit_screen/expense_dialog.js`, `expense_dialog.xml` (diálogo de gasto), `recurring_dialog.js`, `recurring_dialog.xml` (diálogo de fijo)
- Modify: `profit_screen.js`, `profit_screen.xml`, `profit_screen.scss`

**Interfaces:**
- Consumes: `bbl.expense.bbl_add_expense`, `action_confirm`, `action_cancel`, `write`; `bbl.recurring` `write`, `action_toggle_pause`, `action_archive`; acción `action_bbl_expense_form` (Tasks 2–3).
- Produces: nada para otras tareas.

**Gotcha:** con `web_single_company_select` hay una sola empresa activa. Toda llamada `orm` de la pantalla pasa `context: { allowed_company_ids: <ids de filters.companies> }` para poder editar gastos de otra empresa cuando se mira "Todas".

- [ ] **Step 1: Diálogo "Agregar gasto"** (`Dialog` de `@web/core/dialog/dialog`): Descripción, Monto, Categoría (select de `filters.categories` + opción "+ Nueva categoría…" que crea `bbl.category` con `orm.create` y la selecciona), Fecha (hoy si se mira el mes actual; si no, último día del mes mirado), Empresa (solo con "Todas"), casilla "Se repite todos los meses". Guardar → `bbl_add_expense`, cerrar, `load()`. Validación en el diálogo: monto > 0 y descripción no vacía, con el mensaje al lado del campo.
- [ ] **Step 2: Edición en la fila**: clic en monto o descripción → input; Enter guarda (`write`), Escape cancela, blur guarda. Error del servidor → notificación y valor anterior.
- [ ] **Step 3: Acciones de fila**: ✓ en "a confirmar" (`action_confirm`), botón "Confirmar todos" (`action_confirm` sobre los ids pendientes), menú `⋯` con Editar (abre el mismo diálogo con valores), Anular (confirmación con `ConfirmationDialog`, después `action_cancel`) y Ver historial (`action_service.doAction("business_balance.action_bbl_expense_form", {props: {resId}})`).
- [ ] **Step 4: Gastos fijos**: "+ Nuevo fijo" y Editar abren `recurring_dialog` (Descripción, Monto, Categoría, Día 1–28, Empresa con "Todas"); `⋯` con Pausar/Reanudar (`action_toggle_pause`) y Eliminar (confirmación → `action_archive`). Texto bajo el monto: "próximo: $ {next_amount}" si difiere de `amount`.
- [ ] **Step 5: Upgrade + restart y verificar en el navegador**: agregar gasto, editar monto en la fila, confirmar un pendiente, anular, crear fijo desde la casilla y ver que el mes no lo duplica, editar un gasto de la empresa B mirando "Todas" con la empresa A activa, ver historial. Consola sin errores.
- [ ] **Step 6: Commit** — `feat(bbl): cargar, editar y confirmar gastos desde la pantalla`

---

### Task 8: Instalar en prod local, PR y vault

**Files:**
- Modify: descripción del PR #168
- Create: `/home/alexis/ObsidianVault/02-Prometeo/01-Odoo/Modulos/business_balance.md`; agregarla al MOC `Modulos` bajo `## #subsistema/metricas-dashboards`

- [ ] **Step 1: Tests completos** con el comando de Global Constraints. Expected: PASS.
- [ ] **Step 2: Reinstalar en `prod` local** (no tiene datos del módulo: 0 movimientos, 0 cuentas): desinstalar con `odoo shell -d prod --no-http` → `env.ref("base.module_business_balance").button_immediate_uninstall(); env.cr.commit()`; después `docker exec odoo-odoo-1 odoo -c /etc/odoo/odoo.conf -d prod -i business_balance --stop-after-init --no-http` y `docker restart odoo-odoo-1`. Expected: estado `installed`, sin `ERROR`.
- [ ] **Step 3: Verificación en `prod`** por navegador: abre la pantalla, las ventas del último mes con datos (octubre 2026) coinciden con `sum(amount_total - amount_tax)` de `pos_order` por SQL para ese mes y empresa.
- [ ] **Step 4: Push y actualizar la descripción del PR #168** (resumen del rediseño, sin `Co-Authored-By`; cierre con la línea de Claude Code).
- [ ] **Step 5: Nota del vault** según `AGENTS.md` (plantilla de hoja, tags `[subsistema/metricas-dashboards, odoo, modulo, propio, owl, multi-company]`, gotchas: `allowed_company_ids` en las llamadas `orm`, restricción `unique(recurring_id, period)`, IVA solo RI, cuenta corriente excluida a propósito). Commit en el vault.
