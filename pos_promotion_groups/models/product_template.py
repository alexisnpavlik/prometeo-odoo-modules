# -*- coding: utf-8 -*-

from odoo import api, fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    promotion_group_line_ids = fields.One2many("pos.promotion.group.line", "product_tmpl_id")
    promotion_group_id = fields.Many2one(
        "pos.promotion.group", string="Grupo de promoción", ondelete="set null", index=True, copy=False,
        compute="_compute_promotion_group_id", inverse="_inverse_promotion_group_id", store=True, readonly=False)

    @api.depends("promotion_group_line_ids.group_id")
    def _compute_promotion_group_id(self):
        """El grupo sale de la línea; queda guardado en el producto porque el POS lo lee de ahí."""
        for product in self:
            product.promotion_group_id = product.promotion_group_line_ids[:1].group_id

    def _inverse_promotion_group_id(self):
        """Elegir, cambiar o vaciar el grupo desde la ficha crea, mueve o borra la línea."""
        # sudo: quien edita la ficha del producto no siempre administra los grupos.
        targets = [(product, product.promotion_group_id) for product in self.sudo()]
        for product, group in targets:
            lines = product.promotion_group_line_ids
            if not group:
                lines.unlink()
            elif lines:
                lines.write({"group_id": group.id})
            else:
                lines.create({"group_id": group.id, "product_tmpl_id": product.id})

    def write(self, vals):
        """Un administrador de grupos puede asignar el grupo aunque no gestione productos; solo ese campo."""
        if (
            set(vals) == {"promotion_group_id"}
            and not self.env.su
            and self.env.user.has_group("pos_promotion_groups.group_promotion_group_manager")
        ):
            return super(ProductTemplate, self.sudo()).write(vals)
        return super().write(vals)
