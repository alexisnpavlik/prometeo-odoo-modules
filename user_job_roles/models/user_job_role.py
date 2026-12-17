# -*- coding: utf-8 -*-

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..roles import PENDING_PARAM, add_groups


class UserJobRole(models.Model):
    _name = "user.job.role"
    _description = "Puesto de usuario"
    _order = "sequence, id"

    name = fields.Char("Puesto", required=True)
    sequence = fields.Integer(default=10)
    description = fields.Text("Qué puede hacer")
    group_ids = fields.Many2many(
        "res.groups", "user_job_role_group_rel", "role_id", "group_id", string="Permisos",
        help="Al guardar se actualizan todos los usuarios que tienen este puesto.",
    )
    user_ids = fields.One2many("res.users", "job_role_id", string="Usuarios", readonly=True)
    user_count = fields.Integer("Usuarios", compute="_compute_user_count")

    _sql_constraints = [("name_unique", "unique(name)", "Ya existe un puesto con ese nombre.")]

    @api.depends("user_ids")
    def _compute_user_count(self):
        """Cuántos usuarios activos tienen el puesto."""
        for role in self:
            role.user_count = len(role.user_ids)

    def write(self, vals):
        """Cambiar los permisos del puesto actualiza a quienes lo tienen."""
        res = super().write(vals)
        if "group_ids" in vals:
            self.with_context(active_test=False).user_ids._apply_job_role()
        return res

    def _register_hook(self):
        """Al instalar después un módulo previsto en los puestos, se suma su permiso."""
        super()._register_hook()
        env = self.sudo().env
        pending = env["ir.config_parameter"].get_param(PENDING_PARAM)
        entries = pending.split(",") if pending else []
        if any(env.ref(entry.split(":")[1], raise_if_not_found=False) for entry in entries):
            add_groups(env, entries)

    @api.ondelete(at_uninstall=False)
    def _unlink_except_used(self):
        """Un puesto en uso no se borra: sus usuarios quedarían sin puesto sin que nadie lo note."""
        if self.with_context(active_test=False).user_ids:
            raise UserError(_("Hay usuarios con este puesto: asignales otro antes de borrarlo."))
