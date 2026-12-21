{
    "name": "Hora del servidor",
    "version": "18.0.1.1.0",
    "category": "Hidden/Tools",
    "summary": "Todo Odoo (backend y POS) usa la hora del servidor y una zona horaria única, elegida en Ajustes",
    "description": """
        Una sola hora para todo el sistema: la del servidor, en la zona elegida en Ajustes.

        Sin esto, cada PC pone lo suyo: la pantalla muestra las horas con la zona
        del navegador, los filtros "Hoy" y los tableros usan el reloj de la PC, el
        POS guarda la fecha de la orden y de los pagos con ese reloj, y Odoo le
        copia al usuario la zona del navegador en su primer login (con la que el
        servidor arma PDFs, mails y la fecha de las facturas).

        - Zona horaria: se elige en Ajustes > Hora del servidor (por defecto
          Argentina/Buenos Aires). Al guardar, y al instalar o crear usuarios,
          todos quedan con esa zona. Los cambios de zona del usuario se ignoran,
          incluido el del primer login.
        - Reloj: al cargar Odoo (backend o POS) y cada 5 minutos se pide la hora
          al servidor y se compensa el desfase de la PC. Todo "ahora" de luxon
          pasa a ser la hora del servidor, y las fechas se muestran en la zona
          elegida.
        - POS, red de seguridad: al sincronizar, la caja manda su hora; si difiere
          del servidor en más de 2 minutos, el servidor corrige la fecha de la
          orden y de los pagos. Una venta hecha sin internet conserva su hora real.
    """,
    "author": "Alexis Medina",
    "website": "alexis.medn@gmail.com",
    "license": "LGPL-3",
    "depends": ["web", "point_of_sale"],
    "data": [
        "views/res_config_settings_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "server_time/static/src/js/server_clock.js",
        ],
        "point_of_sale._assets_pos": [
            "server_time/static/src/js/server_clock.js",
            "server_time/static/src/js/pos_store.js",
        ],
    },
    "post_init_hook": "post_init_hook",
    "installable": True,
    "auto_install": False,
    "application": False,
}
