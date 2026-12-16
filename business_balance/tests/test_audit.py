# -*- coding: utf-8 -*-
from datetime import date

from odoo.tests import tagged

from ..controllers.dashboard_controller import BblDashboardController
from .common import BblCommon


@tagged("post_install", "-at_install")
class TestBblAudit(BblCommon):
    """Quién cargó y quién modificó cada gasto y gasto fijo."""

    def _flush_tracking(self):
        """Publica los mensajes de cambios pendientes, como al terminar cada pedido."""
        self.env.flush_all()
        self.env.cr.precommit.run()

    def _tracked(self, record, user):
        """`record` escrito por `user` con el historial activado (los tests lo apagan)."""
        return record.with_user(user).with_context(tracking_disable=False, mail_notrack=False)

    def _recurring(self, **vals):
        return self.env["bbl.recurring"].create({
            "name": "Alquiler", "amount": 900, "category_id": self.cat_rent.id, "company_id": self.company.id, **vals,
        })

    def test_created_by_without_edits(self):
        exp = self._expense(100).with_user(self.bbl_user)
        audit = exp._bbl_audit()[exp.id]
        self.assertEqual(audit["created_by"], self.env.user.name)
        self.assertFalse(audit["edited_on"])

    def test_edit_shows_last_editor(self):
        exp = self._expense(100)
        self._flush_tracking()
        self._tracked(exp, self.bbl_user).amount = 150
        self._flush_tracking()
        audit = exp._bbl_audit()[exp.id]
        self.assertEqual((audit["created_by"], audit["edited_by"]), (self.env.user.name, self.bbl_user.name))
        self.assertTrue(audit["edited_on"])

    def test_generated_expense_is_automatic(self):
        """Lo genera el sistema aunque lo dispare quien abrió la pantalla."""
        self._recurring()
        created = self.env["bbl.recurring"].with_user(self.bbl_user)._bbl_generate(today=date(2026, 11, 5))
        self.assertFalse(created._bbl_audit()[created.id]["created_by"])

    def test_generation_is_not_an_edit_of_the_recurring(self):
        rec = self._recurring().with_context(tracking_disable=False, mail_notrack=False)
        self._flush_tracking()
        rec.with_user(self.bbl_user)._bbl_generate(today=date(2026, 11, 5))
        self._flush_tracking()
        self.assertEqual(rec.last_generated_period, date(2026, 11, 1))
        self.assertFalse(rec._bbl_audit()[rec.id]["edited_on"])

    def test_raise_from_expense_is_an_edit_of_the_recurring(self):
        rec = self._recurring()
        exp = rec._bbl_generate(today=date(2026, 11, 5))
        self._flush_tracking()
        self._tracked(exp, self.bbl_user).amount = 1200
        self._flush_tracking()
        self.assertEqual(rec._bbl_audit()[rec.id]["edited_by"], self.bbl_user.name)

    def test_dates_use_local_time(self):
        self.env.user.tz = "America/Argentina/Buenos_Aires"
        exp = self._expense(100)
        self.env.cr.execute("UPDATE bbl_expense SET create_date = '2026-12-01 02:30:00' WHERE id = %s", [exp.id])
        exp.invalidate_recordset()
        self.assertEqual(exp._bbl_audit()[exp.id]["created_on"], "2026-11-30 23:30")

    def test_month_payload_includes_audit(self):
        self._expense(100)
        self._recurring()
        data = BblDashboardController()._bbl_month(self.env(user=self.bbl_user), "2026-11-01", "all")
        for row in (data["expense_rows"][0], data["recurrings"][0]):
            self.assertEqual(row["created_by"], self.env.user.name)
            self.assertIn("edited_by", row)
