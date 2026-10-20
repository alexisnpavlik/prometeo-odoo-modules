# -*- coding: utf-8 -*-
from odoo import fields, models


class AccountJournal(models.Model):
    _inherit = "account.journal"

    bbl_account_id = fields.Many2one(
        "bbl.account",
        string="Cuenta de Balance",
        domain="[('company_id', '=', company_id)]",
        help="Cuenta de dinero del módulo Balance donde entran los cobros de clientes de este diario.",
    )
