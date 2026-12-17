/** @odoo-module **/

import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { Dropdown } from "@web/core/dropdown/dropdown";
import { DropdownItem } from "@web/core/dropdown/dropdown_item";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { ExpenseDialog } from "./expense_dialog";
import { BblScreen, currentPeriod, today } from "./screen_base";
import { formatAmountInput, parseAmount, pickCompany } from "./utils";

/** App Gastos: cargar y corregir gastos y gastos fijos. No muestra ventas ni ganancia. */
export class ExpensesScreen extends BblScreen {
    static template = "business_balance.ExpensesScreen";
    static components = { Dropdown, DropdownItem };
    static route = "/business_balance/expenses";

    setup() {
        super.setup();
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.action = useService("action");
        this.state.editing = null;
    }

    get canEdit() {
        return true;
    }

    get isCurrentMonth() {
        return this.state.period === currentPeriod();
    }

    /** Empresas que ofrece el diálogo de alta: las elegidas en el filtro, o todas. */
    get dialogCompanies() {
        const chosen = this.state.companies;
        const all = this.state.filters.companies;
        return chosen.length ? all.filter((c) => chosen.includes(c.id)) : all;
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
            canSeeRestricted: this.state.filters.can_see_restricted,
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
            canSeeRestricted: this.state.filters.can_see_restricted,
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

    confirmExpenses(ids) {
        return this.run(() => this.orm.call("bbl.expense", "action_confirm", [ids], this.ormContext));
    }

    confirmAll() {
        const ids = this.state.data.expense_rows.filter((e) => e.state === "to_confirm" && !e.hidden).map((e) => e.id);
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

registry.category("actions").add("business_balance.expenses_screen", ExpensesScreen);
