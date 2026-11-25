from odoo.tests import tagged

from .common import ExpiryCommon


@tagged("post_install", "-at_install")
class TestWizard(ExpiryCommon):

    def _confirm(self, entry, action, qty):
        wizard = self.env["stock.expiry.review.wizard"].create({
            "entry_id": entry.id, "action": action, "qty": qty,
        })
        return wizard.action_confirm()

    def test_wizard_remaining(self):
        entry = self._entry(10)
        self._confirm(entry, "remaining", 4)
        self.assertEqual(entry.qty_remaining, 4)
        self.assertEqual(entry.review_ids.action, "remaining")

    def test_wizard_removed(self):
        entry = self._entry(10)
        self._confirm(entry, "removed", 10)
        self.assertEqual(entry.state, "removed")
        self.assertEqual(entry.review_ids.qty, 10)

    def test_button_opens_wizard_with_defaults(self):
        entry = self._entry(10)
        action = entry.action_review_removed()
        self.assertEqual(action["res_model"], "stock.expiry.review.wizard")
        self.assertEqual(action["context"]["default_action"], "removed")
        self.assertEqual(action["context"]["default_entry_id"], entry.id)
        self.assertEqual(action["context"]["default_qty"], 10)

    def test_sold_out_button_confirms_directly(self):
        entry = self._entry(10)
        entry.action_review_sold_out()
        self.assertEqual(entry.state, "sold_out")

    def test_settings_write_company(self):
        settings = self.env["res.config.settings"].create({"expiry_alert_days": 7})
        settings.execute()
        self.assertEqual(self.company.expiry_alert_days, 7)
