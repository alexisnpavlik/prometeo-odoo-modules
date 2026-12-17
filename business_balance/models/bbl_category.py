# -*- coding: utf-8 -*-
import re

from odoo import api, fields, models

SALARY_NAME = re.compile(r"sueldo|salario", re.IGNORECASE)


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
    restricted = fields.Boolean(
        string="Reservada",
        tracking=True,
        help="Los montos de esta categoría los ven solo los usuarios con el permiso Ver rentabilidad.",
    )
    active = fields.Boolean(default=True, tracking=True)

    @api.model_create_multi
    def create(self, vals_list):
        """Una categoría nueva de sueldos nace reservada: la puede crear quien solo carga gastos."""
        for vals in vals_list:
            vals.setdefault("restricted", bool(SALARY_NAME.search(vals.get("name") or "")))
        return super().create(vals_list)
