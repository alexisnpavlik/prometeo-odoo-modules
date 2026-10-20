# -*- coding: utf-8 -*-
from odoo import api, fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    bbl_include_pos = fields.Boolean(related="company_id.bbl_include_pos", readonly=False)
    bbl_include_invoices = fields.Boolean(related="company_id.bbl_include_invoices", readonly=False)
    bbl_include_checking = fields.Boolean(related="company_id.bbl_include_checking", readonly=False)
    bbl_purchases_subtract = fields.Boolean(related="company_id.bbl_purchases_subtract", readonly=False)
    bbl_method_cash_account_id = fields.Many2one(related="company_id.bbl_method_cash_account_id", readonly=False, domain="[('company_id', '=', company_id)]")
    bbl_method_transfer_account_id = fields.Many2one(related="company_id.bbl_method_transfer_account_id", readonly=False, domain="[('company_id', '=', company_id)]")
    bbl_method_card_account_id = fields.Many2one(related="company_id.bbl_method_card_account_id", readonly=False, domain="[('company_id', '=', company_id)]")
    bbl_method_check_account_id = fields.Many2one(related="company_id.bbl_method_check_account_id", readonly=False, domain="[('company_id', '=', company_id)]")
    bbl_method_other_account_id = fields.Many2one(related="company_id.bbl_method_other_account_id", readonly=False, domain="[('company_id', '=', company_id)]")
    bbl_has_checking = fields.Boolean(compute="_compute_bbl_has_modules")
    bbl_has_purchase = fields.Boolean(compute="_compute_bbl_has_modules")

    @api.depends("company_id")
    def _compute_bbl_has_modules(self):
        """Detecta si están instalados los módulos opcionales de cuenta corriente y compras."""
        has_checking = "cca.payment" in self.env or "caw.payment" in self.env
        has_purchase = "purchase.order" in self.env
        for settings in self:
            settings.bbl_has_checking = has_checking
            settings.bbl_has_purchase = has_purchase
