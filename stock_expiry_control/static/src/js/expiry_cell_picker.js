/** @odoo-module **/

/**
 * Un solo clic para abrir el calendario de la celda Vencimiento de la OC.
 *
 * El selector de fecha de Odoo se abre con un click sobre el <input>, pero en una
 * lista editable el primer clic solo pone la fila en edición: recién ahí se
 * renderiza el input, así que hacía falta un segundo clic. Acá, después del clic
 * en la celda, se espera a que aparezca el input y se le manda el click.
 */

const CELL_SELECTOR = "td.o_expiry_cell";
const PICKER_SELECTOR = ".o_datetime_picker";
const MAX_FRAMES = 10;

/** Dispara el click en el input de la celda en edición, cuando Owl termina de renderizar. */
const openPickerWhenReady = (frame = 0) => {
    if (document.querySelector(PICKER_SELECTOR)) {
        return;
    }
    const input = document.querySelector(`tr.o_selected_row ${CELL_SELECTOR} input`);
    if (input) {
        input.focus();
        input.click();
        return;
    }
    if (frame < MAX_FRAMES) {
        requestAnimationFrame(() => openPickerWhenReady(frame + 1));
    }
};

document.addEventListener(
    "click",
    (ev) => {
        const cell = ev.target.closest?.(CELL_SELECTOR);
        // Si ya hay input, el click original lo abre solo.
        if (cell && !cell.querySelector("input")) {
            requestAnimationFrame(() => openPickerWhenReady());
        }
    },
    true
);
