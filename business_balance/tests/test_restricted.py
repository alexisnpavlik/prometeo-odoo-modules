# -*- coding: utf-8 -*-
from datetime import date

from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged

from ..controllers.dashboard_controller import BblDashboardController
from .common import BblCommon


@tagged("post_install", "-at_install")
class TestBblRestricted(BblCommon):
    """Categorías reservadas (sueldos): quien solo carga gastos no ve sus montos."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ctrl = BblDashboardController()
        cls.cat_salary = cls.env.ref("business_balance.bbl_category_salary")
        cls.loader = new_test_user(
            cls.env, login="bbl_loader", groups="base.group_user,business_balance.group_bbl_expense",
            company_id=cls.company.id, company_ids=[cls.company.id, cls.company_b.id],
        )

    def _salary(self, amount=5000, **vals):
        return self._expense(amount, name="Sueldo de Juan", category_id=self.cat_salary.id, **vals)

    def _salary_recurring(self):
        return self.env["bbl.recurring"].create({
            "name": "Sueldo de Juan", "amount": 5000, "category_id": self.cat_salary.id, "company_id": self.company.id,
        })

    def _expenses(self, user):
        return self.ctrl._bbl_expenses_screen(self.env(user=user), "2026-11-01", "all")

    def test_salary_category_is_restricted(self):
        self.assertTrue(self.cat_salary.restricted)
        self.assertFalse(self.cat_rent.restricted)

    def test_new_salary_category_starts_restricted(self):
        """Quien solo carga gastos puede crear categorías: una de sueldos no puede quedar a la vista."""
        Category = self.env["bbl.category"].with_user(self.loader)
        self.assertTrue(Category.create({"name": "SUELDOS administración"}).restricted)
        self.assertTrue(Category.create({"name": "Salarios"}).restricted)
        self.assertFalse(Category.create({"name": "Flete"}).restricted)

    def test_loader_payload_hides_salary_amount(self):
        self._expense(300)
        self._salary(state="to_confirm")
        self._salary_recurring()
        data = self._expenses(self.loader)
        salary = next(r for r in data["expense_rows"] if r["name"] == "Sueldo de Juan")
        self.assertTrue(salary["hidden"])
        self.assertFalse(salary["amount"])
        self.assertNotIn("5000", str(data))
        self.assertTrue(data["recurrings"][0]["hidden"])
        self.assertFalse(data["recurrings"][0]["amount"] or data["recurrings"][0]["next_amount"])
        # El total no lo incluye: si no, restando se deduce el sueldo
        self.assertEqual((data["expenses"], data["hidden_count"], data["pending_count"]), (300, 1, 0))

    def test_full_user_sees_salary(self):
        self._expense(300)
        self._salary()
        data = self._expenses(self.bbl_user)
        self.assertEqual((data["expenses"], data["hidden_count"]), (5300, 0))
        self.assertEqual(sorted(r["amount"] for r in data["expense_rows"]), [300, 5000])
        profit = self.ctrl._bbl_month(self.env(user=self.bbl_user), "2026-11-01", "all")
        self.assertEqual(profit["expenses"], 5300)

    def test_loader_cannot_reach_salary_through_orm(self):
        """El corte no puede estar solo en la pantalla: search, read y agrupados también lo respetan."""
        salary, recurring = self._salary(), self._salary_recurring()
        for record in (salary, recurring):
            mine = record.with_user(self.loader)
            mine.invalidate_recordset()
            self.assertFalse(mine.search([("id", "=", record.id)]))
            with self.assertRaises(AccessError):
                mine.read(["amount"])
            with self.assertRaises(AccessError):
                mine.write({"amount": 1})
            self.assertEqual(record.with_user(self.bbl_user).read(["amount"])[0]["amount"], 5000)
        groups = self.env["bbl.expense"].with_user(self.loader).read_group([], ["amount:sum"], ["category_id"])
        self.assertNotIn(self.cat_salary.id, [g["category_id"][0] for g in groups])

    def test_loader_cannot_read_salary_history(self):
        salary = self._salary().with_context(tracking_disable=False, mail_notrack=False)
        self.env.flush_all()
        self.env.cr.precommit.run()
        salary.amount = 6000
        self.env.flush_all()
        self.env.cr.precommit.run()
        messages = self.env["mail.message"].search([("model", "=", "bbl.expense"), ("res_id", "=", salary.id)])
        self.assertTrue(messages)
        self.assertFalse(self.env["mail.message"].with_user(self.loader).search([("id", "in", messages.ids)]))

    def test_loader_can_load_a_salary(self):
        """Puede cargarlo, con fijo incluido, aunque después no vea el monto."""
        env = self.env(user=self.loader, context=dict(self.env.context, tracking_disable=False, mail_notrack=False))
        expense_id = env["bbl.expense"].bbl_add_expense({
            "name": "Sueldo de Ana", "amount": 7000, "date": "2026-11-05",
            "category_id": self.cat_salary.id, "company_id": self.company.id,
        }, make_recurring=True)
        env["bbl.recurring"].create({
            "name": "Sueldo de Luz", "amount": 8000, "category_id": self.cat_salary.id, "company_id": self.company.id,
        })
        self.env.flush_all()
        self.env.cr.precommit.run()
        expense = self.env["bbl.expense"].browse(expense_id)
        self.assertEqual((expense.amount, expense.recurring_id.amount, expense.create_uid), (7000, 7000, self.loader))
        self.assertTrue(next(r for r in self._expenses(self.loader)["expense_rows"])["hidden"])

    def test_loader_cannot_load_in_foreign_company(self):
        only_a = new_test_user(
            self.env, login="bbl_only_a", groups="base.group_user,business_balance.group_bbl_expense",
            company_id=self.company.id, company_ids=[self.company.id],
        )
        with self.assertRaises(AccessError):
            self.env["bbl.expense"].with_user(only_a).bbl_add_expense({
                "name": "Ajeno", "amount": 1, "date": "2026-11-05",
                "category_id": self.cat_rent.id, "company_id": self.company_b.id,
            })

    def test_loader_cannot_lift_the_restriction(self):
        with self.assertRaises(AccessError):
            self.cat_salary.with_user(self.loader).restricted = False

    def test_generated_salary_is_hidden(self):
        self._salary_recurring()
        self.env["bbl.recurring"].with_user(self.loader)._bbl_generate(today=date(2026, 11, 5))
        data = self._expenses(self.loader)
        self.assertEqual((len(data["expense_rows"]), data["expenses"], data["hidden_count"]), (1, 0, 1))
