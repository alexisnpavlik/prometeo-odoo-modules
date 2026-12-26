/** @odoo-module **/

import { Component, onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { rpc } from "@web/core/network/rpc";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { useSetupAction } from "@web/search/action_hook";
import { currentPeriod, shiftPeriod, today } from "../profit_screen/screen_base";
import { capitalize, formatAmountInput, formatMoney, monthName, parseAmount } from "../profit_screen/utils";
import { ExpenseDialog, isSalaryName } from "./expense_dialog";

/** App Gastos: cargar, revisar y corregir gastos. No muestra ventas ni ganancia. */
export class ExpensesScreen extends Component {
    static template = "business_balance.ExpensesScreen";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.action = useService("action");

        // Al volver de un historial se retoma lo que se estaba mirando
        useSetupAction({
            getLocalState: () => {
                const { period, companyId, tab, category, search } = this.state;
                return { view: { period, companyId, tab, category, search } };
            },
        });
        this.state = useState({
            period: currentPeriod(),
            companyId: 0, // 0 = todas las empresas
            tab: "month", // "month" (gastos del mes) o "recurring" (se repiten)
            category: 0, // 0 = todas las categorías
            search: "",
            ...((this.props.state && this.props.state.view) || {}),
            reviewing: null, // {id, value}: gasto al que se le está cambiando el monto en "Para revisar"
            filters: { companies: [], categories: [], default_company: false, can_see_restricted: false },
            data: null,
            loading: true,
            failed: false,
            saving: false,
            flash: "", // aviso de "guardado"
        });

        onWillStart(async () => {
            this.state.filters = await rpc("/business_balance/filters", {});
            await this.load();
        });
        onWillUnmount(() => clearTimeout(this.flashTimer));
    }

    // --- Datos ---

    /** Trae el mes elegido. Si falla no relanza: la pantalla ofrece reintentar. */
    async load() {
        // Solo la última consulta pinta: si se cambió de mes mientras cargaba, la anterior se descarta
        const seq = (this.loadSeq = (this.loadSeq || 0) + 1);
        this.state.loading = true;
        let data = null;
        try {
            data = await rpc("/business_balance/expenses", {
                period: this.state.period,
                company: JSON.stringify(this.state.companyId ? [this.state.companyId] : []),
            }, { silent: true });
        } catch (e) {
            console.error(e);
        }
        if (seq !== this.loadSeq) {
            return;
        }
        this.state.data = data;
        this.state.failed = !data;
        this.state.loading = false;
        if (data && !this.categories.some((c) => c.id === this.state.category)) {
            this.state.category = 0;
        }
    }

    shiftMonth(delta) {
        const next = shiftPeriod(this.state.period, delta);
        if (next <= currentPeriod()) {
            this.state.period = next;
            this.state.reviewing = null;
            this.load();
        }
    }

    onCompanyChange(ev) {
        this.state.companyId = Number(ev.target.value);
        this.state.reviewing = null;
        this.load();
    }

    // --- Lo que se muestra ---

    get isCurrentMonth() {
        return this.state.period === currentPeriod();
    }

    get periodLabel() {
        return this.monthLabel(this.state.period);
    }

    monthLabel(period) {
        return `${capitalize(monthName(period))} ${period.slice(0, 4)}`;
    }

    get hasCompanies() {
        return this.state.filters.companies.length > 1;
    }

    /** Se miran varias empresas a la vez: cada fila dice de cuál es y al cargar hay que elegirla. */
    get showCompany() {
        return this.hasCompanies && !this.state.companyId;
    }

    /** Gastos sin revisar que el usuario puede ver. */
    get pending() {
        return this.state.data.expense_rows.filter((e) => e.state === "to_confirm" && !e.hidden);
    }

    get pendingTotal() {
        return this.pending.reduce((sum, e) => sum + e.amount, 0);
    }

    /** Categorías con gastos en el mes y su total, de mayor a menor. */
    get categories() {
        const byId = {};
        for (const e of this.state.data.expense_rows) {
            const c = (byId[e.category_id] ||= { id: e.category_id, name: e.category_name, total: 0, hidden: false });
            c.total += e.amount || 0;
            c.hidden ||= e.hidden;
        }
        return Object.values(byId).sort((a, b) => b.total - a.total || a.name.localeCompare(b.name));
    }

    /** Gastos filtrados y agrupados por día, del más nuevo al más viejo. */
    get days() {
        const term = this.normalize(this.state.search.trim());
        const rows = this.state.data.expense_rows
            .filter((e) => !this.state.category || e.category_id === this.state.category)
            .filter((e) => !term || this.normalize(`${e.name} ${e.category_name} ${e.company_name}`).includes(term))
            .sort((a, b) => b.date.localeCompare(a.date) || b.id - a.id);
        const days = [];
        for (const row of rows) {
            if (!days.length || days.at(-1).date !== row.date) {
                days.push({ date: row.date, label: this.dayLabel(row.date), rows: [] });
            }
            days.at(-1).rows.push(row);
        }
        return days;
    }

    /** Para buscar sin importar mayúsculas ni acentos. */
    normalize(text) {
        return text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
    }

    dayLabel(iso) {
        const { DateTime } = luxon;
        const now = DateTime.fromISO(today());
        if (iso === now.toISODate()) {
            return "Hoy";
        }
        if (iso === now.minus({ days: 1 }).toISODate()) {
            return "Ayer";
        }
        return capitalize(DateTime.fromISO(iso).setLocale("es").toFormat("cccc d 'de' LLLL"));
    }

    /** Segunda línea de un gasto: solo lo que agrega algo al nombre. */
    expenseNote(e) {
        return [
            e.category_name !== e.name && e.category_name,
            this.showCompany && e.company_name,
            e.recurring && "se repite",
        ].filter(Boolean).join(" · ");
    }

    recurringNote(r) {
        return [
            r.category_name !== r.name && r.category_name,
            this.showCompany && r.company_name,
            `el día ${r.day} de cada mes`,
        ].filter(Boolean).join(" · ");
    }

    money(value) {
        return formatMoney(value, this.state.data.currency_symbol || "$");
    }

    // --- Escritura ---

    /**
     * Contexto de toda escritura: todas las empresas del usuario. Con web_single_company_select
     * hay una sola activa y, mirando todas, editar un gasto de otra empresa chocaría con la regla.
     */
    get ormContext() {
        return { context: { allowed_company_ids: this.state.filters.companies.map((c) => c.id) } };
    }

    /** Aviso breve abajo. No usa las notificaciones de Odoo: tapan los botones y frenan cargar varios seguidos. */
    flash(message) {
        clearTimeout(this.flashTimer);
        this.state.flash = message;
        this.flashTimer = setTimeout(() => {
            this.state.flash = "";
        }, 3500);
    }

    /** Ejecuta una escritura, avisa cómo salió y recarga si salió bien. Devuelve true si salió bien. */
    async run(fn, message) {
        if (this.state.saving) {
            return false;
        }
        this.state.saving = true;
        try {
            await fn();
        } catch (e) {
            this.notification.add((e.data && e.data.message) || e.message || "No se pudo guardar.", { type: "danger" });
            return false;
        } finally {
            this.state.saving = false;
        }
        this.flash(message);
        await this.load();
        return true;
    }

    /**
     * Id de la categoría elegida. Si se escribió una nueva la crea, salvo que ya exista una con ese
     * nombre (también evita duplicarla al reintentar después de un error).
     */
    async resolveCategory(values) {
        if (!values.new_category) {
            return values.category_id;
        }
        const name = values.new_category;
        const existing = this.state.filters.categories.find((c) => this.normalize(c.name) === this.normalize(name));
        if (existing) {
            return existing.id;
        }
        const [id] = await this.orm.create("bbl.category", [{ name }], this.ormContext);
        this.state.filters.categories.push({ id, name, restricted: isSalaryName(name) });
        return id;
    }

    /** Fecha de un gasto nuevo: hoy si se mira el mes actual, si no el último día del mes mirado. */
    defaultDate() {
        return this.isCurrentMonth ? today() : luxon.DateTime.fromISO(this.state.period).endOf("month").toISODate();
    }

    /** Aviso al guardar: si la fecha es de otro mes, dice en cuál quedó porque no se ve en la lista. */
    savedMessage(date) {
        const period = `${date.slice(0, 7)}-01`;
        return period === this.state.period ? "Gasto guardado." : `Gasto guardado en ${this.monthLabel(period)}.`;
    }

    /** Props que comparten las cuatro formas de abrir la ventana. */
    openDialog(props) {
        this.dialog.add(ExpenseDialog, {
            categories: this.state.filters.categories,
            canSeeRestricted: this.state.filters.can_see_restricted,
            companies: !props.record && this.showCompany ? this.state.filters.companies : [],
            currencySymbol: this.state.data.currency_symbol || "$",
            ...props,
        });
    }

    companyFor(values) {
        return values.company_id || this.state.companyId || this.state.filters.default_company;
    }

    addExpense() {
        this.openDialog({
            mode: "expense",
            defaults: { date: this.defaultDate() },
            onSave: (values) => this.run(async () => {
                const vals = {
                    name: values.name,
                    amount: values.amount,
                    date: values.date,
                    company_id: this.companyFor(values),
                    category_id: await this.resolveCategory(values),
                };
                await this.orm.call("bbl.expense", "bbl_add_expense", [vals], { make_recurring: values.repeat, ...this.ormContext });
            }, this.savedMessage(values.date)),
        });
    }

    openExpense(expense) {
        this.openDialog({
            mode: "expense",
            record: expense,
            onSave: (values) => this.run(async () => {
                const vals = {
                    name: values.name,
                    amount: values.amount,
                    date: values.date,
                    category_id: await this.resolveCategory(values),
                };
                if (expense.state === "to_confirm") {
                    vals.state = "confirmed"; // quien lo abrió y guardó ya lo revisó
                }
                await this.orm.write("bbl.expense", [expense.id], vals, this.ormContext);
            }, this.savedMessage(values.date)),
            onRemove: () => this.run(
                () => this.orm.call("bbl.expense", "action_cancel", [[expense.id]], this.ormContext), "Gasto anulado."
            ),
            onHistory: () => this.openHistory(expense, "expense"),
        });
    }

    addRecurring() {
        this.openDialog({
            mode: "recurring",
            defaults: { day: 1 },
            onSave: (values) => this.run(async () => {
                await this.orm.create("bbl.recurring", [{
                    name: values.name,
                    amount: values.amount,
                    day: values.day,
                    company_id: this.companyFor(values),
                    category_id: await this.resolveCategory(values),
                }], this.ormContext);
            }, "Listo: se va a cargar solo todos los meses."),
        });
    }

    openRecurring(recurring) {
        this.openDialog({
            mode: "recurring",
            record: recurring,
            onSave: (values) => this.run(async () => {
                await this.orm.write("bbl.recurring", [recurring.id], {
                    name: values.name,
                    amount: values.amount,
                    day: values.day,
                    category_id: await this.resolveCategory(values),
                }, this.ormContext);
            }, "Cambios guardados."),
            onRemove: () => this.run(
                () => this.orm.call("bbl.recurring", "action_archive", [[recurring.id]], this.ormContext), "Ya no se repite."
            ),
            onTogglePause: () => this.run(
                () => this.orm.call("bbl.recurring", "action_toggle_pause", [[recurring.id]], this.ormContext),
                recurring.paused ? "Se vuelve a cargar todos los meses." : "En pausa: no se carga hasta que lo reanudes."
            ),
            onHistory: () => this.openHistory(recurring, "recurring"),
        });
    }

    /** Ficha con todos los cambios. `kind`: "expense" o "recurring". */
    openHistory(row, kind) {
        this.action.doAction(`business_balance.action_bbl_${kind}_form`, {
            props: { resId: row.id },
            additionalContext: this.ormContext.context,
        });
    }

    // --- Para revisar ---

    confirmExpenses(expenses) {
        const message = expenses.length === 1 ? "Gasto revisado." : "Gastos revisados.";
        return this.run(() => this.orm.call("bbl.expense", "action_confirm", [expenses.map((e) => e.id)], this.ormContext), message);
    }

    startReview(expense) {
        this.state.reviewing = { id: expense.id, value: formatAmountInput(expense.amount) };
        // autofocus no aplica a nodos insertados después de cargar la página
        setTimeout(() => {
            const input = document.querySelector(".o_bbl_expenses .o_bbl_review_input");
            if (input) {
                input.focus();
                input.select();
            }
        });
    }

    onReviewKeydown(ev, expense) {
        if (ev.key === "Enter") {
            this.saveReview(expense);
        } else if (ev.key === "Escape") {
            this.state.reviewing = null;
        }
    }

    async saveReview(expense) {
        const amount = parseAmount(this.state.reviewing.value);
        if (!(amount > 0)) {
            this.notification.add("Escribí un monto mayor a cero.", { type: "warning" });
            return;
        }
        const write = () => this.orm.write("bbl.expense", [expense.id], { amount, state: "confirmed" }, this.ormContext);
        if (await this.run(write, "Monto cambiado.")) {
            this.state.reviewing = null;
        }
    }
}

registry.category("actions").add("business_balance.expenses_screen", ExpensesScreen);
