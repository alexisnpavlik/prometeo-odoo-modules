# -*- coding: utf-8 -*-
from odoo import api, fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    bbl_include_invoices = fields.Boolean(related="company_id.bbl_include_invoices", readonly=False)
    bbl_purchases_subtract = fields.Boolean(related="company_id.bbl_purchases_subtract", readonly=False)
    bbl_has_purchase = fields.Boolean(compute="_compute_bbl_has_purchase")

    @api.depends("company_id")
    def _compute_bbl_has_purchase(self):
        """Detecta si está instalado el módulo de compras."""
        has_purchase = "purchase.order" in self.env
        for settings in self:
            settings.bbl_has_purchase = has_purchase
