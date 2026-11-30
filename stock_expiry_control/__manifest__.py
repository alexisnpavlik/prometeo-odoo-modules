{
    "name": "Vencimientos",
    "version": "18.0.1.0.0",
    "category": "Inventory/Inventory",
    "summary": "Fechas de vencimiento desde la orden de compra, alertas por sucursal y revisión en góndola",
    "description": """
Carga de fechas de vencimiento (con cantidad) desde cada línea de la orden de
compra, app propia "Vencimientos" con calendario y lista de lo que está por
vencer, alerta diaria como actividad para los responsables de cada sucursal y
revisión con tres botones: Quedan unidades / Retirar mercadería / Todo vendido.
No usa lotes ni toca el stock ni el POS.
    """,
    "author": "Alexis Medina",
    "website": "alexis.medn@gmail.com",
    "license": "LGPL-3",
    "depends": ["purchase_stock", "mail"],
    "data": [
        "security/security.xml",
        "security/ir.model.access.csv",
        "data/mail_activity_type.xml",
        "data/ir_cron.xml",
        "views/purchase_order_views.xml",
        "views/stock_expiry_entry_views.xml",
        "views/stock_expiry_review_views.xml",
        "wizard/stock_expiry_review_wizard_views.xml",
        "views/res_config_settings_views.xml",
        "views/menu_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "stock_expiry_control/static/src/js/expiry_badge_service.js",
            "stock_expiry_control/static/src/js/expiry_cell_picker.js",
            "stock_expiry_control/static/src/scss/expiry_badge.scss",
            "stock_expiry_control/static/src/scss/purchase_line_expiry.scss",
        ],
    },
    "installable": True,
    "auto_install": False,
    "application": True,
}
