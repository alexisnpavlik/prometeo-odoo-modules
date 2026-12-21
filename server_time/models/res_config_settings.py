from odoo import api, fields, models
from odoo.addons.base.models.res_partner import _tz_get

from .res_users import TZ_PARAM, get_system_tz


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    server_time_tz = fields.Selection(
        _tz_get,
        string="Zona horaria",
        config_parameter=TZ_PARAM,
        default="America/Argentina/Buenos_Aires",
    )

    @api.model
    def get_values(self):
        """Muestra la zona guardada, o Argentina si nunca se eligió."""
        res = super().get_values()
        res["server_time_tz"] = get_system_tz(self.env)
        return res

    def set_values(self):
        """Guarda la zona y se la pone a todos los usuarios."""
        super().set_values()
        self.env["res.users"].with_context(active_test=False).search([])._server_time_sync_tz()
