# -*- coding: utf-8 -*-
from datetime import date

from odoo.exceptions import ValidationError
from odoo.tests import tagged

from .common import BblCommon

OCT_FROM, OCT_TO = date(2026, 10, 1), date(2026, 10, 31)


@tagged("post_install", "-at_install")
class TestBblSourcePos(BblCommon):
    """Ventas POS como fuente automática de ingresos y de saldo."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._setup_pos()

    def _sources(self):
        """Fuentes de ingreso de octubre como dict clave → monto."""
        rows = self.env["bbl.report"]._bbl_income_sources(OCT_FROM, OCT_TO, [self.company.id])
        return {row["key"]: row["amount"] for row in rows}

    def test_pos_income_and_balance(self):
        self._pos_order(800, self.pm_cash, "2026-10-05 15:00:00")
        self._pos_order(200, self.pm_card, "2026-10-06 15:00:00")
        self.assertEqual(self._sources()["pos"], 1000)
        self.assertEqual(self.cash.balance, 1000 + 800)
        self.assertEqual(self.env["bbl.report"]._bbl_unmapped(OCT_FROM, OCT_TO, [self.company.id]), 200)

    def test_pos_switch_off(self):
        self.company.bbl_include_pos = False
        self._pos_order(800, self.pm_cash, "2026-10-05 15:00:00")
        self.assertNotIn("pos", self._sources())

    def test_pos_late_night_counts_in_local_day(self):
        self.env.user.tz = "America/Argentina/Buenos_Aires"
        self._pos_order(500, self.pm_cash, "2026-11-01 01:00:00")  # 31/10 22:00 local
        self.assertEqual(self._sources()["pos"], 500)

    def test_pos_refund_subtracts(self):
        self._pos_order(800, self.pm_cash, "2026-10-05 15:00:00")
        self._pos_order(-300, self.pm_cash, "2026-10-07 15:00:00")
        self.assertEqual(self._sources()["pos"], 500)
        self.assertEqual(self.cash.balance, 1500)

    def test_pos_before_opening_not_in_balance(self):
        self._pos_order(800, self.pm_cash, "2025-12-15 15:00:00")
        self.assertEqual(self.cash.balance, 1000)

    def test_pay_later_not_unmapped_nor_mappable(self):
        pm_later = self.pm_later
        self._pos_order(400, pm_later, "2026-10-05 15:00:00")
        self.assertEqual(self._sources()["pos"], 400)
        self.assertEqual(self.env["bbl.report"]._bbl_unmapped(OCT_FROM, OCT_TO, [self.company.id]), 0)
        # Odoo no deja editar medios de una sesión abierta: la restricción se prueba en uno suelto.
        with self.assertRaises(ValidationError):
            self.env["pos.payment.method"].create({
                "name": "Fiado suelto BBL",
                "company_id": self.company.id,
                "bbl_account_id": self.cash.id,
            })

    def test_pos_switch_off_keeps_balance(self):
        self._pos_order(800, self.pm_cash, "2026-10-05 15:00:00")
        self.company.bbl_include_pos = False
        self.cash.invalidate_recordset(["balance"])
        self.assertEqual(self.cash.balance, 1800)
