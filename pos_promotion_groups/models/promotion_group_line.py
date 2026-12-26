# -*- coding: utf-8 -*-

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class PromotionGroupLine(models.Model):
    """Producto de un grupo de promoción. Cada producto está en un solo grupo, una sola vez."""

    _name = "pos.promotion.group.line"
    _description = "Producto de un grupo de promoción"
    _order = "id"
    _rec_name = "product_tmpl_id"

    group_id = fields.Many2one(
        "pos.promotion.group", string="Grupo", required=True, ondelete="cascade", index=True)
    product_tmpl_id = fields.Many2one(
        "product.template", string="Producto", required=True, ondelete="cascade", index=True,
        domain=[("sale_ok", "=", True)])
    default_code = fields.Char(related="product_tmpl_id.default_code", string="Referencia interna")
    barcode = fields.Char(related="product_tmpl_id.barcode", string="Código de barras")
    list_price = fields.Float(related="product_tmpl_id.list_price", string="Precio de venta")
    currency_id = fields.Many2one(related="product_tmpl_id.currency_id")

    _sql_constraints = [
        ("product_unique", "unique(product_tmpl_id)",
         "Un producto puede estar en un solo grupo de promoción y una sola vez."),
    ]

    @api.model
    def _taken_message(self, line):
        """Texto que explica en qué grupo está hoy el producto de `line`."""
        archived = "" if line.group_id.active else " (archivado)"
        return (
            f"{line.product_tmpl_id.display_name} ya está en el grupo «{line.group_id.name}»{archived}. "
            "Un producto puede estar en un solo grupo: quitalo de ese grupo para poder agregarlo acá.")

    @api.onchange("product_tmpl_id")
    def _onchange_product_tmpl_id(self):
        """Avisa en el momento y vacía la línea si el producto ya está en otro grupo o repetido en este."""
        product = self.product_tmpl_id._origin
        if not product:
            return None
        message = False
        taken = self.sudo().search([("product_tmpl_id", "=", product.id)], limit=1)
        if taken and taken.group_id != self.group_id._origin:
            message = self._taken_message(taken)
        elif len(self.group_id.line_ids.filtered(lambda line: line.product_tmpl_id._origin == product)) > 1:
            message = f"{product.display_name} ya está en este grupo."
        if not message:
            return None
        self.product_tmpl_id = False
        return {"warning": {"title": "Producto ya agrupado", "message": message}}

    @api.model
    def _check_products_free(self, product_ids, ignored=None):
        """Bloquea con un mensaje claro, antes que la base, los productos que ya tienen grupo."""
        domain = [("product_tmpl_id", "in", product_ids)]
        if ignored:
            domain.append(("id", "not in", ignored.ids))
        taken = self.sudo().search(domain)
        if taken:
            raise ValidationError("\n".join(self._taken_message(line) for line in taken))

    @api.model_create_multi
    def create(self, vals_list):
        """No deja agregar un producto que ya está en un grupo."""
        self._check_products_free([vals.get("product_tmpl_id") for vals in vals_list])
        return super().create(vals_list)

    def write(self, vals):
        """No deja cambiar la línea a un producto que ya está en un grupo."""
        if vals.get("product_tmpl_id"):
            self._check_products_free([vals["product_tmpl_id"]], ignored=self)
        return super().write(vals)
