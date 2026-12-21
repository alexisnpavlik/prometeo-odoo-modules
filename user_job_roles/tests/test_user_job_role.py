from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests import Form, TransactionCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestUserJobRole(TransactionCase):
    """El puesto define los permisos exactos del usuario."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Group = cls.env["res.groups"]
        cls.base_group = Group.create({"name": "UJR Base"})
        cls.plus_group = Group.create({"name": "UJR Plus", "implied_ids": [Command.link(cls.base_group.id)]})
        cls.other_group = Group.create({"name": "UJR Otro"})
        Role = cls.env["user.job.role"]
        cls.low = Role.create({"name": "UJR Bajo", "group_ids": [Command.set(cls.base_group.ids)]})
        cls.high = Role.create({"name": "UJR Alto", "group_ids": [Command.set(cls.plus_group.ids)]})
        cls.user = new_test_user(cls.env, "ujr_user", "base.group_user")

    def _extra(self, user):
        """Permisos del usuario que no vienen de ser usuario interno."""
        internal = self.env.ref("base.group_user")
        return user.groups_id - internal - internal.trans_implied_ids

    def test_changing_role_removes_old_groups(self):
        self.user.groups_id += self.other_group
        self.user.job_role_id = self.high
        self.assertEqual(self._extra(self.user), self.plus_group | self.base_group)
        self.user.job_role_id = self.low
        self.assertEqual(self._extra(self.user), self.base_group)

    def test_extra_groups_survive_role_change(self):
        self.user.write({"job_role_id": self.high.id, "job_extra_group_ids": [Command.set(self.other_group.ids)]})
        self.user.job_role_id = self.low
        self.assertEqual(self._extra(self.user), self.base_group | self.other_group)

    def test_editing_role_updates_only_its_users(self):
        other = new_test_user(self.env, "ujr_other", "base.group_user")
        self.user.job_role_id = self.low
        before = other.groups_id
        self.low.group_ids = self.other_group
        self.assertEqual(self._extra(self.user), self.other_group)
        self.assertEqual(other.groups_id, before)

    def test_multi_company_group_and_companies(self):
        multi = self.env.ref("base.group_multi_company")
        second = self.env["res.company"].create({"name": "UJR Empresa"})
        self.user.job_role_id = self.low
        companies = self.user.company_ids
        self.assertNotIn(multi, self.user.groups_id)
        self.user.company_ids += second
        self.assertIn(multi, self.user.groups_id)
        self.user.job_role_id = self.high
        self.assertEqual(self.user.company_ids, companies | second)
        self.assertIn(multi, self.user.groups_id)

    def test_preview_before_saving(self):
        self.user.groups_id += self.other_group
        with Form(self.user, view="base.view_users_form") as form:
            form.job_role_id = self.high
            self.assertIn("UJR Plus", form.job_role_diff_html)
            self.assertIn("UJR Otro", form.job_role_diff_html)
            self.assertIn(self.other_group, self.user.groups_id)
        self.assertNotIn(self.other_group, self.user.groups_id)
        self.assertIn("exactamente", self.user.job_role_diff_html)

    def test_new_user_starts_as_cashier(self):
        action = self.env["ir.actions.act_window"]._for_xml_id("base.action_res_users")
        cashier = self.env.ref("user_job_roles.role_cashier")
        self.assertIn(f"'default_job_role_id': {cashier.id}", action["context"])
        self.env.ref("base.default_user").groups_id += self.other_group
        with Form(self.env["res.users"].with_context(default_job_role_id=self.low.id), view="base.view_users_form") as form:
            form.name = "UJR Nuevo"
            form.login = "ujr_nuevo"
        self.assertEqual(self._extra(form.save()), self.base_group)
        # Los usuarios creados por otra vía (portal, invitaciones) no reciben puesto.
        self.assertFalse(new_test_user(self.env, "ujr_portal", "base.group_portal").job_role_id)

    def test_only_owner_role_has_settings(self):
        system = self.env.ref("base.group_system") | self.env.ref("base.group_erp_manager")
        for name in ("administration", "supervisor", "buyer", "cashier"):
            groups = self.env.ref(f"user_job_roles.role_{name}").group_ids
            self.assertTrue(groups)
            self.assertFalse((groups | groups.trans_implied_ids) & system, name)
        self.assertIn(self.env.ref("base.group_system"), self.env.ref("user_job_roles.role_owner").group_ids)

    def test_cashier_can_open_invoices(self):
        if "account.move" not in self.env:
            self.skipTest("account no está instalado")
        cashier = new_test_user(self.env, "ujr_cajero", "base.group_user")
        cashier.job_role_id = self.env.ref("user_job_roles.role_cashier")
        self.assertTrue(cashier.has_group("account.group_account_readonly"))
        fields = ["partner_credit_warning", "invoice_has_outstanding",
                  "invoice_payments_widget", "invoice_outstanding_credits_debits_widget"]
        self.env["account.move"].with_user(cashier).check_field_access_rights("read", fields)

    def test_admin_cannot_lose_own_settings(self):
        system = self.env.ref("base.group_system")
        admin = new_test_user(self.env, "ujr_admin", "base.group_user,base.group_system")
        with self.assertRaises(UserError):
            admin.with_user(admin).write({"job_role_id": self.low.id})
        owner = self.env["user.job.role"].create({"name": "UJR Dueño", "group_ids": [Command.set(system.ids)]})
        admin.with_user(admin).write({"job_role_id": owner.id})
        with self.assertRaises(UserError):
            owner.with_user(admin).write({"group_ids": [Command.set(self.base_group.ids)]})
        # A otro usuario sí se le puede sacar.
        other = new_test_user(self.env, "ujr_admin2", "base.group_user,base.group_system")
        other.with_user(admin).write({"job_role_id": self.low.id})
        self.assertNotIn(system, other.groups_id)

    def test_module_installed_later(self):
        param = self.env["ir.config_parameter"]
        supervisor = self.env.ref("user_job_roles.role_supervisor")
        self.user.job_role_id = supervisor
        param.set_param("user_job_roles.pending_groups", "role_supervisor:ujr_mod.group_late,role_buyer:ujr_mod.group_never")
        self.env["user.job.role"]._register_hook()
        self.assertNotIn(self.other_group, supervisor.group_ids)
        self.env["ir.model.data"].create({
            "module": "ujr_mod", "name": "group_late", "model": "res.groups", "res_id": self.other_group.id})
        self.env["user.job.role"]._register_hook()
        self.assertIn(self.other_group, supervisor.group_ids)
        self.assertIn(self.other_group, self.user.groups_id)
        # Si después se saca a mano, no vuelve.
        supervisor.group_ids -= self.other_group
        self.env["user.job.role"]._register_hook()
        self.assertNotIn(self.other_group, supervisor.group_ids)
        self.assertEqual(param.get_param("user_job_roles.pending_groups"), "role_buyer:ujr_mod.group_never")

    def test_security(self):
        self.user.job_role_id = self.low
        with self.assertRaises(UserError):
            self.low.unlink()
        with self.assertRaises(AccessError):
            self.user.with_user(self.user).write({"job_role_id": self.high.id})
        with self.assertRaises(AccessError):
            self.low.with_user(self.user).write({"group_ids": [Command.link(self.other_group.id)]})
