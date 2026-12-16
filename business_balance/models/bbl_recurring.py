# -*- coding: utf-8 -*-
import logging

import psycopg2

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)

MAX_DAY = 28


class BblRecurring(models.Model):
    _name = "bbl.recurring"
    _description = "Gasto fijo"
    _inherit = ["mail.thread"]
    _order = "day, name"

    name = fields.Char(string="Descripción", required=True, tracking=True)
    amount = fields.Monetary(string="Monto", required=True, currency_field="currency_id", tracking=True)
    category_id = fields.Many2one("bbl.category", string="Categoría", required=True, tracking=True)
    company_id = fields.Many2one(
        "res.company", string="Compañía", required=True, index=True, default=lambda self: self.env.company,
    )
    currency_id = fields.Many2one(related="company_id.currency_id", string="Moneda")
    day = fields.Integer(string="Día del mes", required=True, default=1, tracking=True)
    paused = fields.Boolean(string="Pausado", tracking=True)
    active = fields.Boolean(default=True, tracking=True)
    last_generated_period = fields.Date(string="Último mes generado", readonly=True)
    expense_ids = fields.One2many("bbl.expense", "recurring_id", string="Gastos")

    @api.constrains("day")
    def _check_day(self):
        """El día va de 1 a 28 para que exista en todos los meses."""
        for recurring in self:
            if not 1 <= recurring.day <= MAX_DAY:
                raise ValidationError(_("El día del mes tiene que estar entre 1 y %s.", MAX_DAY))

    @api.constrains("amount")
    def _check_amount(self):
        """El monto tiene que ser mayor a cero."""
        for recurring in self:
            if recurring.amount <= 0:
                raise ValidationError(_("El monto tiene que ser mayor a cero."))

    def _bbl_next_amount(self):
        """Monto del último gasto confirmado de este fijo, o el monto del fijo si no hay ninguno."""
        self.ensure_one()
        last = self.env["bbl.expense"].sudo().search(
            [("recurring_id", "=", self.id), ("state", "=", "confirmed")], order="date desc, id desc", limit=1,
        )
        return last.amount or self.amount

    def action_toggle_pause(self):
        """Pausa o reanuda la generación mensual."""
        for recurring in self:
            recurring.paused = not recurring.paused

    @api.model
    def _bbl_generate(self, today=None, company_ids=None):
        """Crea los gastos del mes de `today` que falten para los fijos activos y no pausados.

        Idempotente: un fijo nunca tiene dos gastos en el mismo mes (búsqueda previa más
        restricción SQL, por si el cron y la pantalla corren a la vez).
        """
        today = today or fields.Date.context_today(self)
        period = today.replace(day=1)
        domain = [("paused", "=", False), ("day", "<=", today.day)]
        if company_ids is not None:
            domain.append(("company_id", "in", company_ids))
        Expense = self.env["bbl.expense"].sudo()
        created = Expense
        for recurring in self.sudo().search(domain):
            if Expense.search_count([("recurring_id", "=", recurring.id), ("period", "=", period)]):
                continue
            try:
                with self.env.cr.savepoint():
                    created |= Expense.create({
                        "name": recurring.name,
                        "amount": recurring._bbl_next_amount(),
                        "category_id": recurring.category_id.id,
                        "company_id": recurring.company_id.id,
                        "date": period.replace(day=recurring.day),
                        "recurring_id": recurring.id,
                        "state": "to_confirm",
                    })
                    recurring.last_generated_period = period
            except psycopg2.IntegrityError:
                _logger.info("Gasto fijo %s ya generado para %s por otro proceso", recurring.id, period)
        return created
