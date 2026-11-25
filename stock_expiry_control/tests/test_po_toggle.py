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
