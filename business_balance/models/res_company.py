# -*- coding: utf-8 -*-
from odoo import fields, models

AFIP_RESPONSABLE_INSCRIPTO = "1"


class ResCompany(models.Model):
    _inherit = "res.company"

    bbl_include_invoices = fields.Boolean(string="Incluir facturas fuera del POS", default=False)
    bbl_purchases_subtract = fields.Boolean(string="Las compras restan de la ganancia", default=True)

    def _bbl_is_vat_registered(self):
        """True si la empresa discrimina IVA (Responsable Inscripto).

        Sin localización argentina, o sin responsabilidad cargada, se asume
        Responsable Inscripto: ante la duda se descuenta el IVA de lo facturado.
        """
        self.ensure_one()
        partner = self.sudo().partner_id
        if "l10n_ar_afip_responsibility_type_id" not in partner._fields:
            return True
        responsibility = partner.l10n_ar_afip_responsibility_type_id
        return not responsibility or responsibility.code == AFIP_RESPONSABLE_INSCRIPTO
