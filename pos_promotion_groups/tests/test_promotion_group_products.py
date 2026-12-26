from odoo import Command
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestPromotionGroupProducts(TransactionCase):
    """Líneas de productos del grupo, permisos de asignación y quitar sin borrar."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Group = cls.env["pos.promotion.group"]
        cls.group_a = cls.Group.create({"name": "PPG A", "quantity": 4, "price": 4000})
        cls.group_b = cls.Group.create({"name": "PPG B", "quantity": 3, "price": 3000})
        cls.products = cls.env["product.template"].create(
            [{"name": f"PPG Producto {i}", "list_price": 100 * (i + 1)} for i in range(3)])

    def _add_lines(self, group, products):
        """Agrega productos como líneas del grupo, igual que el formulario."""
        group.write({"line_ids": [Command.create({"product_tmpl_id": product.id}) for product in products]})

    def test_lines_assign_group(self):
        self._add_lines(self.group_a, self.products)
        self.assertEqual(self.products.promotion_group_id, self.group_a)
        self.assertEqual(self.group_a.product_tmpl_ids, self.products)
        self.assertEqual(self.group_a.product_count, 3)

    def test_line_of_other_group_blocked(self):
        self._add_lines(self.group_b, self.products[0])
        with self.assertRaisesRegex(ValidationError, "PPG B"):
            self._add_lines(self.group_a, self.products[0])
        self._add_lines(self.group_a, self.products[1])
        with self.assertRaisesRegex(ValidationError, "PPG B"):
            self.group_a.line_ids.product_tmpl_id = self.products[0]

    def test_form_warns_and_clears_other_group(self):
        self._add_lines(self.group_b, self.products[0])
        line = self.env["pos.promotion.group.line"].new(
            {"group_id": self.group_a.id, "product_tmpl_id": self.products[0].id})
        result = line._onchange_product_tmpl_id()
        self.assertIn("PPG B", result["warning"]["message"])
        self.assertFalse(line.product_tmpl_id)

    def test_form_clears_repeated_product(self):
        """El repetido se detecta con las líneas todavía sin guardar, también en un grupo nuevo."""
        for record in (self.Group, self.group_a):
            form = Form(record)
            with form.line_ids.new() as line:
                line.product_tmpl_id = self.products[0]
            with self.assertLogs("odoo.tests.form", "WARNING"), form.line_ids.new() as line:
                line.product_tmpl_id = self.products[0]
                self.assertFalse(line.product_tmpl_id)
                line.product_tmpl_id = self.products[1]

    def test_form_remove_and_add_again(self):
        self._add_lines(self.group_a, self.products[0])
        with Form(self.group_a) as form:
            form.line_ids.remove(0)
            with form.line_ids.new() as line:
                line.product_tmpl_id = self.products[0]
        self.assertEqual(self.group_a.line_ids.product_tmpl_id, self.products[0])
        self.assertEqual(self.products[0].promotion_group_id, self.group_a)

    def test_search_by_barcode(self):
        self.products[2].barcode = "7790000999123"
        found = self.env["product.template"].name_search("7790000999123", [("sale_ok", "=", True)])
        self.assertEqual([item[0] for item in found], self.products[2].ids)

    def test_product_form_moves_line(self):
        product = self.products[0]
        product.promotion_group_id = self.group_a
        self.assertEqual(self.group_a.line_ids.product_tmpl_id, product)
        product.promotion_group_id = self.group_b
        self.assertFalse(self.group_a.line_ids)
        self.assertEqual(self.group_b.line_ids.product_tmpl_id, product)
        product.promotion_group_id = False
        self.assertFalse(self.group_b.line_ids)

    def test_manager_edits_lines(self):
        user = new_test_user(
            self.env, "ppg_mgr_lines", "base.group_user,pos_promotion_groups.group_promotion_group_manager")
        self._add_lines(self.group_a.with_user(user), self.products)
        self.assertEqual(self.products.promotion_group_id, self.group_a)
        self.group_a.with_user(user).line_ids[0].unlink()
        self.assertFalse(self.products[0].promotion_group_id)

    def test_manager_without_product_rights(self):
        user = new_test_user(
            self.env, "ppg_mgr", "base.group_user,pos_promotion_groups.group_promotion_group_manager")
        product = self.products[0].with_user(user)
        product.write({"promotion_group_id": self.group_a.id})
        self.assertEqual(self.products[0].promotion_group_id, self.group_a)
        with self.assertRaises(AccessError):
            product.write({"list_price": 1})
        with self.assertRaises(AccessError):
            product.write({"promotion_group_id": False, "list_price": 1})

    def test_viewer_cannot_assign(self):
        user = new_test_user(
            self.env, "ppg_view", "base.group_user,pos_promotion_groups.group_promotion_group_user")
        with self.assertRaises(AccessError):
            self.products[0].with_user(user).write({"promotion_group_id": self.group_a.id})

    def test_remove_keeps_product(self):
        self.products.promotion_group_id = self.group_a
        product = self.products[0]
        self.group_a.write({"product_tmpl_ids": [Command.unlink(product.id)]})
        self.assertFalse(product.promotion_group_id)
        self.assertTrue(product.exists())
        self.assertTrue(product.active)
        self.assertEqual(self.group_a.product_count, 2)

    def test_delete_line_keeps_product(self):
        product = self.products[1]
        self._add_lines(self.group_a, product)
        self.group_a.line_ids.unlink()
        self.assertFalse(product.promotion_group_id)
        self.assertTrue(product.exists())
