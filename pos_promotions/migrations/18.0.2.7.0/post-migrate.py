# -*- coding: utf-8 -*-
"""Permisos propios de Promociones: cada usuario conserva lo que ya podía hacer."""

import logging

from odoo import SUPERUSER_ID, Command, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Todos los internos ven la app; editan los que eran administradores del Punto de venta."""
    env = api.Environment(cr, SUPERUSER_ID, {"active_test": False})
    template = env.ref("base.default_user", raise_if_not_found=False) or env["res.users"]
    user_group = env.ref("pos_promotions.group_promotion_user")
    manager_group = env.ref("pos_promotions.group_promotion_manager")

    internal = env["res.users"].search([("share", "=", False)]) | template
    internal.write({"groups_id": [Command.link(user_group.id)]})
    # La plantilla trae administrador del Punto de venta: no tiene que dar Administrador acá.
    managers = env.ref("point_of_sale.group_pos_manager").users.filtered(lambda u: not u.share) - template
    managers.write({"groups_id": [Command.link(manager_group.id)]})
    _logger.info("pos_promotions: %s usuarios ven promociones, %s administran", len(internal), len(managers))
