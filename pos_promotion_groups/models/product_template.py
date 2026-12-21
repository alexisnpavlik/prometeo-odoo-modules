# -*- coding: utf-8 -*-

from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    promotion_group_id = fields.Many2one(
        "pos.promotion.group", string="Grupo de promoción", ondelete="set null", index=True, copy=False)

    def write(self, vals):
        """Un administrador de grupos puede asignar el grupo aunque no gestione productos; solo ese campo."""
        if (
            set(vals) == {"promotion_group_id"}
            and not self.env.su
            and self.env.user.has_group("pos_promotion_groups.group_promotion_group_manager")
        ):
            return super(ProductTemplate, self.sudo()).write(vals)
        return super().write(vals)

    def action_remove_promotion_group(self):
        """Saca el producto de su grupo de promoción sin borrarlo."""
        self.write({"promotion_group_id": False})
        return True
