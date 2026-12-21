import time

from odoo import http
from odoo.http import request

DEFAULT_TZ = "America/Argentina/Buenos_Aires"


class PosServerTimeController(http.Controller):

    @http.route("/pos_server_time/now", type="json", auth="user")
    def server_now(self):
        """Hora actual del servidor (ms epoch UTC) y zona horaria con la que mostrar fechas.

        La zona sale de la empresa y no del usuario: Odoo copia al usuario la zona
        del navegador en su primer login, así que una PC mal configurada la contagia.
        """
        return {
            "now_ms": int(time.time() * 1000),
            "tz": request.env.company.partner_id.tz or DEFAULT_TZ,
        }
