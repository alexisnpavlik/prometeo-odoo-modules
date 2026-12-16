/** @odoo-module **/

const THOUSANDS_AR = /^\d{1,3}(\.\d{3})+(,\d+)?$/;

/**
 * Convierte lo que tipea el usuario en número. Acepta formato argentino ("1.234,56",
 * "950.000") y también un punto solo como decimal ("1234.56"). Devuelve NaN si no es un monto.
 */
export function parseAmount(text) {
    let s = String(text ?? "").replace(/[$\s]/g, "");
    if (!s) {
        return NaN;
    }
    if (THOUSANDS_AR.test(s) || s.includes(",")) {
        s = s.replace(/\./g, "").replace(",", ".");
    }
    return /^\d+(\.\d+)?$/.test(s) ? Number(s) : NaN;
}

/** Monto para un input editable: sin separador de miles y con coma decimal ("1234,56"). */
export function formatAmountInput(value) {
    return Number(value).toLocaleString("es-AR", { useGrouping: false, maximumFractionDigits: 2 });
}

/**
 * Empresa donde se crea un gasto o fijo: la elegida en el diálogo, si no la del filtro,
 * y si el filtro es "Todas" la empresa del usuario. Nunca null (company_id es obligatorio).
 */
export function pickCompany(dialogCompany, filterCompany, defaultCompany) {
    return Number(dialogCompany) || Number(filterCompany) || defaultCompany;
}
