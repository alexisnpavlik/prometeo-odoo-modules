/** @odoo-module **/

import { registry } from "@web/core/registry";
import { Component, onWillStart, onMounted, onWillUnmount, useRef, useState } from "@odoo/owl";
import { rpc } from "@web/core/network/rpc";
import { loadBundle } from "@web/core/assets";
import { user } from "@web/core/user";

const DEFAULT_TZ = "America/Argentina/Buenos_Aires";
const ACCOUNT_TYPES = { cash: "Efectivo", bank: "Banco", wallet: "Billetera virtual", other: "Otro" };

/** Fecha de hoy (YYYY-MM-DD) en la zona horaria del usuario de Odoo. */
function todayParts() {
    const tz = (user.context && user.context.tz) || DEFAULT_TZ;
    const parts = new Intl.DateTimeFormat("en-CA", { timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit" })
        .formatToParts(new Date());
    const get = (type) => parseInt(parts.find((p) => p.type === type).value, 10);
    return { y: get("year"), m: get("month"), d: get("day") };
}

const pad = (n) => String(n).padStart(2, "0");
const iso = (y, m, d) => `${y}-${pad(m)}-${pad(d)}`;
const lastDay = (y, m) => new Date(y, m, 0).getDate();

class BblDashboard extends Component {
    static template = "business_balance.DashboardTemplate";

    setup() {
        const t = todayParts();
        this.state = useState({
            preset: "month",
            startDate: iso(t.y, t.m, 1),
            endDate: iso(t.y, t.m, lastDay(t.y, t.m)),
            company: "all",
            companies: [],
            loading: true,
            theme: "dark",
            data: null,
        });
        this.incomeRef = useRef("incomeChart");
        this.expenseRef = useRef("expenseChart");
        this.charts = {};

        onWillStart(async () => {
            try {
                await loadBundle("web.chartjs_lib");
            } catch (e) {
                console.warn("Chart.js no disponible", e);
            }
            const filters = await rpc("/business_balance/filters", {});
            this.state.companies = filters.companies;
            await this.loadData();
        });
        onMounted(() => this.renderCharts());
        onWillUnmount(() => this.destroyCharts());
    }

    // --- Filtros ---

    setPreset(preset) {
        const t = todayParts();
        this.state.preset = preset;
        if (preset === "month") {
            this.state.startDate = iso(t.y, t.m, 1);
            this.state.endDate = iso(t.y, t.m, lastDay(t.y, t.m));
        } else if (preset === "last_month") {
            const y = t.m === 1 ? t.y - 1 : t.y;
            const m = t.m === 1 ? 12 : t.m - 1;
            this.state.startDate = iso(y, m, 1);
            this.state.endDate = iso(y, m, lastDay(y, m));
        } else if (preset === "year") {
            this.state.startDate = iso(t.y, 1, 1);
            this.state.endDate = iso(t.y, 12, 31);
        }
        this.refresh();
    }

    onDateChange(field, ev) {
        this.state.preset = "custom";
        this.state[field] = ev.target.value;
        if (this.state.startDate && this.state.endDate && this.state.startDate <= this.state.endDate) {
            this.refresh();
        }
    }

    onCompanyChange(ev) {
        this.state.company = ev.target.value;
        this.refresh();
    }

    toggleTheme() {
        this.state.theme = this.state.theme === "dark" ? "light" : "dark";
        this.renderCharts();
    }

    // --- Datos ---

    async loadData() {
        this.state.loading = true;
        try {
            this.state.data = await rpc("/business_balance/dashboard", {
                start_date: this.state.startDate,
                end_date: this.state.endDate,
                company: this.state.company,
            });
        } finally {
            this.state.loading = false;
        }
    }

    async refresh() {
        await this.loadData();
        this.renderCharts();
    }

    // --- Formato ---

    money(value) {
        const symbol = (this.state.data && this.state.data.currency_symbol) || "$";
        const number = new Intl.NumberFormat("es-AR", { minimumFractionDigits: 0, maximumFractionDigits: 0 }).format(value || 0);
        return `${symbol} ${number}`;
    }

    variation(key) {
        const value = this.state.data && this.state.data.variation[key];
        if (value === null || value === undefined) {
            return "—";
        }
        return `${value > 0 ? "+" : ""}${value.toFixed(1)}% vs período anterior`;
    }

    variationClass(key, inverse = false) {
        const value = this.state.data && this.state.data.variation[key];
        if (value === null || value === undefined || value === 0) {
            return "bbl-neutral";
        }
        return (value > 0) !== inverse ? "bbl-up" : "bbl-down";
    }

    accountType(type) {
        return ACCOUNT_TYPES[type] || type;
    }

    // --- Gráficos ---

    destroyCharts() {
        Object.values(this.charts).forEach((chart) => chart && chart.destroy());
        this.charts = {};
    }

    renderCharts() {
        this.destroyCharts();
        if (!window.Chart || !this.state.data) {
            return;
        }
        Chart.defaults.color = this.state.theme === "light" ? "#475569" : "#94a3b8";
        const current = this.state.data.current;
        this.charts.income = this.barChart(this.incomeRef.el, current.income_by_origin, "#22c55e");
        this.charts.expense = this.barChart(this.expenseRef.el, current.expense_by_category, "#ef4444");
    }

    barChart(canvas, rows, color) {
        if (!canvas || !rows.length) {
            return null;
        }
        const grid = this.state.theme === "light" ? "rgba(15,23,42,0.08)" : "rgba(148,163,184,0.12)";
        return new Chart(canvas, {
            type: "bar",
            data: {
                labels: rows.map((r) => r.label),
                datasets: [{ data: rows.map((r) => r.amount), backgroundColor: color, borderRadius: 6, maxBarThickness: 28 }],
            },
            options: {
                indexAxis: "y",
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { display: false },
                    tooltip: { callbacks: { label: (ctx) => this.money(ctx.raw) } },
                },
                scales: {
                    x: { grid: { color: grid }, ticks: { callback: (v) => this.money(v) } },
                    y: { grid: { display: false } },
                },
            },
        });
    }
}

registry.category("actions").add("business_balance.dashboard", BblDashboard);
