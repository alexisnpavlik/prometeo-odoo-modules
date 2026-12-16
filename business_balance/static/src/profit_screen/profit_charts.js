/** @odoo-module **/

import { Component, useState } from "@odoo/owl";
import {
    axisFor, capitalize, formatMoney, formatPct, formatShort, monthName, splitPer100, variation,
} from "./utils";

const VISIBLE_COMPANIES = 6;
const COSTS = [
    { key: "purchases", label: "Compras", color: "buy" },
    { key: "expenses", label: "Gastos", color: "exp" },
    { key: "vat", label: "IVA facturado", color: "vat" },
];

/** Base de los bloques de gráficos: formato, mes mirado y con qué se lo compara. */
class ProfitBlock extends Component {
    get d() {
        return this.props.data;
    }

    get month() {
        return monthName(this.d.period);
    }

    /** "agosto", o "los mismos días de agosto" si el mes mirado todavía no terminó. */
    get previousName() {
        const name = monthName(this.d.prev.period);
        return this.d.prev.partial ? `los mismos días de ${name}` : name;
    }

    /** Costos que aplican: sin módulo de Compras o sin Responsables Inscriptos hay menos. */
    get costs() {
        return COSTS.filter((c) => (c.key !== "purchases" || this.d.has_purchase) && (c.key !== "vat" || this.d.show_vat));
    }

    money(value) {
        return formatMoney(value, this.d.currency_symbol || "$");
    }

    short(value) {
        return formatShort(value);
    }

    pct(value) {
        return formatPct(value);
    }

    monthLabel(period) {
        return capitalize(monthName(period));
    }
}

/** Lo que entró y salió mes a mes, y en qué se va cada $ 100 vendidos. */
export class ProfitOverview extends ProfitBlock {
    static template = "business_balance.ProfitOverview";
    static props = { data: Object, selected: String, onSelectMonth: Function, onAddExpense: Function };

    /** Título que responde cómo fue el mes, partido para pintar solo el dato. */
    get flowTitle() {
        const { has_data, profit, prev, in_progress } = this.d;
        const when = `${in_progress ? "Hasta hoy, en" : "En"} ${this.month}`;
        if (!has_data) {
            return { before: `En ${this.month} todavía no hay movimientos` };
        }
        if (profit < 0) {
            return { before: `${when} salió más de lo que entró: `, strong: `perdiste ${this.money(-profit)}`, tone: "bad" };
        }
        const change = prev.has_data ? variation(profit, prev.profit) : null;
        if (change === null) {
            return { before: `${when} ganaste `, strong: this.money(profit), tone: "good" };
        }
        if (!change) {
            return { before: `${when} ganaste casi lo mismo que en ${this.previousName}` };
        }
        return {
            before: `${when} ganaste `,
            strong: `${formatPct(Math.abs(change))} ${change < 0 ? "menos" : "más"}`,
            tone: change < 0 ? "bad" : "good",
            after: ` que en ${this.previousName}`,
        };
    }

    /** Por qué cambió la ganancia: cuánto más o menos entró y salió. */
    get flowReason() {
        const { has_data, prev, sales, profit } = this.d;
        if (!has_data || !prev.has_data) {
            return "La diferencia entre las dos barras es lo que te queda.";
        }
        const more = (diff) => `${this.money(Math.abs(diff))} ${diff < 0 ? "menos" : "más"}`;
        const out = (sales - profit) - (prev.sales - prev.profit);
        return `Vendiste ${more(sales - prev.sales)} y salieron ${more(out)} que en ${this.previousName}.`;
    }

    get axis() {
        return axisFor(Math.max(...this.d.series.map((s) => Math.max(s.sales, s.sales - s.profit))));
    }

    get months() {
        const { top } = this.axis;
        const height = (value) => `${(Math.max(value, 0) / top) * 100}%`;
        return this.d.series.map((s) => {
            const loss = s.profit < 0;
            const keeps = s.sales > 0 ? Math.round((s.profit / s.sales) * 100) : null;
            // Con join y no en un template: el minificador de Odoo se come el espacio de "}, ${"
            const detail = [
                `ventas ${this.money(s.sales)}`,
                ...this.costs.map((c) => `${c.label} ${this.money(s[c.key])}`),
                `${loss ? "pérdida" : "ganancia"} ${this.money(Math.abs(s.profit))}`,
            ].join(", ");
            return {
                ...s,
                loss,
                keeps,
                label: this.monthLabel(s.period),
                selected: s.period === this.props.selected,
                salesHeight: height(s.sales),
                parts: this.costs.filter((c) => s[c.key] > 0).map((c) => ({ ...c, height: height(s[c.key]) })),
                aria: `${this.monthLabel(s.period)}: ` + (s.has_data ? detail : "sin datos") + (s.in_progress ? ". Mes en curso" : ""),
            };
        });
    }

    /** Pesos de cada $ 100 vendidos: lo que queda (negativo si falta) y cada costo. Null sin ventas. */
    per100(source) {
        if (!(source.sales > 0)) {
            return null;
        }
        const costs = this.costs.map((c) => source[c.key]);
        if (source.profit < 0) {
            const split = splitPer100(costs, source.sales);
            return { keeps: 100 - split.reduce((a, b) => a + b, 0), costs: split };
        }
        const [keeps, ...split] = splitPer100([source.profit, ...costs], source.sales);
        return { keeps, costs: split };
    }

    /** "$ 18", o "menos de $ 1" cuando hay monto pero no llega a un peso de cada cien. */
    pesos(units, amount) {
        return units === 0 && Math.round(amount) !== 0 ? `menos de ${this.money(1)}` : this.money(units);
    }

    get split() {
        const now = this.per100(this.d);
        if (!now) {
            return null;
        }
        const before = this.per100(this.d.prev);
        const loss = this.d.profit < 0;
        return {
            loss,
            keeps: this.pesos(Math.abs(now.keeps), this.d.profit),
            keepsBefore: before && `en ${this.previousName} ${before.keeps < 0 ? "te faltaban" : "te quedaban"} ${this.money(Math.abs(before.keeps))}`,
            segments: [{ key: "profit", color: "gain" }, ...this.costs]
                .filter((c) => this.d[c.key] > 0)
                .map((c) => ({ ...c, grow: this.d[c.key] })),
            rows: this.costs.map((c, i) => ({
                ...c,
                amount: this.d[c.key],
                units: this.pesos(now.costs[i], this.d[c.key]),
                before: before && `en ${this.previousName}: ${this.money(before.costs[i])}`,
                missing: c.key === "expenses" && !this.d.expenses,
            })),
        };
    }
}

/** Ganancia por sucursal, cuánto se facturó y los mismos números en tabla. */
export class ProfitBreakdown extends ProfitBlock {
    static template = "business_balance.ProfitBreakdown";
    static props = { data: Object };

    setup() {
        this.state = useState({ showAll: false });
    }

    toggleAll() {
        this.state.showAll = !this.state.showAll;
    }

    get showCompanies() {
        return this.d.companies.length > 1;
    }

    /** Filas de mayor a menor ganancia, con la barra ubicada respecto del cero común. */
    get companies() {
        const rows = [...this.d.companies].sort((a, b) => b.profit - a.profit);
        const high = Math.max(0, ...rows.map((r) => r.profit));
        const low = Math.max(0, ...rows.map((r) => -r.profit));
        const span = high + low || 1;
        const zero = (low / span) * 100;
        return rows.map((r) => {
            const width = (Math.abs(r.profit) / span) * 100;
            return {
                ...r,
                name: r.name.replace(/^Sucursal\s+/i, ""),
                loss: r.profit < 0,
                left: r.profit < 0 ? zero - width : zero,
                width,
                keeps: r.sales > 0 ? formatPct(Math.round((r.profit / r.sales) * 100)) : "sin ventas",
                change: r.profit > 0 ? variation(r.profit, r.prev_profit) : null,
            };
        });
    }

    /** Las primeras y, si hay pérdidas más abajo, las dos peores: lo malo no queda escondido. */
    get visibleCompanies() {
        const rows = this.companies;
        if (this.state.showAll || rows.length <= VISIBLE_COMPANIES) {
            return rows;
        }
        return [...rows.slice(0, VISIBLE_COMPANIES), ...rows.slice(VISIBLE_COMPANIES).filter((r) => r.loss).slice(-2)];
    }

    get canExpand() {
        return this.d.companies.length > VISIBLE_COMPANIES;
    }

    get companiesTitle() {
        const rows = this.companies;
        const losses = rows.filter((r) => r.loss);
        const gains = rows.filter((r) => r.profit > 0);
        if (losses.length && this.d.profit < 0) {
            return { before: `${losses.length} de ${rows.length} sucursales ${losses.length === 1 ? "dio" : "dieron"} `, strong: "pérdida", tone: "bad" };
        }
        if (gains.length > 2) {
            const total = gains.reduce((sum, r) => sum + r.profit, 0);
            const share = Math.round(((gains[0].profit + gains[1].profit) / total) * 100);
            return { before: `${gains[0].name} y ${gains[1].name} dejan el ${formatPct(share)} de lo ganado` };
        }
        return { before: gains.length ? `${gains[0].name} es la que más deja` : "Ninguna sucursal dejó ganancia" };
    }

    get companiesNote() {
        const losses = this.companies.filter((r) => r.loss).reverse();
        if (!losses.length) {
            return "Ninguna dio pérdida.";
        }
        const names = losses.slice(0, 4).map((r) => r.name).join(", ");
        const rest = losses.length > 4 ? ` y ${losses.length - 4} más` : "";
        return `${losses.length === 1 ? "Dio pérdida" : "Dieron pérdida"}: ${names}${rest}.`;
    }

    get invoicedWidth() {
        return `${Math.min(Math.max(this.d.invoiced_pct, 0), 100)}%`;
    }

    get invoicedMonths() {
        return this.d.series.map((s) => ({
            period: s.period,
            label: this.monthLabel(s.period).slice(0, 3),
            pct: s.invoiced_pct,
            height: `${Math.min(Math.max(s.invoiced_pct || 0, 0), 100)}%`,
            selected: s.period === this.d.period,
        }));
    }
}
