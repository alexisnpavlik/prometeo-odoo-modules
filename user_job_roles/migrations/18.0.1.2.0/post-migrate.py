# -*- coding: utf-8 -*-
from odoo import SUPERUSER_ID, api

from odoo.addons.user_job_roles.roles import PROMOTION_GROUPS_MANAGER, add_groups


def migrate(cr, version):
    """Grupos de promoción: Lectura en todos los puestos, Administrador en Compras, Supervisor, Administración y Owner."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    reader = "pos_promotion_groups.group_promotion_group_user"
    roles = ["role_owner", "role_administration", "role_supervisor", "role_buyer", "role_cashier"]
    managers = ["role_owner", "role_administration", "role_supervisor", "role_buyer"]
    add_groups(env, [f"{role}:{reader}" for role in roles] + [f"{role}:{PROMOTION_GROUPS_MANAGER}" for role in managers])
