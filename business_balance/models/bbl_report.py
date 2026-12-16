# -*- coding: utf-8 -*-
from datetime import datetime, time, timedelta

import pytz

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models

POS_DONE_STATES = ("paid", "done", "invoiced")
DEFAULT_TZ = "America/Argentina/Buenos_Aires"
EXPENSE_COUNTED_STATES = ("to_confirm", "confirmed")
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
        """Suma de `field` sobre `model` con `domain`, como {id de compañía: total}, leyendo con sudo."""
        rows = self.env[model].sudo()._read_group(domain, ["company_id"], [f"{field}:sum"])
        return {company.id: total or 0.0 for company, total in rows}

    @api.model
    def _bbl_previous_range(self, date_from, date_to, today):
        """Período de comparación con los mismos días transcurridos.

        Si el rango son meses calendario completos, se compara contra los meses
        calendario anteriores; si no, contra los días inmediatamente previos.
        En ambos casos, si el rango termina en el futuro, se comparan solo los
        días que ya pasaron (el 20 de octubre se compara contra el 1-20 de septiembre).
        Meses ya terminados van contra los anteriores enteros, aunque tengan otra cantidad de días.
        """
        effective_to = min(date_to, max(today, date_from))
        elapsed = (effective_to - date_from).days
        is_full_months = date_from.day == 1 and (date_to + timedelta(days=1)).day == 1
        if is_full_months:
            delta = relativedelta(date_to + timedelta(days=1), date_from)
            months = delta.years * 12 + delta.months
            prev_from = date_from - relativedelta(months=months)
            prev_to = date_from - timedelta(days=1)
            if today < date_to:
                prev_to = min(prev_from + timedelta(days=elapsed), prev_to)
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
        """Ventas del período por compañía: POS más facturas fuera del POS (si la empresa las incluye)."""
        start, end = self._bbl_bounds(date_from, date_to)
        totals = self._bbl_sum("pos.order", [
            ("state", "in", POS_DONE_STATES), ("date_order", ">=", start), ("date_order", "<", end),
            ("company_id", "in", company_ids),
        ], "amount_total")
        invoice_companies = self.env["res.company"].sudo().browse(company_ids).filtered("bbl_include_invoices").ids
        if invoice_companies:
            invoices = self._bbl_sum("account.move", [
                ("move_type", "in", ("out_invoice", "out_refund")),
                ("state", "=", "posted"),
                ("pos_order_ids", "=", False),
                ("invoice_date", ">=", date_from),
                ("invoice_date", "<=", date_to),
                ("company_id", "in", invoice_companies),
            ], "amount_total_signed")
            for company_id, total in invoices.items():
                totals[company_id] = totals.get(company_id, 0.0) + total
        return totals

    @api.model
    def _bbl_invoiced(self, date_from, date_to, company_ids):
        """Total e IVA por compañía de los comprobantes de cliente del período; las notas de crédito restan.

        Con factura electrónica argentina cuentan solo los que tienen CAE. Entran también los que no
        vienen del POS, aunque no sumen a las ventas: el IVA se debe igual.
        """
        if not company_ids:
            return {}, {}
        domain = [
            ("move_type", "in", ("out_invoice", "out_refund")),
            ("state", "=", "posted"),
            ("invoice_date", ">=", date_from),
            ("invoice_date", "<=", date_to),
            ("company_id", "in", company_ids),
        ]
        if "afip_auth_code" in self.env["account.move"]._fields:
            domain.append(("afip_auth_code", "not in", (False, "")))
        return (
            self._bbl_sum("account.move", domain, "amount_total_signed"),
            self._bbl_sum("account.move", domain, "amount_tax_signed"),
        )

    @api.model
    def _bbl_purchases(self, date_from, date_to, company_ids):
        """Órdenes de compra confirmadas en el período por compañía, si Compras está instalado y la empresa las resta."""
        if "purchase.order" not in self.env:
            return {}
        subtract_ids = self.env["res.company"].sudo().browse(company_ids).filtered("bbl_purchases_subtract").ids
        start, end = self._bbl_bounds(date_from, date_to)
        return self._bbl_sum("purchase.order", [
            ("state", "in", ("purchase", "done")), ("date_approve", ">=", start), ("date_approve", "<", end),
            ("company_id", "in", subtract_ids),
        ], "amount_total_cc")

    @api.model
    def _bbl_expenses(self, date_from, date_to, company_ids):
        """Gastos del período por compañía que cuentan: confirmados y a confirmar."""
        return self._bbl_sum("bbl.expense", [
            ("company_id", "in", company_ids),
            ("state", "in", EXPENSE_COUNTED_STATES),
            ("date", ">=", date_from),
            ("date", "<=", date_to),
        ], "amount")

    @api.model
    def _bbl_profit_by_company(self, date_from, date_to, company_ids):
        """Desglose y ganancia del período de cada compañía: {id: ventas, compras, gastos, IVA, facturado...}."""
        vat_ids = self._bbl_vat_company_ids(company_ids)
        sales = self._bbl_sales(date_from, date_to, company_ids)
        purchases = self._bbl_purchases(date_from, date_to, company_ids)
        expenses = self._bbl_expenses(date_from, date_to, company_ids)
        invoiced, vat = self._bbl_invoiced(date_from, date_to, vat_ids)
        result = {}
        for company_id in company_ids:
            row = {
                "sales": sales.get(company_id, 0.0),
                "purchases": purchases.get(company_id, 0.0),
                "expenses": expenses.get(company_id, 0.0),
                "vat": vat.get(company_id, 0.0),
                "invoiced": invoiced.get(company_id, 0.0),
                # Lo que vendieron las empresas que pagan IVA: base de facturado / sin facturar
                "vat_sales": sales.get(company_id, 0.0) if company_id in vat_ids else 0.0,
            }
            row["has_data"] = any(row.values())
            row["profit"] = row["sales"] - row["purchases"] - row["expenses"] - row["vat"]
            result[company_id] = row
        return result

    @api.model
    def _bbl_totals(self, rows):
        """Suma de los desgloses por compañía, con lo facturado, lo no facturado y los porcentajes."""
        rows = list(rows)
        keys = ("sales", "purchases", "expenses", "vat", "invoiced", "vat_sales", "profit")
        total = {key: sum(row[key] for row in rows) for key in keys}
        vat_sales = total.pop("vat_sales")
        total.update({
            "has_data": any(row["has_data"] for row in rows),
            "not_invoiced": max(vat_sales - total["invoiced"], 0.0),
            "invoiced_pct": round(total["invoiced"] / vat_sales * 100) if vat_sales else None,
        })
        return total

    @api.model
    def _bbl_profit_for(self, date_from, date_to, company_ids):
        """Ganancia del período: ventas - compras - gastos - IVA de lo facturado, con su desglose."""
        return self._bbl_totals(self._bbl_profit_by_company(date_from, date_to, company_ids).values())

    # ------------------------------------------------------------------
    # Mes
    # ------------------------------------------------------------------

    @api.model
    def _bbl_month_range(self, period):
        """Primer y último día del mes de `period`."""
        start = period.replace(day=1)
        return start, start + relativedelta(months=1, days=-1)

    @api.model
    def _bbl_series(self, date_from, company_ids, today):
        """Desglose de SERIES_MONTHS meses que incluyen al de `date_from`.

        Termina en el mes actual mientras el elegido entre en la ventana: así, al mirar un mes
        pasado, los siguientes no desaparecen de la pantalla. Si es más viejo, termina en él.
        """
        current = today.replace(day=1)
        oldest = current - relativedelta(months=SERIES_MONTHS - 1)
        last = current if oldest <= date_from <= current else date_from
        series = []
        for offset in range(SERIES_MONTHS - 1, -1, -1):
            month_from, month_to = self._bbl_month_range(last - relativedelta(months=offset))
            series.append({
                **self._bbl_profit_for(month_from, month_to, company_ids),
                "period": fields.Date.to_string(month_from),
                "in_progress": month_from == current,
            })
        return series

    @api.model
    def _bbl_open_month(self, date_from, company_ids, today):
        """Al abrir el mes actual genera los gastos fijos que falten. Devuelve los datos comunes a todo usuario."""
        in_progress = date_from == today.replace(day=1)
        if in_progress:
            self.env["bbl.recurring"]._bbl_generate(today=today, company_ids=company_ids)
        return {
            "period": fields.Date.to_string(date_from),
            "in_progress": in_progress,
            "mixed_currency": len(self.env["res.company"].sudo().browse(company_ids).currency_id) > 1,
        }

    @api.model
    def _bbl_get_expenses_month(self, period, company_ids, today=None):
        """Mes para quien solo carga gastos: su total, sin ventas, compras, IVA ni ganancia."""
        today = today or fields.Date.context_today(self)
        date_from, date_to = self._bbl_month_range(period)
        result = self._bbl_open_month(date_from, company_ids, today)
        result["expenses"] = sum(self._bbl_expenses(date_from, date_to, company_ids).values())
        return result

    @api.model
    def _bbl_get_month(self, period, company_ids, today=None):
        """Rentabilidad del mes de `period`: desglose, mes anterior, serie, compañías y banderas de la pantalla."""
        today = today or fields.Date.context_today(self)
        date_from, date_to = self._bbl_month_range(period)
        common = self._bbl_open_month(date_from, company_ids, today)
        by_company = self._bbl_profit_by_company(date_from, date_to, company_ids)
        prev_from, prev_to = self._bbl_previous_range(date_from, date_to, today)
        prev_by_company = self._bbl_profit_by_company(prev_from, prev_to, company_ids)
        companies = self.env["res.company"].sudo().browse(company_ids)
        result = self._bbl_totals(by_company.values())
        result.update({
            **common,
            "prev": {
                **self._bbl_totals(prev_by_company.values()),
                "period": fields.Date.to_string(prev_from),
                # Mes en curso: se compara contra los mismos días del anterior, no contra el mes entero
                "partial": prev_to < date_from - timedelta(days=1),
            },
            "series": self._bbl_series(date_from, company_ids, today),
            "companies": [{
                "id": company.id,
                "name": company.name,
                "sales": by_company[company.id]["sales"],
                "profit": by_company[company.id]["profit"],
                "prev_profit": prev_by_company[company.id]["profit"],
            } for company in companies if by_company[company.id]["has_data"]] if len(companies) > 1 else [],
            "has_purchase": "purchase.order" in self.env,
            "show_vat": bool(self._bbl_vat_company_ids(company_ids)),
        })
        return result
