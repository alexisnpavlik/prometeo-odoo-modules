# -*- coding: utf-8 -*-

from odoo import api, models

from odoo.addons.base.models.res_users import name_selection_groups


class ResUsers(models.Model):
    _inherit = "res.users"

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        """Ficha del usuario: Promociones no ofrece la opción vacía (Ver promociones es el mínimo)."""
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == "form":
            employee = self.env.ref("base.group_user")
            names = {}
            for app, kind, groups, _category in self.env["res.groups"].sudo().get_groups_by_application():
                if kind == "selection":
                    names[app.xml_id] = name_selection_groups(groups.ids)
            level = names.get("pos_promotions.module_category_promotions")
            user_type = names.get("base.module_category_user_type")
            if level and user_type:
                for node in arch.iterfind(f".//field[@name='{level}']"):
                    # Solo internos: en portal el campo está oculto y vacío.
                    node.set("required", f"{user_type} == {employee.id}")
        return arch, view
