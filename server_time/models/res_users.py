import logging

from odoo import api, models

_logger = logging.getLogger(__name__)

DEFAULT_TZ = "America/Argentina/Buenos_Aires"


class ResUsers(models.Model):
    _inherit = "res.users"

    def _server_time_company_tz(self):
        """Zona horaria de la empresa del usuario (Argentina si la empresa no tiene)."""
        self.ensure_one()
        return self.company_id.partner_id.tz or DEFAULT_TZ

    def _server_time_sync_tz(self):
        """Pone a cada usuario la zona horaria de su empresa, sin pasar por write()."""
        for user in self:
            tz = user._server_time_company_tz()
            if user.partner_id.tz != tz:
                _logger.info("server_time: %s pasa de zona %s a %s", user.login, user.partner_id.tz, tz)
                user.partner_id.sudo().tz = tz

    @api.model_create_multi
    def create(self, vals_list):
        """Usuario nuevo: zona de la empresa, no la que venga."""
        for vals in vals_list:
            vals.pop("tz", None)
        users = super().create(vals_list)
        users._server_time_sync_tz()
        return users

    def write(self, vals):
        """Ignora cambios de zona horaria.

        Incluye el de Odoo en el primer login, que copia la zona del navegador
        (res_users._login). Si cambia la empresa, se resincroniza.
        """
        vals = dict(vals)
        vals.pop("tz", None)
        res = super().write(vals) if vals else True
        if "company_id" in vals:
            self._server_time_sync_tz()
        return res
