# -*- coding: utf-8 -*-

from odoo import api, fields, models


class PromotionGroupAddProducts(models.TransientModel):
    """Carga masiva: agrega muchos productos a un grupo de promoción de una vez."""

    _name = "pos.promotion.group.add.products"
    _description = "Agregar productos a un grupo de promoción"

    group_id = fields.Many2one("pos.promotion.group", string="Grupo", required=True, ondelete="cascade")
    product_tmpl_ids = fields.Many2many(
        "product.template", string="Productos", domain=[("sale_ok", "=", True)])
    moved_names = fields.Char("Se mueven desde otro grupo", compute="_compute_moved_names")

    @api.depends("group_id", "product_tmpl_ids")
    def _compute_moved_names(self):
        """Nombres de los productos elegidos que hoy están en otro grupo."""
        for wizard in self:
            moved = wizard.product_tmpl_ids.filtered(
                lambda p: p.promotion_group_id and p.promotion_group_id != wizard.group_id)
            wizard.moved_names = ", ".join(
                f"{p.name} ({p.promotion_group_id.name})" for p in moved) if moved else False

    def action_confirm(self):
        """Asigna los productos al grupo y avisa cuántos se agregaron y cuáles se movieron."""
        self.ensure_one()
        moved = self.product_tmpl_ids.filtered(
            lambda p: p.promotion_group_id and p.promotion_group_id != self.group_id)
        moved_names = ", ".join(moved.mapped("name"))
        self.product_tmpl_ids.write({"promotion_group_id": self.group_id.id})
        message = f"{len(self.product_tmpl_ids)} productos agregados"
        if moved:
            message += f". {len(moved)} movidos desde otro grupo: {moved_names}"
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "type": "success",
                "message": message,
                "sticky": False,
                "next": {"type": "ir.actions.act_window_close"},
            },
        }
