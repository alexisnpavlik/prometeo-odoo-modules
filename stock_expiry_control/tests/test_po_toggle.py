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

    def test_line_date_creates_entry_with_line_qty(self):
        po = self._make_po(10)
        line = po.order_line
        self.assertFalse(line.expiry_date)
        d = self.today + timedelta(days=20)
        line.expiry_date = d
        entry = line.expiry_entry_ids
        self.assertEqual(len(entry), 1)
        self.assertEqual(entry.expiry_date, d)
        self.assertEqual(entry.qty_initial, 10)
        self.assertEqual(entry.company_id, self.company)
        self.assertEqual(line.expiry_date, d)
        self.assertTrue(po.expiry_enabled)

    def test_line_date_change_updates_same_entry(self):
        po = self._make_po(10)
        line = po.order_line
        line.expiry_date = self.today + timedelta(days=20)
        entry = line.expiry_entry_ids
        line.expiry_date = self.today + timedelta(days=30)
        self.assertEqual(line.expiry_entry_ids, entry)
        self.assertEqual(entry.expiry_date, self.today + timedelta(days=30))

    def test_line_date_cleared_deletes_entry(self):
        po = self._make_po(10)
        line = po.order_line
        line.expiry_date = self.today + timedelta(days=20)
        entry = line.expiry_entry_ids
        line.expiry_date = False
        self.assertFalse(entry.exists())

    def test_line_qty_change_syncs_entry(self):
        po = self.env["purchase.order"].create({
            "partner_id": self.partner.id,
            "company_id": self.company.id,
            "order_line": [Command.create({"product_id": self.product.id, "product_qty": 4, "price_unit": 10})],
        })
        line = po.order_line
        line.expiry_date = self.today + timedelta(days=20)
        line.product_qty = 9
        self.assertEqual(line.expiry_entry_ids.qty_initial, 9)
        self.assertEqual(line.expiry_entry_ids.qty_remaining, 9)

    def test_line_date_set_by_buyer(self):
        buyer = self._user("exp_buyer_date", "purchase.group_purchase_user", self.company)
        po = self._make_po(10)
        line = po.order_line.with_user(buyer)
        line.expiry_date = self.today + timedelta(days=15)
        self.assertEqual(len(line.expiry_entry_ids), 1)
