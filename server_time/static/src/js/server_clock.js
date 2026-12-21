/** @odoo-module **/

import { registry } from "@web/core/registry";
import { rpc } from "@web/core/network/rpc";
import { user } from "@web/core/user";

const { Info, Settings } = luxon;

const DEFAULT_TZ = "America/Argentina/Buenos_Aires";
const REFRESH_MS = 5 * 60 * 1000;

// Diferencia (ms) entre el reloj del servidor y el de esta PC.
let clockOffsetMs = 0;

// Todo DateTime.now() de Odoo (backend y POS) pasa a ser la hora del servidor.
Settings.now = () => Date.now() + clockOffsetMs;

/** Muestra las fechas en la zona de la empresa, no en la de la PC. */
function applyTimezone(tz) {
    const zone = tz || DEFAULT_TZ;
    if (Info.isValidIANAZone(zone)) {
        Settings.defaultZone = zone;
    }
}

// Antes de la primera respuesta: la zona del usuario (server_time la iguala a la de la empresa).
applyTimezone(user.tz);

/** Pide la hora al servidor y recalcula el desfase, descontando media latencia. */
export async function syncServerClock() {
    const sentAt = Date.now();
    const result = await rpc("/server_time/now", {}, { silent: true });
    const receivedAt = Date.now();
    clockOffsetMs = result.now_ms + (receivedAt - sentAt) / 2 - receivedAt;
    applyTimezone(result.tz);
    return clockOffsetMs;
}

async function refreshServerClock() {
    try {
        const offset = await syncServerClock();
        if (Math.abs(offset) > 60 * 1000) {
            console.warn(`[server_time] reloj de esta PC desfasado ${Math.round(offset / 1000)} s`);
        }
    } catch {
        // Sin conexión: se mantiene el último desfase conocido.
    }
}

export const serverClockService = {
    start() {
        // Sin await: si arranca sin internet no se traba la carga.
        refreshServerClock();
        setInterval(refreshServerClock, REFRESH_MS);
    },
};

registry.category("services").add("server_clock", serverClockService);
