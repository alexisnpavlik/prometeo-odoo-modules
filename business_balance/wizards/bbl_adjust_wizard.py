# -*- coding: utf-8 -*-
from odoo import _, fields, models
from odoo.exceptions import UserError


class BblAdjustWizard(models.TransientModel):
    _name = "bbl.adjust.wizard"
    _description = "Ajustar saldo de cuenta"

    account_id = fields.Many2one("bbl.account", string="Cuenta", required=True)
    currency_id = fields.Many2one(related="account_id.currency_id")
    current_balance = fields.Monetary(related="account_id.balance", string="Saldo en sistema", currency_field="currency_id")
    real_amount = fields.Monetary(string="Monto contado", required=True, currency_field="currency_id")
    date = fields.Date(string="Fecha", required=True, default=fields.Date.context_today)
    note = fields.Text(string="Nota")

    def action_confirm(self):
        """Crea un ajuste por la diferencia entre el monto contado y el saldo del sistema."""
        self.ensure_one()
        difference = self.real_amount - self.account_id.balance
        if self.currency_id.is_zero(difference):
            raise UserError(_("El saldo ya coincide con el monto contado."))
        self.env["bbl.move"].create({
            "move_type": "adjustment",
            "account_id": self.account_id.id,
            "amount": difference,
            "date": self.date,
            "note": self.note,
        })
        return {"type": "ir.actions.act_window_close"}
