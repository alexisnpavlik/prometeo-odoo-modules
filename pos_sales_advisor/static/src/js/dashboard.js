/** @odoo-module **/

import { registry } from "@web/core/registry";
import { Component, onWillStart, onMounted, useState, onWillUnmount, useExternalListener } from "@odoo/owl";
import { rpc } from "@web/core/network/rpc";
import { loadJS } from "@web/core/assets";


/**
 * "Ahora" como Date local con el reloj y la zona de luxon: con server_time, la hora
 * del servidor en la zona de la empresa; sin él, la de la PC (igual que new Date()).
 */
function companyNow() {
    const n = luxon.DateTime.now();
    return new Date(n.year, n.month - 1, n.day, n.hour, n.minute, n.second);
}

class PosSalesAdvisorDashboard extends Component {
    static template = "pos_sales_advisor.DashboardTemplate";

    setup() {
        this.state = useState({
            preset: "30days",
            startDate: "",
            endDate: "",
            advisor: [],
            pos: [],
            openFilter: null,
            filterSearch: { advisor: "", company: "", pos: "" },
            company: [],
            search: "",
            activeTab: "summary",
            loading: false,
            syncTime: "Cargando...",
            theme: "dark",
        });

        this.filtersData = useState({
            advisors: [],
            pos_configs: [],
            pos_configs_by_company: {},
            companies: [],
            min_date: "",
            max_date: "",
        });

        this.metricsData = useState({
            kpis: {
                net_sales: 0,
                gross_sales: 0,
                refunds: 0,
                orders_count: 0,
                ticket_average: 0,
                without_advisor_count: 0,
                without_advisor_pct: 0,
            },
            charts: {
                advisor_ranking: { labels: [], values: [] },
                sales_trend: { labels: [], advisors: {}, timeframe: "Diario" },
                advisor_share: { labels: [], values: [] },
            },
            table: [],
        });

        this.salesData = useState({
            sales: [],
            page: 1,
            pages: 1,
            total: 0,
            perPage: 50,
        });

        this.charts = {};

        // Click afuera cierra el desplegable abierto; adentro lo frena t-on-click.stop

        useExternalListener(window, "click", () => {

            this.state.openFilter = null;

        });


        onWillStart(async () => {
            await loadJS("https://cdn.jsdelivr.net/npm/chart.js");
            this.setPresetDates(this.state.preset);
            await this.loadFiltersMetadata();
            await this.refreshData();
        });

        onMounted(() => {
            this.renderAllCharts();
        });

        onWillUnmount(() => {
            Object.values(this.charts).forEach((chart) => {
                if (chart) {
                    chart.destroy();
                }
            });
        });
    }

    // --- Getters reactivos ---
    get currentPosList() {
        const companies = this.state.company;
        if (!companies.length) {
            return this.filtersData.pos_configs;
        }
        const byCompany = this.filtersData.pos_configs_by_company;
        return companies.flatMap((company) => byCompany[company] || []);
    }

    get filteredTableRows() {
        const search = (this.state.search || "").toLowerCase().trim();
        if (!search) return this.metricsData.table;
        return this.metricsData.table.filter(
            (r) => r.asesor && r.asesor.toLowerCase().includes(search)
        );
    }

    // --- Manejo de eventos ---
    onPresetClick(preset) {
        this.state.preset = preset;
        this.setPresetDates(preset);
    }

    onStartDateChange(ev) {
        this.state.preset = "custom";
        this.state.startDate = ev.target.value;
    }

    onEndDateChange(ev) {
        this.state.preset = "custom";
        this.state.endDate = ev.target.value;
    }

    onSearchInput(ev) {
        this.state.search = ev.target.value;
    }

    onCompanyChange() {
        // Al cambiar de empresa, descartar las cajas que ya no pertenecen a la lista filtrada.
        const posList = this.currentPosList;
        this.state.pos = this.state.pos.filter((pos) => posList.includes(pos));
    }

    switchTab(tab) {
        this.state.activeTab = tab;
        if (tab === "sales") {
            this.loadSales();
        } else if (tab === "summary") {
            setTimeout(() => this.renderAllCharts(), 50);
        }
    }

    async prevSalesPage() {
        if (this.salesData.page > 1) {
            this.salesData.page--;
            await this.loadSales();
        }
    }

    async nextSalesPage() {
        if (this.salesData.page < this.salesData.pages) {
            this.salesData.page++;
            await this.loadSales();
        }
    }

    toggleTheme() {
        this.state.theme = this.state.theme === "dark" ? "light" : "dark";
        setTimeout(() => this.renderAllCharts(), 50);
    }

    // --- Filtros multi-selección (mismo patrón que métricas gerenciales) ---
    filterOptions(field) {
        if (field === "advisor") return this.filtersData.advisors.map((a) => [a, a]);
        if (field === "company") return this.filtersData.companies.map((c) => [c, c]);
        if (field === "pos") return this.currentPosList.map((p) => [p, p]);
        return [];
    }

    visibleOptions(field) {
        const term = this.state.filterSearch[field].toLowerCase().trim();
        const options = this.filterOptions(field);
        return term ? options.filter(([, label]) => String(label).toLowerCase().includes(term)) : options;
    }

    multiLabel(field, emptyLabel, pluralLabel) {
        const selection = this.state[field];
        if (!selection.length) return emptyLabel;
        if (selection.length === 1) {
            const option = this.filterOptions(field).find(([value]) => value === selection[0]);
            return option ? option[1] : selection[0];
        }
        return `${selection.length} ${pluralLabel}`;
    }

    toggleFilterPanel(field) {
        this.state.openFilter = this.state.openFilter === field ? null : field;
    }

    isFilterSelected(field, value) {
        return this.state[field].includes(value);
    }

    toggleFilterValue(field, value) {
        const selection = this.state[field];
        const idx = selection.indexOf(value);
        if (idx === -1) {
            selection.push(value);
        } else {
            selection.splice(idx, 1);
        }
        if (field === "company") {
            this.onCompanyChange();
        }
    }

    selectAllFilterValues(field) {
        this.state[field] = [];
        if (field === "company") {
            this.onCompanyChange();
        }
    }

    onFilterSearchInput(field, ev) {
        this.state.filterSearch[field] = ev.target.value;
    }

    async applyFilters() {
        this.state.openFilter = null;
        this.salesData.page = 1;
        await this.refreshData();
        if (this.state.activeTab === "sales") {
            await this.loadSales();
        }
    }

    async clearFilters() {
        this.state.preset = "30days";
        this.setPresetDates("30days");
        this.state.advisor = [];
        this.state.pos = [];
        this.state.company = [];
        this.state.filterSearch = { advisor: "", company: "", pos: "" };
        this.state.openFilter = null;
        this.state.search = "";
        this.salesData.page = 1;
        await this.refreshData();
        if (this.state.activeTab === "sales") {
            await this.loadSales();
        }
    }

    // --- Formateadores ---
    formatCurrency(val) {
        return new Intl.NumberFormat("es-AR", {
            style: "currency",
            currency: "ARS",
            minimumFractionDigits: 2,
        }).format(val || 0);
    }

    formatPercent(val) {
        return `${(val || 0).toFixed(1)}%`;
    }

    // --- Fechas predefinidas ---
    setPresetDates(preset) {
        const today = companyNow();
        let start = companyNow();
        let end = companyNow();

        switch (preset) {
            case "today":
                break;
            case "yesterday":
                start.setDate(today.getDate() - 1);
                end.setDate(today.getDate() - 1);
                break;
            case "7days":
                start.setDate(today.getDate() - 7);
                break;
            case "30days":
                start.setDate(today.getDate() - 30);
                break;
            case "60days":
                start.setDate(today.getDate() - 60);
                break;
            case "90days":
                start.setDate(today.getDate() - 90);
                break;
            case "all":
                start = null;
                end = null;
                break;
        }

        const formatDate = (d) => {
            if (!d) return "";
            const year = d.getFullYear();
            const month = String(d.getMonth() + 1).padStart(2, "0");
            const day = String(d.getDate()).padStart(2, "0");
            return `${year}-${month}-${day}`;
        };

        this.state.startDate = formatDate(start);
        this.state.endDate = formatDate(end);
    }

    // --- RPC ---
    async loadFiltersMetadata() {
        try {
            const data = await rpc("/pos_sales_advisor/filters", {});
            Object.assign(this.filtersData, data);
        } catch (e) {
            console.error("Error al cargar metadatos de filtros:", e);
        }
    }

    async refreshData() {
        this.state.loading = true;
        this.state.syncTime = "Sincronizando...";
        try {
            const metrics = await rpc("/pos_sales_advisor/metrics", {
                start_date: this.state.startDate || null,
                end_date: this.state.endDate || null,
                advisor: [...this.state.advisor],
                pos: [...this.state.pos],
                company: [...this.state.company],
            });
            Object.assign(this.metricsData, metrics);
            setTimeout(() => this.renderAllCharts(), 50);
            this.state.syncTime = `Sincronizado: ${companyNow().toLocaleTimeString()}`;
        } catch (e) {
            console.error("Error al sincronizar métricas de asesores:", e);
            this.state.syncTime = "Error de sincronización";
        } finally {
            this.state.loading = false;
        }
    }

    exportCSV() {
        const params = new URLSearchParams({
            start_date: this.state.startDate || "",
            end_date: this.state.endDate || "",
            advisor: JSON.stringify(this.state.advisor),
            pos: JSON.stringify(this.state.pos),
            company: JSON.stringify(this.state.company),
        });
        window.open(`/pos_sales_advisor/export?${params.toString()}`, "_blank");
    }

    async loadSales() {
        this.state.loading = true;
        try {
            const data = await rpc("/pos_sales_advisor/sales", {
                start_date: this.state.startDate || null,
                end_date: this.state.endDate || null,
                advisor: [...this.state.advisor],
                pos: [...this.state.pos],
                company: [...this.state.company],
                page: this.salesData.page,
                per_page: this.salesData.perPage,
            });
            Object.assign(this.salesData, data);
        } catch (e) {
            console.error("Error al cargar ventas por asesor:", e);
        } finally {
            this.state.loading = false;
        }
    }

    exportSalesCSV() {
        const params = new URLSearchParams({
            start_date: this.state.startDate || "",
            end_date: this.state.endDate || "",
            advisor: JSON.stringify(this.state.advisor),
            pos: JSON.stringify(this.state.pos),
            company: JSON.stringify(this.state.company),
        });
        window.open(`/pos_sales_advisor/export_sales?${params.toString()}`, "_blank");
    }

    // --- Gráficos ---
    createOrUpdateChart(canvasId, type, data, extraOptions = {}) {
        const canvas = document.getElementById(canvasId);
        if (!canvas) return;
        if (this.charts[canvasId]) {
            this.charts[canvasId].destroy();
        }
        this.charts[canvasId] = new Chart(canvas, {
            type: type,
            data: data,
            options: Object.assign(
                {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: { legend: { display: false } },
                },
                extraOptions
            ),
        });
    }

    renderAllCharts() {
        const isLight = this.state.theme === "light";
        const textColor = isLight ? "#475569" : "#94a3b8";
        const gridColor = isLight ? "rgba(0, 0, 0, 0.05)" : "rgba(255, 255, 255, 0.04)";
        Chart.defaults.color = textColor;

        const gridConfig = {
            color: gridColor,
            borderColor: "transparent",
            drawBorder: false,
        };

        const palette = [
            { border: "#3b82f6", bg: "rgba(59, 130, 246, 0.08)" },
            { border: "#a855f7", bg: "rgba(168, 85, 247, 0.08)" },
            { border: "#10b981", bg: "rgba(16, 185, 129, 0.08)" },
            { border: "#f59e0b", bg: "rgba(245, 158, 11, 0.08)" },
            { border: "#ec4899", bg: "rgba(236, 72, 153, 0.08)" },
            { border: "#06b6d4", bg: "rgba(6, 182, 212, 0.08)" },
        ];

        // 1. Ranking de asesores (barras horizontales por neto)
        const ranking = this.metricsData.charts.advisor_ranking;
        this.createOrUpdateChart("chart-advisor-ranking", "bar", {
            labels: ranking.labels,
            datasets: [{
                label: "Ventas Netas",
                data: ranking.values,
                backgroundColor: "rgba(59, 130, 246, 0.5)",
                borderColor: "#3b82f6",
                borderWidth: 2,
                borderRadius: 6,
            }],
        }, {
            indexAxis: "y",
            scales: {
                x: { grid: gridConfig, ticks: { callback: (v) => this.formatCurrency(v).split(",")[0] } },
                y: { grid: gridConfig },
            },
        });

        // 2. Evolución temporal por asesor (líneas, top 6)
        const trend = this.metricsData.charts.sales_trend;
        const datasets = [];
        let colorIdx = 0;
        Object.keys(trend.advisors).forEach((advisorName) => {
            const color = palette[colorIdx % palette.length];
            colorIdx++;
            datasets.push({
                label: advisorName,
                data: trend.advisors[advisorName],
                borderColor: color.border,
                backgroundColor: color.bg,
                fill: true,
                tension: 0.4,
                borderWidth: 3,
                pointBackgroundColor: color.border,
                pointHoverRadius: 6,
            });
        });
        this.createOrUpdateChart("chart-advisor-trend", "line", {
            labels: trend.labels,
            datasets: datasets,
        }, {
            plugins: {
                legend: {
                    display: true,
                    position: "top",
                    labels: {
                        color: textColor,
                        boxWidth: 12,
                        boxHeight: 12,
                        usePointStyle: true,
                        pointStyle: "circle",
                        font: { size: 11, weight: "bold" },
                        padding: 15,
                    },
                },
            },
            scales: {
                x: { grid: gridConfig },
                y: { grid: gridConfig, ticks: { callback: (v) => this.formatCurrency(v).split(",")[0] } },
            },
        });

        // 3. Participación por asesor (doughnut)
        const share = this.metricsData.charts.advisor_share;
        this.createOrUpdateChart("chart-advisor-share", "doughnut", {
            labels: share.labels,
            datasets: [{
                data: share.values,
                backgroundColor: share.labels.map((_, i) => palette[i % palette.length].border),
                borderWidth: 0,
            }],
        }, {
            cutout: "62%",
            plugins: {
                legend: {
                    display: true,
                    position: "bottom",
                    labels: {
                        color: textColor,
                        boxWidth: 10,
                        boxHeight: 10,
                        usePointStyle: true,
                        pointStyle: "circle",
                        font: { size: 11 },
                        padding: 10,
                    },
                },
                tooltip: {
                    callbacks: {
                        label: (ctx) => {
                            const total = share.values.reduce((a, b) => a + b, 0);
                            const pct = total > 0 ? ((ctx.parsed / total) * 100).toFixed(1) : 0;
                            return ` ${ctx.label}: ${pct}% (${this.formatCurrency(ctx.parsed)})`;
                        },
                    },
                },
            },
        });
    }
}

registry.category("actions").add("pos_sales_advisor.dashboard", PosSalesAdvisorDashboard);
