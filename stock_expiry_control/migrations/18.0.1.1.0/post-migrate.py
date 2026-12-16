# -*- coding: utf-8 -*-
"""Permiso por defecto: Vencimientos / Administrador para los usuarios internos."""

import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Agrega el grupo al usuario plantilla; Odoo lo propaga a los usuarios internos que ya existen."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    template = env.ref("base.default_user", raise_if_not_found=False)
    if not template:
        return
    template.write({"groups_id": [(4, env.ref("stock_expiry_control.group_expiry_manager").id)]})
    _logger.info("stock_expiry_control: permiso por defecto asignado a los usuarios internos")
