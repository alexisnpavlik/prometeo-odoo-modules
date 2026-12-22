# -*- coding: utf-8 -*-

from odoo import api, fields, models


class PosOrderLine(models.Model):
    _inherit = "pos.order.line"

    promotion_group_id = fields.Many2one(
        "pos.promotion.group",
        string="Grupo de promoción",
        index="btree_not_null",
        help="Grupo que puso el descuento de la línea; sin grupo, el descuento lo puso el cajero.",
    )

    @api.model
    def _load_pos_data_fields(self, config_id):
        """El POS guarda qué grupo puso el descuento, para no confundirlo con uno manual."""
        return super()._load_pos_data_fields(config_id) + ["promotion_group_id"]
