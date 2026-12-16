# -*- coding: utf-8 -*-
from odoo import fields, models


class BblCategory(models.Model):
    _name = "bbl.category"
    _description = "Categoría de gasto"
    _inherit = ["mail.thread"]
    _order = "name"

    name = fields.Char(string="Nombre", required=True, tracking=True)
    company_id = fields.Many2one(
        "res.company",
        string="Compañía",
        index=True,
        help="Vacío = compartida entre compañías.",
    )
    active = fields.Boolean(default=True, tracking=True)
