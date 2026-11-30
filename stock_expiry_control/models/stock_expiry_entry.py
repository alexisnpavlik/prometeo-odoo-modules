import logging
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class StockExpiryEntry(models.Model):
    _name = "stock.expiry.entry"
    _description = "Vencimiento de producto"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    # alert_reset primero: lo que falta controlar queda arriba, lo controlado abajo
    _order = "alert_reset, expiry_date, id"
    _rec_name = "product_id"

    product_id = fields.Many2one("product.product", string="Producto", required=True, index=True, tracking=True)
    company_id = fields.Many2one(
        "res.company", string="Sucursal", required=True, index=True,
        default=lambda self: self.env.company, tracking=True,
    )
    purchase_line_id = fields.Many2one("purchase.order.line", string="Línea de compra", index=True, ondelete="set null")
    purchase_id = fields.Many2one(related="purchase_line_id.order_id", string="Orden de compra", store=True, index=True)
    partner_id = fields.Many2one(related="purchase_line_id.order_id.partner_id", string="Proveedor", store=True)
    # Guardado en la entrada para filtrar sin permisos de Compras (repositores)
    line_qty_received = fields.Float(related="purchase_line_id.qty_received", string="Recibido en la OC", store=True)
    expiry_date = fields.Date(string="Vence", required=True, index=True, tracking=True)
    qty_initial = fields.Float(string="Cantidad recibida", digits="Product Unit of Measure")
    qty_remaining = fields.Float(string="Cantidad restante", digits="Product Unit of Measure", tracking=True)
    state = fields.Selection(
        [("open", "Abierto"), ("removed", "Retirado"), ("sold_out", "Agotado")],
        string="Estado", default="open", required=True, index=True, tracking=True,
    )
    alert_reset = fields.Boolean(
        string="Ya controlado",
        help="Tras una revisión que deja unidades, la alerta vuelve recién el día del vencimiento.",
    )
    control_status = fields.Selection(
        [("todo", "Sin controlar"), ("controlled", "Ya controlado")],
        string="Control", compute="_compute_control_status", store=True, index=True,
        help="Separa en la lista lo que falta revisar de lo que ya se revisó y sigue en góndola.",
    )
    last_review_date = fields.Date(
        string="Controlado", compute="_compute_last_review_date", store=True,
        help="Fecha de la última revisión de góndola.",
    )
    alert_date = fields.Date(
        string="Revisar desde", compute="_compute_alert_date", store=True, index=True,
    )
    is_pending = fields.Boolean(string="Por revisar", compute="_compute_is_pending", search="_search_is_pending")
    is_in_window = fields.Boolean(
        string="En ventana de aviso", compute="_compute_is_in_window", search="_search_is_in_window",
    )
    is_expired = fields.Boolean(string="Vencido", compute="_compute_is_expired")
    expiry_level = fields.Selection(
        [("expired", "Vencido"), ("week", "Vence en 7 días"), ("window", "Por vencer"), ("later", "Más adelante")],
        string="Urgencia", compute="_compute_expiry_level",
    )
    review_ids = fields.One2many("stock.expiry.review", "entry_id", string="Revisiones")

    @api.depends("expiry_date", "alert_reset", "company_id.expiry_alert_days")
    def _compute_alert_date(self):
        """Fecha desde la que la entrada aparece como pendiente de revisar."""
        for entry in self:
            if not entry.expiry_date:
                entry.alert_date = False
            elif entry.alert_reset:
                entry.alert_date = entry.expiry_date
            else:
                entry.alert_date = entry.expiry_date - timedelta(days=entry.company_id.expiry_alert_days or 0)

    @api.depends("alert_reset")
    def _compute_control_status(self):
        """Ya controlado = alguien revisó y dejó unidades en góndola."""
        for entry in self:
            entry.control_status = "controlled" if entry.alert_reset else "todo"

    @api.depends("review_ids.date")
    def _compute_last_review_date(self):
        """Fecha (zona del usuario) de la revisión más reciente."""
        for entry in self:
            dates = entry.review_ids.mapped("date")
            entry.last_review_date = fields.Date.context_today(entry, max(dates)) if dates else False

    def _today(self):
        """Fecha de hoy en la zona horaria del usuario."""
        return fields.Date.context_today(self)

    def _compute_is_expired(self):
        """Vencido = la fecha de vencimiento es hoy o ya pasó."""
        today = self._today()
        for entry in self:
            entry.is_expired = bool(entry.expiry_date) and entry.expiry_date <= today

    @api.model
    def _pending_domain(self):
        """Abiertas, dentro de la ventana de alerta y con mercadería recibida (o cargadas a mano)."""
        return [
            ("state", "=", "open"),
            ("alert_date", "<=", self._today()),
            "|", ("purchase_line_id", "=", False), ("line_qty_received", ">", 0),
        ]

    @api.model
    def _window_domain(self):
        """Lo que se muestra en la pantalla: abiertas en ventana de aviso, controladas o no."""
        return [
            ("state", "=", "open"),
            "|", ("alert_date", "<=", self._today()), ("alert_reset", "=", True),
            "|", ("purchase_line_id", "=", False), ("line_qty_received", ">", 0),
        ]

    def _compute_is_in_window(self):
        """Evalúa _window_domain sobre los registros guardados."""
        in_window = self.filtered("id").filtered_domain(self._window_domain())
        for entry in self:
            entry.is_in_window = entry in in_window

    def _search_is_in_window(self, operator, value):
        """Permite filtrar por is_in_window en búsquedas y vistas."""
        if operator not in ("=", "!=") or not isinstance(value, bool):
            raise UserError(_("Operación no soportada sobre 'En ventana de aviso'."))
        positive = (operator == "=") == value
        ids = self._search(self._window_domain())
        return [("id", "in" if positive else "not in", ids)]

    def _compute_is_pending(self):
        """Evalúa _pending_domain sobre los registros guardados."""
        pending = self.filtered("id").filtered_domain(self._pending_domain())
        for entry in self:
            entry.is_pending = entry in pending

    def _search_is_pending(self, operator, value):
        """Permite filtrar por is_pending en búsquedas y vistas."""
        if operator not in ("=", "!=") or not isinstance(value, bool):
            raise UserError(_("Operación no soportada sobre 'Por revisar'."))
        positive = (operator == "=") == value
        ids = self._search(self._pending_domain())
        return [("id", "in" if positive else "not in", ids)]

    @api.model_create_multi
    def create(self, vals_list):
        """Completa producto y sucursal desde la línea de compra y arranca la cantidad restante."""
        for vals in vals_list:
            if vals.get("purchase_line_id"):
                line = self.env["purchase.order.line"].browse(vals["purchase_line_id"])
                vals.setdefault("product_id", line.product_id.id)
                vals.setdefault("company_id", line.company_id.id)
            if "qty_remaining" not in vals:
                vals["qty_remaining"] = vals.get("qty_initial", 0.0)
        return super().create(vals_list)

    def write(self, vals):
        """Protege el historial de lo revisado y mantiene la cantidad restante mientras nadie revisó."""
        locked = {"product_id", "expiry_date", "qty_initial"} & set(vals)
        if (
            locked
            and not self.env.su
            and self.filtered("review_ids")
            and not self.env.user.has_group("stock_expiry_control.group_expiry_manager")
        ):
            raise UserError(_("Este vencimiento ya fue revisado: solo un administrador puede cambiar producto, fecha o cantidad."))
        res = super().write(vals)
        if "qty_initial" in vals and "qty_remaining" not in vals:
            for entry in self.filtered(lambda e: not e.review_ids):
                entry.qty_remaining = entry.qty_initial
        return res

    def unlink(self):
        """Las entradas con revisiones solo las borra un administrador de vencimientos."""
        if self.filtered("review_ids") and not self.env.user.has_group("stock_expiry_control.group_expiry_manager"):
            raise UserError(_("No se puede borrar un vencimiento que ya fue revisado."))
        return super().unlink()

    def register_review(self, action, qty=0.0):
        """Registra una revisión de góndola y actualiza estado, cantidad y alerta.

        action: 'remaining' (quedan `qty`), 'removed' (se retiraron `qty`) o 'sold_out'.
        Devuelve el stock.expiry.review creado y marca hechas las actividades abiertas.
        """
        self.ensure_one()
        if self.state != "open":
            raise UserError(_("Este vencimiento ya está cerrado."))
        if qty < 0:
            raise UserError(_("La cantidad no puede ser negativa."))
        vals = {}
        if action == "remaining":
            if self.is_expired:
                raise UserError(_("El producto ya venció: hay que retirarlo o informar que no queda nada."))
            vals = {"qty_remaining": qty, "alert_reset": True}
        elif action == "removed":
            if not qty:
                raise UserError(_("Indicá cuántas unidades se retiraron."))
            if qty >= self.qty_remaining:
                qty = self.qty_remaining  # no se puede retirar más de lo que quedaba
                vals = {"state": "removed", "qty_remaining": 0.0}
            else:
                vals = {"qty_remaining": self.qty_remaining - qty, "alert_reset": True}
        elif action == "sold_out":
            vals = {"state": "sold_out", "qty_remaining": 0.0}
            qty = 0.0
        else:
            raise UserError(_("Resultado de revisión desconocido: %s", action))
        review = self.env["stock.expiry.review"].create({"entry_id": self.id, "action": action, "qty": qty})
        self.write(vals)
        self.activity_ids.action_feedback(feedback=dict(review._fields["action"].selection)[action])
        return review

    @api.model
    def _cron_schedule_expiry_activities(self):
        """Crea la actividad "Revisar vencimiento" para los responsables de cada sucursal.

        Solo para entradas pendientes que todavía no tienen una abierta (sin spam).
        Responsable válido: activo, con el grupo Vencimientos / Usuario y acceso a la empresa.
        """
        activity_type = self.env.ref("stock_expiry_control.mail_activity_type_expiry_review")
        entries = self.sudo().search(self._pending_domain()).filtered(
            lambda e: activity_type not in e.activity_ids.activity_type_id
        )
        today = self._today()
        created = 0
        for entry in entries:
            company = entry.company_id
            users = company.expiry_responsible_ids.filtered(
                lambda u: u.active
                and u.has_group("stock_expiry_control.group_expiry_user")
                and company in u.company_ids
            )
            for user in users:
                # quick_update: sin mail por cada actividad (serían decenas por mañana)
                entry.with_context(mail_activity_quick_update=True).activity_schedule(
                    activity_type_id=activity_type.id,
                    date_deadline=today,
                    user_id=user.id,
                )
                created += 1
        _logger.info("Vencimientos: %s actividades creadas sobre %s entradas pendientes", created, len(entries))

    @api.depends("expiry_date")
    def _compute_expiry_level(self):
        """Urgencia para colores: vencido, vence en 7 días, dentro de la anticipación o más adelante."""
        today = self._today()
        for entry in self:
            if not entry.expiry_date:
                entry.expiry_level = "later"
            elif entry.expiry_date <= today:
                entry.expiry_level = "expired"
            elif entry.expiry_date <= today + timedelta(days=7):
                entry.expiry_level = "week"
            elif entry.alert_date and entry.alert_date <= today:
                entry.expiry_level = "window"
            else:
                entry.expiry_level = "later"

    def _open_review_wizard(self, action):
        """Abre el popup de revisión con la cantidad restante precargada."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": dict(self.env["stock.expiry.review"]._fields["action"].selection)[action],
            "res_model": "stock.expiry.review.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_entry_id": self.id,
                "default_action": action,
                "default_qty": self.qty_remaining,
            },
        }

    def action_review_remaining(self):
        """Botón "Quedan unidades"."""
        return self._open_review_wizard("remaining")

    def action_review_removed(self):
        """Botón "Retirar mercadería"."""
        return self._open_review_wizard("removed")

    def action_review_sold_out(self):
        """Botón "Todo vendido": no pide cantidad."""
        for entry in self:
            entry.register_review("sold_out", 0.0)
        return True

    @api.model
    def get_pending_count(self):
        """Pendientes de revisar en las sucursales activas del usuario (contador del ícono)."""
        if not self.env.user.has_group("stock_expiry_control.group_expiry_user"):
            return 0
        return self.search_count(self._pending_domain() + [("company_id", "in", self.env.companies.ids)])
