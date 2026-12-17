/** @odoo-module **/

import { registry } from "@web/core/registry";
import { ProfitBreakdown, ProfitOverview } from "./profit_charts";
import { BblScreen } from "./screen_base";
import { capitalize, formatPct, monthName, variation } from "./utils";

/** App Rentabilidad: solo para ver. Los gastos se cargan en la app Gastos. */
export class ProfitScreen extends BblScreen {
    static template = "business_balance.ProfitScreen";
    static components = { ProfitBreakdown, ProfitOverview };
    static route = "/business_balance/month";

    /** Desde el gráfico: va directo a ese mes, sin pasar por "Aplicar". */
    goToPeriod(period) {
        this.state.period = period;
        this.draft.period = period;
        this.refresh();
    }

    /** Clases de la grilla de tarjetas: la cantidad varía si no hay Compras o si nadie paga IVA. */
    get kpiGridClass() {
        const { has_purchase, show_vat } = this.state.data;
        return `kpi-grid bbl-kpis bbl-kpis-${3 + (has_purchase ? 1 : 0) + (show_vat ? 1 : 0)}`;
    }

    /**
     * Cambio de un total contra el mes anterior, para el pie de su tarjeta. `good` = "up" si subir es
     * bueno; sin él no se colorea (comprar más no es bueno ni malo por sí solo).
     */
    change(key, good) {
        const { prev, has_data } = this.state.data;
        const month = monthName(prev.period);
        const previous = prev.partial ? `mismos días de ${month}` : month;
        if (!has_data || !prev.has_data) {
            return { text: has_data ? `Sin datos en ${month}` : "Sin movimientos" };
        }
        const pct = this.state.data[key] < 0 ? null : variation(this.state.data[key], prev[key]);
        if (pct === null) {
            return { text: `${capitalize(previous)}: ${this.money(prev[key])}` };
        }
        if (!pct) {
            return { text: `Casi igual que ${previous}` };
        }
        return {
            arrow: `${pct > 0 ? "▲" : "▼"} ${formatPct(Math.abs(pct))}`,
            tone: good ? (pct > 0 ? "bbl-good" : "bbl-bad") : "",
            text: `vs ${previous}`,
        };
    }
}

registry.category("actions").add("business_balance.profit_screen", ProfitScreen);
