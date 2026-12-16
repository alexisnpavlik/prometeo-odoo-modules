# -*- coding: utf-8 -*-
from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import new_test_user, tagged


@tagged("post_install", "-at_install")
class BblCommon(AccountTestInvoicingCommon):
    """Fixtures compartidos: dos compañías, categorías y un usuario del grupo con acceso a ambas."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.company_data["company"]
        cls.company_b = cls.setup_other_company()["company"]
        cls.env.user.groups_id = [(4, cls.env.ref("business_balance.group_bbl_user").id)]
        Category = cls.env["bbl.category"]
        cls.cat_rent = Category.create({"name": "Alquiler Test"})
        cls.cat_services = Category.create({"name": "Servicios Test"})
        cls.bbl_user = new_test_user(
            cls.env,
            login="bbl_user",
            groups="base.group_user,business_balance.group_bbl_user",
            company_id=cls.company.id,
            company_ids=[cls.company.id, cls.company_b.id],
        )

    def _expense(self, amount, date="2026-11-10", company=None, **vals):
        """Crea un gasto (confirmado salvo que se indique otro estado) en la compañía de test."""
        return self.env["bbl.expense"].create({
            "name": vals.pop("name", "Gasto test"),
            "amount": amount,
            "date": date,
            "category_id": vals.pop("category_id", self.cat_rent.id),
            "company_id": (company or self.company).id,
            **vals,
        })
