# -*- coding: utf-8 -*-
{
    "name": "POS - Promociones en grupo",
    "version": "18.0.1.2.0",
    "category": "Sales/Point Of Sale",
    "summary": "Lleve N artículos cualesquiera de un grupo por un precio fijo",
    "description": """
        App Promociones en grupo: un grupo reúne muchos productos y fija una
        cantidad N y un precio. En la caja, cualquier combinación de N unidades
        del grupo se cobra ese precio (por ejemplo 4 artículos por $4.000).
        Los productos se agregan como líneas en el grupo, por nombre o código de
        barras, o desde la ficha del producto. Un producto que ya está en otro
        grupo no se puede agregar. Las sucursales donde vale y los
        avisos en el POS se configuran en el propio grupo.

        Reparto proporcional: el descuento es el mismo porcentaje sobre todas
        las unidades (si el grupo cobra más que la lista, es un recargo
        proporcional). Entran primero las unidades más caras y se aplica por
        múltiplos de N; el centavo sobrante lo absorbe la última línea.

        Impuestos: con IVA incluido en el precio (lo habitual) el grupo cobra
        exacto el precio fijado. Si un producto tiene un impuesto NO incluido,
        el precio del grupo se toma antes de impuestos y el impuesto se suma.

        Los productos con lote o número de serie no entran en los grupos.

        Convivencia con pos_promotions (sin depender de él): un combo fijo
        gana y el grupo toma lo que sobra; los chequeos son blandos, solo si
        el módulo está instalado.

        El descuento se guarda con 8 decimales en la caja y sin redondear en la
        factura, para que el total del grupo dé exacto; en pantalla se ve con 2.
        Al instalarlo sube la precisión decimal "Discount" a 4 decimales. pos_deletion_reason_log reconoce los
        cambios de precio, descuento y partición de línea hechos por un grupo
        y no pide motivo por ellos.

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
        "views/menu_views.xml",
        "views/report_invoice.xml",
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
