from odoo import Command
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestPosData(TransactionCase):
    """Carga de grupos y campos en los datos de la sesión del POS."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.other_company = cls.env["res.company"].create({"name": "PPG Otra sucursal"})
        cls.env["pos.promotion.group.branch"]._sync_branches()
        Branch = cls.env["pos.promotion.group.branch"]
        Group = cls.env["pos.promotion.group"]
        cls.group = Group.create({
            "name": "PPG Cargado", "quantity": 4, "price": 4000,
            "branch_ids": [Command.set(Branch.search([("company_id", "=", cls.company.id)]).ids)]})
        cls.group_other = Group.create({
            "name": "PPG Otra", "quantity": 3, "price": 3000,
            "branch_ids": [Command.set(Branch.search([("company_id", "=", cls.other_company.id)]).ids)]})
        cls.group_archived = Group.create({
            "name": "PPG Archivado", "quantity": 2, "price": 2000, "active": False,
            "branch_ids": [Command.set(Branch.search([("company_id", "=", cls.company.id)]).ids)]})
        cls.category = cls.env["pos.category"].create({"name": "PPG Categoría ajena"})
        cls.product = cls.env["product.product"].create({
            "name": "PPG Producto", "list_price": 1000, "available_in_pos": True, "sale_ok": True,
            "promotion_group_id": cls.group.id})
        cls.config = cls.env["pos.config"].create({"name": "PPG Caja", "company_id": cls.company.id})

    def _session(self):
        """Sesión abierta de la caja de prueba."""
        self.config.open_ui()
        return self.config.current_session_id

    def test_loads_company_groups(self):
        data = self._session().load_data(["pos.config", "pos.order", "pos.order.line", "pos.promotion.group", "product.product"], only_data=True)
        loaded = data["pos.promotion.group"]["data"]
        self.assertEqual([g["id"] for g in loaded], [self.group.id])
        self.assertEqual(set(data["pos.promotion.group"]["fields"]),
                         {"id", "name", "quantity", "price", "use_dates", "date_from", "date_to"})
        self.assertIn("promotion_group_id", data["product.product"]["fields"])
        self.assertIn("promotion_group_id", data["pos.order.line"]["fields"])

    def test_missing_products_loaded(self):
        products = []
        self.env["product.product"]._add_missing_products(
            products, self.config.id, {"pos.order.line": {"data": []}})
        self.assertIn(self.product.id, [p["id"] for p in products])

    def test_limited_categories(self):
        self.config.write({"limit_categories": True, "iface_available_categ_ids": [Command.set([self.category.id])]})
        domain = self.config._get_available_product_domain()
        found = self.env["product.product"].search(domain)
        self.assertIn(self.product, found)

    def test_line_field_saved(self):
        session = self._session()
        uid = "00001-001-0001"
        line = {
            "product_id": self.product.id, "qty": 1, "price_unit": 1000, "price_subtotal": 1000,
            "price_subtotal_incl": 1000, "discount": 0, "tax_ids": [], "promotion_group_id": self.group.id,
        }
        order = {
            "name": "PPG/1", "pos_reference": uid, "session_id": session.id, "amount_paid": 0,
            "amount_total": 1000, "amount_tax": 0, "amount_return": 0, "lines": [Command.create(line)],
            "payment_ids": [], "uuid": "ppg-uuid-1", "user_id": self.env.uid, "company_id": self.company.id,
            "date_order": "2026-12-21 12:00:00", "fiscal_position_id": False, "pricelist_id": False,
            "sequence_number": 1, "to_invoice": False, "state": "draft", "partner_id": False,
        }
        result = self.env["pos.order"].sync_from_ui([order])
        saved = self.env["pos.order"].browse(result["pos.order"][0]["id"])
        self.assertEqual(saved.lines.promotion_group_id, self.group)
