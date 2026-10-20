# -*- coding: utf-8 -*-
from odoo import fields, models


class BblCategory(models.Model):
    _name = "bbl.category"
    _description = "Categoría de ingreso o gasto"
    _inherit = ["mail.thread"]
    _order = "category_type, name"

    name = fields.Char(string="Nombre", required=True, tracking=True)
    category_type = fields.Selection(
        selection=[("income", "Ingreso"), ("expense", "Gasto")],
        string="Tipo",
        required=True,
        tracking=True,
    )
    company_id = fields.Many2one(
        "res.company",
        string="Compañía",
        default=lambda self: self.env.company,
        index=True,
        help="Vacío = compartida entre compañías.",
    )
    active = fields.Boolean(default=True, tracking=True)
