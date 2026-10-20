# -*- coding: utf-8 -*-
from odoo.tests import tagged

from .common import BblCommon


@tagged("post_install", "-at_install")
class TestBblInstall(BblCommon):
    """Instalación: modelos, grupo, categorías iniciales y saldo de apertura."""

    def test_models_and_group(self):
        self.assertIn("bbl.account", self.env)
        self.assertTrue(self.env.user.has_group("business_balance.group_bbl_user"))

    def test_seed_categories(self):
        names = self.env["bbl.category"].search([("category_type", "=", "expense")]).mapped("name")
        for name in ["Alquiler", "Sueldos", "Servicios", "Impuestos", "Otros gastos"]:
            self.assertIn(name, names)

    def test_new_account_balance_is_opening(self):
        self.assertEqual(self.cash.balance, 1000)
