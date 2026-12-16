# -*- coding: utf-8 -*-
from datetime import datetime, time, timedelta

import pytz

from dateutil.relativedelta import relativedelta

from odoo import api, models

POS_DONE_STATES = ("paid", "done", "invoiced")
DEFAULT_TZ = "America/Argentina/Buenos_Aires"


class BblReport(models.AbstractModel):
    _name = "bbl.report"
    _description = "Rentabilidad: ventas, compras y gastos por mes"

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @api.model
    def _bbl_utc(self, day):
        """Inicio del día local `day` expresado en UTC naive."""
        tz = pytz.timezone(self.env.user.tz or DEFAULT_TZ)
        local = tz.localize(datetime.combine(day, time.min))
        return local.astimezone(pytz.utc).replace(tzinfo=None)

    @api.model
    def _bbl_bounds(self, date_from, date_to):
        """Rango [date_from 00:00 local, date_to+1 00:00 local) en UTC naive."""
        return self._bbl_utc(date_from), self._bbl_utc(date_to + timedelta(days=1))

    @api.model
    def _bbl_sum(self, model, domain, field):
        """Suma de `field` sobre `model` con `domain`, leyendo con sudo."""
        rows = self.env[model].sudo()._read_group(domain, aggregates=[f"{field}:sum"])
        return (rows[0][0] or 0.0) if rows else 0.0

    @api.model
    def _bbl_previous_range(self, date_from, date_to, today):
        """Período de comparación con los mismos días transcurridos.

        Si el rango son meses calendario completos, se compara contra los meses
        calendario anteriores; si no, contra los días inmediatamente previos.
        En ambos casos, si el rango termina en el futuro, se comparan solo los
        días que ya pasaron (el 20 de octubre se compara contra el 1-20 de septiembre).
        """
        effective_to = min(date_to, max(today, date_from))
        elapsed = (effective_to - date_from).days
        is_full_months = date_from.day == 1 and (date_to + timedelta(days=1)).day == 1
        if is_full_months:
            delta = relativedelta(date_to + timedelta(days=1), date_from)
            months = delta.years * 12 + delta.months
            prev_from = date_from - relativedelta(months=months)
            prev_to = min(prev_from + timedelta(days=elapsed), date_from - timedelta(days=1))
        else:
            prev_to = date_from - timedelta(days=1)
            prev_from = prev_to - timedelta(days=elapsed)
        return prev_from, prev_to
