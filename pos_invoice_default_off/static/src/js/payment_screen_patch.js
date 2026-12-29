import { PaymentScreen } from "@point_of_sale/app/screens/payment_screen/payment_screen";
import { patch } from "@web/core/utils/patch";

patch(PaymentScreen.prototype, {
    /**
     * Deja 'Facturar' destildado al abrir el pago, salvo en el reembolso de una
     * venta facturada: ahí queda tildado para que salga la nota de crédito.
     */
    onMounted() {
        super.onMounted();
        if (this.currentOrder && !this.currentOrder.finalized) {
            this.currentOrder.to_invoice = this.currentOrder.lines.some((line) =>
                Boolean(line.refunded_orderline_id?.order_id?.raw.account_move)
            );
        }
    },
});
