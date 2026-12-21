# -*- coding: utf-8 -*-
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Suma Contabilidad solo lectura al puesto Cajero, para que pueda abrir facturas."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    role = env.ref("user_job_roles.role_cashier", raise_if_not_found=False)
    group = env.ref("account.group_account_readonly", raise_if_not_found=False)
    if role and group and group not in role.group_ids:
        role.group_ids |= group
