# -*- coding: utf-8 -*-
import json

from odoo import fields, http
from odoo.exceptions import AccessError
from odoo.http import request

STATE_ORDER = {"to_confirm": 0, "confirmed": 1}


class BblDashboardController(http.Controller):

    def _check_access(self, env):
        """Valida que el usuario pueda al menos cargar gastos."""
        if not env.user.has_group("business_balance.group_bbl_expense"):
            raise AccessError("No tenés permisos para ver la Rentabilidad.")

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
            "categories": [{"id": c.id, "name": c.name} for c in categories],
        }

    def _bbl_month(self, env, period, company):
        """Gastos y gastos fijos del mes, más la rentabilidad si el usuario puede verla.

        El corte se hace acá y no en la pantalla: a quien solo carga gastos no le llegan ventas,
        compras ni ganancia.
        """
        self._check_access(env)
        company_ids = self._bbl_company_ids(env, company)
        date_from = fields.Date.to_date(period).replace(day=1)
        can_see_profit = env.user.has_group("business_balance.group_bbl_user")
        report = env["bbl.report"]
        data = (report._bbl_get_month if can_see_profit else report._bbl_get_expenses_month)(date_from, company_ids)
        _from, date_to = env["bbl.report"]._bbl_month_range(date_from)
        expenses = env["bbl.expense"].sudo().search([
            ("company_id", "in", company_ids),
            ("state", "!=", "cancel"),
            ("date", ">=", date_from),
            ("date", "<=", date_to),
        ])
        expenses = expenses.sorted(lambda e: (STATE_ORDER[e.state], -e.date.toordinal(), -e.id))
        recurrings = env["bbl.recurring"].sudo().search([("company_id", "in", company_ids)])
        expense_audit, recurring_audit = expenses._bbl_audit(), recurrings._bbl_audit()
        currency = env["res.company"].sudo().browse(company_ids[:1]).currency_id or env.company.currency_id
        data.update({
            "can_see_profit": can_see_profit,
            "expense_rows": [{
                "id": e.id,
                "name": e.name,
                "amount": e.amount,
                "date": fields.Date.to_string(e.date),
                "state": e.state,
                "category_id": e.category_id.id,
                "category_name": e.category_id.name,
                "recurring": bool(e.recurring_id),
                "company_id": e.company_id.id,
                "company_name": e.company_id.name,
                **expense_audit[e.id],
            } for e in expenses],
            "pending_count": sum(1 for e in expenses if e.state == "to_confirm"),
            "recurrings": [{
                "id": r.id,
                "name": r.name,
                "amount": r.amount,
                "next_amount": r._bbl_next_amount(),
                "day": r.day,
                "paused": r.paused,
                "category_id": r.category_id.id,
                "category_name": r.category_id.name,
                "company_id": r.company_id.id,
                "company_name": r.company_id.name,
                **recurring_audit[r.id],
            } for r in recurrings],
            "currency_symbol": currency.symbol,
        })
        return data

    @http.route("/business_balance/filters", type="json", auth="user")
    def filters(self, **kwargs):
        """Datos fijos de la pantalla: compañías y categorías."""
        return self._bbl_filters(request.env)

    @http.route("/business_balance/month", type="json", auth="user")
    def month(self, period=None, company="all", **kwargs):
        """Rentabilidad, gastos y gastos fijos del mes pedido (YYYY-MM-01)."""
        period = period or fields.Date.to_string(fields.Date.context_today(request.env.user))
        return self._bbl_month(request.env, period, company)
