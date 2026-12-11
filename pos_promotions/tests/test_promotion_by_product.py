from datetime import timedelta

from odoo import Command, fields
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestPromotionByProduct(TransactionCase):
    """Buscar promociones por producto y ver desde la ficha del producto sus promociones."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        values = {"available_in_pos": True, "sale_ok": True}
        cls.mate = cls.env["product.product"].create({**values, "name": "PBP Mate Calabaza", "default_code": "PBP-MATE"})
        cls.yerba = cls.env["product.product"].create({**values, "name": "PBP Yerba"})
        cls.sueltito = cls.env["product.product"].create({**values, "name": "PBP Sin promo"})
        today = fields.Date.context_today(cls.env.user)
        cls.combo = cls._pack("PBP Combo matero", [cls.mate, cls.yerba])
        cls.solo = cls._pack("PBP Mate en oferta", [cls.mate])
        cls.vencida = cls._pack("PBP Vencida", [cls.mate], quantity=2, promotion_date_end=today - timedelta(days=1))
        cls.archivada = cls._pack("PBP Archivada", [cls.mate], quantity=3, active=False)

    @classmethod
    def _pack(cls, name, products, quantity=1, **extra):
        return cls.env["product.template"].create({
            "name": name, "list_price": 100, "available_in_pos": True, "is_promotion_pack": True,
            "promotion_pack_line_ids": [Command.create({"product_id": p.id, "quantity": quantity}) for p in products],
            **extra,
        })

    def _search(self, text):
        """Lo que hace la barra de búsqueda de Promociones con el campo Producto."""
        return self.env["product.template"].search([
            ("is_promotion_pack", "=", True),
            ("promotion_pack_line_ids.product_id", "ilike", text),
        ])

    def test_search_by_product_name(self):
        self.assertEqual(self._search("PBP Yerba"), self.combo)
        self.assertEqual(self._search("Calabaza"), self.combo | self.solo | self.vencida)

    def test_search_by_product_code(self):
        self.assertEqual(self._search("PBP-MATE"), self.combo | self.solo | self.vencida)

    def test_search_view_has_product_field(self):
        """El primer campo (el que usa Enter) busca por nombre de promoción o por producto."""
        arch = self.env.ref("pos_promotions.promotion_pack_search").arch
        first = arch.split('<field name="name"', 1)[1].split("/>", 1)[0]
        self.assertIn("promotion_pack_line_ids.product_id", first)

    def test_product_counts_current_promotions(self):
        """Cuenta las promociones activas y no vencidas que incluyen el producto."""
        self.assertEqual(self.mate.product_tmpl_id.promotion_count, 2)
        self.assertEqual(self.yerba.product_tmpl_id.promotion_count, 1)
        self.assertEqual(self.sueltito.product_tmpl_id.promotion_count, 0)
        self.assertEqual(self.mate.promotion_count, 2)

    def test_promotion_itself_has_no_count(self):
        self.assertEqual(self.combo.promotion_count, 0)

    def test_action_opens_product_promotions(self):
        for record in (self.mate.product_tmpl_id, self.mate):
            action = record.action_view_promotions()
            self.assertEqual(action["res_model"], "product.template")
            found = self.env["product.template"].search(action["domain"])
            self.assertEqual(found, self.combo | self.solo)
