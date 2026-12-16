/** @odoo-module **/

const THOUSANDS_AR = /^\d{1,3}(\.\d{3})+(,\d+)?$/;

/**
 * Convierte lo que tipea el usuario en número. Acepta formato argentino ("1.234,56",
 * "950.000") y también un punto solo como decimal ("1234.56"). Devuelve NaN si no es un monto.
 */
export function parseAmount(text) {
    let s = String(text ?? "").replace(/[$\s]/g, "");
    if (!s) {
        return NaN;
    }
    if (THOUSANDS_AR.test(s) || s.includes(",")) {
        s = s.replace(/\./g, "").replace(",", ".");
    }
    return /^\d+(\.\d+)?$/.test(s) ? Number(s) : NaN;
}

/** Monto para un input editable: sin separador de miles y con coma decimal ("1234,56"). */
export function formatAmountInput(value) {
    return Number(value).toLocaleString("es-AR", { useGrouping: false, maximumFractionDigits: 2 });
}

/**
 * Empresa donde se crea un gasto o fijo: la elegida en el diálogo, si no la del filtro,
 * y si el filtro es "Todas" la empresa del usuario. Nunca null (company_id es obligatorio).
 */
export function pickCompany(dialogCompany, filterCompany, defaultCompany) {
    return Number(dialogCompany) || Number(filterCompany) || defaultCompany;
}

const MONTHS = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
];
const NBSP = " ";

export function capitalize(text) {
    return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Nombre del mes de un período "YYYY-MM-01", en minúscula. */
export function monthName(period) {
    return MONTHS[Number(period.split("-")[1]) - 1];
}

/** Monto entero con símbolo y signo menos tipográfico: "− $ 1.234". No se corta en dos líneas. */
export function formatMoney(value, symbol = "$") {
    const rounded = Math.round(value || 0);
    const number = new Intl.NumberFormat("es-AR").format(Math.abs(rounded));
    return `${rounded < 0 ? `−${NBSP}` : ""}${symbol}${NBSP}${number}`;
}

/** Monto abreviado para ejes y pantallas angostas: "178,7 M", "850 mil", "320". */
export function formatShort(value) {
    const abs = Math.abs(value || 0);
    const number = (n, digits) => new Intl.NumberFormat("es-AR", { maximumFractionDigits: digits }).format(n);
    let text = number(abs, 0);
    if (abs >= 999500) {
        text = `${number(abs / 1e6, 1)}${NBSP}M`;
    } else if (abs >= 1000) {
        text = `${number(abs / 1e3, 0)}${NBSP}mil`;
    }
    return value < 0 ? `−${text}` : text;
}

/** Porcentaje entero "17 %", con signo menos tipográfico si es negativo. */
export function formatPct(value) {
    return `${value < 0 ? "−" : ""}${Math.abs(value)}${NBSP}%`;
}

/**
 * Reparte `total` en pesos enteros de cada $ 100 entre `values`. Los enteros suman lo mismo que el
 * reparto exacto redondeado (los pesos que faltan van a los restos más grandes).
 */
export function splitPer100(values, total) {
    const exact = values.map((v) => (v / total) * 100);
    const result = exact.map(Math.floor);
    const missing = Math.round(exact.reduce((a, b) => a + b, 0)) - result.reduce((a, b) => a + b, 0);
    exact
        .map((v, i) => [v - result[i], i])
        .sort((a, b) => b[0] - a[0])
        .slice(0, missing)
        .forEach(([, i]) => result[i]++);
    return result;
}

/** Eje desde 0 hasta un tope redondo con 3 a 6 marcas que cubre `max`. */
export function axisFor(max) {
    const top = max > 0 ? max : 1;
    const base = 10 ** Math.floor(Math.log10(top));
    const step = [0.2, 0.5, 1, 2].map((f) => f * base).find((s) => top / s <= 5);
    const count = Math.ceil(top / step - 1e-9);
    return { top: count * step, ticks: Array.from({ length: count + 1 }, (_, i) => i * step) };
}

/** Variación en % entera contra un valor anterior positivo; null si no se puede comparar. */
export function variation(value, previous) {
    return previous > 0 ? Math.round((value / previous - 1) * 100) : null;
}
