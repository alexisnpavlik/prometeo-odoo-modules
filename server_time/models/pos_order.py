import logging
from datetime import timedelta

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

# Diferencia de reloj tolerada entre la caja y el servidor (latencia, redondeos).
CLOCK_TOLERANCE = timedelta(minutes=2)


class PosOrder(models.Model):
    _inherit = "pos.order"

    @api.model
    def sync_from_ui(self, orders):
        """Corrige las fechas que vienen del reloj de la caja antes de guardarlas."""
        delta = self._pos_clock_delta()
        if delta:
            _logger.warning(
                "Reloj de la caja (config %s) desfasado %+d min respecto del servidor: se corrigen %s orden(es)",
                self.env.context.get("config_id"), round(-delta.total_seconds() / 60), len(orders),
            )
            for order in orders:
                self._pos_shift_order_dates(order, delta)
        return super().sync_from_ui(orders)

    @api.model
    def _pos_clock_delta(self):
        """Diferencia servidor - caja según la hora que mandó la caja al sincronizar.

        Devuelve None si la caja no mandó su hora o si la diferencia está dentro
        de la tolerancia.
        """
        client_now = self.env.context.get("pos_client_now")
        if not client_now:
            return None
        try:
            client_dt = fields.Datetime.to_datetime(client_now)
        except (TypeError, ValueError):
            _logger.warning("pos_client_now inválido: %r", client_now)
            return None
        delta = fields.Datetime.now() - client_dt
        if abs(delta) <= CLOCK_TOLERANCE:
            return None
        return delta

    @api.model
    def _pos_shift_order_dates(self, order, delta):
        """Mueve date_order y payment_date de los pagos del dict de la orden en `delta`."""
        order["date_order"] = self._pos_shift_datetime(order.get("date_order"), delta)
        for command in order.get("payment_ids") or []:
            if len(command) == 3 and isinstance(command[2], dict) and command[2].get("payment_date"):
                command[2]["payment_date"] = self._pos_shift_datetime(command[2]["payment_date"], delta)
        return order

    @api.model
    def _pos_shift_datetime(self, value, delta):
        """Suma `delta` a una fecha serializada; sin fecha devuelve la hora del servidor."""
        if not value:
            return fields.Datetime.to_string(fields.Datetime.now())
        return fields.Datetime.to_string(fields.Datetime.to_datetime(value) + delta)
