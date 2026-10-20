# -*- coding: utf-8 -*-
from odoo import fields, http
from odoo.exceptions import AccessError
from odoo.http import request


class BblDashboardController(http.Controller):

    def _check_access(self, env=None):
        """Valida que el usuario pertenezca al grupo Balance."""
        env = env or request.env
        if not env.user.has_group("business_balance.group_bbl_user"):
            raise AccessError("No tenés permisos para acceder al dashboard de Balance.")

    def _bbl_company_ids(self, env, company):
        """Compañías a consultar: todas las permitidas o una sola validada."""
        if not company or company == "all":
            return env.companies.ids
        company_id = int(company)
        if company_id not in env.companies.ids:
            raise AccessError("No tenés acceso a esa compañía.")
        return [company_id]

    def _bbl_dashboard(self, env, start_date, end_date, company):
        """Datos del dashboard para el rango (YYYY-MM-DD) y la compañía pedida."""
        company_ids = self._bbl_company_ids(env, company)
        data = env["bbl.report"].get_dashboard(
            fields.Date.to_date(start_date), fields.Date.to_date(end_date), company_ids
        )
        currency = env["res.company"].browse(company_ids[:1]).currency_id or env.company.currency_id
        data["currency_symbol"] = currency.symbol
        return data

    @http.route("/business_balance/filters", type="json", auth="user")
    def filters(self, **kwargs):
        """Compañías disponibles para el selector del dashboard."""
        self._check_access()
        return {"companies": [{"id": c.id, "name": c.display_name} for c in request.env.companies]}

    @http.route("/business_balance/dashboard", type="json", auth="user")
    def dashboard(self, start_date=None, end_date=None, company="all", **kwargs):
        """KPIs, desgloses y saldos del período."""
        self._check_access()
        return self._bbl_dashboard(request.env, start_date, end_date, company)
