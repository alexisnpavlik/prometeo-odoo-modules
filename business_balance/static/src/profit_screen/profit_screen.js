/** @odoo-module **/

import { registry } from "@web/core/registry";
import { Component, onWillStart, onMounted, onWillUnmount, useRef, useState } from "@odoo/owl";
import { rpc } from "@web/core/network/rpc";
import { loadBundle } from "@web/core/assets";
import { user } from "@web/core/user";

const DEFAULT_TZ = "America/Argentina/Buenos_Aires";
const MONTHS = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
];

/** Primer día del mes actual en la zona horaria del usuario, como "YYYY-MM-01". */
function currentPeriod() {
    const now = luxon.DateTime.now().setZone(user.tz || DEFAULT_TZ);
    return `${now.year}-${String(now.month).padStart(2, "0")}-01`;
}

/** Suma `delta` meses a un período "YYYY-MM-01". */
function shiftPeriod(period, delta) {
    const [y, m] = period.split("-").map(Number);
    const index = y * 12 + (m - 1) + delta;
    return `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, "0")}-01`;
}

export class ProfitScreen extends Component {
    static template = "business_balance.ProfitScreen";
    static props = ["*"];

    setup() {
        this.state = useState({
            period: currentPeriod(),
            company: "all",
            withVat: localStorage.getItem("bbl_with_vat") === "1",
            theme: localStorage.getItem("bbl_theme") || "dark",
            filters: { companies: [], categories: [], default_company: false },
            data: null,
            loading: true,
        });
        this.chartRef = useRef("profitChart");
        this.chart = null;

        onWillStart(async () => {
            try {
                await loadBundle("web.chartjs_lib");
            } catch (e) {
                console.warn("Chart.js no disponible", e);
            }
            this.state.filters = await rpc("/business_balance/filters", {});
            if (this.state.filters.companies.length > 1) {
                this.state.company = String(this.state.filters.default_company);
            }
            await this.load();
        });
        onMounted(() => this.renderChart());
        onWillUnmount(() => this.destroyChart());
    }

    // --- Datos ---

    async load() {
        this.state.loading = true;
        try {
            this.state.data = await rpc("/business_balance/month", {
                period: this.state.period,
                company: this.state.company,
                with_vat: this.state.withVat,
            });
        } finally {
            this.state.loading = false;
        }
    }

    async refresh() {
        await this.load();
        this.renderChart();
    }

    // --- Navegación y filtros ---

    get isCurrentMonth() {
        return this.state.period === currentPeriod();
    }

    get monthLabel() {
        const [y, m] = this.state.period.split("-").map(Number);
        const name = MONTHS[m - 1];
        return `${name.charAt(0).toUpperCase()}${name.slice(1)} ${y}`;
    }

    get prevMonthName() {
        const [, m] = shiftPeriod(this.state.period, -1).split("-").map(Number);
        return MONTHS[m - 1];
    }

    get isAllCompanies() {
        return this.state.company === "all";
    }

    get showCompanySelector() {
        return this.state.filters.companies.length > 1;
    }

    goMonth(delta) {
        const next = shiftPeriod(this.state.period, delta);
        if (delta > 0 && next > currentPeriod()) {
            return;
        }
        this.state.period = next;
        this.refresh();
    }

    goToPeriod(period) {
        this.state.period = period;
        this.refresh();
    }

    onCompanyChange(ev) {
        this.state.company = ev.target.value;
        this.refresh();
    }

    setVat(withVat) {
        if (this.state.withVat === withVat) {
            return;
        }
        this.state.withVat = withVat;
        localStorage.setItem("bbl_with_vat", withVat ? "1" : "0");
        this.refresh();
    }

    toggleTheme() {
        this.state.theme = this.state.theme === "dark" ? "light" : "dark";
        localStorage.setItem("bbl_theme", this.state.theme);
        this.renderChart();
    }

    // --- Formato ---

    money(value) {
        const symbol = (this.state.data && this.state.data.currency_symbol) || "$";
        const number = new Intl.NumberFormat("es-AR", { maximumFractionDigits: 0 }).format(Math.abs(value || 0));
        return `${value < 0 ? "−" : ""}${symbol} ${number}`;
    }

    get heroLabel() {
        const won = this.state.data.profit >= 0;
        const verb = won ? "ganaste" : "perdiste";
        if (this.isCurrentMonth) {
            return `Este mes ${verb}`;
        }
        const [, m] = this.state.period.split("-").map(Number);
        return `En ${MONTHS[m - 1]} ${verb}`;
    }

    get variationText() {
        const v = this.state.data.variation_pct;
        if (v === null || v === undefined) {
            return "";
        }
        const arrow = v > 0 ? "▲" : v < 0 ? "▼" : "=";
        return `${arrow} ${Math.abs(v)} % vs ${this.prevMonthName}`;
    }

    get variationClass() {
        const v = this.state.data.variation_pct;
        return !v ? "bbl-neutral" : v > 0 ? "bbl-up" : "bbl-down";
    }

    formatDate(iso) {
        const [, m, d] = iso.split("-");
        return `${d}/${m}`;
    }

    // --- Gráfico ---

    destroyChart() {
        if (this.chart) {
            this.chart.destroy();
            this.chart = null;
        }
    }

    renderChart() {
        this.destroyChart();
        const canvas = this.chartRef.el;
        if (!window.Chart || !canvas || !this.state.data) {
            return;
        }
        const light = this.state.theme === "light";
        Chart.defaults.color = light ? "#475569" : "#94a3b8";
        const series = this.state.data.series;
        const colors = series.map((s) => {
            const selected = s.period === this.state.period;
            if (s.profit >= 0) {
                return selected ? "#16a34a" : "rgba(34, 197, 94, 0.45)";
            }
            return selected ? "#dc2626" : "rgba(239, 68, 68, 0.45)";
        });
        this.chart = new Chart(canvas, {
            type: "bar",
            data: {
                labels: series.map((s) => s.label),
                datasets: [{ data: series.map((s) => s.profit), backgroundColor: colors, borderRadius: 6, maxBarThickness: 48 }],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                onClick: (_ev, elements) => {
                    if (elements.length) {
                        this.goToPeriod(series[elements[0].index].period);
                    }
                },
                plugins: {
                    legend: { display: false },
                    tooltip: { callbacks: { label: (ctx) => this.money(ctx.raw) } },
                },
                scales: {
                    x: { grid: { display: false } },
                    y: {
                        grid: { color: light ? "rgba(15,23,42,0.08)" : "rgba(148,163,184,0.12)" },
                        ticks: { callback: (v) => this.money(v), maxTicksLimit: 5 },
                    },
                },
            },
        });
    }
}

registry.category("actions").add("business_balance.profit_screen", ProfitScreen);
