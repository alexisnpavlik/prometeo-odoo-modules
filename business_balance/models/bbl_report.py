# -*- coding: utf-8 -*-
from collections import defaultdict
from datetime import datetime, time, timedelta

import pytz

from odoo import api, models

POS_DONE_STATES = ("paid", "done", "invoiced")
DEFAULT_TZ = "America/Argentina/Buenos_Aires"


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
    def _bbl_pos_payment_domain(self, company_ids):
        """Dominio base de pagos POS de órdenes cerradas en compañías con POS incluido."""
        companies = self._bbl_companies(company_ids, "bbl_include_pos")
        return [
            ("company_id", "in", companies),
            ("pos_order_id.state", "in", POS_DONE_STATES),
        ]

    # ------------------------------------------------------------------
    # API usada por cuentas y dashboard
    # ------------------------------------------------------------------

    @api.model
    def _bbl_income_sources(self, date_from, date_to, company_ids):
        """Ingresos automáticos del período por origen; omite los orígenes en cero."""
        sources = [
            ("pos", "Ventas POS", self._bbl_pos_income(date_from, date_to, company_ids)),
        ]
        return [
            {"key": key, "label": label, "amount": amount}
            for key, label, amount in sources
            if amount
        ]

    @api.model
    def _bbl_account_inflows(self, accounts):
        """Cobros automáticos por cuenta de dinero desde su fecha de apertura."""
        inflows = defaultdict(float)
        for account in accounts.sudo():
            if not account.id:
                continue
            start = self._bbl_utc(account.opening_date)
            methods = self.env["pos.payment.method"].sudo().with_context(active_test=False).search(
                [("bbl_account_id", "=", account.id)]
            )
            if methods:
                inflows[account.id] += self._bbl_sum("pos.payment", self._bbl_pos_payment_domain(account.company_id.ids) + [
                    ("payment_method_id", "in", methods.ids),
                    ("payment_date", ">=", start),
                ], "amount")
        return dict(inflows)

    @api.model
    def _bbl_unmapped(self, date_from, date_to, company_ids):
        """Cobros del período cuyo medio de pago no tiene cuenta de dinero asignada."""
        start, end = self._bbl_bounds(date_from, date_to)
        return self._bbl_sum("pos.payment", self._bbl_pos_payment_domain(company_ids) + [
            ("payment_method_id.bbl_account_id", "=", False),
            ("payment_date", ">=", start),
            ("payment_date", "<", end),
        ], "amount")
