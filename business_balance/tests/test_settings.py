# -*- coding: utf-8 -*-
from odoo.tests import tagged

from .common import BblCommon


@tagged("post_install", "-at_install")
class TestBblSettings(BblCommon):
    """Switches de fuentes y mapeo de medios de pago a cuentas."""

    def test_defaults_on(self):
        for field in ["bbl_include_pos", "bbl_include_invoices", "bbl_include_checking", "bbl_purchases_subtract"]:
            self.assertTrue(self.company[field])

    def test_method_account(self):
        self.company.bbl_method_transfer_account_id = self.bank
        self.assertEqual(self.company._bbl_method_account("transfer"), self.bank)
        self.assertFalse(self.company._bbl_method_account("payroll_deduction"))
        self.assertFalse(self.company._bbl_method_account("cash"))

    def test_settings_related(self):
        settings = self.env["res.config.settings"].with_company(self.company).create({"bbl_purchases_subtract": False})
        settings.execute()
        self.assertFalse(self.company.bbl_purchases_subtract)

    def test_mapping_fields_exist(self):
        self.assertIn("bbl_account_id", self.env["pos.payment.method"]._fields)
        self.assertIn("bbl_account_id", self.env["account.journal"]._fields)
