from odoo import api, fields, models


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    expiry_entry_ids = fields.One2many("stock.expiry.entry", "purchase_line_id", string="Vencimientos")
    # compute_sudo: Inventario y Contabilidad leen OC sin acceso a vencimientos
    expiry_count = fields.Integer(string="Fechas de vencimiento", compute="_compute_expiry_count", compute_sudo=True)
    expiry_allowed = fields.Boolean(compute="_compute_expiry_allowed")
    expiry_date = fields.Date(
        string="Vencimiento",
        compute="_compute_expiry_date", inverse="_inverse_expiry_date", compute_sudo=True,
        help="Fecha de vencimiento de lo comprado en esta línea. Con varias fechas se editan desde la app Vencimientos.",
    )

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

    @api.depends("expiry_entry_ids.expiry_date")
    def _compute_expiry_date(self):
        """La fecha más próxima cargada en la línea."""
        for line in self:
            dates = line.expiry_entry_ids.filtered("expiry_date").mapped("expiry_date")
            line.expiry_date = min(dates) if dates else False

    def _inverse_expiry_date(self):
        """Elegir la fecha en la línea crea, mueve o borra su única entrada (cantidad = la de la línea)."""
        for line in self:
            entries = line.expiry_entry_ids
            if len(entries) > 1:
                continue  # varias fechas: se manejan desde la app
            if not line.expiry_date:
                entries.filtered(lambda e: not e.review_ids).unlink()
            elif not entries:
                self.env["stock.expiry.entry"].create({
                    "purchase_line_id": line.id,
                    "expiry_date": line.expiry_date,
                    "qty_initial": line.product_qty,
                })
            elif entries.expiry_date != line.expiry_date:
                entries.expiry_date = line.expiry_date

    def write(self, vals):
        """Si cambia la cantidad comprada, la única fecha sin revisar la acompaña."""
        res = super().write(vals)
        if "product_qty" in vals:
            for line in self:
                entry = line.sudo().expiry_entry_ids
                if len(entry) == 1 and not entry.review_ids and entry.qty_initial != line.product_qty:
                    entry.qty_initial = line.product_qty
        return res

    def unlink(self):
        """Borra las fechas sin revisiones: esa mercadería nunca va a llegar."""
        self.expiry_entry_ids.filtered(lambda e: not e.review_ids).sudo().unlink()
        return super().unlink()
