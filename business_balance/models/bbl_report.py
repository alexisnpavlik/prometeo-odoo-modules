# -*- coding: utf-8 -*-
from datetime import datetime, time, timedelta

import pytz

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models

POS_DONE_STATES = ("paid", "done", "invoiced")
DEFAULT_TZ = "America/Argentina/Buenos_Aires"
EXPENSE_COUNTED_STATES = ("to_confirm", "confirmed")
MONTH_LABELS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
SERIES_MONTHS = 6


class BblReport(models.AbstractModel):
    _name = "bbl.report"
    _description = "Rentabilidad: ventas, compras y gastos por mes"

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
    def _bbl_sum(self, model, domain, field):
        """Suma de `field` sobre `model` con `domain`, leyendo con sudo."""
        rows = self.env[model].sudo()._read_group(domain, aggregates=[f"{field}:sum"])
        return (rows[0][0] or 0.0) if rows else 0.0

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

    # ------------------------------------------------------------------
    # Fuentes
    # ------------------------------------------------------------------

    @api.model
    def _bbl_vat_company_ids(self, company_ids):
        """Compañías que pagan IVA por lo que facturan (Responsable Inscripto)."""
        companies = self.env["res.company"].sudo().browse(company_ids)
        return companies.filtered(lambda c: c._bbl_is_vat_registered()).ids

    @api.model
    def _bbl_sales(self, date_from, date_to, company_ids):
        """Ventas totales del período: POS más facturas fuera del POS (si la empresa las incluye)."""
        start, end = self._bbl_bounds(date_from, date_to)
        total = self._bbl_sum("pos.order", [
            ("state", "in", POS_DONE_STATES), ("date_order", ">=", start), ("date_order", "<", end),
            ("company_id", "in", company_ids),
        ], "amount_total")
        invoice_companies = self.env["res.company"].sudo().browse(company_ids).filtered("bbl_include_invoices").ids
        if invoice_companies:
            total += self._bbl_sum("account.move", [
                ("move_type", "in", ("out_invoice", "out_refund")),
                ("state", "=", "posted"),
                ("pos_order_ids", "=", False),
                ("invoice_date", ">=", date_from),
                ("invoice_date", "<=", date_to),
                ("company_id", "in", invoice_companies),
            ], "amount_total_signed")
        return total

    @api.model
    def _bbl_invoiced(self, date_from, date_to, company_ids):
        """Total e IVA de los comprobantes de cliente del período; las notas de crédito restan.

        Con factura electrónica argentina cuentan solo los que tienen CAE. Entran también los que no
        vienen del POS, aunque no sumen a las ventas: el IVA se debe igual.
        """
        if not company_ids:
            return 0.0, 0.0
        Move = self.env["account.move"].sudo()
        domain = [
            ("move_type", "in", ("out_invoice", "out_refund")),
            ("state", "=", "posted"),
            ("invoice_date", ">=", date_from),
            ("invoice_date", "<=", date_to),
            ("company_id", "in", company_ids),
        ]
        if "afip_auth_code" in Move._fields:
            domain.append(("afip_auth_code", "not in", (False, "")))
        total, tax = Move._read_group(domain, aggregates=["amount_total_signed:sum", "amount_tax_signed:sum"])[0]
        return total or 0.0, tax or 0.0

    @api.model
    def _bbl_purchases(self, date_from, date_to, company_ids):
        """Total de órdenes de compra confirmadas en el período, si Compras está instalado y la empresa las resta."""
        if "purchase.order" not in self.env:
            return 0.0
        subtract_ids = self.env["res.company"].sudo().browse(company_ids).filtered("bbl_purchases_subtract").ids
        start, end = self._bbl_bounds(date_from, date_to)
        return self._bbl_sum("purchase.order", [
            ("state", "in", ("purchase", "done")), ("date_approve", ">=", start), ("date_approve", "<", end),
            ("company_id", "in", subtract_ids),
        ], "amount_total_cc")

    @api.model
    def _bbl_expenses(self, date_from, date_to, company_ids):
        """Gastos del período que cuentan: confirmados y a confirmar."""
        return self._bbl_sum("bbl.expense", [
            ("company_id", "in", company_ids),
            ("state", "in", EXPENSE_COUNTED_STATES),
            ("date", ">=", date_from),
            ("date", "<=", date_to),
        ], "amount")

    @api.model
    def _bbl_profit_for(self, date_from, date_to, company_ids):
        """Ganancia del período: ventas - compras - gastos - IVA de lo facturado, con su desglose."""
        vat_ids = self._bbl_vat_company_ids(company_ids)
        sales = self._bbl_sales(date_from, date_to, company_ids)
        purchases = self._bbl_purchases(date_from, date_to, company_ids)
        expenses = self._bbl_expenses(date_from, date_to, company_ids)
        invoiced, vat = self._bbl_invoiced(date_from, date_to, vat_ids)
        # Facturado / sin facturar se mide sobre lo que vendieron las empresas que pagan IVA
        vat_sales = sales if len(vat_ids) == len(company_ids) else self._bbl_sales(date_from, date_to, vat_ids)
        return {
            "sales": sales,
            "purchases": purchases,
            "expenses": expenses,
            "vat": vat,
            "invoiced": invoiced,
            "not_invoiced": max(vat_sales - invoiced, 0.0),
            "invoiced_pct": round(invoiced / vat_sales * 100) if vat_sales else None,
            "profit": sales - purchases - expenses - vat,
            "purchases_pct": round(purchases / sales * 100) if sales else None,
        }

    # ------------------------------------------------------------------
    # Mes
    # ------------------------------------------------------------------

    @api.model
    def _bbl_month_range(self, period):
        """Primer y último día del mes de `period`."""
        start = period.replace(day=1)
        return start, start + relativedelta(months=1, days=-1)

    @api.model
    def _bbl_get_month(self, period, company_ids, today=None):
        """Rentabilidad del mes de `period` con variación, serie de 6 meses y banderas de la pantalla."""
        today = today or fields.Date.context_today(self)
        date_from, date_to = self._bbl_month_range(period)
        if date_from == today.replace(day=1):
            self.env["bbl.recurring"]._bbl_generate(today=today, company_ids=company_ids)
        result = self._bbl_profit_for(date_from, date_to, company_ids)
        prev_from, prev_to = self._bbl_previous_range(date_from, date_to, today)
        prev_profit = self._bbl_profit_for(prev_from, prev_to, company_ids)["profit"]
        series = []
        for offset in range(SERIES_MONTHS - 1, -1, -1):
            month_from, month_to = self._bbl_month_range(date_from - relativedelta(months=offset))
            series.append({
                "period": fields.Date.to_string(month_from),
                "label": MONTH_LABELS[month_from.month - 1],
                "profit": result["profit"] if not offset else self._bbl_profit_for(
                    month_from, month_to, company_ids)["profit"],
            })
        companies = self.env["res.company"].sudo().browse(company_ids)
        result.update({
            "period": fields.Date.to_string(date_from),
            "prev_profit": prev_profit,
            "variation_pct": round((result["profit"] - prev_profit) / abs(prev_profit) * 100) if prev_profit else None,
            "series": series,
            "has_purchase": "purchase.order" in self.env,
            "show_vat": bool(self._bbl_vat_company_ids(company_ids)),
            "mixed_currency": len(companies.currency_id) > 1,
        })
        return result
