# -*- coding: utf-8 -*-

from odoo import models
from odoo.osv import expression


class PosConfig(models.Model):
    _inherit = "pos.config"

    def _get_available_product_domain(self):
        """Si el POS limita categorías, carga igual los productos de los grupos de la empresa:
        un producto del grupo de otra categoría no se cargaría y no entraría en la promoción."""
        domain = super()._get_available_product_domain()
        if not (self.limit_categories and self.iface_available_categ_ids):
            return domain
        category_leaf = ("pos_categ_ids", "in", self._get_available_categories().ids)
        if category_leaf not in domain:
            return domain
        Group = self.env["pos.promotion.group"].sudo()
        group_ids = Group.search(Group._domain_for_company(self.company_id)).ids
        index = domain.index(category_leaf)
        widened = expression.OR([[category_leaf], [("promotion_group_id", "in", group_ids)]])
        return domain[:index] + widened + domain[index + 1:]
