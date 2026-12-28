# -*- coding: utf-8 -*-
{
    "name": "Puestos de usuario",
    "version": "18.0.1.3.0",
    "category": "Administration",
    "summary": "Un puesto por usuario: define todos sus permisos de una vez",
    "description": """
        Agrega el campo Puesto a la ficha del usuario. Al elegirlo, el usuario queda
        exactamente con los permisos del puesto: suma los que faltan y saca los que
        sobran. Antes de guardar se ve qué gana y qué pierde.

        Puestos de fábrica: Owner, Administración, Supervisor, Compras / Rubro y Cajero.
        Se editan en Ajustes > Usuarios y compañías > Puestos; al cambiar un puesto se
        actualizan los usuarios que lo tienen.

        Instalarlo no cambia a ningún usuario: el puesto se asigna a mano. Las sucursales
        de cada usuario tampoco se tocan.

        Incluye el permiso "Notas de crédito desde Facturas": un botón en la factura de
        cliente que emite la nota por el total, sin dar Contabilidad / Facturación.
    """,
    "author": "Alexis Medina",
    "website": "alexis.medn@gmail.com",
    "license": "LGPL-3",
    "depends": ["account"],
    "data": [
        "security/security.xml",
        "security/ir.model.access.csv",
        "data/user_job_role_data.xml",
        "views/user_job_role_views.xml",
        "views/res_users_views.xml",
        "views/credit_note_views.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "auto_install": False,
    "application": False,
}
