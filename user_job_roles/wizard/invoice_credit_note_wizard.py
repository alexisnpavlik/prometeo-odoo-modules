# -*- coding: utf-8 -*-
import logging

from odoo import _, fields, models
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)

GROUP = "user_job_roles.group_invoice_credit_note"


class InvoiceCreditNoteWizard(models.TransientModel):
    _name = "invoice.credit.note.wizard"
    _description = "Nota de crédito por el total de una factura de cliente"

    move_id = fields.Many2one("account.move", "Factura", required=True, readonly=True, ondelete="cascade")
    partner_id = fields.Many2one(related="move_id.partner_id")
    currency_id = fields.Many2one(related="move_id.currency_id")
    amount_total = fields.Monetary(related="move_id.amount_total", string="Total a acreditar")
    reason = fields.Char("Motivo", required=True)

    def action_confirm(self):
        """Emite la nota de crédito por el total y la abre.

        Corre con sudo para no darle Facturación al usuario: por eso valida acá
        el permiso, la empresa y la factura antes de elevar.
        """
        self.ensure_one()
        invoice = self.move_id
        self._check_invoice(invoice)
        # Escribir la factura hace que dos confirmaciones a la vez no dupliquen la
        # nota: la segunda falla por concurrencia y Odoo la reintenta con lo nuevo.
        self.env.cr.execute("UPDATE account_move SET write_date = write_date WHERE id = %s", [invoice.id])
        credit_note = self._get_credit_note(invoice.sudo().with_company(invoice.company_id))
        credit_note.action_post()
        _logger.info("Nota de crédito %s sobre %s emitida por %s", credit_note.name, invoice.name, self.env.user.login)
        return {
            "type": "ir.actions.act_window",
            "res_model": "account.move",
            "view_mode": "form",
            "res_id": credit_note.id,
        }

    def _check_invoice(self, invoice):
        """Solo facturas de cliente confirmadas de las empresas activas del usuario."""
        if not self.env.user.has_group(GROUP):
            raise AccessError(_("No tenés permiso para hacer notas de crédito desde Facturas."))
        invoice.check_access("read")
        if invoice.company_id not in self.env.companies:
            raise AccessError(_("La factura es de otra empresa: cambiá de empresa y probá de nuevo."))
        if invoice.move_type != "out_invoice" or invoice.state != "posted":
            raise UserError(_("Solo se puede hacer sobre una factura de cliente confirmada."))

    def _get_credit_note(self, invoice):
        """Nota de crédito en borrador: la que rechazó AFIP en un intento anterior o una nueva."""
        previous = invoice.reversal_move_ids.filtered(lambda m: m.state != "cancel")
        posted = previous.filtered(lambda m: m.state == "posted")
        if posted:
            raise UserError(_("Esta factura ya tiene la nota de crédito %s.", ", ".join(posted.mapped("name"))))
        if previous:
            draft = previous[0]
            if len(previous) > 1 or invoice.currency_id.compare_amounts(draft.amount_total, invoice.amount_total):
                raise UserError(_("Esta factura ya tiene una nota de crédito en borrador. Pedile a Administración que la revise."))
            return draft
        reversal = self.env["account.move.reversal"].sudo().with_company(invoice.company_id).with_context(
            active_model="account.move", active_ids=invoice.ids,
        ).create({"reason": self.reason, "journal_id": invoice.journal_id.id})
        reversal.refund_moves()
        return reversal.new_move_ids
