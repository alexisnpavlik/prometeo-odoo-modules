/** @odoo-module **/

import { Component } from "@odoo/owl";
import { usePos } from "@point_of_sale/app/store/pos_hook";

/** Burbujas con los grupos de promoción que la orden arrancó y no completó; la × las descarta en esa orden. */
export class PromotionGroupHints extends Component {
    static template = "pos_promotion_groups.PromotionGroupHints";
    static props = {};

    /** Toma el POS. */
    setup() {
        this.pos = usePos();
    }

    /** Orden activa. */
    get order() {
        return this.pos.get_order();
    }

    /** Avisos de la orden activa. */
    get hints() {
        return this.order?.getPromotionGroupHints() || [];
    }

    /** "Te falta 1 para <grupo>" o "Te faltan N para <grupo>". */
    hintText(hint) {
        return `${hint.missing === 1 ? "Te falta 1" : `Te faltan ${hint.missing}`} para ${hint.name}`;
    }

    /** Importe con la moneda del POS. */
    formatCurrency(amount) {
        return this.env.utils.formatCurrency(amount);
    }

    /** Descarta el aviso para esta orden. */
    onClose(hint) {
        const uiState = this.order.uiState;
        uiState.dismissedPromotionGroupHints = [...(uiState.dismissedPromotionGroupHints || []), hint.groupId];
    }
}
