# -*- coding: utf-8 -*-
import json

from odoo import fields, http
from odoo.exceptions import AccessError
from odoo.http import request

STATE_ORDER = {"to_confirm": 0, "confirmed": 1}


class BblDashboardController(http.Controller):

    def _can_see_profit(self, env):
        """El usuario ve la rentabilidad y, con ella, los montos de las categorías reservadas."""
        return env.user.has_group("business_balance.group_bbl_user")

    def _check_access(self, env):
        """Valida que el usuario pueda al menos cargar gastos."""
        if not env.user.has_group("business_balance.group_bbl_expense"):
            raise AccessError("No tenés permisos para ver los gastos.")

    def _bbl_company_ids(self, env, company):
        """Compañías a consultar: las elegidas (validadas) o, si no hay ninguna, todas las del usuario.

        Acepta lista de ids, la misma lista en JSON, un id suelto o "all". Usa las compañías del
        usuario y no las activas: con web_single_company_select hay una sola activa.
        """
        allowed = env.user.company_ids.ids
        if isinstance(company, str):
            company = company.strip()
            if company.startswith("["):
                try:
                    company = json.loads(company)
                except (ValueError, RecursionError):
                    raise AccessError("Empresa inválida.")
        if company in (None, "", "all", False):
            return allowed
        ids = company if isinstance(company, list) else [company]
        try:
            ids = [int(c) for c in ids]
        except (TypeError, ValueError, OverflowError):
            raise AccessError("Empresa inválida.")
        if not ids:
            return allowed
        if any(c not in allowed for c in ids):
            raise AccessError("No tenés acceso a esa compañía.")
        return ids

    def _bbl_filters(self, env):
        """Compañías del usuario, compañía por defecto y categorías activas."""
        self._check_access(env)
        companies = env.user.company_ids.sudo()
        categories = env["bbl.category"].sudo().search([
            "|", ("company_id", "=", False), ("company_id", "in", companies.ids),
        ])
        return {
            "companies": [{"id": c.id, "name": c.name} for c in companies],
            "default_company": env.company.id,
            "categories": [{"id": c.id, "name": c.name, "restricted": c.restricted} for c in categories],
            "can_see_restricted": self._can_see_profit(env),
        }

    def _bbl_rows(self, env, date_from, company_ids):
        """Gastos del mes y gastos fijos, para las tablas de las dos apps.

        Se leen con sudo y el corte se hace acá: a quien solo carga gastos, los de categorías
        reservadas (sueldos) le llegan sin monto y fuera del total, para que no se deduzca restando.
        """
        see_all = self._can_see_profit(env)
        _from, date_to = env["bbl.report"]._bbl_month_range(date_from)
        expenses = env["bbl.expense"].sudo().search([
            ("company_id", "in", company_ids),
            ("state", "!=", "cancel"),
            ("date", ">=", date_from),
            ("date", "<=", date_to),
        ])
        expenses = expenses.sorted(lambda e: (STATE_ORDER[e.state], -e.date.toordinal(), -e.id))
        recurrings = env["bbl.recurring"].sudo().search([("company_id", "in", company_ids)])
        visible = expenses.filtered(lambda e: see_all or not e.category_id.restricted)
        currency = env["res.company"].sudo().browse(company_ids[:1]).currency_id or env.company.currency_id

        def common(record, audit):
            hidden = not see_all and record.category_id.restricted
            return {
                "id": record.id,
                "name": record.name,
                "hidden": hidden,
                "amount": False if hidden else record.amount,
                "category_id": record.category_id.id,
                "category_name": record.category_id.name,
                "company_id": record.company_id.id,
                "company_name": record.company_id.name,
                **audit[record.id],
            }

        expense_audit, recurring_audit = expenses._bbl_audit(), recurrings._bbl_audit()
        recurring_rows = []
        for recurring in recurrings:
            row = common(recurring, recurring_audit)
            row.update({
                "next_amount": not row["hidden"] and recurring._bbl_next_amount(),
                "day": recurring.day,
                "paused": recurring.paused,
            })
            recurring_rows.append(row)
        return {
            "expense_rows": [{
                **common(expense, expense_audit),
                "date": fields.Date.to_string(expense.date),
                "state": expense.state,
                "recurring": bool(expense.recurring_id),
            } for expense in expenses],
            "expenses": sum(visible.mapped("amount")),
            "hidden_count": len(expenses - visible),
            "pending_count": len(visible.filtered(lambda e: e.state == "to_confirm")),
            "recurrings": recurring_rows,
            "currency_symbol": currency.symbol,
        }

    def _bbl_expenses_screen(self, env, period, company):
        """App Gastos: lo cargado en el mes. Nunca incluye ventas, compras ni ganancia."""
        self._check_access(env)
        company_ids = self._bbl_company_ids(env, company)
        date_from = fields.Date.to_date(period).replace(day=1)
        today = fields.Date.context_today(env["bbl.report"])
        data = env["bbl.report"]._bbl_open_month(date_from, company_ids, today)
        data.update(self._bbl_rows(env, date_from, company_ids))
        return data

    def _bbl_month(self, env, period, company):
        """App Rentabilidad: ganancia del mes más los gastos, solo para quien puede verla."""
        if not self._can_see_profit(env):
            raise AccessError("No tenés permisos para ver la Rentabilidad.")
        company_ids = self._bbl_company_ids(env, company)
        date_from = fields.Date.to_date(period).replace(day=1)
        data = env["bbl.report"]._bbl_get_month(date_from, company_ids)
        data.update(self._bbl_rows(env, date_from, company_ids))
        return data

    @http.route("/business_balance/filters", type="json", auth="user")
    def filters(self, **kwargs):
        """Datos fijos de las dos apps: compañías y categorías."""
        return self._bbl_filters(request.env)

    @http.route("/business_balance/month", type="json", auth="user")
    def month(self, period=None, company="all", **kwargs):
        """Rentabilidad, gastos y gastos fijos del mes pedido (YYYY-MM-01)."""
        period = period or fields.Date.to_string(fields.Date.context_today(request.env.user))
        return self._bbl_month(request.env, period, company)

    @http.route("/business_balance/expenses", type="json", auth="user")
    def expenses(self, period=None, company="all", **kwargs):
        """Gastos y gastos fijos del mes pedido (YYYY-MM-01), para la app Gastos."""
        period = period or fields.Date.to_string(fields.Date.context_today(request.env.user))
        return self._bbl_expenses_screen(request.env, period, company)
