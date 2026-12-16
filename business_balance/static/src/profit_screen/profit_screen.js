/** @odoo-module **/

import { registry } from "@web/core/registry";
import { Component, onWillStart, onMounted, onWillUnmount, useRef, useState } from "@odoo/owl";
import { rpc } from "@web/core/network/rpc";
import { loadBundle } from "@web/core/assets";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { ExpenseDialog } from "./expense_dialog";
import { formatAmountInput, parseAmount, pickCompany } from "./utils";

const DEFAULT_TZ = "America/Argentina/Buenos_Aires";
const MONTHS = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
];

/** Hoy en la zona horaria del usuario, como "YYYY-MM-DD". */
function today() {
    return luxon.DateTime.now().setZone(user.tz || DEFAULT_TZ).toISODate();
}

/** Primer día del mes actual en la zona horaria del usuario, como "YYYY-MM-01". */
function currentPeriod() {
    return `${today().slice(0, 7)}-01`;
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
    static components = { Dropdown, DropdownItem };

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.action = useService("action");
        this.state = useState({
            period: currentPeriod(),
            company: "all",
            withVat: localStorage.getItem("bbl_with_vat") === "1",
            theme: localStorage.getItem("bbl_theme") || "dark",
            filters: { companies: [], categories: [], default_company: false },
            data: null,
            loading: true,
            editing: null,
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
            // Con una sola empresa no hay vista "Todas": se arranca en la empresa del usuario.
            if (this.state.filters.default_company) {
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

    // --- Escritura ---

    /**
     * Contexto de toda escritura: todas las empresas del usuario. Con web_single_company_select
     * hay una sola activa y, mirando "Todas", editar un gasto de otra empresa chocaría con la regla.
     */
    get ormContext() {
        return { context: { allowed_company_ids: this.state.filters.companies.map((c) => c.id) } };
    }

    /** Empresa para un registro nuevo: la elegida en la pantalla, o la del diálogo si se mira "Todas". */
    targetCompany(values) {
        return pickCompany(values.company_id, this.state.company, this.state.filters.default_company);
    }

    /** Fecha por defecto de un gasto nuevo: hoy si se mira el mes actual, si no el último día del mes mirado. */
    defaultDate() {
        if (this.isCurrentMonth) {
            return today();
        }
        const [y, m] = this.state.period.split("-").map(Number);
        return luxon.DateTime.local(y, m, 1).endOf("month").toISODate();
    }

    /** Devuelve el id de la categoría elegida, creándola si el usuario escribió una nueva. */
    async resolveCategory(values) {
        if (!values.new_category) {
            return values.category_id;
        }
        const [id] = await this.orm.create("bbl.category", [{ name: values.new_category }], this.ormContext);
        this.state.filters.categories.push({ id, name: values.new_category });
        return id;
    }

    /** Ejecuta una escritura, avisa el error sin relanzarlo y recarga. Devuelve true si salió bien. */
    async run(fn) {
        let ok = true;
        try {
            await fn();
        } catch (e) {
            ok = false;
            const message = (e.data && e.data.message) || e.message || "No se pudo guardar.";
            this.notification.add(message, { type: "danger" });
        }
        await this.refresh();
        return ok;
    }

    openExpenseDialog(expense = null) {
        this.dialog.add(ExpenseDialog, {
            title: expense ? "Editar gasto" : "Agregar gasto",
            mode: "expense",
            isNew: !expense,
            values: expense || { date: this.defaultDate() },
            categories: this.state.filters.categories,
            companies: this.state.filters.companies,
            showCompany: !expense && this.isAllCompanies && this.showCompanySelector,
            onSave: (values) => this.run(async () => {
                const vals = {
                    name: values.name,
                    amount: values.amount,
                    date: values.date,
                    category_id: await this.resolveCategory(values),
                };
                if (expense) {
                    await this.orm.write("bbl.expense", [expense.id], vals, this.ormContext);
                } else {
                    vals.company_id = this.targetCompany(values);
                    await this.orm.call("bbl.expense", "bbl_add_expense", [vals], { make_recurring: values.repeat, ...this.ormContext });
                }
            }),
        });
    }

    openRecurringDialog(recurring = null) {
        this.dialog.add(ExpenseDialog, {
            title: recurring ? "Editar gasto fijo" : "Nuevo gasto fijo",
            mode: "recurring",
            isNew: !recurring,
            values: recurring || { day: 1 },
            categories: this.state.filters.categories,
            companies: this.state.filters.companies,
            showCompany: !recurring && this.isAllCompanies && this.showCompanySelector,
            onSave: (values) => this.run(async () => {
                const vals = {
                    name: values.name,
                    amount: values.amount,
                    day: values.day,
                    category_id: await this.resolveCategory(values),
                };
                if (recurring) {
                    await this.orm.write("bbl.recurring", [recurring.id], vals, this.ormContext);
                } else {
                    vals.company_id = this.targetCompany(values);
                    await this.orm.create("bbl.recurring", [vals], this.ormContext);
                }
            }),
        });
    }

    confirmExpenses(ids) {
        return this.run(() => this.orm.call("bbl.expense", "action_confirm", [ids], this.ormContext));
    }

    confirmAll() {
        const ids = this.state.data.expense_rows.filter((e) => e.state === "to_confirm").map((e) => e.id);
        return this.confirmExpenses(ids);
    }

    cancelExpense(expense) {
        this.dialog.add(ConfirmationDialog, {
            title: "Anular gasto",
            body: `¿Anular "${expense.name}"? Deja de contar en la ganancia y queda en el historial.`,
            confirmLabel: "Anular",
            cancelLabel: "Volver",
            confirm: () => this.run(() => this.orm.call("bbl.expense", "action_cancel", [[expense.id]], this.ormContext)),
            cancel: () => {},
        });
    }

    openHistory(expense) {
        this.action.doAction("business_balance.action_bbl_expense_form", {
            props: { resId: expense.id },
            additionalContext: this.ormContext.context,
        });
    }

    toggleRecurringPause(recurring) {
        return this.run(() => this.orm.call("bbl.recurring", "action_toggle_pause", [[recurring.id]], this.ormContext));
    }

    deleteRecurring(recurring) {
        this.dialog.add(ConfirmationDialog, {
            title: "Eliminar gasto fijo",
            body: `¿Eliminar "${recurring.name}"? Deja de generarse cada mes. Los gastos ya cargados no se tocan.`,
            confirmLabel: "Eliminar",
            cancelLabel: "Volver",
            confirm: () => this.run(() => this.orm.call("bbl.recurring", "action_archive", [[recurring.id]], this.ormContext)),
            cancel: () => {},
        });
    }

    // --- Edición en la fila ---

    isEditing(expense, field) {
        const ed = this.state.editing;
        return ed && ed.id === expense.id && ed.field === field;
    }

    startEdit(expense, field) {
        this.state.editing = { id: expense.id, field, value: field === "amount" ? formatAmountInput(expense[field]) : String(expense[field]), original: expense[field] };
        // autofocus no aplica a nodos insertados después de cargar la página.
        setTimeout(() => {
            const input = document.querySelector(".bbl-profit-wrap .bbl-inline-input");
            if (input) {
                input.focus();
                input.select();
            }
        });
    }

    onEditKeydown(ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            ev.target.blur();
        } else if (ev.key === "Escape") {
            this.state.editing = null;
        }
    }

    async commitEdit() {
        const ed = this.state.editing;
        if (!ed) {
            return;
        }
        this.state.editing = null;
        let value = ed.value.trim();
        if (ed.field === "amount") {
            value = parseAmount(value);
            if (!(value > 0)) {
                this.notification.add("El monto tiene que ser mayor a cero.", { type: "warning" });
                return;
            }
        } else if (!value) {
            return;
        }
        if (value === ed.original) {
            return;
        }
        await this.run(() => this.orm.write("bbl.expense", [ed.id], { [ed.field]: value }, this.ormContext));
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
