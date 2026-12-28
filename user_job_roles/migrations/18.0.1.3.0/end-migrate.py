# -*- coding: utf-8 -*-
from odoo import SUPERUSER_ID, Command, api


def migrate(cr, version):
    """Si el puesto Cajero tenía Facturación, la cambia por el permiso de solo notas de crédito.

    Los clientes cuyo Cajero no tiene Facturación quedan igual. Va en "end" para
    reaplicar los permisos de los usuarios con todos los módulos ya cargados.
    """
    env = api.Environment(cr, SUPERUSER_ID, {})
    role = env.ref("user_job_roles.role_cashier", raise_if_not_found=False)
    invoicing = env.ref("account.group_account_invoice")
    if role and invoicing in role.group_ids:
        credit_note = env.ref("user_job_roles.group_invoice_credit_note")
        role.group_ids = [Command.unlink(invoicing.id), Command.link(credit_note.id)]
