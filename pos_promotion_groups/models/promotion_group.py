# -*- coding: utf-8 -*-

from odoo import api, fields, models
from odoo.exceptions import ValidationError


class PromotionGroup(models.Model):
    """Grupo de productos: cualquier combinación de `quantity` unidades sale `price`."""

    _name = "pos.promotion.group"
    _inherit = ["pos.load.mixin"]
    _description = "Grupo de promoción"
    _order = "name"

    name = fields.Char("Nombre", required=True)
    quantity = fields.Integer("Cantidad", required=True, default=4, help="Unidades del grupo que forman una promoción.")
    price = fields.Float(
        "Precio del grupo", required=True, digits="Product Price",
        help="Lo que paga el cliente por las N unidades cuando los precios incluyen IVA (lo habitual). "
             "Si el producto tiene un impuesto que NO está incluido en el precio, este importe es "
             "antes de impuestos y el impuesto se suma encima.")
    active = fields.Boolean("Activo", default=True)
    use_dates = fields.Boolean("Con vigencia")
    date_from = fields.Date("Desde")
    date_to = fields.Date("Hasta")
    branch_ids = fields.Many2many(
        "pos.promotion.group.branch", "pos_promotion_group_branch_rel", "group_id", "branch_id", string="Sucursales")
    product_tmpl_ids = fields.One2many("product.template", "promotion_group_id", string="Productos")
    product_count = fields.Integer("Productos", compute="_compute_product_count")

    @api.depends("product_tmpl_ids")
    def _compute_product_count(self):
        """Cantidad de productos del grupo."""
        counts = {
            group.id: count
            for group, count in self.env["product.template"].sudo()._read_group(
                [("promotion_group_id", "in", self.ids)], ["promotion_group_id"], ["__count"])
        }
        for group in self:
            group.product_count = counts.get(group.id, 0)

    def action_open_add_products(self):
        """Abre el asistente para agregar productos a este grupo."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Agregar productos",
            "res_model": "pos.promotion.group.add.products",
            "view_mode": "form",
            "target": "new",
            "context": {"default_group_id": self.id},
        }

    @api.constrains("quantity")
    def _check_quantity(self):
        """El grupo necesita al menos dos unidades."""
        for group in self:
            if group.quantity < 2:
                raise ValidationError("La cantidad del grupo tiene que ser 2 o más.")

    @api.constrains("price")
    def _check_price(self):
        """El precio del grupo tiene que ser mayor a cero."""
        for group in self:
            if group.price <= 0:
                raise ValidationError("El precio del grupo tiene que ser mayor a cero.")

    @api.constrains("use_dates", "date_from", "date_to")
    def _check_dates(self):
        """La fecha de inicio no puede ser posterior a la de fin."""
        for group in self:
            if group.use_dates and group.date_from and group.date_to and group.date_from > group.date_to:
                raise ValidationError("La fecha 'Desde' no puede ser posterior a 'Hasta'.")

    @api.model
    def _domain_for_company(self, company):
        """Grupos activos de la sucursal; la vigencia se filtra en la caja con la fecha local."""
        return [("active", "=", True), ("branch_ids.company_id", "=", company.id)]

    @api.model
    def _load_pos_data_domain(self, data):
        """Grupos de la empresa de la caja; la vigencia se filtra en el cliente."""
        company = self.env["res.company"].browse(data["pos.config"]["data"][0]["company_id"])
        return self._domain_for_company(company)

    @api.model
    def _load_pos_data_fields(self, config_id):
        """Campos del grupo que necesita el motor de la caja."""
        return ["id", "name", "quantity", "price", "use_dates", "date_from", "date_to"]
