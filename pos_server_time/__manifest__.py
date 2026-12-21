{
    "name": "POS - Hora del servidor",
    "version": "18.0.1.0.0",
    "category": "Sales/Point Of Sale",
    "summary": "El POS usa la hora y la zona horaria del servidor, no las de la PC de la caja",
    "description": """
        Una sola hora para todo el sistema: la del servidor.

        Hoy el POS pone la fecha de la orden y de los pagos con el reloj de la PC
        de la caja. Si la PC tiene la hora mal o otra zona horaria, la venta queda
        con un horario equivocado (y la factura, el remito y los reportes con él).

        - Al abrir la caja (y cada 5 minutos) el POS pide la hora al servidor y
          calcula cuánto se desvía el reloj de la PC. Desde ahí todo "ahora" del
          POS es la hora del servidor: orden, pagos, vigencia de promociones,
          vencimientos de cuenta corriente.
        - Las fechas se muestran (ticket incluido) en la zona horaria de la empresa
          (Argentina si no tiene), no en la de la PC ni en la del usuario: Odoo le
          copia al usuario la zona del navegador en su primer login.
        - Red de seguridad en el servidor: al sincronizar, la caja manda su hora
          actual; si difiere de la del servidor en más de 2 minutos, el servidor
          corrige la fecha de la orden y de los pagos por esa diferencia. Una
          venta hecha sin internet conserva cuándo se hizo de verdad.
    """,
    "author": "Alexis Medina",
    "website": "alexis.medn@gmail.com",
    "license": "LGPL-3",
    "depends": ["point_of_sale"],
    "assets": {
        "point_of_sale._assets_pos": [
            "pos_server_time/static/src/js/server_clock.js",
        ],
    },
    "installable": True,
    "auto_install": False,
    "application": False,
}
