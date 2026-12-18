# -*- coding: utf-8 -*-
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    pos_metrics_margin_iva_mode = fields.Selection(
        selection=[
            ("net", "Sin IVA (responsable inscripto)"),
            ("gross", "Con IVA (monotributo o exento)"),
        ],
        string="Margen de las métricas",
        default="net",
        config_parameter="pos_management_metrics.margin_iva_mode",
        help="Sin IVA: venta neta contra costo sin IVA, para quien recupera el IVA de compra. "
             "Con IVA: precio final contra costo más IVA de compra, para quien no lo recupera.",
    )
