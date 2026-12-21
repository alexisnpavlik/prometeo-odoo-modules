/** @odoo-module **/

import { PosStore } from "@point_of_sale/app/store/pos_store";
import { patch } from "@web/core/utils/patch";
import { serializeDateTime } from "@web/core/l10n/dates";

patch(PosStore.prototype, {
    /** La caja manda su hora actual para que el servidor detecte un reloj desfasado. */
    getSyncAllOrdersContext(orders, options = {}) {
        return {
            ...super.getSyncAllOrdersContext(orders, options),
            pos_client_now: serializeDateTime(luxon.DateTime.now()),
        };
    },
});
