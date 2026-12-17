import importlib.util

from lxml import etree

from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.tools import file_path

from odoo.addons.base.models.res_users import name_selection_groups


@tagged("post_install", "-at_install")
class TestPromotionAccess(TransactionCase):
    """Niveles de Promociones y sucursales con una sola empresa activa en el selector."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.companies = cls.env["res.company"].create([{"name": f"PAC Sucursal {i}"} for i in range(3)])
        cls.hidden = cls.env["res.company"].create({"name": "PAC Ajena"})
        values = {"company_id": cls.companies[0].id, "company_ids": [Command.set(cls.companies.ids)]}
        cls.viewer = new_test_user(
            cls.env, "pac_viewer", "base.group_user,point_of_sale.group_pos_manager,product.group_product_manager", **values)
        cls.viewer.groups_id = [
            Command.unlink(cls.env.ref("pos_promotions.group_promotion_manager").id),
            Command.link(cls.env.ref("pos_promotions.group_promotion_user").id),
        ]
        cls.manager = new_test_user(cls.env, "pac_manager", "base.group_user,pos_promotions.group_promotion_manager", **values)
        cls.product = cls.env["product.product"].create({"name": "PAC Vela", "available_in_pos": True, "list_price": 1900})
        cls.promo = cls.env["product.template"].create(cls._vals(2, (cls.companies | cls.hidden).ids))

    @classmethod
    def _vals(cls, quantity, company_ids=None):
        vals = {
            "name": f"PAC Promo x{quantity}", "list_price": 4000, "available_in_pos": True, "is_promotion_pack": True,
            "promotion_pack_line_ids": [Command.create({"product_id": cls.product.id, "quantity": quantity})],
        }
        if company_ids:
            vals["promotion_company_ids"] = [Command.set(company_ids)]
        return vals

    def _as(self, user, record=None):
        """El registro como lo abre el usuario con solo su primera empresa tildada."""
        self.env.flush_all()
        self.env.invalidate_all()
        record = self.promo if record is None else record
        return record.with_user(user).with_context(allowed_company_ids=self.companies[0].ids)

    def _stored(self):
        self.env.flush_all()
        self.env.cr.execute(
            "SELECT company_id FROM pos_promotion_company_rel WHERE product_tmpl_id = %s", [self.promo.id])
        return {row[0] for row in self.env.cr.fetchall()}

    def test_branches_with_one_active_company(self):
        spec = {"promotion_overpriced_warning": {}, "promotion_branch_prices_html": {}, "promotion_company_visible_ids": {}}
        for user in (self.viewer, self.manager):
            data = self._as(user).web_read(spec)[0]
            self.assertEqual(len(data["promotion_company_visible_ids"]), 3)

    def test_save_keeps_and_removes_branches(self):
        branches = self.env["pos.promotion.branch"]._for_companies(self.companies)
        removed = branches.filtered(lambda b: b.company_id == self.companies[2])
        spec = {"promotion_overpriced_warning": {}, "promotion_company_visible_ids": {}}
        promo = self._as(self.manager)
        promo.web_read(spec)
        promo.web_save({"name": "PAC Otro nombre"}, spec)
        self.assertEqual(self._stored(), set((self.companies | self.hidden).ids))
        promo = self._as(self.manager)
        promo.web_read(spec)
        promo.web_save({"promotion_company_visible_ids": [Command.unlink(removed.id)]}, spec)
        self.assertEqual(self._stored(), set((self.companies[:2] | self.hidden).ids))

    def test_viewer_cannot_change_promotions(self):
        promo = self._as(self.viewer)
        for vals in ({"list_price": 1}, {"active": False}, {"promotion_discount_percent": 5}):
            with self.assertRaises(AccessError):
                promo.write(vals)
        with self.assertRaises(AccessError):
            promo.promotion_pack_line_ids.write({"quantity": 9})
        with self.assertRaises(AccessError):
            promo.unlink()
        Template = promo.browse()
        with self.assertRaises(AccessError):
            Template.create(self._vals(5))
        # Los productos comunes no cambian.
        plain = Template.create({"name": "PAC Común"})
        plain.write({"list_price": 50})
        with self.assertRaises(AccessError):
            plain.write({"is_promotion_pack": True})

    def test_manager_full_cycle(self):
        promo = self._as(self.manager).browse().create(self._vals(7))
        promo.write({"list_price": 5000, "active": False})
        promo.unlink()

    def test_views_readonly_for_viewer(self):
        view = self.env.ref("pos_promotions.promotion_pack_form")
        for user, expected in ((self.manager, None), (self.viewer, "0"), (self.manager, None)):
            arch = etree.fromstring(self.env["product.template"].with_user(user).get_view(view.id, "form")["arch"])
            self.assertEqual(arch.get("edit"), expected)

    def test_menu_only_with_permission(self):
        menu = self.env.ref("pos_promotions.menu_promotions_root")
        self.assertEqual(menu.groups_id, self.env.ref("pos_promotions.group_promotion_user"))

    def test_user_form_has_two_levels(self):
        user_group = self.env.ref("pos_promotions.group_promotion_user")
        manager_group = self.env.ref("pos_promotions.group_promotion_manager")
        name = name_selection_groups([user_group.id, manager_group.id])
        arch = etree.fromstring(self.env["res.users"].get_view(self.env.ref("base.view_users_form").id, "form")["arch"])
        node = arch.find(f".//field[@name='{name}']")
        self.assertIn(f"== {self.env.ref('base.group_user').id}", node.get("required"))
        employee = new_test_user(self.env, "pac_new", "base.group_user")
        self.assertEqual(employee.read([name])[0][name], user_group.id)
        # Subir a Administrador, volver a Ver, e intentar dejarlo vacío.
        for value, expected in ((manager_group.id, manager_group.id), (user_group.id, user_group.id), (False, user_group.id)):
            employee.write({name: value})
            self.assertEqual(employee.read([name])[0][name], expected)

    def test_migration_keeps_current_access(self):
        user_group = self.env.ref("pos_promotions.group_promotion_user")
        manager_group = self.env.ref("pos_promotions.group_promotion_manager")
        cashier = new_test_user(self.env, "pac_cashier", "base.group_user,point_of_sale.group_pos_user")
        boss = new_test_user(self.env, "pac_boss", "base.group_user,point_of_sale.group_pos_manager")
        path = file_path("pos_promotions/migrations/18.0.2.7.0/post-migrate.py")
        spec = importlib.util.spec_from_file_location("pac_migration", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.migrate(self.env.cr, "18.0.2.6.1")
        self.env.invalidate_all()
        self.assertIn(user_group, cashier.groups_id)
        self.assertNotIn(manager_group, cashier.groups_id)
        self.assertIn(manager_group, boss.groups_id)
        self.assertNotIn(manager_group, self.env.ref("base.default_user").groups_id)
