from odoo import Command
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestPromotionOverpriced(TransactionCase):
    """Aviso en el formulario cuando la promoción sale más cara que los sueltos."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        values = {"available_in_pos": True, "sale_ok": True}
        cls.small = cls.env["product.product"].create({**values, "name": "POV Chico", "list_price": 1100})
        cls.big = cls.env["product.product"].create({**values, "name": "POV Grande", "list_price": 1400})

    def _pack(self, price, mode="fixed", small_qty=2):
        return self.env["product.template"].create({
            "name": f"POV Pack {price} {mode}", "list_price": price, "available_in_pos": True,
            "is_promotion_pack": True, "promotion_price_mode": mode, "promotion_discount_percent": 10,
            "promotion_pack_line_ids": [
                Command.create({"product_id": self.small.id, "quantity": small_qty}),
                Command.create({"product_id": self.big.id, "quantity": 1}),
            ],
        })

    def test_branch_rows_overpriced(self):
        pack = self._pack(4000)
        rows = [("A", "Lista A", 3600, 4000, []), ("B", "Lista B", 3600, 4000, []), ("C", "Lista C", 4200, 4000, [])]
        warning = pack._promotion_overpriced_warning(rows)
        self.assertIn("2 de 3 sucursales", warning)
        self.assertIn("400", warning)

    def test_branch_rows_cheaper_no_warning(self):
        pack = self._pack(3000)
        self.assertFalse(pack._promotion_overpriced_warning([("A", "Lista A", 3600, 3000, [])]))

    def test_fallback_to_product_price(self):
        self.assertIn("precio de la ficha", self._pack(4000)._promotion_overpriced_warning([]))
        # 1 chico + 1 grande = 2.500 sueltos (otra combinación: el constraint no deja duplicar).
        self.assertFalse(self._pack(2000, small_qty=1)._promotion_overpriced_warning([]))

    def test_percent_never_warns(self):
        pack = self._pack(4000, mode="percent")
        self.assertFalse(pack._promotion_overpriced_warning([("A", "Lista A", 3600, 4000, [])]))
