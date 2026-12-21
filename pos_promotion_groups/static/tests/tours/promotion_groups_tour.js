/** @odoo-module **/

import * as ProductScreen from "@point_of_sale/../tests/tours/utils/product_screen_util";
import * as PaymentScreen from "@point_of_sale/../tests/tours/utils/payment_screen_util";
import * as ReceiptScreen from "@point_of_sale/../tests/tours/utils/receipt_screen_util";
import * as Dialog from "@point_of_sale/../tests/tours/utils/dialog_util";
import * as Chrome from "@point_of_sale/../tests/tours/utils/chrome_util";
import { registry } from "@web/core/registry";

const GROUP = "Librería 4 x $4.000";
const BADGE = ".o_promotion_group_badge";

/** Corta el tour con un mensaje que identifica al módulo. */
function fail(message) {
    throw new Error(`pos_promotion_groups: ${message}`);
}

/** Orden activa de la caja. */
function order() {
    return window.posmodel.get_order();
}

/**
 * Resumen de las líneas: "producto|cantidad|grupo|combo" (grupo y combo vacíos si no hay).
 * Suma las cantidades de las líneas iguales: si pos_promotions está instalado junta las
 * líneas del mismo producto y precio, y sin él pueden quedar separadas.
 */
function lineSummary() {
    const qty = new Map();
    for (const line of order().get_orderlines()) {
        const key = [
            line.product_id.name,
            line.promotion_group_id?.name || "",
            line.promotion_pack_tmpl_id ? "combo" : "",
        ].join("|");
        qty.set(key, (qty.get(key) || 0) + line.get_quantity());
    }
    return [...qty].map(([key, units]) => {
        const [name, ...rest] = key.split("|");
        return [name, units, ...rest].join("|");
    }).sort();
}

/** Paso que compara el total de la orden al centavo. */
function totalIs(amount) {
    return {
        content: `total ${amount}`,
        trigger: ".product-list",
        run: () => {
            const total = order().get_total_with_tax();
            if (Math.round(total * 100) !== Math.round(amount * 100)) {
                fail(`esperaba total ${amount}, hay ${total} (${JSON.stringify(lineSummary())})`);
            }
        },
    };
}

/** Paso que compara las líneas de la orden (ver lineSummary). */
function linesAre(expected) {
    return {
        content: `líneas ${JSON.stringify(expected)}`,
        trigger: ".product-list",
        run: () => {
            const got = lineSummary();
            if (JSON.stringify(got) !== JSON.stringify([...expected].sort())) {
                fail(`esperaba líneas ${JSON.stringify([...expected].sort())}, hay ${JSON.stringify(got)}`);
            }
        },
    };
}

/** Paso que cuenta las etiquetas del grupo en las líneas de la pantalla. */
function badgesAre(count) {
    return {
        content: `${count} etiquetas del grupo`,
        trigger: ".product-list",
        run: () => {
            const badges = [...document.querySelectorAll(`.orderline ${BADGE}`)];
            const named = badges.filter((badge) => badge.textContent.includes(GROUP));
            if (badges.length !== count || named.length !== count) {
                fail(`esperaba ${count} etiquetas "${GROUP}", hay ${badges.length} (${named.length} con el nombre)`);
            }
        },
    };
}

/**
 * Simula que el recálculo de pos_promotions corre último (pasa si Odoo cargó sus patches
 * por fuera de los nuestros): el resultado de los grupos tiene que quedar igual.
 */
function packsRecomputeLast() {
    return {
        content: "pos_promotions recalcula sus combos al final",
        trigger: ".product-list",
        run: () => order().applyPromotionPacks?.(),
    };
}

/** Abre la caja. */
function start() {
    return [Chrome.startPoS(), Dialog.confirm("Open Register")];
}

/** Agrega el producto `times` veces tocando su tarjeta. */
function add(name, times = 1) {
    return Array.from({ length: times }, () => ProductScreen.clickDisplayedProduct(name)).flat();
}

/** Registra un tour del módulo. */
function tour(name, steps) {
    registry.category("web_tour.tours").add(name, { steps: () => [...start(), ...steps].flat() });
}

tour("ppg_mixed_four_tour", [
    add("PPG Lápiz"),
    add("PPG Goma"),
    add("PPG Sacapuntas"),
    add("PPG Regla"),
    totalIs(4000),
    linesAre([`PPG Lápiz|1|${GROUP}|`, `PPG Goma|1|${GROUP}|`, `PPG Sacapuntas|1|${GROUP}|`, `PPG Regla|1|${GROUP}|`]),
    badgesAre(4),
    { content: "precio de lista tachado", trigger: `.orderline:contains('PPG Sacapuntas') .price-per-unit s` },
    ProductScreen.clickPayButton(),
    PaymentScreen.clickPaymentMethod("Bank"),
    PaymentScreen.clickValidate(),
    ReceiptScreen.isShown(),
]);

tour("ppg_leftover_tour", [
    add("PPG Lápiz", 4),
    add("PPG Sacapuntas"),
    totalIs(4900),
    linesAre([`PPG Lápiz|3|${GROUP}|`, "PPG Lápiz|1||", `PPG Sacapuntas|1|${GROUP}|`]),
]);

tour("ppg_multiples_tour", [
    add("PPG Regla", 8),
    totalIs(8000),
    linesAre([`PPG Regla|8|${GROUP}|`]),
    add("PPG Regla"),
    totalIs(9000),
    linesAre([`PPG Regla|8|${GROUP}|`, "PPG Regla|1||"]),
    packsRecomputeLast(),
    totalIs(9000),
    linesAre([`PPG Regla|8|${GROUP}|`, "PPG Regla|1||"]),
]);

tour("ppg_surcharge_tour", [
    add("PPG Lápiz", 4),
    totalIs(4000),
    linesAre([`PPG Lápiz|4|${GROUP}|`]),
    badgesAre(1),
    packsRecomputeLast(),
    totalIs(4000),
    linesAre([`PPG Lápiz|4|${GROUP}|`]),
]);

// El combo de pos_promotions se aplica todas las veces que entra (3 reglas = 1 combo y sobra 1):
// el combo toma 2 reglas y el grupo la regla que sobra con lápiz, goma y sacapuntas.
// Si el grupo eligiera primero, tomaría sacapuntas, goma y 2 reglas: $5.900.
tour("ppg_pack_wins_tour", [
    add("PPG Lápiz"),
    add("PPG Goma"),
    add("PPG Sacapuntas"),
    add("PPG Regla", 3),
    totalIs(5500),
    linesAre([
        "PPG Regla|2||combo",
        `PPG Regla|1|${GROUP}|`,
        `PPG Lápiz|1|${GROUP}|`,
        `PPG Goma|1|${GROUP}|`,
        `PPG Sacapuntas|1|${GROUP}|`,
    ]),
]);

tour("ppg_inactive_groups_tour", [
    add("PPG Vencido A"),
    add("PPG Vencido B"),
    add("PPG Ajeno A"),
    add("PPG Ajeno B"),
    totalIs(2000),
    linesAre(["PPG Vencido A|1||", "PPG Vencido B|1||", "PPG Ajeno A|1||", "PPG Ajeno B|1||"]),
    badgesAre(0),
]);

tour("ppg_remove_line_tour", [
    add("PPG Lápiz"),
    add("PPG Goma"),
    add("PPG Sacapuntas"),
    add("PPG Regla", 2),
    totalIs(4900),
    {
        content: "borrar el lápiz",
        trigger: ".product-list",
        run: () => {
            const line = order().get_orderlines().find((l) => l.product_id.name === "PPG Lápiz");
            order().removeOrderline(line);
        },
    },
    totalIs(4000),
    linesAre([`PPG Goma|1|${GROUP}|`, `PPG Sacapuntas|1|${GROUP}|`, `PPG Regla|2|${GROUP}|`]),
]);

const HINT = ".o_promotion_group_hint_card";

/** Espera una burbuja del grupo con ese texto. */
function hintShown(text) {
    return { content: `burbuja "${text}"`, trigger: `${HINT}:contains('${text}')` };
}

/** Espera que no haya ninguna burbuja de grupo. */
function noHint() {
    return { content: "sin burbuja de grupo", trigger: `body:not(:has(${HINT}))` };
}

tour("ppg_hint_missing_tour", [
    add("PPG Lápiz"),
    add("PPG Goma"),
    add("PPG Sacapuntas"),
    hintShown(`Te falta 1 para ${GROUP}`),
    add("PPG Regla"),
    totalIs(4000),
    noHint(),
]);

tour("ppg_hint_dismiss_tour", [
    add("PPG Lápiz"),
    add("PPG Goma"),
    hintShown(`Te faltan 2 para ${GROUP}`),
    add("PPG Sacapuntas"),
    hintShown(`Te falta 1 para ${GROUP}`),
    { content: "descartar", trigger: ".o_promotion_group_hint_close", run: "click" },
    noHint(),
    {
        content: "quitar y volver a agregar el sacapuntas",
        trigger: ".product-list",
        run: () => {
            const line = order().get_orderlines().find((l) => l.product_id.name === "PPG Sacapuntas");
            order().removeOrderline(line);
        },
    },
    add("PPG Sacapuntas"),
    noHint(),
    {
        content: "orden nueva",
        trigger: ".product-list",
        run: () => window.posmodel.add_new_order(),
    },
    add("PPG Lápiz"),
    add("PPG Goma"),
    add("PPG Sacapuntas"),
    hintShown(`Te falta 1 para ${GROUP}`),
]);

tour("ppg_hint_inactive_tour", [
    add("PPG Vencido A"),
    add("PPG Ajeno A"),
    noHint(),
    add("PPG Lápiz"),
    hintShown(`Te faltan 3 para ${GROUP}`),
    {
        content: "una sola burbuja",
        trigger: ".product-list",
        run: () => {
            const cards = document.querySelectorAll(HINT).length;
            if (cards !== 1) {
                fail(`esperaba 1 burbuja, hay ${cards}`);
            }
        },
    },
]);
