/** @odoo-module **/

import { PosStore } from "@point_of_sale/app/store/pos_store";
import { patch } from "@web/core/utils/patch";
import { _t } from "@web/core/l10n/translation";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { askReason, logEvent, snapshotOrder } from "./control_logger";

patch(PosStore.prototype, {
    /**
     * Bloquea el paso a la pantalla de pago si alguna línea tiene precio
     * unitario 0 (producto sin precio cargado) o negativo, cada uno con su
     * propio toggle de configuración. Se excluyen las líneas que legítimamente
     * van en 0 o negativo: hijos de combo (el precio lo lleva la línea padre),
     * componentes de pack (pos_product_pack los explota a precio 0 cuando el
     * pack está configurado con pack_component_price 'ignored' o 'totalized';
     * el campo no existe si ese módulo no está instalado y la exclusión queda
     * inerte), líneas de recompensa (loyalty) y la línea del producto de descuento global
     * (pos_discount la agrega a precio negativo) — si no se excluyera, aplicar un
     * descuento global dejaría la orden imposible de cobrar.
     */
    async pay() {
        // Resolver acá los cambios pendientes de la línea seleccionada (cantidad,
        // descuento, precio). Normalmente se resuelven al deseleccionar la línea,
        // pero si el cajero edita y va derecho a Cobrar nunca se deselecciona:
        // sin esto, el cambio se cobraría sin pedir motivo ni quedar registrado.
        // Acá sí se espera (a diferencia de selectOrderLine) porque el cobro debe
        // quedar bloqueado hasta que el motivo esté resuelto.
        await this._resolvePendingLineChanges(this.get_order());

        const order = this.get_order();
        const discountProduct = this.config.discount_product_id;
        const lines = (order?.get_orderlines() || []).filter(
            (line) =>
                !line.combo_parent_id &&
                !line.is_pack_component &&
                !line.is_reward_line &&
                line.get_product() !== discountProduct
        );
        const blockZero = this.config.block_zero_price_payment;
        const blockNegative = this.config.block_negative_price_payment;
        const badLines = lines.filter((line) => {
            const price = line.get_unit_price();
            return (blockZero && price === 0) || (blockNegative && price < 0);
        });
        if (badLines.length) {
            const names = badLines
                .map((l) => l.get_full_product_name?.() || l.get_product()?.display_name || "")
                .filter(Boolean)
                .join(", ");
            this.env.services.dialog.add(AlertDialog, {
                title: _t("No se puede cobrar"),
                body: _t(
                    "Hay %s producto(s) con precio 0 o negativo en la orden (%s). " +
                        "Cargá el precio correcto antes de cobrar.",
                    badLines.length,
                    names
                ),
            });
            return;
        }

        // Motivo de reembolso (si está activo): una sola justificación por
        // reembolso, pedida al cobrar. Se registra como evento 'refund' en el
        // log; el conteo de reembolsos del dashboard sigue saliendo de la data
        // nativa — este evento solo aporta el motivo. El flag evita re-preguntar
        // si se vuelve a Cobrar sobre la misma orden.
        if (
            this.config.require_reason_refund &&
            order?._isRefundOrder?.() &&
            !order._refundReasonLogged
        ) {
            const reason = await askReason(this, _t("Motivo — Reembolso"));
            if (!reason) {
                return; // cancelado (si se permite cancelar): no se cobra
            }
            order._refundReasonLogged = true;
            await logEvent(this, {
                event_type: "refund",
                order_ref: order.uuid || order.name || "",
                amount_removed: order.get_total_with_tax ? order.get_total_with_tax() : 0,
                reason_id: reason.reason_id,
                reason_note: reason.reason_note,
            });
        }
        return super.pay(...arguments);
    },

    /**
     * Único choke point de eliminación de órdenes en el POS: tanto el ícono de
     * tacho (onDeleteOrder llama a this.deleteOrders([order]) internamente)
     * como "Cancelar órdenes" del popup de cierre de caja (cuando queda una
     * orden sin finalizar) pasan por acá. Se pide un solo motivo para todo el
     * lote antes de ejecutar la baja real.
     *
     * orders=[] con solo serverIds (sync en background de bajas ya decididas
     * en otro lado) no pide motivo: no hay nada nuevo que el cajero esté
     * decidiendo en este momento.
     *
     * Solo se pide motivo por las órdenes CON productos: borrar una orden vacía
     * (incluida la orden en blanco que el POS siempre mantiene abierta) no es un
     * evento a auditar, y pedir motivo ahí trababa al cajero al limpiar órdenes
     * vacías. Las vacías se borran sin preguntar.
     */
    async deleteOrders(orders, serverIds = []) {
        const withProducts = (orders || []).filter(
            (o) => o && o.get_orderlines && o.get_orderlines().length > 0
        );
        if (!this.config.require_reason_order_deletion || !withProducts.length) {
            return this._deleteOrdersKeepingSelection(orders, serverIds);
        }
        const snapshots = withProducts.map((order) => ({ order, snapshot: snapshotOrder(order) }));
        const title =
            withProducts.length > 1
                ? _t("Motivo — Cancelar %s órdenes sin finalizar", withProducts.length)
                : _t("Motivo — Eliminar orden");
        const reason = await askReason(this, title);
        if (!reason) {
            return false; // cancelado: no se elimina ninguna orden del lote
        }
        const result = await this._deleteOrdersKeepingSelection(orders, serverIds);
        if (result) {
            for (const { order, snapshot } of snapshots) {
                const stillExists = this.data.models["pos.order"].get(order.id);
                if (!stillExists) {
                    await logEvent(this, {
                        event_type: "order",
                        ...snapshot,
                        reason_id: reason.reason_id,
                        reason_note: reason.reason_note,
                    });
                }
            }
        }
        return result;
    },

    /**
     * Llama al borrado real del core dejando siempre una orden viva seleccionada.
     *
     * El core saca la orden del modelo (removeOrder) y recién después espera el
     * RPC action_pos_order_cancel. Durante esa espera, get_order() devuelve
     * undefined porque selectedOrderUuid sigue apuntando a la orden borrada, y
     * OWL alcanza a renderizar: el onWillRender de ProductScreen hace
     * `if (currentOrder?.state !== "draft") add_new_order()`, y con undefined esa
     * condición da true. Se crea una orden nueva que después afterOrderDeletion
     * elige como "la última abierta" — por eso al eliminar una orden aparecía otra
     * y la cantidad de órdenes nunca bajaba.
     *
     * Adelantar el cambio de selección a una orden que sobrevive cierra esa
     * ventana: el render intermedio ve una orden draft válida y no crea nada.
     * Si no queda ninguna sobreviviente no se toca nada: ahí que el core cree la
     * orden nueva es justamente lo correcto.
     */
    async _deleteOrdersKeepingSelection(orders, serverIds) {
        const doomed = new Set((orders || []).filter(Boolean).map((o) => o.uuid));
        const current = this.get_order();
        const previous = current;
        let switched = false;
        if (current && doomed.has(current.uuid)) {
            const survivor = this.get_open_orders()
                .filter((o) => !doomed.has(o.uuid))
                .at(-1);
            if (survivor) {
                this.set_order(survivor);
                switched = true;
            }
        }
        const result = await super.deleteOrders(orders, serverIds);
        if (!result && switched && this.get_order() !== previous) {
            // El core abortó el borrado: la orden sigue viva, devolvemos el foco.
            this.set_order(previous);
        }
        return result;
    },

    /**
     * Antes de cambiar la línea seleccionada, resuelve en background cualquier
     * cambio pendiente de motivo sobre la línea que se deja de editar (cantidad
     * reducida, descuento por encima del umbral, o precio bajado). No se espera
     * esa resolución para no romper el código base, que en varios lugares llama
     * a selectOrderLine sin await. Luego captura el estado "de partida" (cantidad,
     * descuento, precio) de la nueva línea seleccionada.
     *
     * Se intercepta acá y no en OrderSummary._setValue porque el numpad dispara
     * _setValue en cada tecla (valor intermedio mientras se escribe), y pedir
     * el motivo ahí interrumpe al cajero a mitad de tipeo con datos falsos.
     * selectOrderLine es el único punto por el que pasan tanto el click manual
     * en una línea como el auto-select al agregar/mergear productos.
     */
    selectOrderLine(order, line) {
        this._resolvePendingLineChanges(order);
        super.selectOrderLine(order, line);
        this._captureLineBaseline(line);
    },

    /**
     * Guarda cantidad, descuento y precio de la línea en el momento en que se
     * selecciona, para poder comparar contra los valores finales cuando se
     * deseleccione.
     */
    _captureLineBaseline(line) {
        if (!line) {
            return;
        }
        if (!this._controlLogBaseline) {
            this._controlLogBaseline = new Map();
        }
        this._controlLogBaseline.set(line.uuid, {
            qty: line.get_quantity(),
            discount: line.get_discount(),
            price: line.get_unit_price(),
            promotion: Boolean(line.promotion_pack_tmpl_id || line.promotion_group_id),
            productQty: this._productQuantity(line),
        });
    },

    /**
     * Compara el estado final de la línea que estaba seleccionada contra su
     * baseline y, si corresponde, pide motivo para cada cambio detectado
     * (cantidad reducida, descuento alto, precio bajado). Si el cajero cancela
     * el motivo de un cambio, ese cambio puntual se revierte (acá el motivo se
     * pide DESPUÉS del cambio, no antes, a diferencia del flujo de eliminación).
     */
    async _resolvePendingLineChanges(order) {
        if (!order || !this._controlLogBaseline) {
            return;
        }
        const line = order.get_selected_orderline && order.get_selected_orderline();
        if (!line) {
            return;
        }
        const before = this._controlLogBaseline.get(line.uuid);
        this._controlLogBaseline.delete(line.uuid);
        if (!before) {
            return;
        }

        await this._resolveQtyReduction(order, line, before);
        await this._resolveHighDiscount(order, line, before);
        await this._resolvePriceChange(order, line, before);
    },

    /**
     * Unidades del producto de la línea sumadas en toda la orden. Cortar una línea en
     * dos (lo que hacen las promociones) baja la cantidad de una pero no el total.
     */
    _productQuantity(line) {
        const order = line.order_id;
        const productId = line.product_id?.id;
        return (order?.get_orderlines?.() || [])
            .filter((other) => other.product_id?.id === productId)
            .reduce((total, other) => total + other.get_quantity(), 0);
    },

    async _resolveQtyReduction(order, line, before) {
        if (!this.config.require_reason_qty_reduction) {
            return;
        }
        const currentQty = line.get_quantity ? line.get_quantity() : 0;
        if (currentQty >= before.qty) {
            return;
        }
        if (before.productQty !== undefined && this._productQuantity(line) >= before.productQty) {
            return; // la línea se partió (promoción): las unidades siguen en la orden
        }
        const product = line.get_product();
        const reason = await askReason(this, _t("Motivo — Reducir cantidad"));
        if (!reason) {
            line.set_quantity(before.qty, Boolean(line.combo_line_ids?.length));
            return;
        }
        await logEvent(this, {
            event_type: "qty_reduction",
            order_ref: order.uuid || order.name || "",
            product_id: product ? product.id : false,
            qty_removed: before.qty - currentQty,
            amount_removed: 0,
            reason_id: reason.reason_id,
            reason_note: reason.reason_note,
        });
    },

    /**
     * Descuento o precio puestos o sacados por una promoción (pos_promotions o pos_promotion_groups): no los hizo
     * el cajero, no se pide motivo. Se evalúa justo al comparar, porque la promoción se
     * recalcula después de seleccionar la línea. Un cambio manual le saca la marca de
     * promoción a la línea, así que ese sí se controla.
     */
    _isPromotionChange(line, before) {
        const promotionApplied = Boolean(line.promotion_pack_tmpl_id || line.promotion_group_id);
        const promotionUndone = before.promotion && !line.get_discount() && line.price_type !== "manual";
        return promotionApplied || promotionUndone;
    },

    async _resolveHighDiscount(order, line, before) {
        if (this._isPromotionChange(line, before)) {
            return;
        }
        if (!this.config.require_reason_high_discount) {
            return;
        }
        const threshold = this.config.high_discount_threshold || 0;
        const currentDiscount = line.get_discount ? line.get_discount() : 0;
        if (currentDiscount <= threshold || currentDiscount <= before.discount) {
            return; // no subió por encima del umbral en esta edición
        }
        const product = line.get_product();
        const reason = await askReason(this, _t("Motivo — Descuento alto"));
        if (!reason) {
            line.set_discount(before.discount);
            return;
        }
        const qty = line.get_quantity ? line.get_quantity() : 0;
        const price = line.get_unit_price ? line.get_unit_price() : 0;
        await logEvent(this, {
            event_type: "high_discount",
            order_ref: order.uuid || order.name || "",
            product_id: product ? product.id : false,
            discount_percent: currentDiscount,
            amount_removed: price * qty * (currentDiscount / 100),
            reason_id: reason.reason_id,
            reason_note: reason.reason_note,
        });
    },

    /**
     * Resuelve el cambio de precio de la línea en ambos sentidos: bajarlo
     * (price_reduction) y subirlo (price_increase), cada uno con su propio
     * toggle de configuración. En el aumento, amount_removed queda negativo
     * (el importe se movió a favor del negocio, no en contra), para que las
     * sumas de importe afectado del dashboard no mezclen los dos sentidos.
     */
    async _resolvePriceChange(order, line, before) {
        if (this._isPromotionChange(line, before)) {
            return;
        }
        const currentPrice = line.get_unit_price ? line.get_unit_price() : 0;
        if (currentPrice === before.price) {
            return;
        }
        const isIncrease = currentPrice > before.price;
        const enabled = isIncrease
            ? this.config.require_reason_price_increase
            : this.config.require_reason_price_reduction;
        if (!enabled) {
            return;
        }
        const product = line.get_product();
        const reason = await askReason(
            this,
            isIncrease ? _t("Motivo — Aumentar precio") : _t("Motivo — Reducir precio")
        );
        if (!reason) {
            line.set_unit_price(before.price);
            return;
        }
        const qty = line.get_quantity ? line.get_quantity() : 0;
        await logEvent(this, {
            event_type: isIncrease ? "price_increase" : "price_reduction",
            order_ref: order.uuid || order.name || "",
            product_id: product ? product.id : false,
            old_price: before.price,
            new_price: currentPrice,
            amount_removed: (before.price - currentPrice) * qty,
            reason_id: reason.reason_id,
            reason_note: reason.reason_note,
        });
    },
});
