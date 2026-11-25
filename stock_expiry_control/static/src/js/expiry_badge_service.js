/** @odoo-module **/
import { rpcBus } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";

const REFRESH_MS = 60000;
const BADGE_CLASS = "o_expiry_badge";
const ROOT_XMLID = "stock_expiry_control.menu_expiry_root";
const PENDING_XMLID = "stock_expiry_control.menu_expiry_pending";

// Llamadas que pueden cambiar los pendientes (las lecturas no cuentan)
const WATCHED_MODELS = ["stock.expiry.entry", "stock.expiry.review.wizard", "purchase.order.line"];
const WRITE_METHODS = ["web_save", "create", "write", "unlink"];

/**
 * Contador de vencimientos por revisar sobre el ícono de la app y en "Por revisar".
 * Adaptado de stock_branch_transfer: se busca por data-menu-xmlid para no
 * depender de qué menú de apps está instalado.
 */
export const expiryBadgeService = {
    dependencies: ["orm"],
    start(env, { orm }) {
        let count = 0;
        let scheduled = false;

        const paintEl = (el) => {
            let badge = el.querySelector(`:scope > .${BADGE_CLASS}`);
            if (!count || el.classList.contains("o_menu_brand")) {
                badge?.remove();
                return;
            }
            if (!badge) {
                badge = document.createElement("span");
                badge.className = `${BADGE_CLASS} badge rounded-pill text-bg-danger`;
                el.appendChild(badge);
            }
            if (badge.textContent !== String(count)) {
                badge.textContent = String(count);
            }
        };

        const paint = () => {
            scheduled = false;
            for (const xmlid of [ROOT_XMLID, PENDING_XMLID]) {
                for (const el of document.querySelectorAll(`[data-menu-xmlid="${xmlid}"]`)) {
                    paintEl(el);
                }
            }
        };

        const schedulePaint = () => {
            if (!scheduled) {
                scheduled = true;
                requestAnimationFrame(paint);
            }
        };

        const refresh = async () => {
            try {
                count = await orm.silent.call("stock.expiry.entry", "get_pending_count", []);
            } catch {
                count = 0;
            }
            schedulePaint();
        };

        new MutationObserver(schedulePaint).observe(document.body, { childList: true, subtree: true });
        env.bus.addEventListener("ACTION_MANAGER:UI-UPDATED", refresh);
        rpcBus.addEventListener("RPC:RESPONSE", ({ detail }) => {
            const params = detail.data?.params || {};
            if (
                WATCHED_MODELS.includes(params.model) &&
                (params.method?.startsWith("action_") || WRITE_METHODS.includes(params.method)) &&
                !detail.error
            ) {
                refresh();
            }
        });
        setInterval(refresh, REFRESH_MS);
        refresh();
    },
};

registry.category("services").add("stock_expiry_control_badge", expiryBadgeService);
