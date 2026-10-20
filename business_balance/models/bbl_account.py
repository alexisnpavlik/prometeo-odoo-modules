# -*- coding: utf-8 -*-
from odoo import api, fields, models


class BblAccount(models.Model):
    _name = "bbl.account"
    _description = "Cuenta de dinero"
    _inherit = ["mail.thread"]
    _order = "name"

    name = fields.Char(string="Nombre", required=True, tracking=True)
    account_type = fields.Selection(
        selection=[
            ("cash", "Efectivo"),
            ("bank", "Banco"),
            ("wallet", "Billetera virtual"),
            ("other", "Otro"),
        ],
        string="Tipo",
        required=True,
        default="cash",
        tracking=True,
    )
    company_id = fields.Many2one(
        "res.company",
        string="Compañía",
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    currency_id = fields.Many2one(related="company_id.currency_id", string="Moneda")
    opening_balance = fields.Monetary(
        string="Saldo inicial",
        currency_field="currency_id",
        default=0.0,
        tracking=True,
    )
    opening_date = fields.Date(
        string="Fecha de apertura",
        required=True,
        default=fields.Date.context_today,
        tracking=True,
        help="Los movimientos y cobros anteriores a esta fecha no afectan el saldo.",
    )
    active = fields.Boolean(default=True, tracking=True)
    balance = fields.Monetary(
        string="Saldo actual",
        currency_field="currency_id",
        compute="_compute_balance",
    )

    @api.depends("opening_balance", "opening_date")
    def _compute_balance(self):
        """Saldo = saldo inicial + movimientos desde la fecha de apertura."""
        for account in self:
            account.balance = account.opening_balance
