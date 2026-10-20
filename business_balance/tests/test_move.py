# -*- coding: utf-8 -*-
from datetime import date

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, new_test_user, tagged

from .common import BblCommon


@tagged("post_install", "-at_install")
class TestBblMove(BblCommon):
    """Movimientos manuales: efecto en saldo, anulación, reglas e historial."""

    def test_balance_by_type(self):
        self._move("income", 500, category_id=self.cat_other_income.id)
        self._move("expense", 200, category_id=self.cat_rent.id)
        self._move("withdrawal", 100)
        self._move("transfer", 300, dest_account_id=self.bank.id)
        self._move("adjustment", -50)
        self.assertEqual(self.cash.balance, 1000 + 500 - 200 - 100 - 300 - 50)
        self.assertEqual(self.bank.balance, 300)

    def test_cancel_excluded_and_locked(self):
        move = self._move("expense", 200, category_id=self.cat_rent.id)
        move.action_cancel()
        self.assertEqual(self.cash.balance, 1000)
        with self.assertRaises(UserError):
            move.amount = 10

    def test_unlink_blocked(self):
        move = self._move("withdrawal", 100)
        with self.assertRaises(UserError):
            move.with_user(self.bbl_user).unlink()

    def test_constraints(self):
        with self.assertRaises(ValidationError):
            self._move("expense", 0, category_id=self.cat_rent.id)
        with self.assertRaises(ValidationError):
            self._move("transfer", 10, dest_account_id=self.cash.id)
        with self.assertRaises(ValidationError):
            self._move("expense", 10, category_id=self.cat_other_income.id)
        with self.assertRaises(ValidationError):
            self._move("income", 10)

    def test_move_before_opening_not_in_balance(self):
        self._move("expense", 200, category_id=self.cat_rent.id, date="2025-12-31")
        self.assertEqual(self.cash.balance, 1000)

    def test_edit_by_user_without_email(self):
        user = new_test_user(
            self.env,
            login="bbl_noemail",
            groups="base.group_user,business_balance.group_bbl_user",
            company_id=self.company.id,
            company_ids=[self.company.id],
        )
        user.partner_id.email = False
        move = self._move("expense", 200, category_id=self.cat_rent.id)
        # Odoo no trackea un registro creado en la misma transacción hasta el próximo flush.
        self.env.flush_all()
        self.env.cr.flush()
        # El contexto base de tests desactiva el tracking: se reactiva para este caso.
        tracked = move.with_user(user).with_context(tracking_disable=False, mail_notrack=False)
        tracked.amount = 250
        self.env.flush_all()
        self.env.cr.flush()
        move.invalidate_recordset()
        self.assertEqual(self.cash.balance, 750)
        self.assertTrue(
            move.message_ids.tracking_value_ids.filtered(lambda t: t.field_id.name == "amount")
        )

    def test_action_new_move(self):
        action = self.env["bbl.move"].with_context(bbl_move_type="expense").action_new_move()
        self.assertEqual(action["context"]["default_move_type"], "expense")
        self.assertEqual(action["res_model"], "bbl.move")

    def test_change_type_clears_hidden_fields(self):
        form = Form(self.env["bbl.move"])
        form.move_type = "expense"
        form.account_id = self.cash
        form.category_id = self.cat_rent
        form.amount = 100
        form.move_type = "withdrawal"
        move = form.save()
        self.assertFalse(move.category_id)
        self.assertEqual(self.cash.balance, 900)

    def test_report_requires_group(self):
        user = new_test_user(self.env, login="bbl_nogroup_rep", groups="base.group_user",
                             company_id=self.company.id, company_ids=[self.company.id])
        with self.assertRaises(AccessError):
            self.env["bbl.report"].with_user(user).get_summary(date(2026, 10, 1), date(2026, 10, 31), [self.company.id])

    def test_balance_without_opening_date_in_form(self):
        self._move("withdrawal", 100)
        draft = self.env["bbl.account"].new({"opening_date": False}, origin=self.cash)
        self.assertEqual(draft.balance, 900)
