# -*- coding: utf-8 -*-
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import BblCommon


@tagged("post_install", "-at_install")
class TestBblAdjust(BblCommon):
    """Asistente de ajuste de saldo contra el monto contado."""

    def test_adjust_down_and_up(self):
        wiz = self.env["bbl.adjust.wizard"].create({"account_id": self.cash.id, "real_amount": 940})
        wiz.action_confirm()
        move = self.env["bbl.move"].search([("move_type", "=", "adjustment"), ("account_id", "=", self.cash.id)])
        self.assertEqual(move.amount, -60)
        self.assertEqual(self.cash.balance, 940)
        wiz = self.env["bbl.adjust.wizard"].create({"account_id": self.cash.id, "real_amount": 1000})
        wiz.action_confirm()
        self.assertEqual(self.cash.balance, 1000)

    def test_adjust_no_difference(self):
        wiz = self.env["bbl.adjust.wizard"].create({"account_id": self.cash.id, "real_amount": 1000})
        with self.assertRaises(UserError):
            wiz.action_confirm()

    def test_action_open_adjust(self):
        action = self.cash.action_open_adjust()
        self.assertEqual(action["res_model"], "bbl.adjust.wizard")
        self.assertEqual(action["context"]["default_account_id"], self.cash.id)
