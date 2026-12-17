# -*- coding: utf-8 -*-

from markupsafe import Markup

from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError


class ResUsers(models.Model):
    _inherit = "res.users"

    job_role_id = fields.Many2one(
        "user.job.role", "Puesto", ondelete="restrict", index=True, copy=False, groups="base.group_erp_manager",
        help="Define todos los permisos del usuario. Vacío: los permisos se manejan a mano.",
    )
    job_extra_group_ids = fields.Many2many(
        "res.groups", "res_users_job_extra_group_rel", "user_id", "group_id", string="Permisos extra",
        copy=False, groups="base.group_erp_manager", help="Permisos de este usuario además de los del puesto.",
    )
    job_role_diff_html = fields.Html(
        "Cambios", compute="_compute_job_role_diff_html", sanitize=False, groups="base.group_erp_manager",
    )

    def _job_role_groups(self):
        """Permisos que le tocan al usuario por su puesto, con los que cada uno incluye."""
        self.ensure_one()
        groups = self.env.ref("base.group_user") | self.job_role_id.group_ids | self.job_extra_group_ids
        # Como Odoo: el selector de empresas aparece solo si tiene más de una.
        if len(self.company_ids) > 1:
            groups |= self.env.ref("base.group_multi_company")
        groups = groups._origin
        return groups | groups.trans_implied_ids

    def _apply_job_role(self):
        """Deja a cada usuario exactamente con los permisos de su puesto."""
        system = self.env.ref("base.group_system")
        for user in self.filtered("job_role_id"):
            groups = user._job_role_groups()
            if user == self.env.user and system in user.groups_id and system not in groups:
                raise UserError(_(
                    "Con el puesto %s perderías tu propio acceso a Ajustes y no podrías volver atrás. "
                    "Para probarlo, asignáselo a otro usuario.", user.job_role_id.name
                ))
            user.write({"groups_id": [Command.set(groups.ids)]})

    @api.depends("job_role_id", "job_extra_group_ids", "company_ids")
    def _compute_job_role_diff_html(self):
        """Qué gana y qué pierde el usuario con el puesto elegido, antes de guardar."""
        for user in self:
            if not user.job_role_id:
                user.job_role_diff_html = False
                continue
            current, target = user._origin.groups_id, user._job_role_groups()
            blocks = [
                self._job_role_diff_block(_("Gana"), "text-success", target - current),
                self._job_role_diff_block(_("Pierde"), "text-danger", current - target),
            ]
            user.job_role_diff_html = Markup("").join(blocks) or Markup("<p class='text-muted'>%s</p>") % _(
                "Tiene exactamente los permisos del puesto."
            )

    @api.model
    def _job_role_diff_block(self, title, css_class, groups):
        """Lista de permisos, sin los que ya vienen incluidos en otro de la misma lista."""
        groups -= groups.mapped("implied_ids").filtered(lambda g: g in groups)
        if not groups:
            return Markup("")
        items = Markup("").join(Markup("<li>%s</li>") % name for name in sorted(groups.mapped("full_name")))
        return Markup("<strong class='%s'>%s</strong><ul>%s</ul>") % (css_class, title, items)

    @api.model_create_multi
    def create(self, vals_list):
        """Un usuario nuevo con puesto no arrastra los permisos de la plantilla de Odoo."""
        users = super().create(vals_list)
        users.sudo()._apply_job_role()
        return users

    def write(self, vals):
        """Al cambiar el puesto, los permisos extra o las empresas se recalculan los permisos."""
        res = super().write(vals)
        if {"job_role_id", "job_extra_group_ids", "company_ids"} & set(vals):
            self.sudo()._apply_job_role()
        return res
