# -*- coding: utf-8 -*-
"""Permiso por defecto: Rentabilidad / Cargar gastos para los usuarios internos."""

import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Agrega el grupo al usuario plantilla; Odoo lo propaga a los usuarios internos que ya existen."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    template = env.ref("base.default_user", raise_if_not_found=False)
    if not template:
        return
    template.write({"groups_id": [(4, env.ref("business_balance.group_bbl_expense").id)]})
    _logger.info("business_balance: permiso por defecto asignado a los usuarios internos")
