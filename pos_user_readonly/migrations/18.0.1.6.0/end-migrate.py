# -*- coding: utf-8 -*-
from odoo import SUPERUSER_ID, Command, api


def migrate(cr, version):
    """Si el puesto Cajero tenía Facturación, la cambia por el permiso de solo notas de crédito.

    Va en "end" porque el puesto es de user_job_roles, que no es dependencia. Los
    clientes cuyo Cajero no tiene Facturación quedan igual.
    """
    env = api.Environment(cr, SUPERUSER_ID, {})
    role = env.ref("user_job_roles.role_cashier", raise_if_not_found=False)
    invoicing = env.ref("account.group_account_invoice")
    if role and invoicing in role.group_ids:
        credit_note = env.ref("pos_user_readonly.group_invoice_credit_note")
        role.group_ids = [Command.unlink(invoicing.id), Command.link(credit_note.id)]
