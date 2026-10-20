# -*- coding: utf-8 -*-
from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged

from .common import BblCommon


@tagged("post_install", "-at_install")
class TestBblDashboardController(BblCommon):
    """Lógica del controller del dashboard, sin pasar por HTTP."""

    def _controller(self):
        """Instancia el controller para llamar sus helpers directamente."""
        from odoo.addons.business_balance.controllers.dashboard_controller import BblDashboardController
        return BblDashboardController()

    def test_access_denied_without_group(self):
        user = new_test_user(self.env, login="bbl_nogroup", groups="base.group_user")
        with self.assertRaises(AccessError):
            self._controller()._check_access(self.env(user=user))

    def test_access_ok_with_group(self):
        self._controller()._check_access(self.env)

    def test_company_ids(self):
        ctrl = self._controller()
        env = self.env(context=dict(self.env.context, allowed_company_ids=[self.company.id]))
        self.assertEqual(ctrl._bbl_company_ids(env, str(self.company.id)), [self.company.id])
        self.assertEqual(ctrl._bbl_company_ids(env, "all"), env.companies.ids)
        with self.assertRaises(AccessError):
            ctrl._bbl_company_ids(env, "999999")

    def test_dashboard_payload(self):
        self._move("expense", 300, category_id=self.cat_rent.id)
        env = self.env(context=dict(self.env.context, allowed_company_ids=[self.company.id]))
        data = self._controller()._bbl_dashboard(env, "2026-10-01", "2026-10-31", str(self.company.id))
        self.assertEqual(data["current"]["expense"], 300)
        self.assertEqual(data["currency_symbol"], self.company.currency_id.symbol)
