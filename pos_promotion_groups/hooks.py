# -*- coding: utf-8 -*-

DISCOUNT_DIGITS = 4


def post_init_hook(env):
    """Sube la precisión de 'Discount' a 4 decimales si es menor, para que el total del grupo dé exacto."""
    precision = env["decimal.precision"].sudo().search([("name", "=", "Discount")], limit=1)
    if precision and precision.digits < DISCOUNT_DIGITS:
        precision.digits = DISCOUNT_DIGITS
