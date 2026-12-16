# -*- coding: utf-8 -*-
import json

from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged

from ..controllers.dashboard_controller import BblDashboardController
from .common import BblCommon


@tagged("post_install", "-at_install")
class TestBblController(BblCommon):
    """Controlador: empresas permitidas, armado del mes y permisos."""

    def setUp(self):
        super().setUp()
        self.ctrl = BblDashboardController()

    def test_all_uses_user_companies_not_active_ones(self):
        env = self.env(user=self.bbl_user, context={"allowed_company_ids": [self.company.id]})
        self.assertEqual(set(self.ctrl._bbl_company_ids(env, "all")), {self.company.id, self.company_b.id})

    def test_foreign_company_rejected(self):
        only_a = new_test_user(
            self.env, login="only_a2", groups="base.group_user,business_balance.group_bbl_user",
            company_id=self.company.id, company_ids=[self.company.id],
        )
        with self.assertRaises(AccessError):
            self.ctrl._bbl_company_ids(self.env(user=only_a), str(self.company_b.id))

    def test_company_list(self):
        env = self.env(user=self.bbl_user)
        self.assertEqual(self.ctrl._bbl_company_ids(env, [self.company_b.id]), [self.company_b.id])
        self.assertEqual(self.ctrl._bbl_company_ids(env, json.dumps([self.company_b.id])), [self.company_b.id])

    def test_empty_list_is_all(self):
        env = self.env(user=self.bbl_user)
        self.assertEqual(set(self.ctrl._bbl_company_ids(env, [])), {self.company.id, self.company_b.id})
        self.assertEqual(set(self.ctrl._bbl_company_ids(env, "[]")), {self.company.id, self.company_b.id})

    def test_company_list_with_foreign_rejected(self):
        only_a = new_test_user(
            self.env, login="only_a4", groups="base.group_user,business_balance.group_bbl_user",
            company_id=self.company.id, company_ids=[self.company.id],
        )
        with self.assertRaises(AccessError):
            self.ctrl._bbl_company_ids(self.env(user=only_a), [self.company.id, self.company_b.id])

    def test_malformed_company_rejected(self):
        env = self.env(user=self.bbl_user)
        for bad in ("abc", "[1, ", {"id": 1}, ["x"], "[Infinity]", "[" * 5000 + "]" * 5000):
            with self.assertRaises(AccessError):
                self.ctrl._bbl_company_ids(env, bad)

    def test_all_for_single_company_user(self):
        only_a = new_test_user(
            self.env, login="only_a3", groups="base.group_user,business_balance.group_bbl_user",
            company_id=self.company.id, company_ids=[self.company.id],
        )
        self.assertEqual(self.ctrl._bbl_company_ids(self.env(user=only_a), "all"), [self.company.id])

    def test_month_payload_orders_pending_first(self):
        self._expense(100, date="2026-11-20")
        self._expense(200, date="2026-11-02", state="to_confirm")
        self._expense(999, date="2026-11-03").action_cancel()
        data = self.ctrl._bbl_month(self.env(user=self.bbl_user), "2026-11-01", "all", False)
        self.assertEqual([e["amount"] for e in data["expense_rows"]], [200, 100])
        self.assertEqual(data["expenses"], 300)
        self.assertEqual(data["pending_count"], 1)
        self.assertEqual(data["expense_rows"][0]["category_name"], "Alquiler Test")
        self.assertIn("currency_symbol", data)

    def test_month_payload_recurrings(self):
        self.env["bbl.recurring"].create({
            "name": "Luz", "amount": 100, "category_id": self.cat_services.id, "company_id": self.company_b.id,
        })
        data = self.ctrl._bbl_month(self.env(user=self.bbl_user), "2026-11-01", "all", False)
        self.assertEqual([(r["name"], r["next_amount"], r["company_name"]) for r in data["recurrings"]],
                         [("Luz", 100, self.company_b.name)])

    def test_filters_payload(self):
        data = self.ctrl._bbl_filters(self.env(user=self.bbl_user, context={"allowed_company_ids": [self.company.id]}))
        self.assertEqual({c["id"] for c in data["companies"]}, {self.company.id, self.company_b.id})
        self.assertEqual(data["default_company"], self.company.id)
        self.assertIn("Servicios Test", [c["name"] for c in data["categories"]])

    def test_group_required(self):
        plain = new_test_user(self.env, login="plain", groups="base.group_user")
        with self.assertRaises(AccessError):
            self.ctrl._bbl_month(self.env(user=plain), "2026-11-01", "all", False)
