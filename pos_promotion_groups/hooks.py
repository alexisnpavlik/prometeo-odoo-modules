# -*- coding: utf-8 -*-

DISCOUNT_DIGITS = 4


def post_init_hook(env):
    """Sube la precisión de 'Discount' a 4 decimales y da el nivel Lectura a los usuarios internos que ya existen."""
    precision = env["decimal.precision"].sudo().search([("name", "=", "Discount")], limit=1)
    if precision and precision.digits < DISCOUNT_DIGITS:
        precision.digits = DISCOUNT_DIGITS
    _grant_default_level(env)


def _grant_default_level(env):
    """Lectura para todo usuario interno sin nivel: el selector del usuario es obligatorio y sin esto no se puede guardar."""
    reader = env.ref("pos_promotion_groups.group_promotion_group_user")
    group_user = env.ref("base.group_user")
    # El XML lo declara, pero base.group_user es noupdate: en un upgrade el XML no lo aplica.
    if reader not in group_user.implied_ids:
        group_user.sudo().write({"implied_ids": [(4, reader.id)]})
    internal = group_user.with_context(active_test=False).users
    missing = internal.filtered(lambda user: reader not in user.groups_id)
    if missing:
        reader.sudo().write({"users": [(4, user.id) for user in missing]})
