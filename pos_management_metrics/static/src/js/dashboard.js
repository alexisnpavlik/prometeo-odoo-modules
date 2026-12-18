/** @odoo-module **/

import { registry } from "@web/core/registry";
import { Component, onWillStart, useState, useExternalListener } from "@odoo/owl";
import { rpc } from "@web/core/network/rpc";

const MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"];
const WEEKDAYS = ["domingo", "lunes", "martes", "miércoles", "jueves", "viernes", "sábado"];
const TABS = [
    ["suc", "Sucursales"], ["ven", "Ventas"], ["art", "Artículos"], ["cat", "Categorías"],
    ["mar", "Márgenes y stock"], ["caj", "Cajas"], ["cca", "Cuenta corriente"],
];
const GOOD = "pmm-good";
const BAD = "pmm-bad";
const MUTED = "pmm-muted";
// Aviso de faltante de caja desde este monto, y de ventas con pérdida desde esta cantidad de líneas
const CASH_ALERT = 20000;
const NEG_LINES_ALERT = 20;
const SESSIONS_PAGE = 25;

/** Fecha local YYYY-MM-DD (nunca toISOString: UTC adelanta el día a la noche). */
function ymd(d) {
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function addDays(d, n) {
    const r = new Date(d);
    r.setDate(r.getDate() + n);
    return r;
}

function ddmm(s) {
    if (!s) return "";
    const [, m, d] = s.split("-");
    return `${d}/${m}`;
}

class PosDashboardMetrics extends Component {
    static template = "pos_management_metrics.DashboardTemplate";

    setup() {
        this.state = useState({
            preset: "month",
            startDate: "",
            endDate: "",
            compareStart: "",
            compareEnd: "",
            compareLabel: "",
            cashier: "all",
            // Multi-selección: lista vacía = "todas"
            pos: [],
            company: [],
            category: [],
            barcode: [],
            barcodeInput: "",
            barcodeNames: {},
            barcodeSuggestions: [],
            barcodeActive: 0,
            openFilter: null,
            posSearch: "",
            companySearch: "",
            categorySearch: "",
            showFilters: false,
            tab: "suc",
            artSort: "revenue",
            marginSign: "positive",
            sesSort: "worst",
            sesAll: false,
            loading: false,
            syncTime: "Cargando...",
            theme: "light",
        });

        this.filtersData = useState({ pos_configs: [], cashiers: [], companies: [], categories: [], min_date: "", max_date: "" });
        this.metricsData = useState({ loaded: false, kpis: {}, charts: {}, profitability: {}, comparison: null });
        this.sessionsData = useState([]);
        this.topArticlesData = useState({ loaded: false, by_revenue: [], by_units: [] });
        // Pestaña Cuenta corriente: con datos sólo si customer_checking_account está instalado
        this.ccaData = useState({ available: false, kpis: {}, withdrawals: [] });
        // Valor del stock: foto del momento. Venta con IVA; costo y margen en el modo del margen
        this.stockData = useState({ loaded: false, gross: { rows: [], totals: {} }, margin: { rows: [], totals: {} } });

        onWillStart(async () => {
            this.setPresetDates(this.state.preset);
            await this.loadFiltersMetadata();
            await this.refreshData();
        });

        // Cierra el panel de checkboxes al hacer clic fuera del filtro
        useExternalListener(window, "click", () => {
            this.state.openFilter = null;
        });
    }

    // ---------------------------------------------------------------- formatos

    money(v) {
        if (v === null || v === undefined || isNaN(v)) return "—";
        const a = Math.abs(v);
        const s = a >= 1e6
            ? "$" + (a / 1e6).toLocaleString("es-AR", { minimumFractionDigits: 1, maximumFractionDigits: 1 }) + " M"
            : "$" + Math.round(a).toLocaleString("es-AR");
        return (v < 0 ? "−" : "") + s;
    }

    num(v, d = 0) {
        return Number(v || 0).toLocaleString("es-AR", { minimumFractionDigits: d, maximumFractionDigits: d }).replace("-", "−");
    }

    pct(v, d = 1) {
        return v === null || v === undefined || !isFinite(v) ? "—" : `${this.num(v, d)} %`;
    }

    /** Variación con flecha y clase de color; null = sin dato para comparar. */
    change(p, suffix = "") {
        if (p === null || p === undefined || !isFinite(p)) return { text: "—", cls: MUTED };
        return { text: `${p >= 0 ? "▲" : "▼"} ${this.num(Math.abs(p), 1)} %${suffix}`, cls: p >= 0 ? GOOD : BAD };
    }

    ratioChange(cur, prev) {
        return prev ? this.change((cur / prev - 1) * 100) : this.change(null);
    }

    // ---------------------------------------------------------------- período

    setPresetDates(preset) {
        const today = new Date();
        let start = today, end = today, cStart = null, cEnd = null, label = "";
        switch (preset) {
            case "today":
                cStart = cEnd = addDays(today, -7);
                label = `el ${WEEKDAYS[today.getDay()]} anterior`;
                break;
            case "week":
                start = addDays(today, -6);
                cStart = addDays(today, -13);
                cEnd = addDays(today, -7);
                label = "los 7 días anteriores";
                break;
            case "month": {
                start = new Date(today.getFullYear(), today.getMonth(), 1);
                cStart = new Date(today.getFullYear(), today.getMonth() - 1, 1);
                const lastPrev = new Date(today.getFullYear(), today.getMonth(), 0);
                cEnd = new Date(cStart.getFullYear(), cStart.getMonth(), Math.min(today.getDate(), lastPrev.getDate()));
                label = `del 1 al ${cEnd.getDate()} de ${MONTHS[cStart.getMonth()]}`;
                break;
            }
            case "prevmonth":
                start = new Date(today.getFullYear(), today.getMonth() - 1, 1);
                end = new Date(today.getFullYear(), today.getMonth(), 0);
                cStart = new Date(today.getFullYear(), today.getMonth() - 2, 1);
                cEnd = new Date(today.getFullYear(), today.getMonth() - 1, 0);
                label = MONTHS[cStart.getMonth()];
                break;
            case "all":
                start = end = null;
                break;
        }
        this.state.startDate = start ? ymd(start) : "";
        this.state.endDate = end ? ymd(end) : "";
        this.state.compareStart = cStart ? ymd(cStart) : "";
        this.state.compareEnd = cEnd ? ymd(cEnd) : "";
        this.state.compareLabel = label;
    }

    get presets() {
        return [["today", "Hoy"], ["week", "Esta semana"], ["month", "Este mes"], ["prevmonth", "Mes anterior"], ["all", "Todo"]];
    }

    get periodLabel() {
        const name = Object.fromEntries(this.presets)[this.state.preset] || "Período elegido";
        if (!this.state.startDate) return `${name} (desde el inicio)`;
        const range = this.state.startDate === this.state.endDate
            ? ddmm(this.state.startDate) : `${ddmm(this.state.startDate)} – ${ddmm(this.state.endDate)}`;
        return `${name} (${range})`;
    }

    /** Contra qué se compara: el texto del atajo o, con fechas a mano, el rango que devolvió el servidor. */
    get compareText() {
        const cmp = this.metricsData.comparison;
        if (!cmp) return "";
        if (this.state.preset !== "custom" && this.state.compareLabel) return this.state.compareLabel;
        return `${ddmm(cmp.start)} – ${ddmm(cmp.end)}`;
    }

    async onPresetClick(preset) {
        this.state.preset = preset;
        this.setPresetDates(preset);
        await this.refreshData();
    }

    onStartDateChange(ev) {
        this.state.preset = "custom";
        this.state.startDate = ev.target.value;
        this.state.compareStart = this.state.compareEnd = this.state.compareLabel = "";
    }

    onEndDateChange(ev) {
        this.state.preset = "custom";
        this.state.endDate = ev.target.value;
        this.state.compareStart = this.state.compareEnd = this.state.compareLabel = "";
    }

    // ---------------------------------------------------------------- filtros

    get visiblePosConfigs() { return this._search(this.filtersData.pos_configs, this.state.posSearch); }
    get visibleCompanies() { return this._search(this.filtersData.companies, this.state.companySearch); }
    get visibleCategories() { return this._search(this.filtersData.categories, this.state.categorySearch); }

    _search(list, term) {
        term = (term || "").toLowerCase().trim();
        return term ? (list || []).filter((c) => c.toLowerCase().includes(term)) : (list || []);
    }

    get posLabel() { return this._multiLabel(this.state.pos, "Todas las cajas", "cajas seleccionadas"); }
    get companyLabel() { return this._multiLabel(this.state.company, "Todas las sucursales", "sucursales seleccionadas"); }
    get categoryLabel() { return this._multiLabel(this.state.category, "Todas las categorías", "categorías seleccionadas"); }

    _multiLabel(selection, emptyLabel, pluralLabel) {
        if (!selection.length) return emptyLabel;
        if (selection.length === 1) return selection[0];
        return `${selection.length} ${pluralLabel}`;
    }

    /** Etiquetas de los filtros aplicados, para que siempre se vea qué se está mirando. */
    get activeFilterChips() {
        const chips = [];
        if (this.state.company.length) chips.push({ key: "company", label: `Sucursal: ${this.companyLabel}` });
        if (this.state.pos.length) chips.push({ key: "pos", label: `Caja: ${this.posLabel}` });
        if (this.state.cashier !== "all") chips.push({ key: "cashier", label: `Cajero: ${this.state.cashier}` });
        if (this.state.category.length) chips.push({ key: "category", label: `Categoría: ${this.categoryLabel}` });
        if (this.state.barcode.length) chips.push({ key: "barcode", label: `Códigos: ${this.state.barcode.length}` });
        return chips;
    }

    async removeFilterChip(key) {
        if (key === "cashier") this.state.cashier = "all";
        else this.state[key] = [];
        await this.refreshData();
    }

    toggleFilterPanel(field) { this.state.openFilter = this.state.openFilter === field ? null : field; }
    isFilterSelected(field, value) { return this.state[field].includes(value); }
    toggleFilterValue(field, value) {
        const selection = this.state[field];
        const idx = selection.indexOf(value);
        if (idx === -1) selection.push(value);
        else selection.splice(idx, 1);
    }
    selectAllFilterValues(field) { this.state[field] = []; }
    onFilterSearchInput(field, ev) { this.state[field] = ev.target.value; }
    toggleFilters() { this.state.showFilters = !this.state.showFilters; }
    set(key, value) { this.state[key] = value; }
    onCashierChange(ev) { this.state.cashier = ev.target.value; }
    toggleTheme() { this.state.theme = this.state.theme === "dark" ? "light" : "dark"; }

    /** Tocar una sucursal en la tabla filtra todo el tablero por ella; tocarla de nuevo lo quita. */
    async pickCompany(key) {
        this.state.company = this.state.company.length === 1 && this.state.company[0] === key ? [] : [key];
        await this.refreshData();
    }

    // --- Código de barras: sugerencias mientras se escribe; el lector manda el código + Enter
    onBarcodeInput(ev) {
        this.state.barcodeInput = ev.target.value;
        clearTimeout(this.barcodeTimer);
        this.barcodeTimer = setTimeout(() => this.searchBarcodes(), 250);
    }

    async searchBarcodes() {
        const term = (this.state.barcodeInput || "").trim();
        if (term.length < 2) {
            this.closeBarcodeSuggestions();
            return;
        }
        try {
            const found = await rpc("/pos_management_metrics/barcode_search", { term });
            if (term !== (this.state.barcodeInput || "").trim()) return;
            this.barcodeSuggestTerm = term;
            this.state.barcodeSuggestions = found.filter((s) => !this.state.barcode.includes(s.barcode));
            this.state.barcodeActive = 0;
        } catch (e) {
            console.error("Error al buscar productos por código de barras:", e);
        }
    }

    closeBarcodeSuggestions() {
        clearTimeout(this.barcodeTimer);
        this.barcodeSuggestTerm = null;
        this.state.barcodeSuggestions = [];
        this.state.barcodeActive = 0;
    }

    async onBarcodeKeydown(ev) {
        const list = this.state.barcodeSuggestions;
        if ((ev.key === "ArrowDown" || ev.key === "ArrowUp") && list.length) {
            ev.preventDefault();
            const step = ev.key === "ArrowDown" ? 1 : -1;
            this.state.barcodeActive = (this.state.barcodeActive + step + list.length) % list.length;
            return;
        }
        if (ev.key === "Escape") {
            this.closeBarcodeSuggestions();
            return;
        }
        if (ev.key !== "Enter") return;
        ev.preventDefault();
        const typed = (this.state.barcodeInput || "").trim();
        const pick = list[this.state.barcodeActive];
        if (pick && this.barcodeSuggestTerm === typed && !list.some((s) => s.barcode === typed)) {
            this.selectBarcode(pick);
        } else {
            await this.addBarcodes();
        }
    }

    selectBarcode(suggestion) {
        this.state.barcodeNames[suggestion.barcode] = suggestion.name;
        if (!this.state.barcode.includes(suggestion.barcode)) this.state.barcode.push(suggestion.barcode);
        this.state.barcodeInput = "";
        this.closeBarcodeSuggestions();
    }

    async addBarcodes() {
        this.closeBarcodeSuggestions();
        const codes = (this.state.barcodeInput || "").split(/[\s,;]+/).filter(Boolean);
        this.state.barcodeInput = "";
        const fresh = [...new Set(codes)].filter((c) => !this.state.barcode.includes(c));
        if (!fresh.length) return;
        this.state.barcode.push(...fresh);
        await this.loadBarcodeNames(fresh);
    }

    removeBarcode(code) { this.state.barcode = this.state.barcode.filter((c) => c !== code); }

    barcodeName(code) {
        const name = this.state.barcodeNames[code];
        return name === null ? "Sin producto" : name || "";
    }

    async loadBarcodeNames(codes) {
        try {
            const names = await rpc("/pos_management_metrics/barcode_names", { barcodes: codes });
            for (const code of codes) this.state.barcodeNames[code] = names[code] || null;
        } catch (e) {
            console.error("Error al buscar los productos de los códigos de barras:", e);
        }
    }

    async applyFilters() {
        await this.addBarcodes();
        this.state.showFilters = false;
        await this.refreshData();
    }

    async clearFilters() {
        Object.assign(this.state, {
            preset: "month", pos: [], cashier: "all", company: [], category: [], barcode: [], barcodeInput: "",
            posSearch: "", companySearch: "", categorySearch: "", openFilter: null, showFilters: false,
        });
        this.setPresetDates("month");
        await this.refreshData();
    }

    // ---------------------------------------------------------------- datos

    get baseParams() {
        return {
            start_date: this.state.startDate || null,
            end_date: this.state.endDate || null,
            pos: JSON.stringify([...this.state.pos]),
            cashier: this.state.cashier,
            company: JSON.stringify([...this.state.company]),
            category: JSON.stringify([...this.state.category]),
            barcode: JSON.stringify([...this.state.barcode]),
        };
    }

    get marginMode() {
        return (this.metricsData.profitability && this.metricsData.profitability.iva_mode) || "net";
    }

    async loadFiltersMetadata() {
        try {
            Object.assign(this.filtersData, await rpc("/pos_management_metrics/filters", {}));
        } catch (e) {
            console.error("Error al cargar metadatos de filtros:", e);
        }
    }

    async refreshData() {
        this.state.loading = true;
        this.state.syncTime = "Sincronizando...";
        this.topArticlesData.loaded = false;
        this.stockData.loaded = false;
        try {
            // Las ventas siempre con IVA (lo cobrado); el servidor calcula el margen en el modo de Ajustes
            const [metrics] = await Promise.all([
                rpc("/pos_management_metrics/metrics", {
                    ...this.baseParams, iva_mode: "gross",
                    compare_start: this.state.compareStart || null,
                    compare_end: this.state.compareEnd || null,
                }),
                this.loadSessions(),
            ]);
            Object.assign(this.metricsData, metrics, { loaded: true });
            await Promise.all([this.loadCca(), this.loadTabData()]);
            this.state.syncTime = `Actualizado ${new Date().toLocaleTimeString("es-AR", { hour: "2-digit", minute: "2-digit" })}`;
        } catch (e) {
            console.error("Error al sincronizar métricas:", e);
            this.state.syncTime = "Error de sincronización";
        } finally {
            this.state.loading = false;
        }
    }

    async switchTab(tab) {
        this.state.tab = tab;
        await this.loadTabData();
    }

    /** Carga diferida de lo que sólo usa una pestaña. */
    async loadTabData() {
        if (this.state.tab === "art" && !this.topArticlesData.loaded) await this.loadTopArticles();
        if (this.state.tab === "mar" && !this.stockData.loaded) await this.loadStockValue();
    }

    async loadSessions() {
        try {
            const p = this.baseParams;
            const data = await rpc("/pos_management_metrics/sessions", {
                start_date: p.start_date, end_date: p.end_date, pos: p.pos, cashier: p.cashier, company: p.company,
            });
            this.sessionsData.length = 0;
            this.sessionsData.push(...data.sessions);
        } catch (e) {
            console.error("Error al cargar auditoría de cajas:", e);
        }
    }

    async loadTopArticles() {
        try {
            const data = await rpc("/pos_management_metrics/top_articles", { ...this.baseParams, limit: 50, iva_mode: "gross" });
            Object.assign(this.topArticlesData, data, { loaded: true });
        } catch (e) {
            console.error("Error al cargar top de artículos:", e);
        }
    }

    async loadCca() {
        try {
            const p = this.baseParams;
            const data = await rpc("/pos_management_metrics/cca", {
                start_date: p.start_date, end_date: p.end_date, company: p.company, category: p.category,
                barcode: p.barcode, iva_mode: this.marginMode,
            });
            this.ccaData.available = Boolean(data && data.kpis);
            this.ccaData.kpis = data ? data.kpis : {};
            this.ccaData.withdrawals = data ? data.withdrawals : [];
        } catch (e) {
            console.error("Error al cargar cuenta corriente:", e);
        }
    }

    async loadStockValue() {
        try {
            const p = this.baseParams;
            const params = { company: p.company, category: p.category, barcode: p.barcode };
            const [gross, margin] = await Promise.all([
                rpc("/pos_management_metrics/stock_value", { ...params, iva_mode: "gross" }),
                rpc("/pos_management_metrics/stock_value", { ...params, iva_mode: this.marginMode }),
            ]);
            Object.assign(this.stockData, { gross, margin, loaded: true });
        } catch (e) {
            console.error("Error al cargar el valor del stock:", e);
        }
    }

    exportTopArticlesExcel() {
        const params = new URLSearchParams({
            ...this.baseParams, start_date: this.state.startDate || "", end_date: this.state.endDate || "",
            limit: 50, iva_mode: "gross",
        });
        window.open(`/pos_management_metrics/export_top_articles?${params.toString()}`, "_blank");
    }

    // ---------------------------------------------------------------- inicio

    get k() {
        const kp = this.metricsData.kpis || {};
        const pr = this.metricsData.profitability || {};
        const cmp = this.metricsData.comparison;
        const vs = this.compareText ? ` vs ${this.compareText}` : "";
        const withCmp = (cur, prev) => {
            if (!cmp || !prev) return { text: cmp ? "sin datos para comparar" : "sin período de comparación", cls: MUTED };
            const c = this.change((cur / prev - 1) * 100, vs);
            return c;
        };
        let marginDelta = { text: "sin período de comparación", cls: MUTED };
        if (cmp) {
            // Con poca cobertura de costo la variación del margen habla de qué se cargó, no del negocio
            if ((pr.cost_coverage_percent || 0) < 30 || (cmp.cost_coverage_percent || 0) < 30) {
                marginDelta = { text: "sin comparación: pocos productos con costo", cls: MUTED };
            } else if (cmp.margin_percent !== null) {
                const d = pr.margin_percent - cmp.margin_percent;
                marginDelta = { text: `${d >= 0 ? "▲" : "▼"} ${this.num(Math.abs(d), 1)} puntos${vs}`, cls: d >= 0 ? GOOD : BAD };
            }
        }
        const hasCost = (pr.costed_revenue || 0) > 0;
        const yoy = pr.yoy_growth_revenue;
        const minDate = this.filtersData.min_date;
        return {
            ventas: this.money(kp.total_revenue),
            ventasDelta: withCmp(kp.total_revenue, cmp && cmp.total_revenue),
            ordenes: this.num(kp.total_orders),
            devol: this.num(kp.refund_orders),
            margin: hasCost ? this.pct(pr.margin_percent) : "sin costos",
            marginDelta,
            profit: this.money(pr.gross_profit),
            costedSales: this.money(pr.costed_revenue),
            cov: this.pct(pr.cost_coverage_percent, 0),
            lowCov: hasCost && (pr.cost_coverage_percent || 0) < 80,
            prodCov: `${this.num(pr.products_with_cost)} de ${this.num(pr.products_sold)}`,
            ivaLabel: this.marginMode === "gross" ? "con IVA" : "sin IVA",
            ticket: this.money(kp.ticket_average),
            ticketDelta: withCmp(kp.ticket_average, cmp && cmp.ticket_average),
            sur: this.money(kp.surcharge_total),
            surPct: this.pct(kp.surcharge_percent),
            disc: this.money(kp.discount_total),
            discPct: this.pct(kp.discount_percent),
            discGlobal: this.money(kp.discount_global),
            discLine: this.money(kp.discount_line),
            units: this.num(kp.total_qty),
            itemsPerTicket: this.num(pr.unidades_por_ticket, 1),
            yoy: yoy === null || yoy === undefined ? { text: "Sin datos", cls: MUTED } : this.change(yoy),
            yoyNote: yoy === null || yoy === undefined
                ? (minDate ? `Hay ventas desde el ${minDate.split("-").reverse().join("/")}` : "Sin ventas el año anterior")
                : "contra el mismo período del año anterior",
            cashDiff: this.money(kp.cash_difference),
            cashCls: (kp.cash_difference || 0) < -1000 ? BAD : "",
        };
    }

    get companyRows() {
        return ((this.metricsData.charts || {}).company_trend || {}).rows || [];
    }

    /** Sólo excepciones accionables, lo urgente primero, cinco como máximo. */
    get alerts() {
        const out = [];
        this.sessionsData
            .filter((s) => s.estado_sesion === "closed" && s.diferencia_caja <= -CASH_ALERT)
            .sort((a, b) => a.diferencia_caja - b.diferencia_caja)
            .slice(0, 3)
            .forEach((s) => out.push({
                key: `caja-${s.sesion_id}`, critical: true,
                title: `${s.punto_venta}: faltante de ${this.money(-s.diferencia_caja)}`,
                meta: `Sesión ${s.sesion} de ${s.abierta_por || "—"}, cerró el ${this.formatDatetime(s.cierre)}`,
                action: "Ver cajas", go: () => this.goToSessions(),
            }));
        this.companyRows
            .filter((r) => (r.neg_lines || 0) >= NEG_LINES_ALERT)
            .sort((a, b) => b.neg_lines - a.neg_lines)
            .slice(0, 2)
            .forEach((r) => out.push({
                key: `neg-${r.key}`, critical: false,
                title: `${r.name}: ${this.num(r.neg_lines)} ventas con costo mayor al precio`,
                meta: `Pérdida aparente de ${this.money(r.neg_loss)}. Probablemente el costo de la ficha está mal cargado.`,
                action: "Ver fugas", go: () => this.goToLeaks(r.key),
            }));
        if (this.state.company.length !== 1) {
            const chain = this.metricsData.charts.company_trend.chain_growth;
            this.companyRows
                .filter((r) => !r.small && r.vs_chain !== null && r.vs_chain < -10 && (r.share_of_total || 0) >= 3 && r.growth !== null)
                .sort((a, b) => a.vs_chain - b.vs_chain)
                .slice(0, 2)
                .forEach((r) => out.push({
                    key: `cae-${r.key}`, critical: false,
                    title: `${r.name} vende ${this.num(Math.abs(r.growth), 0)} % ${r.growth < 0 ? "menos" : "más"} que ${this.compareText || "el período anterior"}`,
                    meta: `La cadena completa: ${this.change(chain).text}. Le fue peor que al resto.`,
                    action: "Ver sucursal", go: () => this.pickCompany(r.key),
                }));
        }
        const pr = this.metricsData.profitability || {};
        if ((pr.costed_revenue || 0) > 0 && (pr.cost_coverage_percent || 0) < 50) {
            out.push({
                key: "cobertura", critical: false,
                title: `El margen se calcula sobre el ${this.pct(pr.cost_coverage_percent, 0)} de la venta`,
                meta: "El resto de los productos vendidos no tiene costo cargado en la ficha.",
                action: "Ver categorías", go: () => this.switchTab("cat"),
            });
        }
        return out.slice(0, 5);
    }

    async goToSessions() {
        this.state.sesSort = "worst";
        await this.switchTab("caj");
    }

    async goToLeaks(companyKey) {
        this.state.marginSign = "negative";
        this.state.tab = "art";
        await this.pickCompany(companyKey);
    }

    get paymentRows() {
        const pm = (this.metricsData.charts || {}).payment_methods || { labels: [], values: [] };
        const total = pm.values.reduce((a, b) => a + b, 0);
        return pm.labels.map((label, i) => ({
            name: label, value: this.money(pm.values[i]), pct: this.pct(total ? pm.values[i] / total * 100 : 0),
        }));
    }

    get paymentTop() {
        const rows = this.paymentRows;
        if (rows.length <= 7) return rows;
        const pm = this.metricsData.charts.payment_methods;
        const total = pm.values.reduce((a, b) => a + b, 0);
        const rest = pm.values.slice(6).reduce((a, b) => a + b, 0);
        return [...rows.slice(0, 6), { name: `Otros (${rows.length - 6})`, value: this.money(rest), pct: this.pct(total ? rest / total * 100 : 0) }];
    }

    // ---------------------------------------------------------------- pestañas

    get tabs() {
        return TABS.map(([id, label]) => ({ id, label }));
    }

    get sucRows() {
        const selected = this.state.company.length === 1 ? this.state.company[0] : null;
        return [...this.companyRows].sort((a, b) => b.revenue - a.revenue).map((r) => ({
            key: r.key,
            name: r.name,
            selected: r.key === selected,
            ventas: this.money(r.revenue),
            d: this.change(r.growth),
            vc: this.change(r.vs_chain),
            du: this.change(r.units_growth),
            dp: this.change(r.price_growth),
            margin: r.margin_percent === null || r.margin_percent === undefined ? "sin costos" : this.pct(r.margin_percent, 0),
            ticket: this.money(r.ticket_average),
            arqueo: this.money(r.cash_difference || 0),
            arqueoCls: (r.cash_difference || 0) < -1000 ? BAD : "",
            share: r.share && r.share.length ? `${r.share.map((v) => this.num(v, 0)).join(" → ")} %` : "—",
        }));
    }

    get sucTotal() {
        const kp = this.metricsData.kpis || {};
        const cmp = this.metricsData.comparison;
        const pr = this.metricsData.profitability || {};
        return {
            ventas: this.money(kp.total_revenue),
            d: cmp ? this.ratioChange(kp.total_revenue, cmp.total_revenue) : this.change(null),
            du: cmp ? this.ratioChange(kp.total_qty, cmp.total_qty) : this.change(null),
            dp: cmp && kp.total_qty && cmp.total_qty
                ? this.ratioChange(kp.total_revenue / kp.total_qty, cmp.total_revenue / cmp.total_qty) : this.change(null),
            margin: (pr.costed_revenue || 0) > 0 ? this.pct(pr.margin_percent, 0) : "sin costos",
            ticket: this.money(kp.ticket_average),
            arqueo: this.money(kp.cash_difference),
            arqueoCls: (kp.cash_difference || 0) < -1000 ? BAD : "",
        };
    }

    _bars(rows) {
        const max = Math.max(1, ...rows.map((r) => r.raw || 0));
        return rows.map((r) => ({ ...r, width: `width: ${Math.max(0, Math.round((r.raw || 0) / max * 100))}%` }));
    }

    get evoRows() {
        const trend = (this.metricsData.charts || {}).sales_trend || { labels: [], companies: {} };
        const series = Object.values(trend.companies || {});
        return this._bars(trend.labels.map((label, i) => {
            const v = series.reduce((s, arr) => s + (arr[i] || 0), 0);
            return { key: label, label: trend.timeframe === "Diario" ? label.slice(0, 5) : label, raw: v, value: this.money(v) };
        }));
    }

    get evoHourly() {
        return ((this.metricsData.charts || {}).sales_trend || {}).timeframe === "Horario";
    }

    get dowRows() {
        const w = (this.metricsData.charts || {}).sales_by_weekday || { labels: [], values: [] };
        return this._bars(w.labels.map((label, i) => ({ key: label, label, raw: w.values[i], value: this.money(w.values[i]) })));
    }

    get hourRows() {
        const h = (this.metricsData.charts || {}).sales_by_hour || { labels: [], values: [], orders: [] };
        return this._bars(h.labels.map((label, i) => ({
            key: label, label, raw: h.values[i], value: this.money(h.values[i]), orders: this.num((h.orders || [])[i]),
        })).filter((r) => r.raw));
    }

    get cajaRows() {
        const p = (this.metricsData.charts || {}).sales_by_pos || { labels: [], values: [], orders: [] };
        return this._bars(p.labels.map((label, i) => ({
            key: label, label, raw: p.values[i], value: this.money(p.values[i]), orders: this.num((p.orders || [])[i]),
        })));
    }

    get artRows() {
        const list = this.state.artSort === "units" ? this.topArticlesData.by_units : this.topArticlesData.by_revenue;
        return (list || []).map((r, i) => ({
            key: `${i}-${r.producto}`,
            pos: i + 1,
            name: r.producto,
            category: r.categoria,
            value: this.money(r.facturacion),
            units: this.num(r.unidades),
            unit: this.money(r.precio_unitario),
            margin: r.margen === null || r.margen === undefined ? "sin costo" : this.pct(r.margen, 0),
            marginCls: r.margen === null || r.margen === undefined ? MUTED : r.margen < 0 ? BAD : "",
        }));
    }

    get marginRows() {
        const positive = this.state.marginSign !== "negative";
        const rows = ((this.metricsData.profitability || {}).product_margins || [])
            .filter((p) => (positive ? p.margin_percent >= 0 : p.margin_percent < 0));
        rows.sort((a, b) => (positive ? b.gross_profit - a.gross_profit : a.margin_percent - b.margin_percent));
        return rows.slice(0, 20).map((p, i) => ({
            key: `${i}-${p.producto}`,
            name: p.producto,
            qty: this.num(p.total_qty),
            revenue: this.money(p.net_revenue),
            cost: this.money(p.total_cost),
            profit: this.money(p.gross_profit),
            margin: this.pct(p.margin_percent, 0),
            cls: p.margin_percent < 0 ? BAD : "",
        }));
    }

    get catRows() {
        const pr = this.metricsData.profitability || {};
        const margins = Object.fromEntries((pr.category_margins || []).map((c) => [c.categoria, c]));
        const coverage = Object.fromEntries((pr.category_coverage || []).map((c) => [c.categoria, c]));
        const rows = (((this.metricsData.charts || {}).category_trend || {}).rows || []);
        return [...rows].sort((a, b) => b.revenue - a.revenue).map((r) => {
            const m = margins[r.key], c = coverage[r.key];
            return {
                key: r.key,
                name: r.name,
                ventas: this.money(r.revenue),
                d: this.change(r.growth),
                vc: this.change(r.vs_chain),
                du: this.change(r.units_growth),
                dp: this.change(r.price_growth),
                margin: m ? this.pct(m.margin_percent, 0) : "sin costo",
                marginCls: !m ? MUTED : m.margin_percent < 0 ? BAD : "",
                products: c ? `${this.num(c.productos_con_costo)} de ${this.num(c.productos)}` : "—",
                cov: c ? this.pct(c.venta_percent, 0) : "—",
                covCls: !c || c.venta_percent < 50 ? "pmm-warn" : "",
            };
        });
    }

    get stock() {
        const g = this.stockData.gross.totals || {};
        const m = this.stockData.margin.totals || {};
        const byCompany = Object.fromEntries((this.stockData.gross.rows || []).map((r) => [r.company, r]));
        return {
            sale: this.money(g.sale_value),
            cost: this.money(m.cost_value),
            withPrice: this.num(m.with_price),
            withCost: this.num(m.with_cost),
            withCostPct: this.pct(m.with_cost_percent),
            margin: this.money(m.potential_margin),
            marginPct: this.pct(m.potential_margin_percent),
            rows: (this.stockData.margin.rows || []).map((r) => {
                const cov = r.products ? r.with_cost / r.products * 100 : 0;
                return {
                    key: r.company,
                    name: (r.company || "").replace(/^Sucursal\s+/i, ""),
                    products: this.num(r.products),
                    qty: this.num(r.qty),
                    sale: this.money((byCompany[r.company] || r).sale_value),
                    cost: this.money(r.cost_value),
                    cov: this.pct(cov),
                    covCls: cov < 50 ? "pmm-warn" : "",
                };
            }),
        };
    }

    get sessionSummary() {
        const closed = this.sessionsData.filter((s) => s.estado_sesion === "closed");
        const total = closed.reduce((a, s) => a + (s.diferencia_caja || 0), 0);
        return {
            total: this.money(total),
            totalCls: total < -1000 ? BAD : "",
            count: this.num(closed.length),
            open: this.num(this.sessionsData.length - closed.length),
            short: this.num(closed.filter((s) => s.diferencia_caja <= -1000).length),
            over: this.num(closed.filter((s) => s.diferencia_caja >= 1000).length),
        };
    }

    get sessionsSorted() {
        const list = [...this.sessionsData];
        if (this.state.sesSort === "worst") {
            list.sort((a, b) => (a.estado_sesion === "closed" ? a.diferencia_caja : 0) - (b.estado_sesion === "closed" ? b.diferencia_caja : 0));
        }
        return list;
    }

    get sessionRows() {
        const list = this.state.sesAll ? this.sessionsSorted : this.sessionsSorted.slice(0, SESSIONS_PAGE);
        return list.map((s) => {
            const closed = s.estado_sesion === "closed";
            return {
                key: s.sesion_id,
                name: s.sesion,
                pos: s.punto_venta,
                user: s.abierta_por || "—",
                open: this.formatDatetime(s.apertura),
                close: closed ? this.formatDatetime(s.cierre) : "Abierta",
                sold: this.money(s.total_vendido),
                start: this.money(s.efectivo_apertura),
                expected: this.money(s.efectivo_esperado),
                counted: closed ? this.money(s.efectivo_contado) : "—",
                diff: closed ? this.money(s.diferencia_caja) : "—",
                diffCls: !closed ? MUTED : s.diferencia_caja <= -1000 ? BAD : s.diferencia_caja >= 1000 ? GOOD : "",
            };
        });
    }

    get sessionHourRows() {
        const hours = {};
        const hourOf = (dt) => (dt ? Number(dt.split(" ")[1].split(":")[0]) : null);
        for (const s of this.sessionsData) {
            const a = hourOf(s.apertura), c = hourOf(s.cierre);
            if (a !== null) (hours[a] = hours[a] || { a: 0, c: 0 }).a++;
            if (c !== null) (hours[c] = hours[c] || { a: 0, c: 0 }).c++;
        }
        const keys = Object.keys(hours).map(Number).sort((x, y) => x - y);
        const maxA = Math.max(1, ...keys.map((h) => hours[h].a));
        const maxC = Math.max(1, ...keys.map((h) => hours[h].c));
        return keys.map((h) => ({
            key: h, label: `${h}:00`, a: hours[h].a, c: hours[h].c,
            wa: `width: ${Math.round(hours[h].a / maxA * 100)}%`, wc: `width: ${Math.round(hours[h].c / maxC * 100)}%`,
        }));
    }

    formatDatetime(dt) {
        if (!dt) return "—";
        const [d, t] = dt.split(" ");
        const [, m, day] = d.split("-");
        return `${day}/${m} ${(t || "").slice(0, 5)}`;
    }

    ccaStateLabel(state) {
        return { pending: "Pendiente", partial: "Pago parcial", paid: "Pagado" }[state] || state;
    }
}

registry.category("actions").add("pos_management_metrics.dashboard", PosDashboardMetrics);
