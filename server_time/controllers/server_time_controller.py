import time

from odoo import http
from odoo.http import request

from ..models.res_users import DEFAULT_TZ


class ServerTimeController(http.Controller):

    @http.route("/server_time/now", type="json", auth="user")
    def server_now(self):
        """Hora actual del servidor (ms epoch UTC) y zona horaria de la empresa activa."""
        return {
            "now_ms": int(time.time() * 1000),
            "tz": request.env.company.partner_id.tz or DEFAULT_TZ,
        }
