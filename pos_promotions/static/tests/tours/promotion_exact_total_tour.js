/** @odoo-module **/

import * as ProductScreen from "@point_of_sale/../tests/tours/utils/product_screen_util";
import * as PaymentScreen from "@point_of_sale/../tests/tours/utils/payment_screen_util";
import * as ReceiptScreen from "@point_of_sale/../tests/tours/utils/receipt_screen_util";
import * as Dialog from "@point_of_sale/../tests/tours/utils/dialog_util";
import * as Chrome from "@point_of_sale/../tests/tours/utils/chrome_util";
import { registry } from "@web/core/registry";

/** Agrega el producto `times` veces tocando su tarjeta. */
function add(name, times = 1) {
    return Array.from({ length: times }, () => ProductScreen.clickDisplayedProduct(name)).flat();
}

/** Compara el total al centavo y que ningún descuento se muestre con más de 2 decimales. */
function totalIs(amount) {
    return {
        content: `total ${amount}`,
        trigger: ".product-list",
        run: () => {
            const order = window.posmodel.get_order();
            const total = order.get_total_with_tax();
            const lines = order.get_orderlines().map((l) => [l.product_id.name, l.qty, l.price_unit, l.discount]);
            if (Math.round(total * 100) !== Math.round(amount * 100)) {
                throw new Error(`pos_promotions: esperaba ${amount}, hay ${total} ${JSON.stringify(lines)}`);
            }
            const long = order.get_orderlines().map((l) => l.get_discount_str()).find((d) => /\.\d{3}/.test(d));
            if (long) {
                throw new Error(`pos_promotions: descuento con decimales de más en pantalla: ${long}`);
            }
        },
    };
}

registry.category("web_tour.tours").add("pos_promotion_exact_total_tour", {
    steps: () =>
        [
            Chrome.startPoS(),
            Dialog.confirm("Open Register"),
            add("PX Taza", 3),
            totalIs(4000),
            add("PX Mate"),
            add("PX Bombilla", 2),
            totalIs(8000),
            add("PX Vela", 3),
            totalIs(12000),
            add("PX Rosa"),
            add("PX Clavel", 2),
            totalIs(13000),
            // Agregar una unidad suelta y sacarla recalcula todo y vuelve al mismo total.
            add("PX Vela"),
            totalIs(14300),
            {
                content: "sacar la vela suelta",
                trigger: ".product-list",
                run: () => {
                    const order = window.posmodel.get_order();
                    order.removeOrderline(order.get_orderlines().find(
                        (l) => l.product_id.name === "PX Vela" && !l.promotion_pack_tmpl_id
                    ));
                },
            },
            totalIs(13000),
            ProductScreen.clickPayButton(),
            PaymentScreen.clickPaymentMethod("Bank"),
            PaymentScreen.clickValidate(),
            ReceiptScreen.isShown(),
        ].flat(),
});
