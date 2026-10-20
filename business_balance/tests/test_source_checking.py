# -*- coding: utf-8 -*-
from datetime import date

from odoo.tests import tagged

from .common import BblCommon

OCT_FROM, OCT_TO = date(2026, 10, 1), date(2026, 10, 31)


@tagged("post_install", "-at_install")
class TestBblSourceChecking(BblCommon):
    """Cobros de cuenta corriente (cca y caw) como fuente opcional."""

    def setUp(self):
        super().setUp()
        if "cca.payment" not in self.env:
            self.skipTest("customer_checking_account no instalado")
        for xmlid in ("customer_checking_account.group_cca_user", "checking_account_withdrawals.group_cc_manager"):
            group = self.env.ref(xmlid, raise_if_not_found=False)
            if group:
                self.env.user.groups_id = [(4, group.id)]
        self.partner_cc = self.env["res.partner"].create({"name": "Cliente CC BBL", "vat": "20333444"})

    def _sources(self):
        """Fuentes de ingreso de octubre como dict clave → monto."""
        rows = self.env["bbl.report"]._bbl_income_sources(OCT_FROM, OCT_TO, [self.company.id])
        return {row["key"]: row["amount"] for row in rows}

    def _unmapped(self):
        """Cobros de octubre sin cuenta asignada."""
        return self.env["bbl.report"]._bbl_unmapped(OCT_FROM, OCT_TO, [self.company.id])

    def _cca_payment(self, amount, method, pay_date):
        """Pago de cuenta corriente de clientes (queda publicado al crearse)."""
        account = self.env["cca.account"]._get_or_create(self.partner_cc, self.company)
        return self.env["cca.payment"].create({
            "account_id": account.id,
            "amount": amount,
            "payment_method": method,
            "date": pay_date,
        })

    def _caw_payment(self, amount, method, pay_date):
        """Pago de retiros a cuenta corriente, publicado."""
        account = self.env["caw.account"]._get_or_create(self.partner_cc, self.company)
        payment = self.env["caw.payment"].create({
            "account_id": account.id,
            "amount": amount,
            "payment_method": method,
            "date": pay_date,
        })
        payment.action_post()
        return payment

    def test_cca_payment_income_and_balance(self):
        self.company.bbl_method_cash_account_id = self.cash
        self._cca_payment(300, "cash", "2026-10-15")
        self._cca_payment(50, "card", "2026-10-15")
        self.assertEqual(self._sources()["checking"], 350)
        self.assertEqual(self.cash.balance, 1300)
        self.assertEqual(self._unmapped(), 50)

    def test_caw_payment_counts(self):
        if "caw.payment" not in self.env:
            self.skipTest("checking_account_withdrawals no instalado")
        self.company.bbl_method_transfer_account_id = self.bank
        self._caw_payment(400, "transfer", "2026-10-15")
        self.assertEqual(self._sources()["checking"], 400)
        self.assertEqual(self.bank.balance, 400)

    def test_checking_switch_off(self):
        self.company.bbl_include_checking = False
        self._cca_payment(300, "cash", "2026-10-15")
        self.assertNotIn("checking", self._sources())
