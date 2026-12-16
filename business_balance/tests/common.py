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
