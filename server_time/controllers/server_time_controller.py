import time

from odoo import http
from odoo.http import request

from ..models.res_users import get_system_tz


class ServerTimeController(http.Controller):

    @http.route("/server_time/now", type="json", auth="user")
    def server_now(self):
        """Hora actual del servidor (ms epoch UTC) y zona horaria del sistema."""
        return {
            "now_ms": int(time.time() * 1000),
            "tz": get_system_tz(request.env),
        }
