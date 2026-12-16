# -*- coding: utf-8 -*-
from datetime import date
from unittest.mock import patch

from odoo.exceptions import AccessError
from odoo.service.model import get_public_method
from odoo.tests import tagged

from .common import BblCommon

NOV = (date(2026, 11, 1), date(2026, 11, 30))


@tagged("post_install", "-at_install")
class TestBblReport(BblCommon):
    """Cálculo del mes: ventas, compras, gastos, IVA por empresa, serie y variación."""

    def setUp(self):
        super().setUp()
        self.env.user.tz = "America/Argentina/Buenos_Aires"
        self.report = self.env["bbl.report"]

    def test_profit_formula(self):
        self._pos_order(1210, 210, "2026-11-10 15:00:00")
        self._purchase(500, "2026-11-11 12:00:00", vat=21)
        self._expense(100)
        r = self.report._bbl_profit_for(*NOV, [self.company.id], with_vat=False)
        self.assertEqual((r["sales"], r["purchases"], r["expenses"], r["profit"]), (1000, 500, 100, 400))
        self.assertEqual(r["purchases_pct"], 50)

    def test_with_vat_uses_totals(self):
        self._pos_order(1210, 210, "2026-11-10 15:00:00")
        self._purchase(500, "2026-11-11 12:00:00", vat=21)
        r = self.report._bbl_profit_for(*NOV, [self.company.id], with_vat=True)
        self.assertEqual((r["sales"], r["purchases"]), (1210, 605))

    def test_monotributo_ignores_selector(self):
        self._pos_order(1210, 210, "2026-11-10 15:00:00")
        with patch.object(type(self.env["res.company"]), "_bbl_is_vat_registered", lambda self: False):
            r = self.report._bbl_profit_for(*NOV, [self.company.id], with_vat=False)
        self.assertEqual(r["sales"], 1210)

    def test_to_confirm_counts_cancel_does_not(self):
        self._expense(300, state="to_confirm")
        self._expense(999).action_cancel()
        self.assertEqual(self.report._bbl_expenses(*NOV, [self.company.id]), 300)

    def test_no_sales_pct_is_none(self):
        self._purchase(100, "2026-11-11 12:00:00")
        self.assertIsNone(self.report._bbl_profit_for(*NOV, [self.company.id], False)["purchases_pct"])

    def test_late_night_sale_stays_in_month(self):
        # 30/11 23:30 en Buenos Aires = 01/12 02:30 UTC
        self._pos_order(500, 0, "2026-12-01 02:30:00")
        self.assertEqual(self.report._bbl_sales(*NOV, [self.company.id], True), 500)

    def test_invoices_switch(self):
        self._invoice(1000, "2026-11-12")
        self.assertEqual(self.report._bbl_sales(*NOV, [self.company.id], True), 0)
        self.company.bbl_include_invoices = True
        self.assertEqual(self.report._bbl_sales(*NOV, [self.company.id], True), 1000)

    def test_purchases_switch_off(self):
        self._purchase(100, "2026-11-11 12:00:00")
        self.company.bbl_purchases_subtract = False
        self.assertEqual(self.report._bbl_purchases(*NOV, [self.company.id], True), 0)

    def test_all_companies_sum(self):
        self._expense(100)
        self._expense(50, company=self.company_b)
        self.assertEqual(self.report._bbl_expenses(*NOV, [self.company.id, self.company_b.id]), 150)

    def test_get_month_series_and_variation(self):
        self._expense(100, date="2026-10-10")
        self._expense(200, date="2026-11-10")
        m = self.report._bbl_get_month(date(2026, 11, 1), [self.company.id], False, today=date(2026, 12, 5))
        self.assertEqual(len(m["series"]), 6)
        self.assertEqual(m["series"][-1]["period"], "2026-11-01")
        self.assertEqual(m["series"][-1]["label"], "nov")
        self.assertEqual((m["profit"], m["prev_profit"]), (-200, -100))
        self.assertEqual(m["variation_pct"], -100)
        self.assertTrue(m["show_vat_selector"])
        self.assertFalse(m["mixed_currency"])

    def test_get_month_generates_recurring_for_current_month(self):
        self.env["bbl.recurring"].create({
            "name": "Alquiler", "amount": 900, "category_id": self.cat_rent.id, "company_id": self.company.id,
        })
        m = self.report._bbl_get_month(date(2026, 12, 1), [self.company.id], False, today=date(2026, 12, 2))
        self.assertEqual(m["expenses"], 900)

    def test_get_month_past_month_does_not_generate(self):
        self.env["bbl.recurring"].create({
            "name": "Alquiler", "amount": 900, "category_id": self.cat_rent.id, "company_id": self.company.id,
        })
        m = self.report._bbl_get_month(date(2026, 11, 1), [self.company.id], False, today=date(2026, 12, 2))
        self.assertEqual(m["expenses"], 0)

    def test_report_not_callable_over_rpc(self):
        for name in ("get_month", "_bbl_get_month", "_bbl_profit_for"):
            try:
                get_public_method(self.report, name)
            except (AccessError, AttributeError):
                continue
            self.fail(f"bbl.report.{name} se puede llamar por RPC")

    def test_purchase_in_foreign_currency_uses_company_currency(self):
        usd = self.setup_other_currency("EUR", rates=[("2016-01-01", 2.0)])
        order = self._purchase(1000, "2026-11-11 12:00:00", vat=21)
        order.currency_id = usd
        order.order_line._compute_amount()
        order._amount_all()
        order._compute_currency_rate()
        order._amount_all()
        self.assertEqual(self.report._bbl_purchases(*NOV, [self.company.id], False), 500)
        self.assertEqual(self.report._bbl_purchases(*NOV, [self.company.id], True), 605)
