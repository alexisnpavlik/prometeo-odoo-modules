# -*- coding: utf-8 -*-
{
    "name": "Balance del Negocio",
    "version": "18.0.1.0.0",
    "category": "Accounting",
    "summary": "Registro de gastos, ingresos, retiros y ajustes de caja con dashboard de ganancia neta",
    "description": """
        Control de gestión propio: cuentas de dinero (caja, banco, billeteras), categorías
        de ingreso y gasto, y movimientos manuales con historial.

        El dashboard junta lo cargado a mano con las ventas POS, facturas, cobros de
        cuenta corriente y compras para mostrar la ganancia neta del período.

        No genera asientos contables ni toca la contabilidad fiscal.
    """,
    "author": "Alexis Medina",
    "website": "alexis.medn@gmail.com",
    "license": "LGPL-3",
    "depends": ["base", "mail", "web", "point_of_sale"],
    "data": [
        "security/security.xml",
        "security/ir.model.access.csv",
        "data/ir_sequence.xml",
        "data/bbl_category_data.xml",
        "views/bbl_adjust_wizard_views.xml",
        "views/res_config_settings_views.xml",
        "views/pos_payment_method_views.xml",
        "views/account_journal_views.xml",
        "views/dashboard_views.xml",
        "views/bbl_account_views.xml",
        "views/bbl_category_views.xml",
        "views/bbl_move_views.xml",
        "views/menu_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "business_balance/static/src/css/dashboard.css",
            "business_balance/static/src/js/dashboard.js",
            "business_balance/static/src/xml/dashboard.xml",
        ],
    },
    "installable": True,
    "auto_install": False,
    "application": True,
}
