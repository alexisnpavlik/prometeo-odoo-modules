from datetime import timedelta

from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import ExpiryCommon


@tagged("post_install", "-at_install")
class TestExpiryEntry(ExpiryCommon):

    def test_alert_date_default(self):
        entry = self._entry(20)
        self.assertEqual(entry.alert_date, self.today + timedelta(days=5))
        self.assertEqual(entry.qty_remaining, 10)
        self.assertEqual(entry.state, "open")

    def test_pending_window(self):
        near = self._entry(10)
        far = self._entry(30)
        self.assertTrue(near.is_pending)
        self.assertFalse(far.is_pending)
        found = self.env["stock.expiry.entry"].search([("is_pending", "=", True)])
        self.assertIn(near, found)
        self.assertNotIn(far, found)

    def test_pending_requires_received(self):
        not_received = self._make_po(10, receive=False)
        on_po = self._entry(3, po=not_received)
        manual = self._entry(3, line=False)
        self.assertFalse(on_po.is_pending)
        self.assertTrue(manual.is_pending)
        found = self.env["stock.expiry.entry"].search([("is_pending", "=", True)])
        self.assertNotIn(on_po, found)
        self.assertIn(manual, found)

    def test_review_remaining_resets_alert(self):
        entry = self._entry(10)
        review = entry.register_review("remaining", 4)
        self.assertEqual(review.action, "remaining")
        self.assertEqual(review.user_id, self.env.user)
        self.assertEqual(entry.qty_remaining, 4)
        self.assertEqual(entry.alert_date, entry.expiry_date)
        self.assertEqual(entry.state, "open")
        self.assertFalse(entry.is_pending)

    def test_controlled_stays_visible(self):
        """Al revisar dejando unidades, sale de pendientes pero queda en la lista como controlado."""
        entry = self._entry(10)
        entry.register_review("remaining", 4)
        self.assertFalse(entry.is_pending)
        self.assertTrue(entry.is_in_window)
        self.assertEqual(entry.control_status, "controlled")
        self.assertEqual(entry.last_review_date, self.today)
        found = self.env["stock.expiry.entry"].search([("is_in_window", "=", True)])
        self.assertIn(entry, found)

    def test_partial_removal_stays_visible(self):
        """Un retiro parcial deja la entrada controlada, no la esconde."""
        entry = self._entry(5)
        entry.register_review("removed", 3)
        self.assertEqual(entry.qty_remaining, 7)
        self.assertFalse(entry.is_pending)
        self.assertTrue(entry.is_in_window)
        self.assertEqual(entry.control_status, "controlled")

    def test_uncontrolled_is_todo(self):
        """Sin revisar, la entrada está en la sección Sin controlar."""
        entry = self._entry(10)
        self.assertEqual(entry.control_status, "todo")
        self.assertFalse(entry.last_review_date)
        self.assertTrue(entry.is_in_window)

    def test_review_remaining_expired_raises(self):
        entry = self._entry(-1)
        with self.assertRaises(UserError):
            entry.register_review("remaining", 2)

    def test_review_removed_all_closes(self):
        entry = self._entry(5)
        entry.register_review("removed", 10)
        self.assertEqual(entry.state, "removed")
        self.assertEqual(entry.qty_remaining, 0)
        self.assertFalse(entry.is_pending)

    def test_review_removed_zero_raises(self):
        entry = self._entry(5)
        with self.assertRaises(UserError):
            entry.register_review("removed", 0)

    def test_partial_removal_expired_stays_pending(self):
        entry = self._entry(-1)
        entry.register_review("removed", 3)
        self.assertEqual(entry.state, "open")
        self.assertEqual(entry.qty_remaining, 7)
        self.assertTrue(entry.is_pending)

    def test_partial_removal_before_expiry_waits_expiry_day(self):
        entry = self._entry(5)
        entry.register_review("removed", 3)
        self.assertEqual(entry.state, "open")
        self.assertEqual(entry.qty_remaining, 7)
        self.assertEqual(entry.alert_date, entry.expiry_date)
        self.assertFalse(entry.is_pending)

    def test_sold_out(self):
        entry = self._entry(5)
        entry.register_review("sold_out", 0)
        self.assertEqual(entry.state, "sold_out")
        self.assertEqual(entry.qty_remaining, 0)

    def test_review_closes_activities(self):
        entry = self._entry(5)
        entry.activity_schedule("mail.mail_activity_data_todo", user_id=self.env.user.id)
        self.assertTrue(entry.activity_ids)
        entry.register_review("sold_out", 0)
        self.assertFalse(entry.activity_ids)

    def test_alert_days_change_recomputes(self):
        untouched = self._entry(20)
        reviewed = self._entry(20)
        reviewed.register_review("remaining", 5)
        self.company.expiry_alert_days = 30
        self.assertEqual(untouched.alert_date, self.today - timedelta(days=10))
        self.assertEqual(reviewed.alert_date, reviewed.expiry_date)

    def test_multicompany_rule(self):
        entry = self._entry(5)
        user_b = self._user("exp_user_b", "stock_expiry_control.group_expiry_user", self.other_company)
        visible = self.env["stock.expiry.entry"].with_user(user_b).with_context(
            allowed_company_ids=self.other_company.ids
        ).search([])
        self.assertNotIn(entry, visible)

    def test_user_cannot_delete_reviewed(self):
        entry = self._entry(5)
        entry.register_review("remaining", 5)
        # Compras puede borrar entradas (editar el popup de la OC), pero no las revisadas
        user = self._user("exp_buyer", "purchase.group_purchase_user", self.company)
        unreviewed = self._entry(5)
        unreviewed.with_user(user).unlink()
        self.assertFalse(unreviewed.exists())
        with self.assertRaisesRegex(UserError, "revis"):
            entry.with_user(user).unlink()

    def test_pending_count(self):
        self._entry(5)
        self._entry(-2)
        self._entry(40)
        self._entry(5, line=False, company=self.other_company)
        user = self._user(
            "exp_counter", "stock_expiry_control.group_expiry_user", self.company | self.other_company
        )
        Entry = self.env["stock.expiry.entry"].with_user(user)
        self.assertEqual(Entry.with_context(allowed_company_ids=self.company.ids).get_pending_count(), 2)
        both = (self.company | self.other_company).ids
        self.assertEqual(Entry.with_context(allowed_company_ids=both).get_pending_count(), 3)
        outsider = self._user("exp_no_group", "base.group_user", self.company)
        self.assertEqual(self.env["stock.expiry.entry"].with_user(outsider).get_pending_count(), 0)

    def test_becomes_pending_when_received(self):
        po = self._make_po(10, receive=False)
        entry = self._entry(3, po=po)
        self.assertFalse(entry.is_pending)
        picking = po.picking_ids
        picking.move_ids.quantity = 10
        picking.move_ids.picked = True
        picking.button_validate()
        found = self.env["stock.expiry.entry"].search([("is_pending", "=", True)])
        self.assertIn(entry, found)

    def test_default_permission_is_manager(self):
        user = self.env["res.users"].create({"name": "Nuevo", "login": "exp_default"})
        self.assertTrue(user.has_group("stock_expiry_control.group_expiry_manager"))
