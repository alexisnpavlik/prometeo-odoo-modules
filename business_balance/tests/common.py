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

    def _pos_session(self, company):
        """Sesión POS abierta de la compañía (una por compañía, creada a demanda)."""
        sessions = self.__dict__.setdefault("_bbl_sessions", {})
        if company.id not in sessions:
            env = self.env(context=dict(self.env.context, allowed_company_ids=[company.id]))
            journal = env["account.journal"].search([("type", "=", "cash"), ("company_id", "=", company.id)], limit=1)
            method = env["pos.payment.method"].create({"name": "Efectivo BBL", "journal_id": journal.id, "company_id": company.id})
            config = env["pos.config"].create({
                "name": f"POS BBL {company.id}", "company_id": company.id, "payment_method_ids": [(6, 0, method.ids)],
            })
            sessions[company.id] = env["pos.session"].create({"config_id": config.id, "user_id": self.env.uid})
        return sessions[company.id]

    def _pos_order(self, total, tax, when, company=None):
        """Orden POS pagada con `total` (IVA incluido) e impuesto `tax`, a la hora UTC `when`."""
        company = company or self.company
        order = self.env["pos.order"].create({
            "session_id": self._pos_session(company).id,
            "company_id": company.id,
            "date_order": when,
            "amount_total": total,
            "amount_paid": total,
            "amount_tax": tax,
            "amount_return": 0,
            "lines": [],
        })
        order.state = "paid"
        return order

    def _invoice(self, amount, day, company=None):
        """Factura de cliente publicada, sin impuestos, fuera del POS."""
        company = company or self.company
        return self.init_invoice("out_invoice", amounts=[amount], invoice_date=day, post=True, company=company, taxes=[])

    def _purchase(self, untaxed, when, company=None, vat=0.0):
        """Orden de compra confirmada por `untaxed` más `vat` % de IVA, aprobada a la hora UTC `when`."""
        company = company or self.company
        env = self.env(context=dict(self.env.context, allowed_company_ids=[company.id]))
        taxes = env["account.tax"]
        if vat:
            taxes = env["account.tax"].create({
                "name": f"IVA compras {vat}", "amount": vat, "type_tax_use": "purchase", "company_id": company.id,
            })
        order = env["purchase.order"].create({
            "partner_id": self.partner_a.id,
            "company_id": company.id,
            "order_line": [(0, 0, {
                "product_id": self.product_a.id, "product_qty": 1, "price_unit": untaxed,
                "taxes_id": [(6, 0, taxes.ids)],
            })],
        })
        order.button_confirm()
        order.date_approve = when
        return order
