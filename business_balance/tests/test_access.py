# -*- coding: utf-8 -*-
from datetime import date
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged

from ..controllers.dashboard_controller import BblDashboardController
from .common import BblCommon

PROFIT_KEYS = {
    "sales", "purchases", "vat", "profit", "invoiced", "not_invoiced", "invoiced_pct", "prev", "series", "companies",
}


@tagged("post_install", "-at_install")
class TestBblAccess(BblCommon):
    """Dos apps: Gastos (cargar, sin ventas ni ganancia) y Rentabilidad (solo para quien puede verla)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ctrl = BblDashboardController()
        cls.loader = new_test_user(
            cls.env, login="bbl_loader", groups="base.group_user,business_balance.group_bbl_expense",
            company_id=cls.company.id, company_ids=[cls.company.id, cls.company_b.id],
        )

    def _month(self, user, period="2026-11-01"):
        """Respuesta de la app Rentabilidad para `user`."""
        return self.ctrl._bbl_month(self.env(user=user), period, "all")

    def _expenses(self, user, period="2026-11-01"):
        """Respuesta de la app Gastos para `user`."""
        return self.ctrl._bbl_expenses_screen(self.env(user=user), period, "all")

    def test_loader_cannot_open_profit(self):
        with self.assertRaises(AccessError):
            self._month(self.loader)

    def test_expenses_app_has_no_profit_data(self):
        """Tampoco para quien ve la rentabilidad: la app Gastos es solo para cargar."""
        self._pos_order(1210, 210, "2026-11-10 15:00:00")
        self._expense(300)
        for user in (self.loader, self.bbl_user):
            data = self._expenses(user)
            self.assertFalse(PROFIT_KEYS & set(data))
            self.assertEqual((data["expenses"], len(data["expense_rows"])), (300, 1))

    def test_full_user_sees_profit(self):
        self._pos_order(1210, 210, "2026-11-10 15:00:00")
        data = self._month(self.bbl_user)
        self.assertTrue(PROFIT_KEYS <= set(data))
        self.assertEqual(data["sales"], 1210)

    def test_full_group_includes_loader(self):
        self.assertTrue(self.bbl_user.has_group("business_balance.group_bbl_expense"))
        self.assertFalse(self.loader.has_group("business_balance.group_bbl_user"))

    def test_loader_opening_current_month_generates_recurring(self):
        self.env["bbl.recurring"].create({
            "name": "Alquiler", "amount": 900, "category_id": self.cat_rent.id, "company_id": self.company.id,
        })
        with patch.object(fields.Date, "context_today", lambda *args, **kwargs: date(2026, 12, 2)):
            data = self._expenses(self.loader, "2026-12-01")
        self.assertEqual((data["expenses"], data["pending_count"]), (900, 1))

    def test_loader_writes_expenses(self):
        env = self.env(user=self.loader)
        category = env["bbl.category"].create({"name": "Flete"})
        expense_id = env["bbl.expense"].bbl_add_expense({
            "name": "Flete", "amount": 100, "date": "2026-11-05", "category_id": category.id, "company_id": self.company.id,
        }, make_recurring=True)
        expense = env["bbl.expense"].browse(expense_id)
        expense.amount = 150
        self.assertEqual(expense.recurring_id.amount, 150)
        expense.recurring_id.action_toggle_pause()
        expense.action_cancel()
        self.assertEqual(expense.state, "cancel")

    def test_loader_cannot_change_categories(self):
        with self.assertRaises(AccessError):
            self.cat_rent.with_user(self.loader).name = "Otro"

    def test_menus_by_level(self):
        """El que carga ve solo Gastos; el que ve la rentabilidad, las dos apps y las categorías."""
        profit = self.env.ref("business_balance.menu_bbl_root")
        expenses = self.env.ref("business_balance.menu_bbl_expenses_root")
        categories = self.env.ref("business_balance.menu_bbl_category")
        loader_menus = self.env["ir.ui.menu"].with_user(self.loader)._visible_menu_ids()
        full_menus = self.env["ir.ui.menu"].with_user(self.bbl_user)._visible_menu_ids()
        self.assertIn(expenses.id, loader_menus)
        self.assertFalse({profit.id, categories.id} & set(loader_menus))
        self.assertTrue({profit.id, expenses.id, categories.id} <= set(full_menus))

    def test_filters_for_loader(self):
        self.assertEqual(len(self.ctrl._bbl_filters(self.env(user=self.loader))["companies"]), 2)

    def test_default_permission_is_expense_loader(self):
        user = self.env["res.users"].create({"name": "Nuevo", "login": "bbl_default"})
        self.assertTrue(user.has_group("business_balance.group_bbl_expense"))
        self.assertFalse(user.has_group("business_balance.group_bbl_user"))
