# -*- coding: utf-8 -*-
"""Marca como reservadas las categorías de sueldos que ya existen (la de fábrica es noupdate)."""

import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Reserva la categoría Sueldos, aunque la hayan renombrado, y toda la que se llame parecido."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    categories = env["bbl.category"].with_context(active_test=False).search([
        "|", ("name", "ilike", "sueldo"), ("name", "ilike", "salario"),
    ])
    categories |= env.ref("business_balance.bbl_category_salary", raise_if_not_found=False) or env["bbl.category"]
    categories.write({"restricted": True})
    _logger.info("business_balance: categorías reservadas: %s", categories.mapped("name"))
