/** @odoo-module **/

import { PosStore } from "@point_of_sale/app/store/pos_store";
import { patch } from "@web/core/utils/patch";
import { rpc } from "@web/core/network/rpc";
import { serializeDateTime } from "@web/core/l10n/dates";

const { DateTime, Info, Settings } = luxon;

const DEFAULT_TZ = "America/Argentina/Buenos_Aires";
const REFRESH_MS = 5 * 60 * 1000;

// Diferencia (ms) entre el reloj del servidor y el de esta PC.
let clockOffsetMs = 0;

// Todo DateTime.now() del POS (orden, pagos, promos, cuenta corriente) pasa a ser
// la hora del servidor.
Settings.now = () => Date.now() + clockOffsetMs;

/** Muestra las fechas en la zona de la empresa (Argentina por defecto), no en la de la PC. */
function applyTimezone(tz) {
    const zone = tz || DEFAULT_TZ;
    if (Info.isValidIANAZone(zone)) {
        Settings.defaultZone = zone;
    }
}

applyTimezone(DEFAULT_TZ);

/** Pide la hora al servidor y recalcula el desfase, descontando media latencia. */
export async function syncServerClock() {
    const sentAt = Date.now();
    const result = await rpc("/pos_server_time/now", {}, { silent: true });
    const receivedAt = Date.now();
    clockOffsetMs = result.now_ms + (receivedAt - sentAt) / 2 - receivedAt;
    applyTimezone(result.tz);
    return clockOffsetMs;
}

export function getClockOffsetMs() {
    return clockOffsetMs;
}

patch(PosStore.prototype, {
    async setup() {
        // Sin await: si la caja arranca sin internet no se traba el inicio.
        this._refreshServerClock();
        this._serverClockTimer = setInterval(() => this._refreshServerClock(), REFRESH_MS);
        return await super.setup(...arguments);
    },

    async _refreshServerClock() {
        try {
            const offset = await syncServerClock();
            if (Math.abs(offset) > 60 * 1000) {
                console.warn(`[pos_server_time] reloj de esta PC desfasado ${Math.round(offset / 1000)} s`);
            }
        } catch {
            // Sin conexión: se mantiene el último desfase conocido.
        }
    },

    getSyncAllOrdersContext(orders, options = {}) {
        return {
            ...super.getSyncAllOrdersContext(orders, options),
            pos_client_now: serializeDateTime(DateTime.now()),
        };
    },
});
