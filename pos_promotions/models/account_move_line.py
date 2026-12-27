from odoo import fields, models


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    # Sin redondear, igual que pos.order.line: si la factura recorta el descuento de la
    # promoción, su total difiere en centavos de lo que cobró la caja.
    discount = fields.Float(digits=0)
