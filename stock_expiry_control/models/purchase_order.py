from odoo import api, fields, models


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    expiry_enabled = fields.Boolean(
        string="Incluye vencimientos",
        compute="_compute_expiry_enabled", store=True, readonly=False, compute_sudo=True,
        help="Muestra en cada línea el botón para cargar fechas de vencimiento.",
    )

    @api.depends("order_line.expiry_entry_ids")
    def _compute_expiry_enabled(self):
        """Se prende solo si ya hay fechas cargadas; si no, queda como lo dejó el usuario."""
        for order in self:
            order.expiry_enabled = order.expiry_enabled or bool(order.order_line.expiry_entry_ids)

    def button_cancel(self):
        """Al cancelar, borra las fechas de vencimiento que nadie revisó."""
        res = super().button_cancel()
        self.order_line.expiry_entry_ids.filtered(lambda e: not e.review_ids).sudo().unlink()
        return res
