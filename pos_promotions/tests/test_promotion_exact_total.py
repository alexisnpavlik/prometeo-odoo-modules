from odoo import Command
from odoo.tests import tagged

from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon


@tagged("post_install", "-at_install")
class TestPromotionExactTotal(TestPointOfSaleHttpCommon):
    """La promoción cobra exacto su precio en la caja, la factura y la devolución."""

    @classmethod
    def setUpClass(cls):
        """Promociones cuyo descuento o recargo no es un porcentaje redondo."""
        super().setUpClass()
        cls.env.user.groups_id += cls.env.ref("pos_promotions.group_promotion_manager")
        company = cls.main_pos_config.company_id
        cls.iva = cls.env["account.tax"].create({
            "name": "PX IVA 21% incluido", "amount": 21, "amount_type": "percent",
            "price_include_override": "tax_included", "company_id": company.id})
        values = {"available_in_pos": True, "sale_ok": True, "taxes_id": [Command.set(cls.iva.ids)]}

        def product(name, price):
            return cls.env["product.product"].create({**values, "name": name, "list_price": price})

        def pack(name, price, lines):
            cls.env["product.template"].create({
                **values, "name": name, "list_price": price,
                "is_promotion_pack": True, "promotion_price_mode": "fixed",
                "promotion_company_ids": [Command.set(company.ids)],
                "promotion_pack_line_ids": [
                    Command.create({"product_id": item.id, "quantity": qty}) for item, qty in lines],
            })

        pack("PX Promo Taza", 4000, [(product("PX Taza", 1500), 3)])
        pack("PX Promo Mate", 4000, [(product("PX Mate", 2700), 1), (product("PX Bombilla", 1000), 2)])
        # Más caras que los sueltos: el precio unitario tiene 2 decimales y 4.000 / 3 no cierra.
        pack("PX Promo Vela", 4000, [(product("PX Vela", 1300), 3)])
        pack("PX Promo Flor", 1000, [(product("PX Rosa", 300), 1), (product("PX Clavel", 310), 2)])

    def _run_method(self, method):
        """Vende las cuatro promociones ($13.000), factura y devuelve con ese redondeo de impuestos."""
        self.main_pos_config.company_id.tax_calculation_rounding_method = method
        self.start_pos_tour("pos_promotion_exact_total_tour")
        order = self.env["pos.order"].search([("config_id", "=", self.main_pos_config.id)], order="id desc", limit=1)
        self.assertEqual(order.amount_total, 13000)
        self.assertTrue(all(line.promotion_pack_tmpl_id for line in order.lines))

        order.partner_id = self.env["res.partner"].create({"name": "PX Cliente"})
        order.action_pos_order_invoice()
        self.assertEqual(order.account_move.amount_total, 13000)
        self.assertEqual(order.account_move.amount_residual, 0)
        html = self.env["ir.actions.report"]._render_qweb_html("account.report_invoice", order.account_move.ids)[0]
        self.assertIn("11.11", html.decode())
        self.assertNotIn("11.111", html.decode())

        refund = self.env["pos.order"].browse(order.refund()["res_id"])
        self.assertEqual(refund.amount_total, -13000)

    def test_round_globally(self):
        """Impuestos redondeados por documento (Mega)."""
        self._run_method("round_globally")

    def test_round_per_line(self):
        """Impuestos redondeados por línea (el valor por defecto de Odoo)."""
        self._run_method("round_per_line")
