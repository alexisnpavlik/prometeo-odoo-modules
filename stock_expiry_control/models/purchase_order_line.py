from odoo import _, api, fields, models
from odoo.tools import float_compare


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    expiry_entry_ids = fields.One2many("stock.expiry.entry", "purchase_line_id", string="Vencimientos")
    # compute_sudo: Inventario y Contabilidad leen OC sin acceso a vencimientos
    expiry_count = fields.Integer(string="Fechas de vencimiento", compute="_compute_expiry_count", compute_sudo=True)
    expiry_allowed = fields.Boolean(compute="_compute_expiry_allowed")
    expiry_summary = fields.Char(string="Vencimiento", compute="_compute_expiry_summary", compute_sudo=True)

    @api.depends("expiry_entry_ids.expiry_date")
    def _compute_expiry_summary(self):
        """Fecha más próxima cargada y cuántas más hay, para la columna de la OC."""
        for line in self:
            dates = sorted(line.expiry_entry_ids.filtered("expiry_date").mapped("expiry_date"))
            if not dates:
                line.expiry_summary = False
                continue
            summary = dates[0].strftime("%d/%m/%Y")
            if len(dates) > 1:
                summary += " (+%s)" % (len(dates) - 1)
            line.expiry_summary = summary

    @api.depends("expiry_entry_ids")
    def _compute_expiry_count(self):
        """Cantidad de fechas de vencimiento cargadas en la línea."""
        for line in self:
            line.expiry_count = len(line.expiry_entry_ids)

    @api.depends("product_id")
    def _compute_expiry_allowed(self):
        """Solo productos físicos almacenables pueden tener vencimientos."""
        for line in self:
            product = line.product_id
            line.expiry_allowed = bool(product) and product.type == "consu" and product.is_storable

    @api.onchange("expiry_entry_ids")
    def _onchange_expiry_entry_ids(self):
        """Avisa (sin bloquear) si las cantidades con vencimiento superan lo comprado."""
        total = sum(self.expiry_entry_ids.mapped("qty_initial"))
        rounding = self.product_uom.rounding or 0.01
        if float_compare(total, self.product_qty, precision_rounding=rounding) > 0:
            return {"warning": {
                "title": _("Cantidad mayor a la comprada"),
                "message": _(
                    "Cargaste %(total)s unidades con vencimiento y la línea tiene %(qty)s.",
                    total=total, qty=self.product_qty,
                ),
            }}
        return None

    def action_open_expiry_entries(self):
        """Abre el popup para cargar fechas de vencimiento y cantidades de la línea."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Vencimientos: %s", self.product_id.display_name),
            "res_model": "purchase.order.line",
            "res_id": self.id,
            "view_mode": "form",
            "views": [(self.env.ref("stock_expiry_control.purchase_order_line_view_form_expiry").id, "form")],
            "target": "new",
        }

    def unlink(self):
        """Borra las fechas sin revisiones: esa mercadería nunca va a llegar."""
        self.expiry_entry_ids.filtered(lambda e: not e.review_ids).sudo().unlink()
        return super().unlink()
