from odoo import api, models

DEFAULT_URL = "https://manuales.prometeo.com.ar/"
URL_PARAM = "prometeo_manuals.url"


class PrometeoManuals(models.AbstractModel):
    _name = "prometeo.manuals"
    _description = "Manuales de Prometeo ERP"

    @api.model
    def get_url(self):
        """URL del sitio de manuales; cae al sitio oficial si el parámetro está vacío."""
        url = self.env["ir.config_parameter"].sudo().get_param(URL_PARAM)
        return (url or "").strip() or DEFAULT_URL
