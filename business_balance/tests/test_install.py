# -*- coding: utf-8 -*-
from odoo.tests import tagged

from .common import BblCommon


@tagged("post_install", "-at_install")
class TestBblInstall(BblCommon):
    """Instalación: categorías de gasto, modelos eliminados y detección de IVA."""

    def test_default_categories(self):
        names = self.env["bbl.category"].search([]).mapped("name")
        for name in ("Alquiler", "Sueldos", "Servicios", "Impuestos", "Otros gastos"):
            self.assertIn(name, names)
        self.assertNotIn("Otros ingresos", names)
        self.assertNotIn("category_type", self.env["bbl.category"]._fields)

    def test_removed_models(self):
        for model in ("bbl.account", "bbl.move", "bbl.adjust.wizard"):
            self.assertNotIn(model, self.env)

    def test_vat_registered_without_l10n_ar(self):
        # Sin l10n_ar instalado toda empresa cuenta como Responsable Inscripto.
        self.assertTrue(self.company._bbl_is_vat_registered())
