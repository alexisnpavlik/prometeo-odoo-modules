from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    expiry_alert_days = fields.Integer(related="company_id.expiry_alert_days", readonly=False)
    expiry_responsible_ids = fields.Many2many(
        related="company_id.expiry_responsible_ids",
        readonly=False,
        domain=lambda self: [("groups_id", "in", self.env.ref("stock_expiry_control.group_expiry_user").ids)],
    )
