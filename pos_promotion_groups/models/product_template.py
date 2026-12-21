# -*- coding: utf-8 -*-

from odoo import fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    promotion_group_id = fields.Many2one(
        "pos.promotion.group", string="Grupo de promoción", ondelete="set null", index=True, copy=False)
