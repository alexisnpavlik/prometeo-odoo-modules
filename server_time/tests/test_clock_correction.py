from datetime import timedelta

from odoo import fields
from odoo.tests import tagged

from odoo.addons.point_of_sale.tests.common import TestPoSCommon


def _ts(dt):
    return fields.Datetime.to_string(dt)


@tagged("post_install", "-at_install")
class TestPosServerTime(TestPoSCommon):
    """La orden y sus pagos quedan con la hora del servidor aunque la caja tenga el reloj mal."""

    def setUp(self):
        super().setUp()
        self.config = self.basic_config
        self.product = self.create_product("Producto hora", self.categ_basic, 100)
        self.open_new_session()

    def _sync(self, order_date, payment_date, client_now=None):
        """Sincroniza una orden pagada con las fechas que pondría la caja."""
        order = self.create_ui_order_data([(self.product, 1)])
        order["date_order"] = _ts(order_date)
        for command in order["payment_ids"]:
            command[2]["payment_date"] = _ts(payment_date)
        ctx = {"config_id": self.config.id}
        if client_now is not None:
            ctx["pos_client_now"] = _ts(client_now)
        result = self.env["pos.order"].with_context(**ctx).sync_from_ui([order])
        return self.env["pos.order"].browse(result["pos.order"][0]["id"])

    def test_clock_ahead_is_corrected(self):
        """PC adelantada 3 h: orden y pago se guardan con la hora real."""
        now = fields.Datetime.now()
        skewed = now + timedelta(hours=3)
        pos_order = self._sync(skewed, skewed, client_now=skewed)
        self.assertLess(abs(pos_order.date_order - now), timedelta(seconds=30))
        self.assertLess(abs(pos_order.payment_ids.payment_date - now), timedelta(seconds=30))

    def test_clock_behind_is_corrected(self):
        """PC atrasada 1 día (otra zona o fecha mal): la venta cae en el día correcto."""
        now = fields.Datetime.now()
        skewed = now - timedelta(days=1)
        pos_order = self._sync(skewed, skewed, client_now=skewed)
        self.assertLess(abs(pos_order.date_order - now), timedelta(seconds=30))

    def test_offline_order_keeps_real_time(self):
        """Venta hecha sin internet hace 2 h con el reloj bien: no se mueve."""
        now = fields.Datetime.now()
        sold_at = now - timedelta(hours=2)
        pos_order = self._sync(sold_at, sold_at, client_now=now)
        self.assertLess(abs(pos_order.date_order - sold_at), timedelta(seconds=1))

    def test_offline_order_with_skewed_clock(self):
        """Venta sin internet hace 2 h en una PC adelantada 3 h: queda hace 2 h reales."""
        now = fields.Datetime.now()
        skew = timedelta(hours=3)
        sold_at = now - timedelta(hours=2)
        pos_order = self._sync(sold_at + skew, sold_at + skew, client_now=now + skew)
        self.assertLess(abs(pos_order.date_order - sold_at), timedelta(seconds=30))

    def test_small_difference_is_ignored(self):
        """Diferencias dentro de la tolerancia (latencia) no tocan la fecha."""
        now = fields.Datetime.now()
        client = now + timedelta(seconds=40)
        pos_order = self._sync(client, client, client_now=client)
        self.assertEqual(pos_order.date_order, client.replace(microsecond=0))

    def test_without_client_time_keeps_dates(self):
        """Caja sin el módulo cargado (no manda su hora): comportamiento estándar."""
        dt = fields.Datetime.now() - timedelta(hours=5)
        pos_order = self._sync(dt, dt)
        self.assertEqual(pos_order.date_order, dt.replace(microsecond=0))

    def test_invalid_client_time_is_ignored(self):
        """Hora de la caja ilegible: no rompe la sincronización."""
        self.assertIsNone(
            self.env["pos.order"].with_context(pos_client_now="no-es-fecha")._pos_clock_delta()
        )
