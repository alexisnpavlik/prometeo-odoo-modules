from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    expiry_alert_days = fields.Integer(
        string="Días de anticipación (vencimientos)",
        default=15,
        help="Cuántos días antes del vencimiento una fecha pasa a 'Por revisar'.",
    )
    expiry_responsible_ids = fields.Many2many(
        "res.users",
        "res_company_expiry_responsible_rel",
        "company_id",
        "user_id",
        string="Responsables de vencimientos",
        help="Usuarios que reciben la actividad diaria de revisión de esta sucursal.",
    )
