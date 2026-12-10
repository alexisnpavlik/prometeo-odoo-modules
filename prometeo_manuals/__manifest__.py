{
    "name": "Manuales Prometeo",
    "version": "18.0.1.0.0",
    "category": "Productivity",
    "summary": "App Manuales: muestra el sitio de manuales de Prometeo ERP dentro de Odoo",
    "description": """
        Agrega la app "Manuales" al menú principal. Muestra embebido el sitio
        https://manuales.prometeo.com.ar/, así los manuales nuevos aparecen solos
        a medida que se publican. Los PDF se abren en otra pestaña.

        La URL se configura en el parámetro del sistema prometeo_manuals.url.
    """,
    "author": "Alexis Medina",
    "website": "https://prometeo.com.ar/",
    "license": "LGPL-3",
    "depends": ["web"],
    "data": [
        "data/ir_config_parameter.xml",
        "views/menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "prometeo_manuals/static/src/manuals_viewer.js",
            "prometeo_manuals/static/src/manuals_viewer.xml",
            "prometeo_manuals/static/src/manuals_viewer.scss",
        ],
    },
    "installable": True,
    "auto_install": False,
    "application": True,
}
