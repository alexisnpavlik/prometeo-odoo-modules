# -*- coding: utf-8 -*-
from odoo.tests import tagged

from .common import BblCommon


@tagged("post_install", "-at_install")
class TestBblSettings(BblCommon):
    """Switches de fuentes y mapeo de medios de pago a cuentas."""

    def test_defaults_on(self):
        for field in ["bbl_include_pos", "bbl_include_checking", "bbl_purchases_subtract"]:
            self.assertTrue(self.company[field])

    def test_invoices_off_by_default(self):
        # Las facturas pueden ser ventas ya cobradas en el POS sin vínculo: sumarlas duplica ingresos.
        self.assertFalse(self.company.bbl_include_invoices)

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

    def test_module_flags_in_form_onchange(self):
        spec = {"company_id": {}, "bbl_has_checking": {}, "bbl_has_purchase": {}}
        values = self.env["res.config.settings"].with_company(self.company).onchange({}, [], spec)["value"]
        self.assertEqual(values["bbl_has_purchase"], "purchase.order" in self.env)
        self.assertEqual(values["bbl_has_checking"], "cca.payment" in self.env or "caw.payment" in self.env)
