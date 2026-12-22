from datetime import date

from odoo import Command
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.pos_promotion_groups.hooks import post_init_hook


@tagged("post_install", "-at_install")
class TestPromotionGroup(TransactionCase):
    """Ficha del grupo: validaciones, sucursales, permisos y precisión del descuento."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.companies = cls.env["res.company"].create([{"name": f"PPG Sucursal {i}"} for i in range(3)])
        cls.Group = cls.env["pos.promotion.group"]
        cls.Branch = cls.env["pos.promotion.group.branch"]
        cls.branches = cls.Branch._for_companies(cls.companies)

    def _group(self, **vals):
        """Crea un grupo válido con los valores dados."""
        base = {"name": "PPG Librería", "quantity": 4, "price": 4000}
        base.update(vals)
        return self.Group.create(base)

    def test_quantity_at_least_two(self):
        with self.assertRaises(ValidationError):
            self._group(quantity=1)

    def test_price_positive(self):
        with self.assertRaises(ValidationError):
            self._group(price=0)

    def test_dates_order(self):
        with self.assertRaises(ValidationError):
            self._group(use_dates=True, date_from=date(2026, 12, 31), date_to=date(2026, 12, 1))

    def test_branch_per_company(self):
        company = self.env["res.company"].create({"name": "PPG Nueva"})
        self.assertTrue(self.Branch.search([("company_id", "=", company.id)]))

    def test_domain_for_company(self):
        a, b = self.companies[0], self.companies[1]
        branch_a = self.branches.filtered(lambda r: r.company_id == a)
        branch_b = self.branches.filtered(lambda r: r.company_id == b)
        active = self._group(name="PPG Activo", branch_ids=[Command.set(branch_a.ids)])
        self._group(name="PPG Archivado", active=False, branch_ids=[Command.set(branch_a.ids)])
        self._group(name="PPG Otra sucursal", branch_ids=[Command.set(branch_b.ids)])
        found = self.Group.search(self.Group._domain_for_company(a))
        self.assertEqual(found, active)

    def test_viewer_cannot_write(self):
        values = {"company_id": self.companies[0].id, "company_ids": [Command.set(self.companies.ids)]}
        viewer = new_test_user(self.env, "ppg_viewer", "base.group_user,pos_promotion_groups.group_promotion_group_user", **values)
        group = self._group(branch_ids=[Command.set(self.branches.ids)])
        self.env.flush_all()
        self.env.invalidate_all()
        as_viewer = group.with_user(viewer).with_context(allowed_company_ids=self.companies[0].ids)
        spec = {"name": {}, "branch_ids": {"fields": {"name": {}}}}
        data = as_viewer.web_read(spec)[0]
        self.assertEqual(len(data["branch_ids"]), 3)
        with self.assertRaises(AccessError):
            as_viewer.write({"name": "Otro"})
        with self.assertRaises(AccessError):
            as_viewer.unlink()
        with self.assertRaises(AccessError):
            as_viewer.browse().create({"name": "X", "quantity": 4, "price": 10})

    def test_manager_full_cycle(self):
        manager = new_test_user(self.env, "ppg_manager", "base.group_user,pos_promotion_groups.group_promotion_group_manager")
        group = self.Group.with_user(manager).create({"name": "PPG Jefe", "quantity": 3, "price": 100})
        group.write({"price": 120})
        group.unlink()

    def test_manager_does_not_imply_product_manager(self):
        manager = self.env.ref("pos_promotion_groups.group_promotion_group_manager")
        self.assertNotIn(self.env.ref("product.group_product_manager"), manager.trans_implied_ids)
        self.assertIn(self.env.ref("pos_promotion_groups.group_promotion_group_user"), manager.implied_ids)

    def test_default_user_level(self):
        level = self.env.ref("pos_promotion_groups.group_promotion_group_user")
        self.assertIn(level, self.env.ref("base.default_user").groups_id)

    def test_product_count_and_set_null(self):
        group = self._group()
        product = self.env["product.template"].create({"name": "PPG Lápiz", "promotion_group_id": group.id})
        self.assertEqual(group.product_count, 1)
        group.unlink()
        self.assertFalse(product.promotion_group_id)

    def test_discount_precision_hook(self):
        precision = self.env["decimal.precision"].search([("name", "=", "Discount")], limit=1)
        precision.digits = 2
        post_init_hook(self.env)
        self.assertEqual(precision.digits, 4)
        precision.digits = 6
        post_init_hook(self.env)
        self.assertEqual(precision.digits, 6)

    def test_hook_grants_existing_users(self):
        """Los usuarios internos que ya existían reciben Lectura; un Administrador sigue siéndolo."""
        reader = self.env.ref("pos_promotion_groups.group_promotion_group_user")
        manager = self.env.ref("pos_promotion_groups.group_promotion_group_manager")
        group_user = self.env.ref("base.group_user")
        # Estado de una base que se actualiza: el XML no pudo sumar Lectura a base.group_user.
        group_user.implied_ids -= reader
        old = new_test_user(self.env, "ppg_old_user", "base.group_user")
        old.groups_id -= reader
        old.toggle_active()
        boss = new_test_user(self.env, "ppg_boss", "base.group_user,pos_promotion_groups.group_promotion_group_manager")
        portal = new_test_user(self.env, "ppg_portal", "base.group_portal")
        self.assertNotIn(reader, old.groups_id)
        post_init_hook(self.env)
        self.assertIn(reader, old.groups_id)
        self.assertIn(reader, group_user.implied_ids)
        self.assertIn(manager, boss.groups_id)
        self.assertNotIn(reader, portal.groups_id)
