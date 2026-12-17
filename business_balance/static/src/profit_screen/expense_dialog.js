/** @odoo-module **/

import { Component, useState } from "@odoo/owl";
import { Dialog } from "@web/core/dialog/dialog";
import { formatAmountInput, parseAmount } from "./utils";

const NEW_CATEGORY = "__new__";

/**
 * Diálogo para crear o editar un gasto (mode "expense") o un gasto fijo (mode "recurring").
 * No escribe nada: devuelve los valores a `onSave`, que decide qué llamar en el servidor.
 */
export class ExpenseDialog extends Component {
    static template = "business_balance.ExpenseDialog";
    static components = { Dialog };
    static props = {
        title: String,
        mode: String,
        isNew: Boolean,
        values: Object,
        categories: Array,
        canSeeRestricted: Boolean,
        companies: Array,
        showCompany: Boolean,
        onSave: Function,
        close: Function,
    };

    setup() {
        const v = this.props.values;
        this.NEW_CATEGORY = NEW_CATEGORY;
        this.state = useState({
            name: v.name || "",
            amount: v.amount ? formatAmountInput(v.amount) : "",
            categoryId: v.category_id ? String(v.category_id) : "",
            newCategory: "",
            date: v.date || "",
            day: v.day ? String(v.day) : "1",
            companyId: v.company_id ? String(v.company_id) : "",
            repeat: false,
            errors: {},
            saving: false,
        });
    }

    get isExpense() {
        return this.props.mode === "expense";
    }

    /** Eligió una categoría reservada y no va a poder ver el monto después: se avisa antes de guardar. */
    get willHide() {
        if (this.props.canSeeRestricted) {
            return false;
        }
        if (this.state.categoryId === NEW_CATEGORY) {
            return /sueldo|salario/i.test(this.state.newCategory); // misma regla que bbl.category.create
        }
        const category = this.props.categories.find((c) => String(c.id) === this.state.categoryId);
        return Boolean(category && category.restricted);
    }

    /** Valida y devuelve los valores limpios, o null si hay errores (quedan en state.errors). */
    validate() {
        const s = this.state;
        const errors = {};
        const amount = parseAmount(s.amount);
        if (!s.name.trim()) {
            errors.name = "Escribí qué es el gasto.";
        }
        if (!(amount > 0)) {
            errors.amount = "El monto tiene que ser mayor a cero.";
        }
        if (!s.categoryId || (s.categoryId === NEW_CATEGORY && !s.newCategory.trim())) {
            errors.category = "Elegí una categoría.";
        }
        if (this.isExpense && !s.date) {
            errors.date = "Elegí la fecha.";
        }
        const day = Number(s.day);
        if (!this.isExpense && !(day >= 1 && day <= 28)) {
            errors.day = "El día va de 1 a 28.";
        }
        if (this.props.showCompany && !s.companyId) {
            errors.company = "Elegí la empresa.";
        }
        s.errors = errors;
        if (Object.keys(errors).length) {
            return null;
        }
        return {
            name: s.name.trim(),
            amount,
            category_id: s.categoryId === NEW_CATEGORY ? null : Number(s.categoryId),
            new_category: s.categoryId === NEW_CATEGORY ? s.newCategory.trim() : null,
            date: s.date,
            day,
            company_id: s.companyId ? Number(s.companyId) : null,
            repeat: s.repeat,
        };
    }

    async save() {
        const values = this.validate();
        if (!values || this.state.saving) {
            return;
        }
        this.state.saving = true;
        try {
            if (await this.props.onSave(values)) {
                this.props.close();
            }
        } finally {
            this.state.saving = false;
        }
    }

    onKeydown(ev) {
        if (ev.key === "Enter" && ev.target.tagName !== "SELECT") {
            ev.preventDefault();
            this.save();
        }
    }
}
