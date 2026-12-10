/** @odoo-module **/
import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

/**
 * Muestra el sitio de manuales embebido. Los PDF los abre el propio sitio en
 * otra pestaña (target="_blank"), por eso el iframe no lleva sandbox.
 */
export class ManualsViewer extends Component {
    static template = "prometeo_manuals.ManualsViewer";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.state = useState({ url: "" });
        onWillStart(async () => {
            this.state.url = await this.orm.call("prometeo.manuals", "get_url", []);
        });
    }

    /** Abre el sitio completo en otra pestaña. */
    openInNewTab() {
        window.open(this.state.url, "_blank", "noopener");
    }
}

registry.category("actions").add("prometeo_manuals.viewer", ManualsViewer);
