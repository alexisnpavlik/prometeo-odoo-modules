/** @odoo-module **/

import { PosOrder } from "@point_of_sale/app/models/pos_order";
import { PosOrderline } from "@point_of_sale/app/models/pos_order_line";
import { Orderline } from "@point_of_sale/app/generic_components/orderline/orderline";
import { PosStore } from "@point_of_sale/app/store/pos_store";
import { formatCurrency } from "@point_of_sale/app/models/utils/currency";
import { patch } from "@web/core/utils/patch";
import { roundDecimals } from "@web/core/utils/numbers";

// Con menos decimales el total del grupo no cierra: 3 artículos de $3.200 por $8.000 daban $7.999,99.
const DISCOUNT_DIGITS = 8;

const recordId = (value) => (value && typeof value === "object" ? value.id : value);

/** Fecha "AAAA-MM-DD" de un campo date cargado en el POS (texto o luxon). */
const dateKey = (value) => (value && typeof value === "object" ? value.toFormat("yyyy-MM-dd") : String(value).slice(0, 10));

// La línea valida la forma de sus datos (en modo debug falla con una clave desconocida).
Orderline.props.line.shape.promotionGroup = { type: String, optional: true };

let packsHooked = false;

/**
 * Si pos_promotions está instalado, después de cada recálculo de sus combos recalcula
 * los grupos. Se engancha al iniciar la caja (con todos los módulos ya cargados) para
 * quedar por fuera de su método sin importar en qué orden cargó Odoo los dos módulos:
 * así el último recálculo siempre es el de los grupos y el resultado es el mismo.
 */
function hookPromotionPacks() {
    if (packsHooked || typeof PosOrder.prototype.applyPromotionPacks !== "function") {
        return;
    }
    packsHooked = true;
    patch(PosOrder.prototype, {
        /** Combos de pos_promotions y, después, los grupos sobre las líneas que quedaron libres. */
        applyPromotionPacks() {
            const res = super.applyPromotionPacks(...arguments);
            if (!this._applyingPromotionGroups) {
                this.applyPromotionGroups();
            }
            return res;
        },
    });
}

patch(PosOrder.prototype, {
    /** Fecha de hoy "AAAA-MM-DD" con luxon (la del servidor si hay módulo de hora del servidor). */
    _getPromotionGroupToday() {
        return luxon.DateTime.now().toFormat("yyyy-MM-dd");
    },

    /** Grupos de la sucursal vigentes hoy: [{group, quantity, price}]. */
    getActivePromotionGroups() {
        const today = this._getPromotionGroupToday();
        return this.models["pos.promotion.group"]
            .getAll()
            .filter((group) => group.quantity >= 2 && group.price > 0)
            .filter((group) =>
                !group.use_dates ||
                ((!group.date_from || dateKey(group.date_from) <= today) &&
                    (!group.date_to || today <= dateKey(group.date_to))))
            .map((group) => ({ group, quantity: group.quantity, price: group.price }));
    },

    /** Líneas que puede tocar un grupo: ventas a precio de lista sin descuento del cajero, combo fijo ni lote/serie. */
    _isPromotionGroupCandidate(line) {
        return (
            line.get_quantity() > 0 &&
            line.price_type !== "manual" &&
            !line.refunded_orderline_id &&
            !line.combo_parent_id &&
            !line.combo_line_ids?.length &&
            !line.promotion_pack_tmpl_id &&
            !line.isLotTracked?.() &&
            !line.pack_lot_ids?.length &&
            (!line.get_discount() || Boolean(line.promotion_group_id))
        );
    },

    /** Saca el grupo de sus líneas: descuento 0 y precio de la lista de la orden. */
    _resetPromotionGroupLines() {
        for (const line of this.get_orderlines()) {
            if (!line.promotion_group_id) {
                continue;
            }
            line.set_discount(0);
            if (line.price_type !== "manual") {
                const listPrice = line.product_id.get_price(
                    this.pricelist_id, line.get_quantity(), line.price_extra || 0
                );
                if (Number.isFinite(listPrice)) {
                    line.set_unit_price(listPrice);
                }
            }
            line.update({ promotion_group_id: false });
        }
    },

    /** Parte la línea: queda con `qty` unidades y el resto va a una línea nueva sin descuento (la devuelve). */
    _splitPromotionGroupLine(line, qty) {
        const rest = line.get_quantity() - qty;
        line.set_quantity(qty, true);
        return this.models["pos.order.line"].create({
            order_id: this,
            product_id: line.product_id,
            qty: rest,
            price_unit: line.price_unit,
            price_type: line.price_type,
            price_extra: line.price_extra,
            full_product_name: line.full_product_name,
            tax_ids: line.tax_ids.map((tax) => ["link", tax]),
            attribute_value_ids: (line.attribute_value_ids || []).map((value) => ["link", value]),
            customer_note: line.customer_note || "",
            note: line.note || "",
        });
    },

    /** Aplica un grupo a sus líneas candidatas: las unidades más caras primero, `floor(unidades / N)` veces. */
    _applyPromotionGroup({ group, quantity, price }, candidates) {
        // Orden estable: a igual precio queda el orden de las líneas en la orden.
        const lines = candidates
            .filter((line) => recordId(line.product_id.promotion_group_id) === group.id)
            .map((line, index) => ({ line, index, unitPrice: line.get_unit_price() }))
            .sort((a, b) => b.unitPrice - a.unitPrice || a.index - b.index);
        const units = lines.reduce((acc, { line }) => acc + Math.floor(line.get_quantity()), 0);
        const times = Math.floor(units / quantity);
        if (!(times > 0)) {
            return;
        }
        let remaining = times * quantity;
        const taken = [];
        let base = 0;
        for (const entry of lines) {
            if (remaining <= 0) {
                break;
            }
            const take = Math.min(Math.floor(entry.line.get_quantity()), remaining);
            if (take <= 0) {
                continue;
            }
            taken.push({ ...entry, take });
            base += take * entry.unitPrice;
            remaining -= take;
        }
        // Productos a $0 en la lista: no hay sobre qué repartir el precio del grupo.
        if (!(base > 0)) {
            return;
        }
        const ratio = 1 - (times * price) / base;
        const total = times * price;
        // Descuento: mismo % en todas las unidades. Recargo: Odoo no acepta descuentos
        // negativos, se sube el precio unitario en la misma proporción.
        const surcharge = ratio < 0;
        const currencyDigits = this.currency?.decimal_places ?? 2;
        const priceDigits = this.models["decimal.precision"].find((dp) => dp.name === "Product Price")?.digits ?? 2;
        const discountFor = (unitPrice, amount) =>
            Math.min(Math.max(roundDecimals((1 - amount / unitPrice) * 100, DISCOUNT_DIGITS), 0), 100);
        const commonValue = (unitPrice) =>
            surcharge ? roundDecimals(unitPrice * (1 - ratio), priceDigits) : roundDecimals(ratio * 100, DISCOUNT_DIGITS);
        // Con redondeo global Odoo suma las líneas sin redondear: acá se suma igual que él.
        const roundPerLine = this.company.tax_calculation_rounding_method === "round_per_line";
        const amountOf = (unitPrice, take, value) => {
            const amount = take * (surcharge ? value : unitPrice * (1 - value / 100));
            return surcharge || roundPerLine ? roundDecimals(amount, currencyDigits) : amount;
        };
        const apply = (line, value) => {
            if (surcharge) {
                line.set_unit_price(value);
            } else {
                line.set_discount(value);
            }
            line.update({ promotion_group_id: group });
        };

        let charged = 0;
        taken.forEach(({ line, take, unitPrice }, position) => {
            if (take < line.get_quantity()) {
                this._splitPromotionGroupLine(line, take);
            }
            const value = commonValue(unitPrice);
            if (position < taken.length - 1) {
                apply(line, value);
                charged += amountOf(unitPrice, take, value);
                return;
            }
            // La última (la más barata) absorbe el redondeo para que el grupo dé exacto al centavo.
            if (!surcharge) {
                apply(line, discountFor(unitPrice, (total - charged) / take));
                return;
            }
            const rest = roundDecimals(total - charged, currencyDigits);
            const exact = roundDecimals(rest / take, priceDigits);
            if (take === 1 || amountOf(unitPrice, take, exact) === rest) {
                apply(line, exact);
                return;
            }
            // Recargo que no cierra repartido (el precio tiene 2 decimales): una unidad sola se lleva la diferencia.
            const single = this._splitPromotionGroupLine(line, take - 1);
            apply(line, value);
            apply(single, roundDecimals(rest - amountOf(unitPrice, take - 1, value), priceDigits));
        });
    },

    /**
     * Recalcula los grupos de toda la orden: los saca, deja que pos_promotions (si está)
     * tome primero las líneas de sus combos fijos y aplica los grupos sobre el resto.
     */
    applyPromotionGroups() {
        if (
            this._applyingPromotionGroups ||
            this._promotionGroupsPaused ||
            this._applyingPromotionPacks ||
            this.finalized
        ) {
            return;
        }
        this._applyingPromotionGroups = true;
        try {
            this._resetPromotionGroupLines();
            if (typeof this.applyPromotionPacks === "function") {
                this.applyPromotionPacks();
            }
            // Al partir líneas cambia la cantidad: que pos_promotions no recalcule a mitad de camino.
            const packsPaused = this._promotionPacksPaused;
            this._promotionPacksPaused = true;
            try {
                const candidates = this.get_orderlines().filter((line) => this._isPromotionGroupCandidate(line));
                for (const active of this.getActivePromotionGroups()) {
                    this._applyPromotionGroup(active, candidates);
                }
            } finally {
                this._promotionPacksPaused = packsPaused;
            }
        } finally {
            this._applyingPromotionGroups = false;
        }
    },

    /** Borrar una línea recalcula los grupos. */
    removeOrderline(line) {
        const res = super.removeOrderline(...arguments);
        this.applyPromotionGroups();
        return res;
    },

    /** Cambiar la lista de precios recalcula los grupos sobre los precios nuevos. */
    set_pricelist(pricelist) {
        const res = super.set_pricelist(...arguments);
        this.applyPromotionGroups();
        return res;
    },
});

patch(PosOrderline.prototype, {
    /** Un descuento o precio puesto a mano (fuera del recálculo) saca la línea del grupo. */
    _dropPromotionGroupOnManualChange() {
        if (
            this.promotion_group_id &&
            !this._settingPromotionGroupQuantity &&
            !this.order_id?._applyingPromotionGroups
        ) {
            this.update({ promotion_group_id: false });
        }
    },

    /** Descuento para mostrar: 2 decimales (el guardado lleva más para que el total cierre). */
    get_discount_str() {
        const shown = roundDecimals(this.discount || 0, 2);
        // Un 99,999% no es gratis: Odoo muestra "Free" cuando el texto es "100".
        return shown ? String(shown === 100 && this.discount < 100 ? 99.99 : shown) : "";
    },

    /** Descuento: si no lo puso el recálculo, la línea sale del grupo. */
    set_discount(discount) {
        const res = super.set_discount(...arguments);
        this._dropPromotionGroupOnManualChange();
        return res;
    },

    /** Precio: si no lo puso el recálculo, la línea sale del grupo. */
    set_unit_price(price) {
        const res = super.set_unit_price(...arguments);
        this._dropPromotionGroupOnManualChange();
        return res;
    },

    /** Cantidad: Odoo vuelve a poner el precio de lista (no es un cambio manual) y se recalcula. */
    set_quantity(quantity, keep_price) {
        this._settingPromotionGroupQuantity = true;
        let res;
        try {
            res = super.set_quantity(...arguments);
        } finally {
            this._settingPromotionGroupQuantity = false;
        }
        this.order_id?.applyPromotionGroups();
        return res;
    },

    /** Nombre del grupo en la línea y precio de lista tachado si el grupo puso descuento. */
    getDisplayData() {
        const data = super.getDisplayData();
        const group = this.promotion_group_id;
        if (group) {
            data.promotionGroup = group.name || "";
            if (this.get_discount()) {
                data.oldUnitPrice = formatCurrency(this.getUnitDisplayPriceBeforeDiscount(), this.currency);
            }
        }
        return data;
    },
});

patch(PosStore.prototype, {
    /** Al iniciar la caja engancha los grupos al recálculo de combos de pos_promotions. */
    async setup() {
        hookPromotionPacks();
        return await super.setup(...arguments);
    },

    /** Pausa los grupos mientras Odoo agrega la línea y después recalcula. */
    async addLineToOrder(vals, order, opts = {}, configure = true) {
        // Al sumar a una línea existente, la nueva todavía está en la orden: el recálculo la contaría dos veces.
        order._promotionGroupsPaused = true;
        let line;
        try {
            line = await super.addLineToOrder(...arguments);
        } finally {
            order._promotionGroupsPaused = false;
        }
        order.applyPromotionGroups();
        return line;
    },
});

patch(PosOrder.prototype, {
    /** Avisos de grupos incompletos: [{groupId, name, missing, price}], hasta 3, los que menos faltan primero. */
    getPromotionGroupHints() {
        if (this.finalized) {
            return [];
        }
        const loose = new Map();
        for (const line of this.get_orderlines()) {
            const groupId = recordId(line.product_id.promotion_group_id);
            if (!groupId || line.promotion_group_id || !this._isPromotionGroupCandidate(line)) {
                continue;
            }
            loose.set(groupId, (loose.get(groupId) || 0) + Math.floor(line.get_quantity()));
        }
        const dismissed = this.uiState.dismissedPromotionGroupHints || [];
        return this.getActivePromotionGroups()
            .filter(({ group, quantity }) => !dismissed.includes(group.id) && (loose.get(group.id) || 0) % quantity > 0)
            .map(({ group, quantity, price }) => ({
                groupId: group.id,
                name: group.name,
                missing: quantity - ((loose.get(group.id) || 0) % quantity),
                price,
            }))
            .sort((a, b) => a.missing - b.missing)
            .slice(0, 3);
    },
});
