from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import ExpiryCommon


@tagged("post_install", "-at_install")
class TestReviewFixes(ExpiryCommon):

    def test_po_readable_without_expiry_access(self):
        """Inventario/Contabilidad leen OC sin estar en Compras ni Vencimientos."""
        self._entry(10)
        stock_user = self._user("exp_stock_only", "stock.group_stock_user", self.company)
        po = self.po.with_user(stock_user).with_context(allowed_company_ids=self.company.ids)
        po.invalidate_recordset()
        po.order_line.invalidate_recordset()
        self.assertEqual(po.order_line.expiry_count, 1)
        result = po.web_read({"order_line": {"fields": {"expiry_count": {}, "expiry_allowed": {}}}})
        self.assertEqual(result[0]["order_line"][0]["expiry_count"], 1)

    def test_edit_qty_initial_syncs_remaining(self):
        entry = self._entry(10, qty=100)
        entry.qty_initial = 10
        self.assertEqual(entry.qty_remaining, 10)

    def test_reviewed_entry_history_locked_for_buyer(self):
        entry = self._entry(10)
        entry.register_review("remaining", 6)
        buyer = self._user("exp_buyer3", "purchase.group_purchase_user", self.company)
        with self.assertRaises(UserError):
            entry.with_user(buyer).write({"qty_initial": 3})
        with self.assertRaises(UserError):
            entry.with_user(buyer).write({"expiry_date": self.today})
        self.assertEqual(entry.qty_remaining, 6)

    def test_removed_qty_clamped_to_remaining(self):
        entry = self._entry(-1)
        entry.register_review("removed", 3)
        review = entry.register_review("removed", 10)
        self.assertEqual(review.qty, 7)
        self.assertEqual(entry.state, "removed")

    def test_cron_does_not_email_each_activity(self):
        group = "stock_expiry_control.group_expiry_user"
        resp = self._user("exp_resp_mail", group, self.company)
        resp.notification_type = "email"
        self.company.expiry_responsible_ids = resp
        self._entry(5)
        self._entry(6)
        before = self.env["mail.message"].search_count([("partner_ids", "in", resp.partner_id.ids)])
        self.env["stock.expiry.entry"]._cron_schedule_expiry_activities()
        after = self.env["mail.message"].search_count([("partner_ids", "in", resp.partner_id.ids)])
        self.assertEqual(after, before)
