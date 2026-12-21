# -*- coding: utf-8 -*-

from datetime import date

from markupsafe import escape

from odoo import Command, _, api, fields, models, tools
from odoo.exceptions import AccessError, ValidationError
from odoo.tools.misc import format_date

# Lo que define una promoción, además de los campos promotion_*. El resto del producto
# (costo, cuentas...) lo siguen escribiendo otros procesos sin el permiso de Promociones.
PROMOTION_PRODUCT_FIELDS = {"is_promotion_pack", "name", "list_price", "active", "available_in_pos", "company_id"}


class ProductTemplate(models.Model):
    _inherit = "product.template"

    is_promotion_pack = fields.Boolean("Es promoción", copy=False)
    promotion_pack_line_ids = fields.One2many(
        "pos.promotion.pack.line", "pack_tmpl_id", string="Productos de la promoción", copy=True
    )
    promotion_pack_regular_price = fields.Float(
        "Precio normal", compute="_compute_promotion_pack_prices", digits="Product Price"
    )
    promotion_pack_auto_price = fields.Float(
        "Último precio sugerido", copy=False, digits="Product Price",
        help="Suma que puso el formulario; si el precio sigue igual, se recalcula al cambiar productos.",
    )
    promotion_pack_saving = fields.Float(
        "Ahorro", compute="_compute_promotion_pack_prices", digits="Product Price"
    )
    promotion_price_mode = fields.Selection(
        [("fixed", "Precio fijo"), ("percent", "% de descuento")],
        string="Tipo de promoción",
        default="fixed",
        required=True,
        help="Precio fijo: la promoción cuesta lo mismo en todas sus listas. "
        "% de descuento: se descuenta sobre el precio de la lista de cada sucursal.",
    )
    promotion_discount_percent = fields.Float(
        "Descuento (%)", digits=(5, 2),
        help="Porcentaje que se descuenta del precio de la lista de la orden.",
    )
    promotion_use_dates = fields.Boolean(
        "Tiene vigencia", compute="_compute_promotion_use_dates", store=True, readonly=False,
        help="Marcalo para cargar desde y hasta cuándo vale. Sin marcar, vale siempre mientras esté activa.",
    )
    promotion_branch_prices_html = fields.Html(
        "Precio en cada sucursal", compute="_compute_promotion_branch_prices_html", sanitize=False,
    )
    promotion_branch_rule_count = fields.Integer(compute="_compute_promotion_branch_prices_html")
    promotion_overpriced_warning = fields.Char(
        "Aviso de promoción más cara", compute="_compute_promotion_branch_prices_html",
        help="Se llena si la promoción cuesta más que comprar sus productos por separado.",
    )
    promotion_expired = fields.Boolean("Vencida", compute="_compute_promotion_expired")
    promotion_status = fields.Selection(
        [("active", "Vigente"), ("scheduled", "Programada"), ("expired", "Vencida")],
        string="Estado", compute="_compute_promotion_expired",
    )
    promotion_date_start = fields.Date(
        "Válida desde", help="Opcional. Vacío: vale desde ya.",
    )
    promotion_date_end = fields.Date(
        "Válida hasta", help="Opcional, inclusive. Vacío: no vence.",
    )
    promotion_company_ids = fields.Many2many(
        "res.company",
        "pos_promotion_company_rel",
        "product_tmpl_id",
        "company_id",
        string="Sucursales",
        help="La promoción se aplica en las cajas de estas sucursales, sobre el precio de su lista.",
    )
    promotion_company_visible_ids = fields.Many2many(
        "pos.promotion.branch",
        string="Sucursales",
        compute="_compute_promotion_company_visible_ids",
        inverse="_inverse_promotion_company_visible_ids",
        help="La promoción se aplica en las cajas de estas sucursales, sobre el precio de su lista. "
        "Solo se muestran las sucursales a las que tenés acceso; las demás se conservan al guardar.",
    )
    promotion_company_names = fields.Char(
        "Sucursales", compute="_compute_promotion_company_visible_ids",
        help="Todas las sucursales de la promoción, también las que el usuario no puede abrir.",
    )
    promotion_allowed_company_ids = fields.Many2many(
        "pos.promotion.branch",
        compute="_compute_promotion_allowed_company_ids",
        help="Sucursales que se pueden elegir: todas a las que el usuario tiene acceso, o solo la de la promoción.",
    )
    promotion_count = fields.Integer(
        "Promociones", compute="_compute_promotion_count",
        help="Promociones activas y no vencidas que incluyen este producto.",
    )
    promotion_ids = fields.Many2many(
        "product.template", string="Promociones", compute="_compute_promotion_count",
        help="Promociones activas y no vencidas que incluyen este producto.",
    )

    def _promotion_for_products_domain(self):
        """Promociones activas y no vencidas con algún producto de estas plantillas."""
        return [
            ("is_promotion_pack", "=", True),
            ("promotion_pack_line_ids.product_id.product_tmpl_id", "in", self.ids),
            "|", ("promotion_date_end", "=", False),
            ("promotion_date_end", ">=", fields.Date.context_today(self)),
        ]

    @api.depends_context("tz")
    def _compute_promotion_count(self):
        """Promociones que incluyen el producto y su cantidad (ninguna para las promociones mismas)."""
        products = self.filtered(lambda t: t.id and not t.is_promotion_pack)
        (self - products).promotion_count = 0
        (self - products).promotion_ids = False
        for template in products:
            promotions = self.search(template._promotion_for_products_domain())
            template.promotion_ids = promotions
            template.promotion_count = len(promotions)

    def action_view_promotions(self):
        """Abre las promociones activas y no vencidas que incluyen este producto."""
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id("pos_promotions.action_promotion_packs")
        action["domain"] = self._promotion_for_products_domain()
        action["context"] = {"create": False}
        action["display_name"] = _("Promociones de %s", self.display_name)
        return action

    def _promotion_check_manager(self, force=False):
        """Solo Promociones / Administrador crea, edita o borra promociones. force: el producto
        se está convirtiendo en promoción."""
        if self.env.su or not (force or any(template.sudo().is_promotion_pack for template in self)):
            return
        if not self.env.user.has_group("pos_promotions.group_promotion_manager"):
            raise AccessError(_(
                "No tenés permiso para modificar promociones. Pedí el nivel Administrador en la "
                "sección Promociones de tu usuario."
            ))

    @api.ondelete(at_uninstall=False)
    def _unlink_except_promotion_manager(self):
        """Borrar una promoción también pide Administrador."""
        self._promotion_check_manager()

    @api.model
    def _get_view_cache_key(self, view_id=None, view_type="form", **options):
        """Las vistas de Promociones cambian según el permiso: no comparten caché."""
        key = super()._get_view_cache_key(view_id, view_type, **options)
        return key + (self.env.user.has_group("pos_promotions.group_promotion_manager"),)

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        """Sin Administrador, la lista y el formulario de Promociones son de solo lectura."""
        arch, view = super()._get_view(view_id, view_type, **options)
        own_views = self.env.ref("pos_promotions.promotion_pack_list") | self.env.ref("pos_promotions.promotion_pack_form")
        if view in own_views and not self.env.user.has_group("pos_promotions.group_promotion_manager"):
            for name in ("create", "edit", "delete", "duplicate"):
                arch.set(name, "0")
            for node in arch.iter("field"):
                node.set("readonly", "1")
        return arch, view

    @api.model
    def _promotion_allowed_companies(self):
        """Sucursales que puede usar una promoción: todas las empresas."""
        return self.env["res.company"].sudo().search([])

    @api.model
    def _promotion_default_companies(self, company=None):
        """Sucursales que trae una promoción nueva: todas a las que el usuario tiene acceso,
        estén o no activas en el selector; si la promoción tiene empresa, solo esa."""
        companies = self._promotion_allowed_companies() & self.env.user.company_ids
        return companies & company if company else companies

    @api.depends("company_id")
    @api.depends_context("uid")
    def _compute_promotion_allowed_company_ids(self):
        """Opciones del campo Sucursales: las empresas a las que el usuario tiene acceso
        (activas o no en el selector); con empresa en la promoción, solo esa."""
        allowed = self._promotion_allowed_companies() & self.env.user.company_ids
        Branch = self.env["pos.promotion.branch"]
        for template in self:
            options = allowed & template.company_id if template.company_id else allowed
            template.promotion_allowed_company_ids = [Command.set(Branch._for_companies(options).ids)]

    @api.depends("promotion_company_ids")
    @api.depends_context("uid")
    def _compute_promotion_company_visible_ids(self):
        """El formulario edita las sucursales (pos.promotion.branch) de las empresas a las que
        el usuario tiene acceso. No se usa res.company: la regla de empresas no deja leer las
        que no están activas en el selector y la pantalla fallaba."""
        own = self.env.user.company_ids
        Branch = self.env["pos.promotion.branch"]
        for template in self:
            companies = template.sudo().promotion_company_ids
            template.promotion_company_visible_ids = [Command.set(Branch._for_companies(companies & own).ids)]
            template.promotion_company_names = ", ".join(companies.mapped("name"))

    def _inverse_promotion_company_visible_ids(self):
        """Guarda lo elegido sin perder las sucursales que el usuario no ve. Solo cuenta
        empresas a las que el usuario tiene acceso."""
        own = self.env.user.company_ids
        for template in self:
            hidden = template.sudo().promotion_company_ids - own
            chosen = template.promotion_company_visible_ids.sudo().company_id & own
            # sudo: sin él, Odoo compara contra las sucursales activas en el selector y las
            # otras que se sacaron quedarían guardadas.
            template.sudo().promotion_company_ids = [Command.set((hidden | chosen).ids)]

    @api.model
    def default_get(self, fields_list):
        """Una promoción nueva arranca con todas las sucursales seleccionadas."""
        res = super().default_get(fields_list)
        if res.get("is_promotion_pack") or self.env.context.get("default_is_promotion_pack"):
            company = self.env["res.company"].browse(res.get("company_id"))
            companies = self._promotion_default_companies(company or None)
            if "promotion_company_ids" in fields_list:
                res["promotion_company_ids"] = [Command.set(companies.ids)]
            if "promotion_company_visible_ids" in fields_list:
                # El formulario usa el campo visible: sin default, arrancaba vacío.
                branches = self.env["pos.promotion.branch"]._for_companies(companies)
                res["promotion_company_visible_ids"] = [Command.set(branches.ids)]
        return res

    @api.depends(
        "list_price", "promotion_price_mode", "promotion_discount_percent",
        "promotion_pack_line_ids.quantity", "promotion_pack_line_ids.product_id.lst_price",
    )
    def _compute_promotion_pack_prices(self):
        """Precio de venta de los productos sueltos y cuánto se ahorra (referencia: en el
        POS manda el precio de la lista de cada sucursal)."""
        for template in self:
            regular = sum(line.lst_price * line.quantity for line in template.promotion_pack_line_ids)
            template.promotion_pack_regular_price = regular
            if not regular:
                template.promotion_pack_saving = 0.0
            elif template.promotion_price_mode == "percent":
                template.promotion_pack_saving = regular * template.promotion_discount_percent / 100
            else:
                template.promotion_pack_saving = regular - template.list_price

    @api.onchange("promotion_pack_line_ids", "promotion_price_mode", "promotion_discount_percent")
    def _onchange_promotion_pack_lines_price(self):
        """Precio del pack por defecto = suma de sus productos. Se recalcula mientras siga
        en el default de Odoo (1) o en la última suma sugerida; un precio puesto a mano se respeta."""
        for template in self.filtered("is_promotion_pack"):
            regular = sum(line.lst_price * line.quantity for line in template.promotion_pack_line_ids)
            if template.promotion_price_mode == "percent":
                # Precio de referencia que muestra la tarjeta del POS; el real sale de la lista.
                if regular:
                    template.list_price = round(regular * (1 - template.promotion_discount_percent / 100), 2)
                continue
            price = template.list_price
            if regular and (price <= 1 or price == template.promotion_pack_auto_price):
                template.list_price = template.promotion_pack_auto_price = regular

    @api.constrains("is_promotion_pack", "list_price", "promotion_pack_line_ids", "promotion_price_mode",
                    "promotion_discount_percent")
    def _check_promotion_pack_price(self):
        """Precio fijo: más de 1. %: entre 0 y 100."""
        for template in self.filtered("is_promotion_pack"):
            if template.promotion_price_mode == "percent":
                if not 0 < template.promotion_discount_percent < 100:
                    raise ValidationError(_("El descuento tiene que ser mayor a 0 y menor a 100%."))
                continue
            # Sin tope contra los sueltos: hay combos que cuestan más juntos (en el POS sube el precio).
            if template.list_price <= 1:
                raise ValidationError(_("Poné el precio de la promoción (no puede ser 1 o menos)."))

    @api.constrains("is_promotion_pack", "promotion_company_ids", "company_id")
    def _check_promotion_companies(self):
        """Al menos una sucursal; si la promoción tiene empresa, solo esa."""
        for template in self.filtered("is_promotion_pack"):
            companies = template.sudo().promotion_company_ids
            if not companies:
                raise ValidationError(_("Elegí al menos una sucursal para la promoción."))
            if template.company_id and companies - template.company_id:
                raise ValidationError(
                    _("Una promoción de %s solo puede aplicarse en esa sucursal.", template.company_id.name)
                )

    @api.depends("promotion_date_start", "promotion_date_end")
    def _compute_promotion_use_dates(self):
        """Marcado si la promoción ya tiene alguna fecha (promociones previas al campo)."""
        for template in self:
            template.promotion_use_dates = bool(template.promotion_date_start or template.promotion_date_end)

    @api.depends("promotion_company_ids", "promotion_pack_line_ids.product_id", "promotion_pack_line_ids.quantity",
                 "promotion_price_mode", "promotion_discount_percent", "list_price")
    def _compute_promotion_branch_prices_html(self):
        """Tabla de lo que cobra la caja en cada sucursal elegida: la lista de sus cajas, los
        productos sueltos a ese precio y la promoción. Marca las listas con precio propio
        para alguno de los productos (regla por producto, no una regla general)."""
        configs = self.env["pos.config"].sudo().search([("pricelist_id", "!=", False)])
        for template in self:
            lines = template.promotion_pack_line_ids.filtered("product_id")
            rows, rule_count = [], 0
            # sudo antes de leer: la lectura sin sudo trae solo las empresas activas en el
            # selector y queda en caché, también para el campo Sucursales.
            for company in template.sudo().promotion_company_ids:
                for pricelist in configs.filtered(lambda c: c.company_id == company).pricelist_id:
                    regular, ruled = 0.0, []
                    for line in lines:
                        product = line.product_id.sudo()
                        regular += pricelist._get_product_price(product, line.quantity) * line.quantity
                        rule = self.env["product.pricelist.item"].sudo().browse(
                            pricelist._get_product_rule(product, line.quantity)
                        )
                        if rule and rule.applied_on in ("0_product_variant", "1_product"):
                            ruled.append(product.name)
                    if template.promotion_price_mode == "percent":
                        promo = regular * (1 - template.promotion_discount_percent / 100)
                    else:
                        promo = template.list_price
                    rule_count += bool(ruled)
                    rows.append((company.name, pricelist.name, regular, promo, ruled))
            template.promotion_branch_rule_count = rule_count
            template.promotion_overpriced_warning = template._promotion_overpriced_warning(rows if lines else [])
            if not rows or not lines:
                template.promotion_branch_prices_html = False
                continue
            currency = template.currency_id
            fmt = lambda amount: tools.format_amount(self.env, amount, currency)
            body = []
            for company_name, pricelist_name, regular, promo, ruled in rows:
                diff = promo - regular
                diff_cls = "text-success" if diff < 0 else "text-danger" if diff > 0 else ""
                note = (_("Precio propio en la lista: %s", ", ".join(ruled)) if ruled else "")
                body.append(
                    f'<tr class="{"table-warning" if ruled else ""}">'
                    f"<td>{escape(company_name)}</td><td>{escape(pricelist_name)}</td>"
                    f'<td class="text-end">{fmt(regular)}</td><td class="text-end">{fmt(promo)}</td>'
                    f'<td class="text-end {diff_cls}">{fmt(diff)}</td><td>{escape(note)}</td></tr>'
                )
            template.promotion_branch_prices_html = (
                '<table class="table table-sm o_promotion_branch_prices"><thead><tr>'
                f'<th>{_("Sucursal")}</th><th>{_("Lista de la caja")}</th>'
                f'<th class="text-end">{_("Sueltos")}</th><th class="text-end">{_("Promoción")}</th>'
                f'<th class="text-end">{_("Diferencia")}</th><th></th></tr></thead>'
                f'<tbody>{"".join(body)}</tbody></table>'
            )

    def _promotion_overpriced_warning(self, rows):
        """Texto del aviso si la promoción sale más cara que los sueltos: por sucursal (lista de
        sus cajas) o, si no hay cajas, contra el precio de la ficha. Solo avisa: hay combos
        que a propósito cuestan más juntos."""
        self.ensure_one()
        if not self.is_promotion_pack or self.promotion_price_mode != "fixed":
            return False
        fmt = lambda amount: tools.format_amount(self.env, amount, self.currency_id)
        if rows:
            diffs = [promo - regular for _name, _pl, regular, promo, _ruled in rows]
            over = [diff for diff in diffs if diff > 0.005]
            if not over:
                return False
            low, high = min(over), max(over)
            amount = fmt(high) if high - low < 0.005 else _("%(low)s a %(high)s", low=fmt(low), high=fmt(high))
            return _(
                "La promoción cuesta más que comprar los productos por separado: %(amount)s más "
                "en %(count)s de %(total)s sucursales.",
                amount=amount, count=len(over), total=len(rows),
            )
        if self.promotion_pack_regular_price and self.promotion_pack_saving < -0.005:
            return _(
                "La promoción cuesta más que comprar los productos por separado: %(amount)s más "
                "que los sueltos al precio de la ficha.",
                amount=fmt(-self.promotion_pack_saving),
            )
        return False

    @api.depends("promotion_date_start", "promotion_date_end")
    @api.depends_context("tz")
    def _compute_promotion_expired(self):
        """Vencida si Válida hasta ya pasó (el último día todavía vale); Programada si
        todavía no llegó Válida desde."""
        today = fields.Date.context_today(self)
        for template in self:
            start, end = template.promotion_date_start, template.promotion_date_end
            template.promotion_expired = bool(end and end < today)
            if template.promotion_expired:
                template.promotion_status = "expired"
            elif start and start > today:
                template.promotion_status = "scheduled"
            else:
                template.promotion_status = "active"

    @api.onchange("promotion_use_dates")
    def _onchange_promotion_use_dates(self):
        """Al desmarcar la vigencia se borran las fechas: si no, seguirían aplicando ocultas."""
        if not self.promotion_use_dates:
            self.promotion_date_start = self.promotion_date_end = False

    def write(self, vals):
        """Mismo criterio que los onchange para escrituras que no pasan por el formulario."""
        if any(name in PROMOTION_PRODUCT_FIELDS or name.startswith("promotion_") for name in vals):
            self._promotion_check_manager(force=bool(vals.get("is_promotion_pack")))
        if "promotion_use_dates" in vals and not vals["promotion_use_dates"]:
            vals = dict(vals, promotion_date_start=False, promotion_date_end=False)
        if "active" in vals and not self.env.su and self and all(self.mapped("is_promotion_pack")):
            # Archivar un producto lee sus reglas de reposición (permiso de Inventario). Una
            # promoción no tiene stock: alcanza con el permiso de Promociones, ya comprobado.
            self.check_access("write")
            vals = dict(vals)
            super(ProductTemplate, self.sudo()).write({"active": vals.pop("active")})
        res = super().write(vals)
        if "promotion_pack_line_ids" in vals:
            self._promotion_merge_pack_lines()
        if {"promotion_price_mode", "promotion_discount_percent", "promotion_pack_line_ids"} & set(vals):
            self._promotion_sync_percent_price()
        return res

    def _promotion_merge_pack_lines(self):
        """Junta las líneas del mismo producto en una sola, sumando cantidades (queda la primera)."""
        for template in self:
            kept = {}
            for line in template.promotion_pack_line_ids:
                first = kept.setdefault(line.product_id, line)
                if first != line:
                    first.quantity += line.quantity
                    line.unlink()

    def _promotion_sync_percent_price(self):
        """Con % de descuento, el precio de la ficha (el que muestra la tarjeta del POS) es
        el de los sueltos con el descuento; la caja cobra sobre la lista de la sucursal."""
        for template in self.filtered(lambda t: t.is_promotion_pack and t.promotion_price_mode == "percent"):
            regular = sum(line.lst_price * line.quantity for line in template.promotion_pack_line_ids)
            price = round(regular * (1 - template.promotion_discount_percent / 100), 2)
            if regular and template.list_price != price:
                super(ProductTemplate, template).write({"list_price": price})

    def _promotion_signature(self):
        """Productos y cantidades de la promoción, sin importar el orden de las líneas."""
        totals = {}
        for line in self.sudo().promotion_pack_line_ids:
            totals[line.product_id.id] = totals.get(line.product_id.id, 0) + line.quantity
        return tuple(sorted(totals.items()))

    @api.constrains("is_promotion_pack", "active", "promotion_pack_line_ids", "promotion_company_ids",
                    "promotion_date_start", "promotion_date_end")
    def _check_promotion_duplicates(self):
        """Dos promociones activas con los mismos productos, alguna sucursal en común y
        fechas que se superponen chocan: en la caja solo se aplicaría la que más ahorra.
        Sin fechas cuenta como siempre."""
        for template in self.filtered(lambda t: t.is_promotion_pack and t.active and t.promotion_pack_line_ids):
            signature = template._promotion_signature()
            start = template.promotion_date_start or date.min
            end = template.promotion_date_end or date.max
            candidates = self.sudo().search([
                ("is_promotion_pack", "=", True),
                ("id", "!=", template.id),
                ("promotion_pack_line_ids.product_id", "=", signature[0][0]),
                ("promotion_company_ids", "in", template.sudo().promotion_company_ids.ids),
            ])
            for other in candidates:
                other_start = other.promotion_date_start or date.min
                other_end = other.promotion_date_end or date.max
                if other_start > end or start > other_end or other._promotion_signature() != signature:
                    continue
                shared = other.promotion_company_ids & template.sudo().promotion_company_ids
                if other.promotion_date_start or other.promotion_date_end:
                    period = _("entre %(start)s y %(end)s",
                               start=format_date(self.env, other.promotion_date_start) if other.promotion_date_start else _("siempre"),
                               end=format_date(self.env, other.promotion_date_end) if other.promotion_date_end else _("sin vencimiento"))
                else:
                    period = _("sin fechas (vale siempre)")
                raise ValidationError(_(
                    "Ya existe '%(other)s' con los mismos productos en %(companies)s, %(period)s. "
                    "Desactivala o cambiá las fechas o las sucursales.",
                    other=other.name, companies=", ".join(shared.mapped("name")), period=period,
                ))

    @api.constrains("promotion_date_start", "promotion_date_end")
    def _check_promotion_dates(self):
        """La fecha de fin no puede ser anterior a la de inicio."""
        for template in self:
            start, end = template.promotion_date_start, template.promotion_date_end
            if start and end and end < start:
                raise ValidationError(_("La fecha Válida hasta no puede ser anterior a Válida desde."))

    @api.constrains("is_promotion_pack", "promotion_pack_line_ids")
    def _check_promotion_pack_lines(self):
        """Un pack necesita al menos un producto."""
        if any(template.is_promotion_pack and not template.promotion_pack_line_ids for template in self):
            raise ValidationError(_("Agregá al menos un producto a la promoción."))

    @api.model_create_multi
    def create(self, vals_list):
        """El pack es un producto sin stock propio: en el POS se venden sus productos."""
        for vals in vals_list:
            if vals.get("is_promotion_pack"):
                vals.update(type="consu", is_storable=False)
                if not vals.get("promotion_company_ids"):
                    company = self.env["res.company"].browse(vals.get("company_id"))
                    vals["promotion_company_ids"] = [
                        Command.set(self._promotion_default_companies(company or None).ids)
                    ]
        templates = super().create(vals_list)
        templates._promotion_check_manager()
        templates._promotion_merge_pack_lines()
        templates._promotion_sync_percent_price()
        return templates
