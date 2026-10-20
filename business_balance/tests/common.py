# -*- coding: utf-8 -*-
from datetime import date

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.tests import new_test_user, tagged


@tagged("post_install", "-at_install")
class BblCommon(AccountTestInvoicingCommon):
    """Fixtures compartidos: compañía con plan de cuentas, cuentas de dinero y categorías."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.company_data["company"]
        cls.env.user.groups_id = [(4, cls.env.ref("business_balance.group_bbl_user").id)]
        cls.cash = cls.env["bbl.account"].create({
            "name": "Caja",
            "account_type": "cash",
            "opening_balance": 1000,
            "opening_date": "2026-01-01",
            "company_id": cls.company.id,
        })
        cls.bank = cls.env["bbl.account"].create({
            "name": "Banco",
            "account_type": "bank",
            "opening_balance": 0,
            "opening_date": "2026-01-01",
            "company_id": cls.company.id,
        })
        Category = cls.env["bbl.category"]
        cls.cat_rent = Category.create({"name": "Alquiler Test", "category_type": "expense", "company_id": cls.company.id})
        cls.cat_salary = Category.create({"name": "Sueldos Test", "category_type": "expense", "company_id": cls.company.id})
        cls.cat_other_income = Category.create({"name": "Otros ingresos Test", "category_type": "income", "company_id": cls.company.id})
        cls.bbl_user = new_test_user(
            cls.env,
            login="bbl_user",
            groups="base.group_user,business_balance.group_bbl_user",
            company_id=cls.company.id,
            company_ids=[cls.company.id],
        )

    @classmethod
    def _setup_pos(cls):
        """Medios de pago (efectivo mapeado a Caja, tarjeta sin cuenta, cuenta de cliente), config y sesión."""
        PaymentMethod = cls.env["pos.payment.method"]
        cls.pm_cash = PaymentMethod.create({
            "name": "Efectivo BBL",
            "journal_id": cls.company_data["default_journal_cash"].id,
            "company_id": cls.company.id,
            "bbl_account_id": cls.cash.id,
        })
        cls.pm_card = PaymentMethod.create({
            "name": "Tarjeta BBL",
            "journal_id": cls.company_data["default_journal_bank"].id,
            "company_id": cls.company.id,
        })
        # Sin diario = "Cuenta de cliente" (pay_later): no es plata cobrada.
        cls.pm_later = PaymentMethod.create({"name": "Cuenta de cliente BBL", "company_id": cls.company.id})
        cls.pos_config = cls.env["pos.config"].create({
            "name": "POS BBL",
            "company_id": cls.company.id,
            "payment_method_ids": [(6, 0, (cls.pm_cash | cls.pm_card | cls.pm_later).ids)],
        })
        cls.pos_session = cls.env["pos.session"].create({
            "config_id": cls.pos_config.id,
            "user_id": cls.env.uid,
        })

    def _pos_order(self, amount, method, date_order):
        """Orden POS pagada con un único pago, sin pasar por el flujo de pago."""
        order = self.env["pos.order"].create({
            "session_id": self.pos_session.id,
            "company_id": self.company.id,
            "date_order": date_order,
            "amount_total": amount,
            "amount_paid": amount,
            "amount_tax": 0,
            "amount_return": 0,
            "lines": [],
        })
        self.env["pos.payment"].create({
            "pos_order_id": order.id,
            "payment_method_id": method.id,
            "amount": amount,
            "payment_date": date_order,
        })
        order.state = "paid"
        return order

    def _move(self, move_type, amount, account=None, date="2026-10-10", **vals):
        """Crea un movimiento manual en la Caja (o la cuenta indicada)."""
        return self.env["bbl.move"].create({
            "move_type": move_type,
            "amount": amount,
            "account_id": (account or self.cash).id,
            "date": date,
            **vals,
        })

    def _summary(self, date_from="2026-10-01", date_to="2026-10-31"):
        """Resumen de ganancia del período para la compañía de test."""
        return self.env["bbl.report"].get_summary(
            date.fromisoformat(date_from), date.fromisoformat(date_to), [self.company.id]
        )
