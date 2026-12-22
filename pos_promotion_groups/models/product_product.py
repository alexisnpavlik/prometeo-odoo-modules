# -*- coding: utf-8 -*-

from odoo import api, models


class ProductProduct(models.Model):
    _inherit = "product.product"

    @api.model
    def _load_pos_data_fields(self, config_id):
        """El POS necesita saber a qué grupo de promoción pertenece cada producto."""
        return super()._load_pos_data_fields(config_id) + ["promotion_group_id"]

    def _add_missing_products(self, products, config_id, data):
        """Carga siempre los productos de los grupos de la caja: el POS precarga una parte
        del catálogo y, si un producto del grupo queda afuera, no entra en la promoción."""
        super()._add_missing_products(products, config_id, data)
        config = self.env["pos.config"].browse(config_id)
        groups = self.env["pos.promotion.group"].sudo().search(
            self.env["pos.promotion.group"]._domain_for_company(config.company_id))
        wanted = set(groups.product_tmpl_ids.product_variant_ids.ids)
        missing = wanted - {product["id"] for product in products}
        if missing:
            products.extend(self._load_product_with_domain(
                [("id", "in", list(missing)), ("available_in_pos", "=", True), ("sale_ok", "=", True)], config_id))
