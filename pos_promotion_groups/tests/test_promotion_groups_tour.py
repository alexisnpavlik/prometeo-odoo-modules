from datetime import timedelta

from odoo import Command, fields
from odoo.tests import tagged

from odoo.addons.point_of_sale.tests.test_frontend import TestPointOfSaleHttpCommon


@tagged("post_install", "-at_install")
class TestPromotionGroupsTour(TestPointOfSaleHttpCommon):
    """Grupos aplicados en la caja: N artículos cualesquiera del grupo por un precio fijo."""

    @classmethod
    def setUpClass(cls):
        """Grupo "Librería 4 x $4.000" con lápiz, goma, sacapuntas y regla, más grupos que no aplican."""
        super().setUpClass()
        config = cls.main_pos_config
        # Los controles de pos_deletion_reason_log (si está instalado) quedan ENCENDIDOS: los
        # grupos no tienen que disparar sus motivos y el cambio manual sí.
        reason_flags = {name: True for name in config._fields if name.startswith("require_reason_")}
        if reason_flags:
            config.write(reason_flags)
        cls.env.user.groups_id += cls.env.ref("pos_promotion_groups.group_promotion_group_manager")
        company = config.company_id
        Branch = cls.env["pos.promotion.group.branch"]
        Group = cls.env["pos.promotion.group"]
        branch = Branch._for_companies(company)
        other_company = cls.env["res.company"].create({"name": "PPG Otra sucursal"})
        other_branch = Branch._for_companies(other_company)

        cls.group = Group.create({
            "name": "Librería 4 x $4.000", "quantity": 4, "price": 4000,
            "branch_ids": [Command.set(branch.ids)]})
        yesterday = fields.Date.today() - timedelta(days=1)
        expired = Group.create({
            "name": "PPG Vencido 2 x $100", "quantity": 2, "price": 100, "use_dates": True,
            "date_from": yesterday - timedelta(days=10), "date_to": yesterday,
            "branch_ids": [Command.set(branch.ids)]})
        foreign = Group.create({
            "name": "PPG Ajeno 2 x $100", "quantity": 2, "price": 100,
            "branch_ids": [Command.set(other_branch.ids)]})

        values = {"available_in_pos": True, "sale_ok": True, "taxes_id": [(5, 0, 0)]}
        Product = cls.env["product.product"]

        def product(name, price, group):
            return Product.create({**values, "name": name, "list_price": price, "promotion_group_id": group.id})

        product("PPG Lápiz", 900, cls.group)
        product("PPG Goma", 1200, cls.group)
        product("PPG Sacapuntas", 1500, cls.group)
        cls.regla = product("PPG Regla", 1000, cls.group)
        # Grupo aparte con un solo producto caro: 4 x $1.800 en $4.000 es un 44% de descuento.
        cheap = Group.create({
            "name": "PPG Caro 4 x $4.000", "quantity": 4, "price": 4000,
            "branch_ids": [Command.set(branch.ids)]})
        product("PPG Caro", 1800, cheap)
        product("PPG Vencido A", 500, expired)
        product("PPG Vencido B", 500, expired)
        product("PPG Ajeno A", 500, foreign)
        product("PPG Ajeno B", 500, foreign)

        cls.company = company
        cls.product_values = values

    def test_mixed_four(self):
        """Lápiz, goma, sacapuntas y regla: $4.000 y la orden guarda el grupo en cada línea."""
        self.start_pos_tour("ppg_mixed_four_tour")
        order = self.env["pos.order"].search([("config_id", "=", self.main_pos_config.id)], order="id desc", limit=1)
        self.assertEqual(len(order.lines), 4)
        self.assertEqual(order.lines.promotion_group_id, self.group)
        self.assertTrue(all(line.promotion_group_id for line in order.lines))
        self.assertAlmostEqual(order.amount_total, 4000, places=2)

    def test_leftover_most_expensive(self):
        """4 lápices y un sacapuntas: entra el sacapuntas y sobra un lápiz a precio normal."""
        self.start_pos_tour("ppg_leftover_tour")

    def test_multiples(self):
        """8 reglas son dos veces el grupo; la novena va a precio normal."""
        self.start_pos_tour("ppg_multiples_tour")

    def test_surcharge(self):
        """4 lápices suman menos que el grupo: se cobra el precio del grupo igual."""
        self.start_pos_tour("ppg_surcharge_tour")

    def test_pack_wins(self):
        """El combo fijo de pos_promotions toma primero sus reglas; el grupo, las que sobran."""
        if self.env["ir.module.module"]._get("pos_promotions").state != "installed":
            self.skipTest("pos_promotions no está instalado")
        manager = self.env.ref("pos_promotions.group_promotion_manager", raise_if_not_found=False)
        if manager:
            self.env.user.groups_id += manager
        self.env["product.template"].create({
            **self.product_values,
            "name": "PPG Combo 2 reglas",
            "list_price": 1500,
            "is_promotion_pack": True,
            "promotion_price_mode": "fixed",
            "promotion_company_ids": [Command.set(self.company.ids)],
            "promotion_pack_line_ids": [Command.create({"product_id": self.regla.id, "quantity": 2})],
        })
        self.start_pos_tour("ppg_pack_wins_tour")

    def test_inactive_groups(self):
        """Un grupo vencido y uno de otra sucursal no se aplican."""
        self.start_pos_tour("ppg_inactive_groups_tour")

    def test_remove_line_recomputes(self):
        """Borrar una línea recalcula el grupo."""
        self.start_pos_tour("ppg_remove_line_tour")

    def test_hint_missing(self):
        """Con 3 del grupo avisa "Te falta 1"; al completar el cuarto desaparece."""
        self.start_pos_tour("ppg_hint_missing_tour")

    def test_hint_dismiss(self):
        """La × oculta la burbuja en esa orden; en una orden nueva vuelve."""
        self.start_pos_tour("ppg_hint_dismiss_tour")

    def test_hint_inactive(self):
        """Un grupo vencido o de otra sucursal no muestra burbuja."""
        self.start_pos_tour("ppg_hint_inactive_tour")

    def test_group_discount_no_reason(self):
        """Un grupo con 44% de descuento no pide motivo y cobra $4.000."""
        self._skip_without_reason_log()
        self.start_pos_tour("ppg_group_discount_no_reason_tour")

    def test_group_split_no_reason(self):
        """Cortar una línea para dejar sobrantes a precio normal no pide "Reducir cantidad"."""
        self._skip_without_reason_log()
        self.start_pos_tour("ppg_group_split_no_reason_tour")

    def test_group_surcharge_no_reason(self):
        """El recargo del grupo (sube el precio unitario) no pide "Aumentar precio"."""
        self._skip_without_reason_log()
        self.start_pos_tour("ppg_group_surcharge_no_reason_tour")

    def test_manual_discount_drops_group(self):
        """Un descuento manual del 50% sí pide motivo y la línea pierde la etiqueta del grupo."""
        self._skip_without_reason_log()
        self.start_pos_tour("ppg_manual_discount_drops_group_tour")

    def test_tax_included(self):
        """Con IVA 21% incluido en el precio el grupo cobra exacto $4.000 (y absorbe el centavo)."""
        tax = self.env["account.tax"].create({
            "name": "PPG IVA 21% incluido", "amount": 21, "amount_type": "percent",
            "price_include_override": "tax_included", "company_id": self.company.id})
        group = self.env["pos.promotion.group"].create({
            "name": "PPG IVA 4 x $4.000", "quantity": 4, "price": 4000,
            "branch_ids": [Command.set(self.env["pos.promotion.group.branch"]._for_companies(self.company).ids)]})
        for name, price in (("PPG IVA A", 999), ("PPG IVA B", 1333), ("PPG IVA C", 1777)):
            self.env["product.product"].create({
                **self.product_values, "name": name, "list_price": price,
                "taxes_id": [Command.set(tax.ids)], "promotion_group_id": group.id})
        self.start_pos_tour("ppg_tax_included_tour")
        order = self.env["pos.order"].search([("config_id", "=", self.main_pos_config.id)], order="id desc", limit=1)
        self.assertEqual(order.amount_total, 4000.00)
        self.assertTrue(all(line.promotion_group_id == group for line in order.lines))

    def _run_exact_total(self, method):
        """Grupos que no dan un porcentaje redondo: $12.000 exactos en la caja, la factura y la devolución."""
        self.company.tax_calculation_rounding_method = method
        branch = self.env["pos.promotion.group.branch"]._for_companies(self.company)
        for name, price, items in (
            ("PPG Exacto 3 x $8.000", 8000, (("PPG Exacto A", 3200), ("PPG Exacto B", 3200), ("PPG Exacto C", 3200))),
            ("PPG Recargo 3 x $4.000", 4000, (("PPG Recargo A", 1300),)),
        ):
            group = self.env["pos.promotion.group"].create({
                "name": name, "quantity": 3, "price": price, "branch_ids": [Command.set(branch.ids)]})
            for product, list_price in items:
                self.env["product.product"].create({
                    **self.product_values, "name": product, "list_price": list_price,
                    "promotion_group_id": group.id})
        self.start_pos_tour("ppg_exact_total_tour")
        order = self.env["pos.order"].search([("config_id", "=", self.main_pos_config.id)], order="id desc", limit=1)
        self.assertEqual(order.amount_total, 12000)
        order.partner_id = self.env["res.partner"].create({"name": "PPG Cliente"})
        order.action_pos_order_invoice()
        self.assertEqual(order.account_move.amount_total, 12000)
        refund = self.env["pos.order"].browse(order.refund()["res_id"])
        self.assertEqual(refund.amount_total, -12000)

    def test_exact_total_round_globally(self):
        """Impuestos redondeados por documento (Mega)."""
        self._run_exact_total("round_globally")

    def test_exact_total_round_per_line(self):
        """Impuestos redondeados por línea (el valor por defecto de Odoo)."""
        self._run_exact_total("round_per_line")

    def test_split_keeps_note(self):
        """Al partir una línea para el grupo, la parte nueva conserva la nota del cliente."""
        self.start_pos_tour("ppg_split_keeps_note_tour")

    def _skip_without_reason_log(self):
        """Saltea el test si pos_deletion_reason_log no está instalado."""
        if self.env["ir.module.module"]._get("pos_deletion_reason_log").state != "installed":
            self.skipTest("pos_deletion_reason_log no está instalado")
