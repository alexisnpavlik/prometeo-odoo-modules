# -*- coding: utf-8 -*-
from datetime import date

from odoo.exceptions import ValidationError
from odoo.tests import tagged

from .common import BblCommon


@tagged("post_install", "-at_install")
class TestBblRecurring(BblCommon):
    """Gastos fijos: generación mensual, idempotencia, monto, pausa y alta desde un gasto."""

    def _recurring(self, **vals):
        return self.env["bbl.recurring"].create({
            "name": "Alquiler",
            "amount": 900000,
            "category_id": self.cat_rent.id,
            "company_id": self.company.id,
            **vals,
        })

    def test_generates_to_confirm_on_day(self):
        rec = self._recurring(day=5)
        created = self.env["bbl.recurring"]._bbl_generate(today=date(2026, 11, 5))
        self.assertEqual(len(created), 1)
        self.assertEqual((created.state, created.date, created.amount), ("to_confirm", date(2026, 11, 5), 900000))
        self.assertEqual(rec.last_generated_period, date(2026, 11, 1))

    def test_not_before_day(self):
        self._recurring(day=10)
        self.assertFalse(self.env["bbl.recurring"]._bbl_generate(today=date(2026, 11, 9)))

    def test_idempotent(self):
        self._recurring()
        Rec = self.env["bbl.recurring"]
        Rec._bbl_generate(today=date(2026, 11, 1))
        self.assertFalse(Rec._bbl_generate(today=date(2026, 11, 20)))

    def test_unique_per_month_even_if_marker_is_stale(self):
        rec = self._recurring()
        self.env["bbl.recurring"]._bbl_generate(today=date(2026, 11, 1))
        rec.last_generated_period = False
        self.assertFalse(self.env["bbl.recurring"]._bbl_generate(today=date(2026, 11, 2)))

    def test_uses_last_confirmed_amount(self):
        self._recurring()
        first = self.env["bbl.recurring"]._bbl_generate(today=date(2026, 11, 1))
        first.write({"amount": 950000})
        first.action_confirm()
        second = self.env["bbl.recurring"]._bbl_generate(today=date(2026, 12, 1))
        self.assertEqual(second.amount, 950000)

    def test_paused_does_not_generate(self):
        self._recurring(paused=True)
        self.assertFalse(self.env["bbl.recurring"]._bbl_generate(today=date(2026, 11, 1)))

    def test_no_backfill(self):
        self._recurring()
        self.env["bbl.recurring"]._bbl_generate(today=date(2026, 12, 3))
        self.assertFalse(self.env["bbl.expense"].search([("period", "=", date(2026, 11, 1))]))

    def test_day_range(self):
        with self.assertRaises(ValidationError):
            self._recurring(day=31)

    def test_company_filter(self):
        self._recurring()
        self._recurring(company_id=self.company_b.id)
        created = self.env["bbl.recurring"]._bbl_generate(today=date(2026, 11, 1), company_ids=[self.company_b.id])
        self.assertEqual(created.company_id, self.company_b)

    def test_add_expense_with_recurring_does_not_duplicate(self):
        exp_id = self.env["bbl.expense"].bbl_add_expense({
            "name": "Luz", "amount": 185000, "category_id": self.cat_services.id,
            "company_id": self.company.id, "date": "2026-11-07",
        }, make_recurring=True)
        exp = self.env["bbl.expense"].browse(exp_id)
        self.assertEqual(exp.state, "confirmed")
        self.assertEqual(exp.recurring_id.day, 7)
        self.assertFalse(self.env["bbl.recurring"]._bbl_generate(today=date(2026, 11, 30)))

    def test_add_expense_day_capped_at_28(self):
        exp_id = self.env["bbl.expense"].bbl_add_expense({
            "name": "Expensas", "amount": 1000, "category_id": self.cat_services.id,
            "company_id": self.company.id, "date": "2026-10-31",
        }, make_recurring=True)
        self.assertEqual(self.env["bbl.expense"].browse(exp_id).recurring_id.day, 28)

    def test_editing_recurring_amount_wins_over_last_confirmed(self):
        rec = self._recurring()
        first = self.env["bbl.recurring"]._bbl_generate(today=date(2026, 11, 1))
        first.action_confirm()
        rec.amount = 1000000
        second = self.env["bbl.recurring"]._bbl_generate(today=date(2026, 12, 1))
        self.assertEqual(second.amount, 1000000)

