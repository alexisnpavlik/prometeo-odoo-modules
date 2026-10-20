# -*- coding: utf-8 -*-
from collections import defaultdict
from datetime import datetime, time, timedelta

import pytz

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError

POS_DONE_STATES = ("paid", "done", "invoiced")
DEFAULT_TZ = "America/Argentina/Buenos_Aires"
CHECKING_PAYMENT_MODELS = ("cca.payment", "caw.payment")


class BblReport(models.AbstractModel):
    _name = "bbl.report"
    _description = "Balance: fuentes automáticas y resumen de ganancia"

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @api.model
    def _bbl_utc(self, day):
        """Inicio del día local `day` expresado en UTC naive."""
        tz = pytz.timezone(self.env.user.tz or DEFAULT_TZ)
        local = tz.localize(datetime.combine(day, time.min))
        return local.astimezone(pytz.utc).replace(tzinfo=None)

    @api.model
    def _bbl_bounds(self, date_from, date_to):
        """Rango [date_from 00:00 local, date_to+1 00:00 local) en UTC naive."""
        return self._bbl_utc(date_from), self._bbl_utc(date_to + timedelta(days=1))

    @api.model
    def _bbl_companies(self, company_ids, flag):
        """Compañías de la lista que tienen activo el switch `flag`."""
        companies = self.env["res.company"].sudo().browse(company_ids)
        return companies.filtered(flag).ids

    @api.model
    def _bbl_scope(self, company_ids, flag, respect_switch):
        """Compañías a leer: con el switch activo para ganancia/aviso, todas para saldos."""
        if respect_switch:
            return self._bbl_companies(company_ids, flag)
        return list(company_ids)

    @api.model
    def _bbl_sum(self, model, domain, field):
        """Suma de `field` sobre `model` con `domain`, leyendo con sudo."""
        rows = self.env[model].sudo()._read_group(domain, aggregates=[f"{field}:sum"])
        return (rows[0][0] or 0.0) if rows else 0.0

    # ------------------------------------------------------------------
    # Ventas POS
    # ------------------------------------------------------------------

    @api.model
    def _bbl_pos_income(self, date_from, date_to, company_ids):
        """Total de órdenes POS cerradas del período."""
        companies = self._bbl_companies(company_ids, "bbl_include_pos")
        if not companies:
            return 0.0
        start, end = self._bbl_bounds(date_from, date_to)
        return self._bbl_sum("pos.order", [
            ("company_id", "in", companies),
            ("state", "in", POS_DONE_STATES),
            ("date_order", ">=", start),
            ("date_order", "<", end),
        ], "amount_total")

    @api.model
    def _bbl_pos_payment_domain(self, company_ids, respect_switch=True):
        """Pagos POS de órdenes cerradas con plata real (excluye "Cuenta de cliente", sin diario)."""
        companies = self._bbl_scope(company_ids, "bbl_include_pos", respect_switch)
        return [
            ("company_id", "in", companies),
            ("pos_order_id.state", "in", POS_DONE_STATES),
            ("payment_method_id.journal_id", "!=", False),
        ]

    # ------------------------------------------------------------------
    # Facturas fuera del POS y cobros de clientes
    # ------------------------------------------------------------------

    @api.model
    def _bbl_invoice_income(self, date_from, date_to, company_ids):
        """Facturas y notas de crédito de cliente publicadas que no vienen del POS."""
        companies = self._bbl_companies(company_ids, "bbl_include_invoices")
        if not companies:
            return 0.0
        return self._bbl_sum("account.move", [
            ("company_id", "in", companies),
            ("move_type", "in", ("out_invoice", "out_refund")),
            ("state", "=", "posted"),
            ("pos_order_ids", "=", False),
            ("invoice_date", ">=", date_from),
            ("invoice_date", "<=", date_to),
        ], "amount_total_signed")

    @api.model
    def _bbl_customer_payment_domain(self, company_ids, respect_switch=True):
        """Dominio base de cobros de clientes que no generó una sesión POS."""
        companies = self._bbl_scope(company_ids, "bbl_include_invoices", respect_switch)
        return [
            ("company_id", "in", companies),
            ("payment_type", "=", "inbound"),
            ("partner_type", "=", "customer"),
            ("state", "in", ("in_process", "paid")),
            ("pos_session_id", "=", False),
        ]

    # ------------------------------------------------------------------
    # Cobros de cuenta corriente (módulos opcionales)
    # ------------------------------------------------------------------

    @api.model
    def _bbl_checking_models(self):
        """Modelos de pago de cuenta corriente instalados."""
        return [model for model in CHECKING_PAYMENT_MODELS if model in self.env]

    @api.model
    def _bbl_checking_rows(self, company_ids, date_from=None, date_to=None, respect_switch=True):
        """Pagos publicados de cuenta corriente agrupados por (compañía, medio de pago)."""
        companies = self._bbl_scope(company_ids, "bbl_include_checking", respect_switch)
        totals = defaultdict(float)
        if not companies:
            return totals
        for model in self._bbl_checking_models():
            domain = [("company_id", "in", companies), ("state", "=", "posted")]
            if date_from:
                domain.append(("date", ">=", date_from))
            if date_to:
                domain.append(("date", "<=", date_to))
            for company, method, amount in self.env[model].sudo()._read_group(
                domain, groupby=["company_id", "payment_method"], aggregates=["amount:sum"]
            ):
                totals[(company.id, method)] += amount or 0.0
        return totals

    @api.model
    def _bbl_checking_income(self, date_from, date_to, company_ids):
        """Total cobrado en cuenta corriente en el período."""
        return sum(self._bbl_checking_rows(company_ids, date_from, date_to).values())

    # ------------------------------------------------------------------
    # API usada por cuentas y dashboard
    # ------------------------------------------------------------------

    @api.model
    def _bbl_income_sources(self, date_from, date_to, company_ids):
        """Ingresos automáticos del período por origen; omite los orígenes en cero."""
        sources = [
            ("pos", "Ventas POS", self._bbl_pos_income(date_from, date_to, company_ids)),
            ("invoices", "Facturas", self._bbl_invoice_income(date_from, date_to, company_ids)),
            ("checking", "Cuenta corriente", self._bbl_checking_income(date_from, date_to, company_ids)),
        ]
        return [
            {"key": key, "label": label, "amount": amount}
            for key, label, amount in sources
            if amount
        ]

    @api.model
    def _bbl_account_inflows(self, accounts):
        """Cobros automáticos por cuenta de dinero desde su fecha de apertura.

        Los switches de Ajustes no aplican acá: definen qué suma a la ganancia,
        no la plata que efectivamente entró a cada cuenta.
        """
        inflows = defaultdict(float)
        for account in accounts.sudo():
            if not account.id or not account.opening_date:
                continue
            start = self._bbl_utc(account.opening_date)
            methods = self.env["pos.payment.method"].sudo().with_context(active_test=False).search(
                [("bbl_account_id", "=", account.id)]
            )
            if methods:
                inflows[account.id] += self._bbl_sum("pos.payment", self._bbl_pos_payment_domain(account.company_id.ids, respect_switch=False) + [
                    ("payment_method_id", "in", methods.ids),
                    ("payment_date", ">=", start),
                ], "amount")
            journals = self.env["account.journal"].sudo().with_context(active_test=False).search(
                [("bbl_account_id", "=", account.id)]
            )
            if journals:
                inflows[account.id] += self._bbl_sum("account.payment", self._bbl_customer_payment_domain(account.company_id.ids, respect_switch=False) + [
                    ("journal_id", "in", journals.ids),
                    ("date", ">=", account.opening_date),
                ], "amount_company_currency_signed")
            company = account.company_id
            for (_company_id, method), amount in self._bbl_checking_rows(company.ids, account.opening_date, respect_switch=False).items():
                if company._bbl_method_account(method) == account:
                    inflows[account.id] += amount
        return dict(inflows)

    @api.model
    def _bbl_unmapped(self, date_from, date_to, company_ids):
        """Cobros del período cuyo medio de pago no tiene cuenta de dinero asignada."""
        start, end = self._bbl_bounds(date_from, date_to)
        unmapped = self._bbl_sum("pos.payment", self._bbl_pos_payment_domain(company_ids) + [
            ("payment_method_id.bbl_account_id", "=", False),
            ("payment_date", ">=", start),
            ("payment_date", "<", end),
        ], "amount")
        unmapped += self._bbl_sum("account.payment", self._bbl_customer_payment_domain(company_ids) + [
            ("journal_id.bbl_account_id", "=", False),
            ("date", ">=", date_from),
            ("date", "<=", date_to),
        ], "amount_company_currency_signed")
        companies = self.env["res.company"].sudo().browse(company_ids)
        for (company_id, method), amount in self._bbl_checking_rows(company_ids, date_from, date_to).items():
            if not companies.browse(company_id)._bbl_method_account(method):
                unmapped += amount
        return unmapped

    # ------------------------------------------------------------------
    # Compras y resumen
    # ------------------------------------------------------------------

    @api.model
    def _bbl_purchases(self, date_from, date_to, company_ids):
        """Órdenes de compra confirmadas del período, si Compras está instalado y el switch activo."""
        if "purchase.order" not in self.env:
            return 0.0
        companies = self._bbl_companies(company_ids, "bbl_purchases_subtract")
        if not companies:
            return 0.0
        start, end = self._bbl_bounds(date_from, date_to)
        return self._bbl_sum("purchase.order", [
            ("company_id", "in", companies),
            ("state", "in", ("purchase", "done")),
            ("date_approve", ">=", start),
            ("date_approve", "<", end),
        ], "amount_total")

    @api.model
    def _bbl_manual_rows(self, date_from, date_to, company_ids):
        """Movimientos manuales publicados del período agrupados por (tipo, categoría)."""
        return self.env["bbl.move"].sudo()._read_group(
            [
                ("company_id", "in", company_ids),
                ("state", "=", "posted"),
                ("date", ">=", date_from),
                ("date", "<=", date_to),
            ],
            groupby=["move_type", "category_id"],
            aggregates=["amount:sum"],
        )

    @api.model
    def _bbl_allowed_companies(self, company_ids):
        """Valida el grupo Balance y recorta las compañías a las del usuario (las lecturas van con sudo)."""
        if not self.env.su and not self.env.user.has_group("business_balance.group_bbl_user"):
            raise AccessError(_("No tenés permisos para ver el Balance."))
        return [cid for cid in company_ids if self.env.su or cid in self.env.user.company_ids.ids]

    @api.model
    def get_summary(self, date_from, date_to, company_ids):
        """Resumen de ganancia del período: totales, desgloses, cobros sin cuenta y saldos."""
        company_ids = self._bbl_allowed_companies(company_ids)
        income_by_origin = self._bbl_income_sources(date_from, date_to, company_ids)
        expense_by_category = []
        purchases = self._bbl_purchases(date_from, date_to, company_ids)
        if purchases:
            expense_by_category.append({"key": "purchases", "label": "Compras de inventario", "amount": purchases})
        withdrawals = adjustments = 0.0
        for move_type, category, amount in self._bbl_manual_rows(date_from, date_to, company_ids):
            amount = amount or 0.0
            row = {"key": f"cat_{category.id}", "label": category.name, "amount": amount}
            if move_type == "income":
                income_by_origin.append(row)
            elif move_type == "expense":
                expense_by_category.append(row)
            elif move_type == "withdrawal":
                withdrawals += amount
            elif move_type == "adjustment":
                adjustments += amount
        income = sum(row["amount"] for row in income_by_origin)
        expense = sum(row["amount"] for row in expense_by_category)
        net = income - expense
        accounts = self.env["bbl.account"].sudo().search([("company_id", "in", company_ids)])
        return {
            "income": income,
            "expense": expense,
            "net": net,
            "withdrawals": withdrawals,
            "adjustments": adjustments,
            "kept": net - withdrawals,
            "income_by_origin": sorted(income_by_origin, key=lambda r: r["amount"], reverse=True),
            "expense_by_category": sorted(expense_by_category, key=lambda r: r["amount"], reverse=True),
            "unmapped": self._bbl_unmapped(date_from, date_to, company_ids),
            "accounts": [
                {"id": acc.id, "name": acc.name, "account_type": acc.account_type, "balance": acc.balance}
                for acc in accounts
            ],
        }

    @api.model
    def _bbl_previous_range(self, date_from, date_to, today):
        """Período de comparación con los mismos días transcurridos.

        Si el rango son meses calendario completos, se compara contra los meses
        calendario anteriores; si no, contra los días inmediatamente previos.
        En ambos casos, si el rango termina en el futuro, se comparan solo los
        días que ya pasaron (el 20 de octubre se compara contra el 1-20 de septiembre).
        """
        effective_to = min(date_to, max(today, date_from))
        elapsed = (effective_to - date_from).days
        is_full_months = date_from.day == 1 and (date_to + timedelta(days=1)).day == 1
        if is_full_months:
            delta = relativedelta(date_to + timedelta(days=1), date_from)
            months = delta.years * 12 + delta.months
            prev_from = date_from - relativedelta(months=months)
            prev_to = min(prev_from + timedelta(days=elapsed), date_from - timedelta(days=1))
        else:
            prev_to = date_from - timedelta(days=1)
            prev_from = prev_to - timedelta(days=elapsed)
        return prev_from, prev_to

    @api.model
    def get_dashboard(self, date_from, date_to, company_ids, today=None):
        """Resumen actual más totales y variación % contra el período anterior comparable."""
        current = self.get_summary(date_from, date_to, company_ids)
        today = today or fields.Date.context_today(self)
        prev_from, prev_to = self._bbl_previous_range(date_from, date_to, today)
        prev = self.get_summary(prev_from, prev_to, company_ids)
        keys = ("income", "expense", "net")
        previous = {key: prev[key] for key in keys}
        variation = {
            key: round((current[key] - previous[key]) / abs(previous[key]) * 100, 1) if previous[key] else None
            for key in keys
        }
        return {"current": current, "previous": previous, "variation": variation}
