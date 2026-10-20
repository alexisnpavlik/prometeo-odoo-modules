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
    move_ids = fields.One2many("bbl.move", "account_id", string="Movimientos")
    incoming_move_ids = fields.One2many("bbl.move", "dest_account_id", string="Transferencias recibidas")
    balance = fields.Monetary(
        string="Saldo actual",
        currency_field="currency_id",
        compute="_compute_balance",
    )

    @api.depends(
        "opening_balance",
        "opening_date",
        "move_ids.amount", "move_ids.state", "move_ids.date", "move_ids.move_type",
        "incoming_move_ids.amount", "incoming_move_ids.state", "incoming_move_ids.date",
    )
    def _compute_balance(self):
        """Saldo = saldo inicial + movimientos manuales + cobros automáticos desde la apertura."""
        inflows = self.env["bbl.report"]._bbl_account_inflows(self._origin)
        for account in self:
            origin_id = account._origin.id
            moves = account.move_ids | account.incoming_move_ids
            if account.opening_date:
                moves = moves.filtered(lambda m: m.date >= account.opening_date)
            flows = moves._bbl_signed_flows()
            account.balance = (
                account.opening_balance
                + flows.get(origin_id, 0.0)
                + inflows.get(origin_id, 0.0)
            )

    def action_open_adjust(self):
        """Abre el asistente para ajustar el saldo al monto contado."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Ajustar saldo",
            "res_model": "bbl.adjust.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_account_id": self.id},
        }

    def action_open_moves(self):
        """Lista de movimientos de la cuenta (como origen o destino)."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.name,
            "res_model": "bbl.move",
            "view_mode": "list,form",
            "domain": ["|", ("account_id", "=", self.id), ("dest_account_id", "=", self.id)],
            "context": {"default_account_id": self.id},
        }
