# -*- coding: utf-8 -*-
from datetime import date

from odoo.exceptions import UserError, ValidationError
from odoo.tests import new_test_user, tagged

from .common import BblCommon


@tagged("post_install", "-at_install")
class TestBblExpense(BblCommon):
    """Gastos: estado, monto, anulación, borrado, historial y regla multiempresa."""

    def test_manual_expense_is_confirmed(self):
        exp = self._expense(1000)
        self.assertEqual(exp.state, "confirmed")
        self.assertEqual(exp.period, date(2026, 11, 1))

    def test_amount_must_be_positive(self):
        with self.assertRaises(ValidationError):
            self._expense(0)

    def test_confirm_and_cancel(self):
        exp = self._expense(500, state="to_confirm")
        exp.action_confirm()
        self.assertEqual(exp.state, "confirmed")
        exp.action_cancel()
        self.assertEqual(exp.state, "cancel")

    def test_cancelled_is_read_only(self):
        exp = self._expense(500)
        exp.action_cancel()
        with self.assertRaises(UserError):
            exp.amount = 600

    def test_only_system_can_delete(self):
        exp = self._expense(500).with_user(self.bbl_user)
        with self.assertRaises(UserError):
            exp.unlink()

    def test_amount_change_is_tracked(self):
        exp = self._expense(500).with_context(tracking_disable=False, mail_notrack=False)
        self.env.flush_all()
        self.env.cr.precommit.run()
        exp.amount = 650
        self.env.flush_all()
        self.env.cr.precommit.run()
        tracked = self.env["mail.tracking.value"].search([
            ("mail_message_id.model", "=", "bbl.expense"),
            ("mail_message_id.res_id", "=", exp.id),
            ("field_id.name", "=", "amount"),
        ])
        self.assertEqual(tracked.old_value_float, 500)

    def test_company_rule(self):
        other = self._expense(500, company=self.company_b)
        only_a = new_test_user(
            self.env, login="only_a", groups="base.group_user,business_balance.group_bbl_user",
            company_id=self.company.id, company_ids=[self.company.id],
        )
        self.assertFalse(self.env["bbl.expense"].with_user(only_a).search([("id", "=", other.id)]))
