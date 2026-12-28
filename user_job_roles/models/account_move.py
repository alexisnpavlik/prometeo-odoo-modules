# -*- coding: utf-8 -*-
from odoo import _, models


class AccountMove(models.Model):
    _inherit = "account.move"

    def action_invoice_credit_note(self):
        """Abre el asistente de nota de crédito para quien no tiene Facturación."""
        self.ensure_one()
        return {
            "name": _("Nota de crédito"),
            "type": "ir.actions.act_window",
            "res_model": "invoice.credit.note.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_move_id": self.id},
        }
