# -*- coding: utf-8 -*-


def migrate(cr, version):
    """Crea una línea por cada producto que ya estaba asignado a un grupo."""
    if not version:
        return
    cr.execute("""
        INSERT INTO pos_promotion_group_line
               (group_id, product_tmpl_id, create_uid, write_uid, create_date, write_date)
        SELECT promotion_group_id, id, 1, 1, now() AT TIME ZONE 'UTC', now() AT TIME ZONE 'UTC'
          FROM product_template
         WHERE promotion_group_id IS NOT NULL
         ORDER BY promotion_group_id, id
        ON CONFLICT (product_tmpl_id) DO NOTHING
    """)
