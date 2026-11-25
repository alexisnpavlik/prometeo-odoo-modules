from odoo import models


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    def button_cancel(self):
        """Al cancelar, borra las fechas de vencimiento que nadie revisó."""
        res = super().button_cancel()
        self.order_line.expiry_entry_ids.filtered(lambda e: not e.review_ids).sudo().unlink()
        return res
