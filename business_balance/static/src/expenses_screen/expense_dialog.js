/** @odoo-module **/

import { Component, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { useAutofocus } from "@web/core/utils/hooks";
import { formatAmountInput, formatMoney, parseAmount } from "../profit_screen/utils";

const NEW_CATEGORY = -1;

/** Una categoría con este nombre nace reservada. Misma regla que bbl.category.create. */
export function isSalaryName(name) {
    return /sueldo|salario/i.test(name);
}

/**
 * Ventana para cargar o corregir un gasto (mode "expense") o uno que se repite (mode "recurring").
 * No escribe nada: cada acción es un callback que devuelve true si salió bien y se puede cerrar.
 */
export class ExpenseDialog extends Component {
    static template = "business_balance.ExpenseDialog";
    static components = { Dialog };
    static props = {
        mode: String,
        record: { type: Object, optional: true },
        defaults: { type: Object, optional: true },
        categories: Array,
        canSeeRestricted: Boolean,
        companies: Array,
        currencySymbol: String,
        onSave: Function,
        onRemove: { type: Function, optional: true },
        onTogglePause: { type: Function, optional: true },
        onHistory: { type: Function, optional: true },
        close: Function,
    };

    setup() {
        const v = this.props.record || this.props.defaults || {};
        this.NEW_CATEGORY = NEW_CATEGORY;
        this.state = useState({
            amount: v.amount ? formatAmountInput(v.amount) : "",
            categoryId: v.category_id || 0,
            newCategory: "",
            name: v.name || "",
            date: v.date || "",
            day: String(v.day || 1),
            companyId: 0,
            repeat: false,
            errors: {},
            busy: false,
            removing: false,
        });
        useAutofocus({ refName: "amount" });
    }

    get isExpense() {
        return this.props.mode === "expense";
    }

    get title() {
        if (this.isExpense) {
            return this.props.record ? "Corregir gasto" : "Agregar gasto";
        }
        return this.props.record ? "Gasto que se repite" : "Agregar gasto que se repite";
    }

    get isPending() {
        return Boolean(this.props.record && this.props.record.state === "to_confirm");
    }

    /** El monto como se va a guardar, para detectar un cero de más o de menos. */
    get amountPreview() {
        const amount = parseAmount(this.state.amount);
        return amount > 0 ? formatMoney(amount, this.props.currencySymbol) : "";
    }

    /** "Cargado por Ana el 24/12/2026", más quién lo modificó si alguien lo hizo. */
    get author() {
        const r = this.props.record;
        const day = (moment) => moment.slice(0, 10).split("-").reverse().join("/");
        const created = r.created_by ? `Cargado por ${r.created_by}` : "Se cargó solo";
        const edited = r.edited_on ? ` · Modificado por ${r.edited_by || "el sistema"} el ${day(r.edited_on)}` : "";
        return `${created} el ${day(r.created_on)}${edited}`;
    }

    /** Eligió una categoría reservada y no va a poder ver el monto después: se avisa antes de guardar. */
    get willHide() {
        if (this.props.canSeeRestricted) {
            return false;
        }
        if (this.state.categoryId === NEW_CATEGORY) {
            return isSalaryName(this.state.newCategory);
        }
        const category = this.props.categories.find((c) => c.id === this.state.categoryId);
        return Boolean(category && category.restricted);
    }

    pickCategory(id) {
        this.state.categoryId = id;
        delete this.state.errors.category;
    }

    /** Al tocar un campo se va su aviso; se vuelve a validar al guardar. `ev.target.dataset.error`: cuál. */
    onInput(ev) {
        delete this.state.errors[ev.target.dataset.error];
    }

    /** Valida y devuelve los valores limpios, o null si hay errores (quedan en state.errors). */
    validate() {
        const s = this.state;
        const errors = {};
        const amount = parseAmount(s.amount);
        const isNew = s.categoryId === NEW_CATEGORY;
        const newCategory = isNew ? s.newCategory.trim() : "";
        const day = Number(s.day);
        if (!(amount > 0)) {
            errors.amount = "Escribí un monto mayor a cero.";
        }
        if (!s.categoryId) {
            errors.category = "Elegí en qué fue.";
        } else if (isNew && !newCategory) {
            errors.category = "Escribí el nombre de la categoría.";
        }
        if (this.isExpense && !s.date) {
            errors.date = "Elegí la fecha.";
        }
        if (!this.isExpense && !(Number.isInteger(day) && day >= 1 && day <= 28)) {
            errors.day = "El día va de 1 a 28.";
        }
        if (this.props.companies.length && !s.companyId) {
            errors.company = "Elegí la empresa.";
        }
        s.errors = errors;
        if (Object.keys(errors).length) {
            return null;
        }
        const category = this.props.categories.find((c) => c.id === s.categoryId);
        return {
            // Sin detalle, el gasto se llama como su categoría
            name: s.name.trim() || newCategory || category.name,
            amount,
            category_id: isNew ? null : s.categoryId,
            new_category: newCategory || null,
            date: s.date,
            day,
            company_id: s.companyId || null,
            repeat: s.repeat,
        };
    }

    /** Corre una acción una sola vez y cierra si salió bien. Si falla queda abierta con lo escrito. */
    async submit(fn) {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        try {
            if (await fn()) {
                this.props.close();
            }
        } finally {
            this.state.busy = false;
        }
    }

    save() {
        const values = this.validate();
        if (values) {
            return this.submit(() => this.props.onSave(values));
        }
    }

    showHistory() {
        this.props.close();
        this.props.onHistory();
    }

    /** Enter guarda desde un campo de texto; en un botón hace lo del botón. */
    onKeydown(ev) {
        if (ev.key === "Enter" && ev.target.tagName === "INPUT") {
            ev.preventDefault();
            this.save();
        }
    }
}
