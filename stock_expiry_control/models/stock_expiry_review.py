from odoo import fields, models

REVIEW_ACTIONS = [
    ("remaining", "Quedan unidades"),
    ("removed", "Mercadería retirada"),
    ("sold_out", "Todo vendido"),
]


class StockExpiryReview(models.Model):
    _name = "stock.expiry.review"
    _description = "Revisión de vencimiento"
    _order = "date desc, id desc"

    entry_id = fields.Many2one("stock.expiry.entry", string="Vencimiento", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="entry_id.company_id", store=True, index=True)
    product_id = fields.Many2one(related="entry_id.product_id", store=True, index=True)
    expiry_date = fields.Date(related="entry_id.expiry_date", store=True)
    user_id = fields.Many2one("res.users", string="Revisó", required=True, default=lambda self: self.env.user)
    date = fields.Datetime(string="Fecha", required=True, default=fields.Datetime.now)
    action = fields.Selection(REVIEW_ACTIONS, string="Resultado", required=True)
    qty = fields.Float(string="Cantidad", digits="Product Unit of Measure")
