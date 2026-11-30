from odoo import fields, models

from ..models.stock_expiry_review import REVIEW_ACTIONS


class StockExpiryReviewWizard(models.TransientModel):
    _name = "stock.expiry.review.wizard"
    _description = "Revisar vencimiento en góndola"

    entry_id = fields.Many2one("stock.expiry.entry", string="Vencimiento", required=True, ondelete="cascade")
    product_id = fields.Many2one(related="entry_id.product_id")
    expiry_date = fields.Date(related="entry_id.expiry_date")
    qty_remaining = fields.Float(related="entry_id.qty_remaining", string="Quedaban")
    action = fields.Selection(REVIEW_ACTIONS, string="Resultado", required=True)
    qty = fields.Float(string="Cantidad", digits="Product Unit of Measure")

    def action_confirm(self):
        """Registra la revisión en la entrada y cierra el popup."""
        self.ensure_one()
        self.entry_id.register_review(self.action, self.qty)
        return {"type": "ir.actions.act_window_close"}
