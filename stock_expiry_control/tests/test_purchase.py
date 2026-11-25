from odoo import Command
from odoo.tests import Form, tagged

from .common import ExpiryCommon


@tagged("post_install", "-at_install")
class TestPurchase(ExpiryCommon):

    def test_entry_from_line_inherits_product_company(self):
        entry = self._entry(10, qty=6)
        self.assertEqual(entry.product_id, self.product)
        self.assertEqual(entry.company_id, self.company)
        self.assertEqual(entry.qty_remaining, 6)
        self.assertEqual(entry.purchase_id, self.po)
        self.assertEqual(entry.partner_id, self.partner)
        line = self.po.order_line
        self.assertEqual(line.expiry_count, 1)
        self.assertIn(entry, line.expiry_entry_ids)

    def test_cancel_po_deletes_unreviewed(self):
        po = self._make_po(10, receive=False)
        reviewed = self._entry(-1, qty=5, po=po)
        unreviewed = self._entry(20, qty=5, po=po)
        reviewed.register_review("sold_out", 0)
        po.button_cancel()
        self.assertTrue(reviewed.exists())
        self.assertFalse(unreviewed.exists())

    def test_unlink_line_deletes_unreviewed(self):
        po = self.env["purchase.order"].create({
            "partner_id": self.partner.id,
            "company_id": self.company.id,
            "order_line": [Command.create({"product_id": self.product.id, "product_qty": 4, "price_unit": 10})],
        })
        entry = self._entry(20, qty=4, po=po)
        reviewed = self._entry(20, qty=4, po=po, line=False)
        reviewed.purchase_line_id = po.order_line
        reviewed.register_review("remaining", 4)
        po.order_line.unlink()
        self.assertFalse(entry.exists())
        self.assertTrue(reviewed.exists())
        self.assertEqual(reviewed.product_id, self.product)

    def test_qty_warning(self):
        line = self.po.order_line
        line.expiry_entry_ids = [
            Command.create({"expiry_date": self.today, "qty_initial": 7}),
            Command.create({"expiry_date": self.today, "qty_initial": 5}),
        ]
        result = line._onchange_expiry_entry_ids()
        self.assertTrue(result and result.get("warning"))
        line.expiry_entry_ids[1].qty_initial = 3
        self.assertFalse(line._onchange_expiry_entry_ids())

    def test_purchase_user_can_create_entry(self):
        buyer = self._user("exp_buyer2", "purchase.group_purchase_user", self.company)
        line = self.po.order_line.with_user(buyer)
        line.write({"expiry_entry_ids": [Command.create({"expiry_date": self.today, "qty_initial": 3})]})
        self.assertEqual(line.expiry_count, 1)
        self.assertEqual(line.expiry_entry_ids.company_id, self.company)

    def test_open_popup_action(self):
        action = self.po.order_line.action_open_expiry_entries()
        self.assertEqual(action["res_model"], "purchase.order.line")
        self.assertEqual(action["res_id"], self.po.order_line.id)
        self.assertEqual(action["target"], "new")

    def test_expiry_allowed_only_storable(self):
        service = self.env["product.product"].create({"name": "Flete", "type": "service", "is_storable": False})
        self.po.order_line = [Command.create({"product_id": service.id, "product_qty": 1, "price_unit": 5})]
        storable_line = self.po.order_line.filtered(lambda l: l.product_id == self.product)
        service_line = self.po.order_line.filtered(lambda l: l.product_id == service)
        self.assertTrue(storable_line.expiry_allowed)
        self.assertFalse(service_line.expiry_allowed)
