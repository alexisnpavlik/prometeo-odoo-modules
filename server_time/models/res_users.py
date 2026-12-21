import logging

import pytz

from odoo import api, models

_logger = logging.getLogger(__name__)

DEFAULT_TZ = "America/Argentina/Buenos_Aires"
TZ_PARAM = "server_time.tz"


def get_system_tz(env):
    """Zona horaria elegida en Ajustes > Hora del servidor (Argentina por defecto)."""
    tz = env["ir.config_parameter"].sudo().get_param(TZ_PARAM)
    return tz if tz in pytz.all_timezones_set else DEFAULT_TZ


class ResUsers(models.Model):
    _inherit = "res.users"

    def _server_time_sync_tz(self):
        """Pone a cada usuario la zona horaria del sistema, sin pasar por write()."""
        tz = get_system_tz(self.env)
        for user in self:
            if user.partner_id.tz != tz:
                _logger.info("server_time: %s pasa de zona %s a %s", user.login, user.partner_id.tz, tz)
                user.partner_id.sudo().tz = tz

    @api.model_create_multi
    def create(self, vals_list):
        """Usuario nuevo: zona del sistema, no la que venga."""
        for vals in vals_list:
            vals.pop("tz", None)
        users = super().create(vals_list)
        users._server_time_sync_tz()
        return users

    def write(self, vals):
        """Ignora cambios de zona horaria.

        Incluye el de Odoo en el primer login, que copia la zona del navegador
        (res_users._login). La zona solo se cambia desde Ajustes.
        """
        vals = dict(vals)
        vals.pop("tz", None)
        return super().write(vals) if vals else True
