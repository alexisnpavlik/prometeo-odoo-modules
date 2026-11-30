from datetime import timedelta

from odoo import Command
from odoo.tests import tagged

from .common import ExpiryCommon


@tagged("post_install", "-at_install")
class TestPoToggle(ExpiryCommon):

    def test_toggle_off_by_default(self):
        po = self._make_po(5)
        self.assertFalse(po.expiry_enabled)

    def test_toggle_turns_on_when_dates_loaded(self):
        po = self._make_po(5)
        po.order_line.expiry_entry_ids = [Command.create({"expiry_date": self.today, "qty_initial": 5})]
        self.assertTrue(po.expiry_enabled)

    def test_lot_name_saved(self):
        entry = self._entry(10)
        entry.lot_name = "L2611-A"
        self.assertEqual(self.env["stock.expiry.entry"].search([("lot_name", "=", "L2611-A")]), entry)

    def test_expiry_summary_column(self):
        po = self._make_po(10)
        line = po.order_line
        self.assertFalse(line.expiry_summary)
        d1 = self.today + timedelta(days=20)
        d2 = self.today + timedelta(days=5)
        line.expiry_entry_ids = [
            Command.create({"expiry_date": d1, "qty_initial": 4}),
            Command.create({"expiry_date": d2, "qty_initial": 6}),
        ]
        self.assertEqual(line.expiry_summary, d2.strftime("%d/%m/%Y") + " (+1)")
        line.expiry_entry_ids[0].unlink()
        self.assertEqual(line.expiry_summary, d2.strftime("%d/%m/%Y"))
