# -*- coding: utf-8 -*-
from datetime import date

from odoo.tests import tagged

from .common import BblCommon

OCT_FROM, OCT_TO = date(2026, 10, 1), date(2026, 10, 31)


@tagged("post_install", "-at_install")
class TestBblSourceInvoices(BblCommon):
    """Facturas de cliente fuera del POS y cobros de clientes por diario."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_pos()
        cls.company.bbl_include_invoices = True

    def _sources(self):
        """Fuentes de ingreso de octubre como dict clave → monto."""
        rows = self.env["bbl.report"]._bbl_income_sources(OCT_FROM, OCT_TO, [self.company.id])
        return {row["key"]: row["amount"] for row in rows}

    def _customer_payment(self, amount, journal, pay_date):
        """Pago entrante de cliente publicado en el diario indicado."""
        payment = self.env["account.payment"].create({
            "payment_type": "inbound",
            "partner_type": "customer",
            "partner_id": self.partner_a.id,
            "amount": amount,
            "journal_id": journal.id,
            "date": pay_date,
        })
        payment.action_post()
        return payment

    def test_invoice_income(self):
        inv = self.init_invoice("out_invoice", amounts=[1000], invoice_date="2026-10-10", post=True)
        refund = self.init_invoice("out_refund", amounts=[200], invoice_date="2026-10-11", post=True)
        self.assertEqual(self._sources()["invoices"], inv.amount_total_signed + refund.amount_total_signed)

    def test_invoice_switch_off(self):
        self.company.bbl_include_invoices = False
        self.init_invoice("out_invoice", amounts=[1000], invoice_date="2026-10-10", post=True)
        self.assertNotIn("invoices", self._sources())

    def test_pos_invoice_excluded(self):
        inv = self.init_invoice("out_invoice", amounts=[1000], invoice_date="2026-10-10", post=True)
        order = self._pos_order(1000, self.pm_cash, "2026-10-10 15:00:00")
        order.account_move = inv
        self.assertNotIn("invoices", self._sources())

    def test_customer_payment_moves_balance(self):
        self.company_data["default_journal_bank"].bbl_account_id = self.bank
        self._customer_payment(500, self.company_data["default_journal_bank"], "2026-10-12")
        self._customer_payment(70, self.company_data["default_journal_cash"], "2026-10-12")
        self.assertEqual(self.bank.balance, 500)
        self.assertEqual(self.env["bbl.report"]._bbl_unmapped(OCT_FROM, OCT_TO, [self.company.id]), 70)

    def test_pos_session_payment_ignored(self):
        self.company_data["default_journal_bank"].bbl_account_id = self.bank
        payment = self._customer_payment(500, self.company_data["default_journal_bank"], "2026-10-12")
        payment.pos_session_id = self.pos_session
        self.assertEqual(self.bank.balance, 0)
