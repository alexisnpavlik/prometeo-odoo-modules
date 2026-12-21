/** @odoo-module **/

import { Component, onWillStart, useExternalListener, useState } from "@odoo/owl";
import { rpc } from "@web/core/network/rpc";
import { user } from "@web/core/user";
import { useSetupAction } from "@web/search/action_hook";
import { capitalize, formatMoney, monthName } from "./utils";


/**
 * "Ahora" como Date local con el reloj y la zona de luxon: con server_time, la hora
 * del servidor en la zona de la empresa; sin él, la de la PC (igual que new Date()).
 */
function companyNow() {
    const n = luxon.DateTime.now();
    return new Date(n.year, n.month - 1, n.day, n.hour, n.minute, n.second);
}

const DEFAULT_TZ = "America/Argentina/Buenos_Aires";

/** Hoy en la zona horaria del usuario, como "YYYY-MM-DD". */
export function today() {
    return luxon.DateTime.now().setZone(user.tz || DEFAULT_TZ).toISODate();
}

/** Primer día del mes actual en la zona horaria del usuario, como "YYYY-MM-01". */
export function currentPeriod() {
    return `${today().slice(0, 7)}-01`;
}

/** Suma `delta` meses a un período "YYYY-MM-01". */
function shiftPeriod(period, delta) {
    const [y, m] = period.split("-").map(Number);
    const index = y * 12 + (m - 1) + delta;
    return `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, "0")}-01`;
}

/**
 * Lo que comparten las dos apps: filtros de mes y empresa, carga de datos, formato y las tablas
 * de gastos en modo lectura. Cada app define su ruta; solo Gastos prende `canEdit`.
 */
export class BblScreen extends Component {
    static props = ["*"];
    static route = "";

    setup() {
        // Al volver de otra pantalla (un historial, por ejemplo) se retoma lo que se estaba mirando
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
            const data = await rpc(this.constructor.route, {
                period: this.state.period,
                company: JSON.stringify(this.state.companies),
            });
            if (seq !== this.loadSeq) {
                return;
            }
            this.state.data = data;
            this.state.syncTime = `Sincronizado: ${companyNow().toLocaleTimeString()}`;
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

    // --- Estado derivado ---

    periodLabel(period) {
        return `${capitalize(monthName(period))} ${period.slice(0, 4)}`;
    }

    /** La pantalla permite cargar y corregir. Apagado, las tablas de gastos son solo datos. */
    get canEdit() {
        return false;
    }

    /** Una fila reservada (sueldos) llega sin monto: no se abre ni se toca. */
    canOpen(row) {
        return this.canEdit && !row.hidden;
    }

    /** Edición en la fila: la implementa la app Gastos. */
    isEditing() {
        return false;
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

    /** Quién cargó y quién modificó, con año y hora: texto de ayuda de la celda. */
    authorTitle(row) {
        const when = (moment) => `${this.formatDate(moment.slice(0, 10))}/${moment.slice(0, 4)} a las ${moment.slice(11)}`;
        const lines = [`Cargado por ${row.created_by || "el sistema"} el ${when(row.created_on)}`];
        if (row.edited_on) {
            lines.push(`Última modificación: ${row.edited_by || "el sistema"}, el ${when(row.edited_on)}`);
        }
        if (this.canOpen(row)) {
            lines.push("Tocá para ver el historial");
        }
        return lines.join("\n");
    }

    formatDate(iso) {
        const [, m, d] = iso.split("-");
        return `${d}/${m}`;
    }
}
