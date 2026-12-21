# -*- coding: utf-8 -*-
{
    "name": "POS - Grupos de promoción",
    "version": "18.0.1.0.0",
    "category": "Sales/Point Of Sale",
    "summary": "Lleve N artículos cualesquiera de un grupo por un precio fijo",
    "description": """
        App Grupos de promoción: un grupo reúne muchos productos y fija una
        cantidad N y un precio. En la caja, cualquier combinación de N unidades
        del grupo se cobra ese precio (por ejemplo 4 artículos por $4.000).

        Módulo independiente: no depende de pos_promotions.
    """,
    "author": "Alexis Medina",
    "website": "alexis.medn@gmail.com",
    "license": "LGPL-3",
    "depends": ["point_of_sale"],
    "data": [
        "security/security.xml",
        "security/ir.model.access.csv",
        "data/promotion_group_branch_data.xml",
        "views/promotion_group_views.xml",
        "views/product_template_views.xml",
        "wizard/promotion_group_add_products_views.xml",
        "views/menu_views.xml",
    ],
    "assets": {
        "point_of_sale._assets_pos": [
            "pos_promotion_groups/static/src/js/promotion_groups.js",
            "pos_promotion_groups/static/src/xml/orderline.xml",
            "pos_promotion_groups/static/src/scss/orderline.scss",
            "pos_promotion_groups/static/src/js/promotion_group_hints.js",
            "pos_promotion_groups/static/src/js/product_screen_patch.js",
            "pos_promotion_groups/static/src/xml/promotion_group_hints.xml",
            "pos_promotion_groups/static/src/scss/promotion_group_hints.scss",
        ],
        "web.assets_tests": [
            "pos_promotion_groups/static/tests/tours/*.js",
        ],
    },
    "post_init_hook": "post_init_hook",
    "application": True,
    "installable": True,
}
