# -*- coding: utf-8 -*-
from odoo import fields, models


class PosPaymentMethod(models.Model):
    _inherit = "pos.payment.method"

    bbl_account_id = fields.Many2one(
        "bbl.account",
        string="Cuenta de Balance",
        domain="[('company_id', '=', company_id)]",
        help="Cuenta de dinero del módulo Balance donde entran los cobros con este medio.",
    )
