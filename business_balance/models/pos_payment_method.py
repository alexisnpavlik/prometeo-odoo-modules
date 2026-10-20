# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class PosPaymentMethod(models.Model):
    _inherit = "pos.payment.method"

    bbl_account_id = fields.Many2one(
        "bbl.account",
        string="Cuenta de Balance",
        domain="[('company_id', '=', company_id)]",
        help="Cuenta de dinero del módulo Balance donde entran los cobros con este medio.",
    )

    @api.constrains("bbl_account_id", "journal_id")
    def _check_bbl_account_id(self):
        """"Cuenta de cliente" (sin diario) no es plata cobrada: no puede ir a una cuenta de dinero."""
        for method in self:
            if method.bbl_account_id and not method.journal_id:
                raise ValidationError(_(
                    "El medio %s es cuenta de cliente (fiado): no se cobra en el momento y no puede asignarse a una cuenta de dinero.",
                    method.name,
                ))
