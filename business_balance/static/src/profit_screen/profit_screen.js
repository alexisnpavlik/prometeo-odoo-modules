/** @odoo-module **/

import { registry } from "@web/core/registry";
import { Component, onWillStart, useExternalListener, useState } from "@odoo/owl";
import { rpc } from "@web/core/network/rpc";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { useSetupAction } from "@web/search/action_hook";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { ExpenseDialog } from "./expense_dialog";
import { ProfitBreakdown, ProfitOverview } from "./profit_charts";
import { capitalize, formatAmountInput, formatMoney, formatPct, monthName, parseAmount, pickCompany, variation } from "./utils";

const DEFAULT_TZ = "America/Argentina/Buenos_Aires";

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
    static components = { Dropdown, DropdownItem, ProfitBreakdown, ProfitOverview };

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.action = useService("action");
        // Al volver de un historial se retoma lo que se estaba mirando
        useSetupAction({ getLocalState: () => ({ filters: this.pickFilters(this.state) }) });
        const restored = (this.props.state && this.props.state.filters) || {};
        this.state = useState({
            // Filtros aplicados: los que usa la consulta
            period: restored.period || currentPeriod(),
            companies: restored.companies || [],
            // Pantalla
            theme: localStorage.getItem("bbl_theme") || "dark",
            showFilters: false,
            companyPanelOpen: false,
            companySearch: "",
            syncTime: "Cargando...",
            filters: { companies: [], categories: [], default_company: false },
            data: null,
            loading: true,
            editing: null,
        });
        // Lo que se edita en la barra lateral: pasa a state recién con "Aplicar", como en los demás dashboards
        this.draft = useState(this.pickFilters(this.state));

        // Cierra el panel de empresas al hacer clic fuera del filtro
        useExternalListener(window, "click", () => {
            this.state.companyPanelOpen = false;
        });

        onWillStart(async () => {
            this.state.filters = await rpc("/business_balance/filters", {});
            await this.load();
        });
    }

    // --- Datos ---

    async load() {
        // Solo la última consulta pinta: si el usuario cambió de mes mientras cargaba, la anterior se descarta
        const seq = (this.loadSeq = (this.loadSeq || 0) + 1);
        this.state.loading = true;
        this.state.syncTime = "Sincronizando...";
        try {
            const data = await rpc("/business_balance/month", {
                period: this.state.period,
                company: JSON.stringify(this.state.companies),
            });
            if (seq !== this.loadSeq) {
                return;
            }
            this.state.data = data;
            this.state.syncTime = `Sincronizado: ${new Date().toLocaleTimeString()}`;
        } catch (e) {
            if (seq === this.loadSeq) {
                this.state.syncTime = "Error de sincronización";
            }
            throw e;
        } finally {
            if (seq === this.loadSeq) {
                this.state.loading = false;
            }
        }
    }

    async refresh() {
        await this.load();
    }

    // --- Barra lateral (borrador) ---

    pickFilters(source) {
        return { period: source.period, companies: [...source.companies] };
    }

    toggleFilters() {
        this.state.showFilters = !this.state.showFilters;
    }

    get thisPeriod() {
        return currentPeriod();
    }

    get lastPeriod() {
        return shiftPeriod(currentPeriod(), -1);
    }

    setDraftPeriod(period) {
        this.draft.period = period;
    }

    shiftDraftPeriod(delta) {
        const next = shiftPeriod(this.draft.period, delta);
        if (next <= currentPeriod()) {
            this.draft.period = next;
        }
    }

    toggleCompanyPanel() {
        this.state.companyPanelOpen = !this.state.companyPanelOpen;
    }

    onCompanySearch(ev) {
        this.state.companySearch = ev.target.value;
    }

    get visibleCompanies() {
        const term = this.state.companySearch.toLowerCase().trim();
        const companies = this.state.filters.companies;
        return term ? companies.filter((c) => c.name.toLowerCase().includes(term)) : companies;
    }

    toggleCompany(id) {
        const selection = this.draft.companies;
        const idx = selection.indexOf(id);
        if (idx === -1) {
            selection.push(id);
        } else {
            selection.splice(idx, 1);
        }
    }

    selectAllCompanies() {
        this.draft.companies = [];
    }

    async applyFilters() {
        Object.assign(this.state, this.pickFilters(this.draft), { showFilters: false, companyPanelOpen: false });
        await this.refresh();
    }

    async clearFilters() {
        Object.assign(this.draft, { period: currentPeriod(), companies: [] });
        this.state.companySearch = "";
        await this.applyFilters();
    }

    /** Desde el gráfico: va directo a ese mes, sin pasar por "Aplicar". */
    goToPeriod(period) {
        this.state.period = period;
        this.draft.period = period;
        this.refresh();
    }

    // --- Estado derivado ---

    get isCurrentMonth() {
        return this.state.period === currentPeriod();
    }

    periodLabel(period) {
        return `${capitalize(monthName(period))} ${period.slice(0, 4)}`;
    }

    /** Quien solo carga gastos no ve ventas ni ganancia: el servidor tampoco se las manda. */
    get canSeeProfit() {
        return Boolean(this.state.data && this.state.data.can_see_profit);
    }

    get showCompanySelector() {
        return this.state.filters.companies.length > 1;
    }

    /** Hay más de una empresa a la vista: hace falta elegir la empresa al crear y ver la columna Empresa. */
    get isAllCompanies() {
        return this.state.companies.length !== 1;
    }

    get showCompanyColumn() {
        return this.showCompanySelector && this.isAllCompanies;
    }

    /** Empresas que ofrece el diálogo de alta: las elegidas en el filtro, o todas. */
    get dialogCompanies() {
        const chosen = this.state.companies;
        const all = this.state.filters.companies;
        return chosen.length ? all.filter((c) => chosen.includes(c.id)) : all;
    }

    /** Clases de la grilla de tarjetas: la cantidad varía si no hay Compras o si nadie paga IVA. */
    get kpiGridClass() {
        const { can_see_profit, has_purchase, show_vat } = this.state.data;
        const cards = can_see_profit ? 3 + (has_purchase ? 1 : 0) + (show_vat ? 1 : 0) : 1;
        return `kpi-grid bbl-kpis bbl-kpis-${cards}`;
    }

    companyLabel(ids) {
        const all = this.state.filters.companies;
        if (!ids.length) {
            return all.length === 1 ? all[0].name : "Todas las empresas";
        }
        if (ids.length === 1) {
            const company = all.find((c) => c.id === ids[0]);
            return company ? company.name : "1 empresa";
        }
        return `${ids.length} empresas seleccionadas`;
    }

    toggleTheme() {
        this.state.theme = this.state.theme === "dark" ? "light" : "dark";
        localStorage.setItem("bbl_theme", this.state.theme);
    }

    // --- Formato ---

    money(value) {
        return formatMoney(value, (this.state.data && this.state.data.currency_symbol) || "$");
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

    /** Quién cargó y quién modificó, con año y hora: texto de ayuda de la celda. */
    authorTitle(row) {
        const when = (moment) => `${this.formatDate(moment.slice(0, 10))}/${moment.slice(0, 4)} a las ${moment.slice(11)}`;
        const lines = [`Cargado por ${row.created_by || "el sistema"} el ${when(row.created_on)}`];
        if (row.edited_on) {
            lines.push(`Última modificación: ${row.edited_by || "el sistema"}, el ${when(row.edited_on)}`);
        }
        return lines.concat("Tocá para ver el historial").join("\n");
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
        const only = this.state.companies.length === 1 ? this.state.companies[0] : "all";
        return pickCompany(values.company_id, only, this.state.filters.default_company);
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
            companies: this.dialogCompanies,
            showCompany: !expense && this.showCompanyColumn,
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
            companies: this.dialogCompanies,
            showCompany: !recurring && this.showCompanyColumn,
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

    /** Desde los gráficos: diálogo de gasto nuevo. */
    addExpense() {
        this.openExpenseDialog();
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

    /** Ficha con todos los cambios. `kind`: "expense" o "recurring". */
    openHistory(row, kind) {
        this.action.doAction(`business_balance.action_bbl_${kind}_form`, {
            props: { resId: row.id },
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
            const input = document.querySelector(".bbl-dashboard-wrap .bbl-inline-input");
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
}

registry.category("actions").add("business_balance.profit_screen", ProfitScreen);
