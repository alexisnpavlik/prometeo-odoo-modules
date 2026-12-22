from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestPromotionGroupProducts(TransactionCase):
    """Carga masiva de productos al grupo, permisos de asignación y quitar sin borrar."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Group = cls.env["pos.promotion.group"]
        cls.group_a = cls.Group.create({"name": "PPG A", "quantity": 4, "price": 4000})
        cls.group_b = cls.Group.create({"name": "PPG B", "quantity": 3, "price": 3000})
        cls.products = cls.env["product.template"].create(
            [{"name": f"PPG Producto {i}", "list_price": 100 * (i + 1)} for i in range(3)])

    def _wizard(self, group, products):
        """Wizard de carga masiva con los productos dados."""
        return self.env["pos.promotion.group.add.products"].create(
            {"group_id": group.id, "product_tmpl_ids": [Command.set(products.ids)]})

    def test_add_products_assigns(self):
        result = self._wizard(self.group_a, self.products).action_confirm()
        self.assertEqual(self.products.promotion_group_id, self.group_a)
        params = result["params"]
        self.assertIn("3 productos agregados", params["message"])
        self.assertNotIn("movidos", params["message"])
        self.assertEqual(params["next"], {"type": "ir.actions.act_window_close"})

    def test_add_products_moves(self):
        moved = self.products[0]
        moved.promotion_group_id = self.group_b
        self.assertEqual(self.group_b.product_count, 1)
        wizard = self._wizard(self.group_a, moved)
        self.assertIn(moved.name, wizard.moved_names)
        result = wizard.action_confirm()
        self.assertEqual(moved.promotion_group_id, self.group_a)
        self.assertIn("1 movidos desde otro grupo", result["params"]["message"])
        self.assertIn(moved.name, result["params"]["message"])
        self.assertEqual(self.group_b.product_count, 0)

    def test_open_add_products(self):
        action = self.group_a.action_open_add_products()
        self.assertEqual(action["res_model"], "pos.promotion.group.add.products")
        self.assertEqual(action["context"]["default_group_id"], self.group_a.id)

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

    def test_remove_button_method(self):
        product = self.products[1]
        product.promotion_group_id = self.group_a
        product.action_remove_promotion_group()
        self.assertFalse(product.promotion_group_id)
        self.assertTrue(product.exists())
