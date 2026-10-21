# -*- coding: utf-8 -*-
from odoo import fields, models

MAPPABLE_METHODS = ("cash", "transfer", "card", "check", "other")


class ResCompany(models.Model):
    _inherit = "res.company"

    bbl_include_pos = fields.Boolean(string="Incluir ventas POS", default=True)
    bbl_include_invoices = fields.Boolean(string="Incluir facturas fuera del POS", default=False)
    bbl_include_checking = fields.Boolean(string="Incluir cobros de cuenta corriente", default=True)
    bbl_purchases_subtract = fields.Boolean(string="Las compras de inventario restan del balance", default=True)
    bbl_method_cash_account_id = fields.Many2one("bbl.account", string="Cuenta para Efectivo", domain="[('company_id', '=', id)]")
    bbl_method_transfer_account_id = fields.Many2one("bbl.account", string="Cuenta para Transferencia", domain="[('company_id', '=', id)]")
    bbl_method_card_account_id = fields.Many2one("bbl.account", string="Cuenta para Tarjeta", domain="[('company_id', '=', id)]")
    bbl_method_check_account_id = fields.Many2one("bbl.account", string="Cuenta para Cheque", domain="[('company_id', '=', id)]")
    bbl_method_other_account_id = fields.Many2one("bbl.account", string="Cuenta para Otro", domain="[('company_id', '=', id)]")

    def _bbl_method_account(self, payment_method):
        """Cuenta de dinero asociada a un medio de pago de cuenta corriente (vacía si no hay mapeo)."""
        self.ensure_one()
        if payment_method not in MAPPABLE_METHODS:
            return self.env["bbl.account"]
        return self[f"bbl_method_{payment_method}_account_id"]
