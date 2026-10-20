# -*- coding: utf-8 -*-
from datetime import date

from odoo.tests import tagged

from .common import BblCommon


@tagged("post_install", "-at_install")
class TestBblSummary(BblCommon):
    """Resumen de ganancia: fórmula, compras, anulados, período anterior y multi-compañía."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_pos()

    def _confirmed_po(self, amount, approve_date):
        """Orden de compra confirmada sin impuestos, con fecha de aprobación forzada."""
        po = self.env["purchase.order"].create({
            "partner_id": self.partner_a.id,
            "company_id": self.company.id,
            "order_line": [(0, 0, {
                "product_id": self.product_a.id,
                "product_qty": 1,
                "price_unit": amount,
                "taxes_id": [(6, 0, [])],
            })],
        })
        po.button_confirm()
        po.date_approve = approve_date
        return po

    def test_net_formula(self):
        self._move("income", 500, category_id=self.cat_other_income.id)
        self._move("expense", 900, category_id=self.cat_rent.id)
        self._move("withdrawal", 100)
        self._move("adjustment", -40)
        self._move("transfer", 50, dest_account_id=self.bank.id)
        self._pos_order(2000, self.pm_cash, "2026-10-05 15:00:00")
        s = self._summary()
        self.assertEqual((s["income"], s["expense"], s["net"]), (2500, 900, 1600))
        self.assertEqual((s["withdrawals"], s["kept"], s["adjustments"]), (100, 1500, -40))
        origins = {row["key"]: row["amount"] for row in s["income_by_origin"]}
        self.assertEqual(origins["pos"], 2000)
        self.assertEqual(origins[f"cat_{self.cat_other_income.id}"], 500)
        expenses = {row["key"]: row["amount"] for row in s["expense_by_category"]}
        self.assertEqual(expenses[f"cat_{self.cat_rent.id}"], 900)
        balances = {row["id"]: row["balance"] for row in s["accounts"]}
        self.assertEqual(balances[self.cash.id], self.cash.balance)

    def test_purchases_switch(self):
        if "purchase.order" not in self.env:
            self.skipTest("purchase no instalado")
        po = self._confirmed_po(600, "2026-10-08 15:00:00")
        s = self._summary()
        self.assertEqual(s["expense"], po.amount_total)
        self.assertEqual({row["key"]: row["amount"] for row in s["expense_by_category"]}["purchases"], po.amount_total)
        self.assertEqual(self.cash.balance, 1000)
        self.company.bbl_purchases_subtract = False
        self.assertEqual(self._summary()["expense"], 0)

    def test_cancelled_move_not_in_summary(self):
        self._move("expense", 900, category_id=self.cat_rent.id).action_cancel()
        self.assertEqual(self._summary()["expense"], 0)

    def test_previous_period_variation(self):
        self._move("income", 1000, category_id=self.cat_other_income.id, date="2026-09-10")
        self._move("income", 1500, category_id=self.cat_other_income.id, date="2026-10-10")
        d = self.env["bbl.report"].get_dashboard(date(2026, 10, 1), date(2026, 10, 31), [self.company.id], today=date(2026, 11, 5))
        self.assertEqual(d["previous"]["income"], 1000)
        self.assertEqual(d["variation"]["income"], 50.0)
        self.assertIsNone(d["variation"]["expense"])
        self.assertEqual(d["current"]["income"], 1500)

    def test_summary_ignores_other_company(self):
        other = self.setup_other_company()["company"]
        self.env.user.company_ids = [(4, other.id)]
        acc = self.env["bbl.account"].create({"name": "Caja 2", "company_id": other.id, "opening_date": "2026-01-01"})
        self.env["bbl.move"].create({
            "move_type": "expense",
            "amount": 999,
            "account_id": acc.id,
            "category_id": self.cat_rent.id,
            "date": "2026-10-10",
        })
        s = self._summary()
        self.assertEqual(s["expense"], 0)
        self.assertNotIn(acc.id, [row["id"] for row in s["accounts"]])

    def test_month_in_progress_compares_same_elapsed_days(self):
        self._move("income", 1000, category_id=self.cat_other_income.id, date="2026-09-10")
        self._move("income", 7000, category_id=self.cat_other_income.id, date="2026-09-25")
        self._move("income", 1500, category_id=self.cat_other_income.id, date="2026-10-10")
        d = self.env["bbl.report"].get_dashboard(date(2026, 10, 1), date(2026, 10, 31), [self.company.id], today=date(2026, 10, 20))
        self.assertEqual(d["previous"]["income"], 1000)  # 1/9 a 20/9
        self.assertEqual(d["variation"]["income"], 50.0)

    def test_full_month_compares_previous_calendar_month(self):
        self._move("income", 1000, category_id=self.cat_other_income.id, date="2026-08-31")
        self._move("income", 2000, category_id=self.cat_other_income.id, date="2026-09-30")
        d = self.env["bbl.report"].get_dashboard(date(2026, 10, 1), date(2026, 10, 31), [self.company.id], today=date(2026, 11, 5))
        self.assertEqual(d["previous"]["income"], 2000)  # septiembre calendario
