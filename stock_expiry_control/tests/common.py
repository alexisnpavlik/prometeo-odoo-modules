from datetime import timedelta

from odoo import fields
from odoo.tests import TransactionCase, new_test_user


class ExpiryCommon(TransactionCase):
    """Empresa aislada con una OC confirmada y recibida de 10 unidades."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env["res.company"].create({"name": "Sucursal Vencimientos"})
        cls.company.expiry_alert_days = 15
        cls.other_company = cls.env["res.company"].create({"name": "Sucursal Otra"})
        cls.env.user.company_ids |= cls.company | cls.other_company
        cls.env = cls.env(context=dict(cls.env.context, allowed_company_ids=[cls.company.id]))
        cls.today = fields.Date.context_today(cls.env["res.partner"])
        cls.partner = cls.env["res.partner"].create({"name": "Proveedor Vencimientos"})
        cls.product = cls.env["product.product"].create({
            "name": "Yogur Test 1L",
            "type": "consu",
            "is_storable": True,
        })
        cls.po = cls._make_po(10, receive=True)

    @classmethod
    def _make_po(cls, qty, receive=False):
        """Crea y confirma una OC de `qty` unidades; la recibe completa si `receive`."""
        po = cls.env["purchase.order"].create({
            "partner_id": cls.partner.id,
            "company_id": cls.company.id,
            "order_line": [(0, 0, {
                "product_id": cls.product.id,
                "product_qty": qty,
                "price_unit": 100,
            })],
        })
        po.button_confirm()
        if receive:
            picking = po.picking_ids
            picking.move_ids.quantity = qty
            picking.move_ids.picked = True
            picking.button_validate()
        return po

    def _entry(self, days, qty=10, line=True, po=None, company=None):
        """Entrada que vence en `days` días (negativo = ya vencida)."""
        vals = {
            "expiry_date": self.today + timedelta(days=days),
            "qty_initial": qty,
        }
        if line:
            vals["purchase_line_id"] = (po or self.po).order_line.id
        else:
            vals["product_id"] = self.product.id
            vals["company_id"] = (company or self.company).id
        return self.env["stock.expiry.entry"].create(vals)

    def _user(self, login, groups, companies):
        """Usuario de prueba con grupos y empresas dados."""
        return new_test_user(
            self.env, login=login, groups=groups,
            company_id=companies[0].id, company_ids=[(6, 0, companies.ids)],
        )
