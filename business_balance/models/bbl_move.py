# -*- coding: utf-8 -*-
from collections import defaultdict

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

MOVE_TYPES = [
    ("income", "Ingreso"),
    ("expense", "Gasto"),
    ("withdrawal", "Retiro"),
    ("adjustment", "Ajuste de caja"),
    ("transfer", "Transferencia"),
]


class BblMove(models.Model):
    _name = "bbl.move"
    _description = "Movimiento de dinero"
    _inherit = ["mail.thread"]
    _order = "date desc, id desc"

    name = fields.Char(string="Número", readonly=True, copy=False, default="/")
    date = fields.Date(string="Fecha", required=True, default=fields.Date.context_today, index=True, tracking=True)
    move_type = fields.Selection(MOVE_TYPES, string="Tipo", required=True, tracking=True)
    account_id = fields.Many2one(
        "bbl.account", string="Cuenta", required=True, index=True, tracking=True,
        domain="[('company_id', 'in', allowed_company_ids)]",
    )
    dest_account_id = fields.Many2one(
        "bbl.account", string="Cuenta destino", index=True, tracking=True,
        domain="[('company_id', '=', company_id), ('id', '!=', account_id)]",
    )
    category_id = fields.Many2one(
        "bbl.category", string="Categoría", index=True, tracking=True,
        domain="[('category_type', '=', move_type)]",
    )
    amount = fields.Monetary(string="Monto", required=True, currency_field="currency_id", tracking=True)
    note = fields.Text(string="Nota", tracking=True)
    user_id = fields.Many2one("res.users", string="Usuario", default=lambda self: self.env.user, required=True)
    company_id = fields.Many2one(related="account_id.company_id", store=True, index=True, string="Compañía")
    currency_id = fields.Many2one(related="company_id.currency_id", string="Moneda")
    state = fields.Selection(
        [("posted", "Publicado"), ("cancel", "Anulado")],
        string="Estado", required=True, default="posted", copy=False, index=True, tracking=True,
    )

    @api.model_create_multi
    def create(self, vals_list):
        """Asigna el número de la secuencia propia."""
        for vals in vals_list:
            if vals.get("name", "/") == "/":
                vals["name"] = self.env["ir.sequence"].next_by_code("bbl.move") or "/"
        return super().create(vals_list)

    def write(self, vals):
        """Bloquea la edición de movimientos anulados."""
        if any(move.state == "cancel" for move in self):
            raise UserError(_("Un movimiento anulado no se puede editar."))
        return super().write(vals)

    def unlink(self):
        """Los movimientos no se borran: se anulan. Solo el admin técnico puede borrar."""
        if not self.env.user.has_group("base.group_system"):
            raise UserError(_("Los movimientos no se borran: anulalos."))
        return super().unlink()

    @api.onchange("move_type")
    def _onchange_move_type(self):
        """Limpia los campos que el tipo elegido no usa (quedarían ocultos y bloquearían el guardado)."""
        if self.move_type not in ("income", "expense"):
            self.category_id = False
        elif self.category_id and self.category_id.category_type != self.move_type:
            self.category_id = False
        if self.move_type != "transfer":
            self.dest_account_id = False

    @api.model
    def action_new_move(self):
        """Abre el formulario de un movimiento nuevo del tipo indicado en el contexto."""
        move_type = self.env.context.get("bbl_move_type", "expense")
        label = dict(MOVE_TYPES).get(move_type, "Movimiento")
        return {
            "type": "ir.actions.act_window",
            "name": _("Nuevo: %s", label),
            "res_model": "bbl.move",
            "view_mode": "form",
            "views": [(False, "form")],
            "target": "current",
            "context": {"default_move_type": move_type},
        }

    def action_cancel(self):
        """Anula el movimiento; queda en el historial y deja de contar."""
        self.filtered(lambda m: m.state == "posted").write({"state": "cancel"})

    @api.constrains("move_type", "amount")
    def _check_amount(self):
        """Monto positivo; el ajuste puede ser negativo pero no cero."""
        for move in self:
            if move.move_type == "adjustment":
                if move.currency_id.is_zero(move.amount):
                    raise ValidationError(_("El ajuste no puede ser cero."))
            elif move.amount <= 0:
                raise ValidationError(_("El monto tiene que ser mayor a cero."))

    @api.constrains("move_type", "account_id", "dest_account_id")
    def _check_dest_account(self):
        """La transferencia necesita una cuenta destino distinta; el resto no lleva destino."""
        for move in self:
            if move.move_type == "transfer":
                if not move.dest_account_id or move.dest_account_id == move.account_id:
                    raise ValidationError(_("La transferencia necesita una cuenta destino distinta a la de origen."))
            elif move.dest_account_id:
                raise ValidationError(_("Solo las transferencias llevan cuenta destino."))

    @api.constrains("move_type", "category_id")
    def _check_category(self):
        """Ingresos y gastos llevan una categoría de su mismo tipo; el resto no lleva categoría."""
        for move in self:
            if move.move_type in ("income", "expense"):
                if not move.category_id:
                    raise ValidationError(_("Elegí una categoría."))
                if move.category_id.category_type != move.move_type:
                    raise ValidationError(_("La categoría %s no corresponde al tipo de movimiento.", move.category_id.name))
            elif move.category_id:
                raise ValidationError(_("Este tipo de movimiento no lleva categoría."))

    def _bbl_signed_flows(self):
        """Efecto en saldo por cuenta de los movimientos publicados del recordset."""
        flows = defaultdict(float)
        for move in self.filtered(lambda m: m.state == "posted"):
            if move.move_type == "income":
                flows[move.account_id.id] += move.amount
            elif move.move_type in ("expense", "withdrawal"):
                flows[move.account_id.id] -= move.amount
            elif move.move_type == "adjustment":
                flows[move.account_id.id] += move.amount
            elif move.move_type == "transfer":
                flows[move.account_id.id] -= move.amount
                flows[move.dest_account_id.id] += move.amount
        return dict(flows)
