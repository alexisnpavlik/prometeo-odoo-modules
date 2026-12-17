# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

EXPENSE_STATES = [
    ("to_confirm", "A confirmar"),
    ("confirmed", "Confirmado"),
    ("cancel", "Anulado"),
]


class BblExpense(models.Model):
    _name = "bbl.expense"
    _description = "Gasto"
    _inherit = ["bbl.audit.mixin"]
    _order = "date desc, id desc"

    name = fields.Char(string="Descripción", required=True, tracking=True)
    date = fields.Date(string="Fecha", required=True, default=fields.Date.context_today, index=True, tracking=True)
    amount = fields.Monetary(string="Monto", required=True, currency_field="currency_id", tracking=True)
    category_id = fields.Many2one("bbl.category", string="Categoría", required=True, index=True, tracking=True)
    company_id = fields.Many2one(
        "res.company", string="Compañía", required=True, index=True, default=lambda self: self.env.company,
    )
    currency_id = fields.Many2one(related="company_id.currency_id", string="Moneda")
    period = fields.Date(string="Mes", compute="_compute_period", store=True, index=True)
    recurring_id = fields.Many2one("bbl.recurring", string="Gasto fijo", index=True, ondelete="set null")
    state = fields.Selection(
        EXPENSE_STATES, string="Estado", required=True, default="confirmed", index=True, tracking=True,
    )

    _sql_constraints = [
        ("recurring_period_unique", "unique(recurring_id, period)", "Ese gasto fijo ya tiene un gasto en ese mes."),
    ]

    @api.depends("date")
    def _compute_period(self):
        """Primer día del mes de la fecha del gasto."""
        for expense in self:
            expense.period = expense.date.replace(day=1) if expense.date else False

    @api.model
    def bbl_add_expense(self, vals, make_recurring=False):
        """Crea un gasto confirmado; con `make_recurring` crea también su gasto fijo.

        El gasto cargado ocupa el mes del fijo, así la generación automática no lo duplica.
        Se crea con los permisos del usuario; el sudo es para después, porque quien solo carga
        gastos puede cargar un sueldo pero no volver a leerlo.
        """
        expense = self.create(dict(vals, state="confirmed")).sudo()
        if make_recurring:
            recurring = self.env["bbl.recurring"].create({
                "name": expense.name,
                "amount": expense.amount,
                "category_id": expense.category_id.id,
                "company_id": expense.company_id.id,
                "day": min(expense.date.day, 28),
                "last_generated_period": expense.period,
            })
            expense.recurring_id = recurring
        return expense.id

    @api.constrains("amount")
    def _check_amount(self):
        """El monto tiene que ser mayor a cero."""
        for expense in self:
            if expense.amount <= 0:
                raise ValidationError(_("El monto tiene que ser mayor a cero."))

    def write(self, vals):
        """Un gasto anulado no se edita."""
        if set(vals) - {"state"} and any(expense.state == "cancel" for expense in self):
            raise UserError(_("Un gasto anulado no se puede editar."))
        result = super().write(vals)
        if "amount" in vals:
            self._bbl_sync_recurring_amount()
        return result

    def _bbl_sync_recurring_amount(self):
        """Lleva al fijo el monto corregido de su gasto más reciente: el mes siguiente sale con ese monto."""
        for expense in self.filtered(lambda e: e.recurring_id and e.state != "cancel"):
            recurring = expense.recurring_id.sudo()
            if not recurring.last_generated_period or expense.period >= recurring.last_generated_period:
                recurring.amount = expense.amount

    def unlink(self):
        """Los gastos se anulan; solo el admin técnico puede borrarlos."""
        if not self.env.user.has_group("base.group_system"):
            raise UserError(_("Los gastos no se borran: anulalos."))
        return super().unlink()

    def action_confirm(self):
        """Confirma los gastos pendientes."""
        self.filtered(lambda e: e.state == "to_confirm").write({"state": "confirmed"})

    def action_cancel(self):
        """Anula el gasto: deja de contar y queda en el historial."""
        self.filtered(lambda e: e.state != "cancel").write({"state": "cancel"})
