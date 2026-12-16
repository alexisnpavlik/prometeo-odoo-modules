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

    def _vat_invoice(self, net, day, move_type="out_invoice", company=None):
        """Comprobante de cliente publicado con 21 % de IVA; con CAE si el módulo de factura electrónica está."""
        company = company or self.company
        tax = self.env["account.tax"].with_company(company).create({
            "name": f"IVA ventas {net} {day} {move_type}", "amount": 21, "type_tax_use": "sale", "company_id": company.id,
        })
        move = self.init_invoice(move_type, amounts=[net], invoice_date=day, post=True, company=company, taxes=tax)
        if "afip_auth_code" in move._fields:
            move.afip_auth_code = "12345678901234"
        return move

    def test_profit_subtracts_only_invoiced_vat(self):
        self._pos_order(1210, 210, "2026-11-10 15:00:00")
        self._pos_order(1210, 210, "2026-11-10 16:00:00")
        self._vat_invoice(1000, "2026-11-10")
        self._purchase(500, "2026-11-11 12:00:00", vat=21)
        self._expense(100)
        r = self.report._bbl_profit_for(*NOV, [self.company.id])
        self.assertEqual((r["sales"], r["purchases"], r["expenses"], r["vat"]), (2420, 605, 100, 210))
        self.assertEqual(r["profit"], 2420 - 605 - 100 - 210)
        self.assertEqual((r["invoiced"], r["not_invoiced"], r["invoiced_pct"]), (1210, 1210, 50))

    def test_credit_note_reduces_vat(self):
        self._pos_order(2420, 420, "2026-11-10 15:00:00")
        self._vat_invoice(1000, "2026-11-10")
        self._vat_invoice(400, "2026-11-12", move_type="out_refund")
        r = self.report._bbl_profit_for(*NOV, [self.company.id])
        self.assertEqual((r["invoiced"], r["vat"]), (726, 126))

    def test_draft_and_other_month_invoices_do_not_count(self):
        self._vat_invoice(1000, "2026-10-31")
        self._vat_invoice(1000, "2026-11-10").button_draft()
        self.assertEqual(self.report._bbl_profit_for(*NOV, [self.company.id])["vat"], 0)

    def test_invoice_without_cae_does_not_count(self):
        if "afip_auth_code" not in self.env["account.move"]._fields:
            self.skipTest("Requiere l10n_ar_afipws_fe")
        self._vat_invoice(1000, "2026-11-10").afip_auth_code = False
        self.assertEqual(self.report._bbl_profit_for(*NOV, [self.company.id])["vat"], 0)

    def test_monotributo_has_no_vat(self):
        self._pos_order(1210, 0, "2026-11-10 15:00:00")
        self._vat_invoice(1000, "2026-11-10")
        with patch.object(type(self.env["res.company"]), "_bbl_is_vat_registered", lambda self: False):
            r = self.report._bbl_profit_for(*NOV, [self.company.id])
        self.assertEqual((r["sales"], r["vat"], r["profit"]), (1210, 0, 1210))

    def test_mixed_companies_split_only_vat_registered_sales(self):
        self._pos_order(1210, 210, "2026-11-10 15:00:00")
        self._pos_order(5000, 0, "2026-11-10 15:00:00", company=self.company_b)
        company = self.company
        with patch.object(type(company), "_bbl_is_vat_registered", lambda self: self.id == company.id):
            r = self.report._bbl_profit_for(*NOV, [self.company.id, self.company_b.id])
        self.assertEqual((r["sales"], r["invoiced"], r["not_invoiced"]), (6210, 0, 1210))

    def test_more_invoiced_than_sold_is_not_negative(self):
        self._vat_invoice(1000, "2026-11-10")
        r = self.report._bbl_profit_for(*NOV, [self.company.id])
        self.assertEqual((r["not_invoiced"], r["invoiced_pct"]), (0, None))

    def test_to_confirm_counts_cancel_does_not(self):
        self._expense(300, state="to_confirm")
        self._expense(999).action_cancel()
        self.assertEqual(self.report._bbl_profit_for(*NOV, [self.company.id])["expenses"], 300)

    def test_late_night_sale_stays_in_month(self):
        # 30/11 23:30 en Buenos Aires = 01/12 02:30 UTC
        self._pos_order(500, 0, "2026-12-01 02:30:00")
        self.assertEqual(self.report._bbl_profit_for(*NOV, [self.company.id])["sales"], 500)

    def test_invoices_switch(self):
        self._invoice(1000, "2026-11-12")
        self.assertEqual(self.report._bbl_profit_for(*NOV, [self.company.id])["sales"], 0)
        self.company.bbl_include_invoices = True
        self.assertEqual(self.report._bbl_profit_for(*NOV, [self.company.id])["sales"], 1000)

    def test_purchases_switch_off(self):
        self._purchase(100, "2026-11-11 12:00:00")
        self.company.bbl_purchases_subtract = False
        self.assertEqual(self.report._bbl_profit_for(*NOV, [self.company.id])["purchases"], 0)

    def test_all_companies_sum(self):
        self._expense(100)
        self._expense(50, company=self.company_b)
        self.assertEqual(self.report._bbl_profit_for(*NOV, [self.company.id, self.company_b.id])["expenses"], 150)

    def test_get_month_series_and_previous(self):
        self._expense(100, date="2026-10-10")
        self._expense(200, date="2026-11-10")
        m = self.report._bbl_get_month(date(2026, 11, 1), [self.company.id], today=date(2026, 12, 5))
        november = m["series"][-2]
        self.assertEqual((november["period"], november["expenses"], november["profit"]), ("2026-11-01", 200, -200))
        self.assertTrue(november["has_data"])
        self.assertFalse(m["series"][0]["has_data"])
        self.assertEqual((m["profit"], m["prev"]["profit"], m["prev"]["period"]), (-200, -100, "2026-10-01"))
        self.assertTrue(m["show_vat"])
        self.assertFalse(m["mixed_currency"])

    def test_series_window_keeps_later_months(self):
        """Mirar un mes reciente no esconde los que siguen; uno viejo queda al final de su ventana."""
        today = date(2026, 12, 5)
        recent = self.report._bbl_get_month(date(2026, 7, 1), [self.company.id], today=today)["series"]
        self.assertEqual([s["period"] for s in recent][::5], ["2026-07-01", "2026-12-01"])
        self.assertEqual([s["in_progress"] for s in recent], [False] * 5 + [True])
        old = self.report._bbl_get_month(date(2026, 6, 1), [self.company.id], today=today)["series"]
        self.assertEqual([s["period"] for s in old][::5], ["2026-01-01", "2026-06-01"])

    def test_finished_month_compares_against_whole_previous_month(self):
        """Noviembre tiene 30 días: el 31 de octubre igual entra en la comparación."""
        self._expense(100, date="2026-10-31")
        m = self.report._bbl_get_month(date(2026, 11, 1), [self.company.id], today=date(2026, 12, 5))
        self.assertEqual(m["prev"]["expenses"], 100)
        self.assertFalse(m["prev"]["partial"])

    def test_current_month_compares_same_days(self):
        self._expense(100, date="2026-10-05")
        self._expense(700, date="2026-10-20")
        m = self.report._bbl_get_month(date(2026, 11, 1), [self.company.id], today=date(2026, 11, 10))
        self.assertEqual(m["prev"]["expenses"], 100)
        self.assertTrue(m["prev"]["partial"])

    def test_companies_breakdown(self):
        self._pos_order(1210, 210, "2026-11-10 15:00:00")
        self._vat_invoice(1000, "2026-11-10")
        self._expense(400, company=self.company_b)
        self._expense(50, date="2026-10-10", company=self.company_b)
        ids = [self.company.id, self.company_b.id]
        m = self.report._bbl_get_month(date(2026, 11, 1), ids, today=date(2026, 12, 5))
        rows = {r["id"]: r for r in m["companies"]}
        self.assertEqual(rows[self.company.id]["profit"], 1000)
        self.assertEqual(rows[self.company.id]["prev_profit"], 0)
        self.assertEqual((rows[self.company_b.id]["profit"], rows[self.company_b.id]["prev_profit"]), (-400, -50))
        self.assertEqual(sum(r["profit"] for r in m["companies"]), m["profit"])

    def test_companies_breakdown_skips_idle_and_single(self):
        self._expense(400)
        ids = [self.company.id, self.company_b.id]
        today = date(2026, 12, 5)
        self.assertEqual([r["id"] for r in self.report._bbl_get_month(date(2026, 11, 1), ids, today=today)["companies"]], [self.company.id])
        self.assertEqual(self.report._bbl_get_month(date(2026, 11, 1), ids[:1], today=today)["companies"], [])

    def test_get_month_generates_recurring_for_current_month(self):
        self.env["bbl.recurring"].create({
            "name": "Alquiler", "amount": 900, "category_id": self.cat_rent.id, "company_id": self.company.id,
        })
        m = self.report._bbl_get_month(date(2026, 12, 1), [self.company.id], today=date(2026, 12, 2))
        self.assertEqual(m["expenses"], 900)

    def test_get_month_past_month_does_not_generate(self):
        self.env["bbl.recurring"].create({
            "name": "Alquiler", "amount": 900, "category_id": self.cat_rent.id, "company_id": self.company.id,
        })
        m = self.report._bbl_get_month(date(2026, 11, 1), [self.company.id], today=date(2026, 12, 2))
        self.assertEqual(m["expenses"], 0)

    def test_report_not_callable_over_rpc(self):
        for name in ("get_month", "_bbl_get_month", "_bbl_get_expenses_month", "_bbl_profit_for"):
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
        self.assertEqual(self.report._bbl_profit_for(*NOV, [self.company.id])["purchases"], 605)
