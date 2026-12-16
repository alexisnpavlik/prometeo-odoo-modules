# -*- coding: utf-8 -*-
{
    "name": "Rentabilidad",
    "version": "18.0.2.0.0",
    "category": "Accounting",
    "summary": "Rentabilidad del negocio: ventas, compras y gastos en una pantalla",
    "description": """
        Pantalla única para saber si el negocio es rentable:
        Ganancia = Ventas (POS y facturas) - Compras confirmadas - Gastos.

        Los gastos se cargan y editan en la misma pantalla; los gastos fijos
        (alquiler, sueldos, servicios) se generan solos cada mes.

        No genera asientos contables ni toca la contabilidad fiscal.
    """,
    "author": "Alexis Medina",
    "website": "alexis.medn@gmail.com",
    "license": "LGPL-3",
    "depends": ["base", "mail", "web", "point_of_sale"],
    "data": [
        "security/security.xml",
        "security/ir.model.access.csv",
        "data/bbl_category_data.xml",
        "data/ir_cron.xml",
        "views/res_config_settings_views.xml",
        "views/dashboard_views.xml",
        "views/bbl_category_views.xml",
        "views/bbl_expense_views.xml",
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
