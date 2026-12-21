/** @odoo-module **/

import { ProductScreen } from "@point_of_sale/app/screens/product_screen/product_screen";
import { patch } from "@web/core/utils/patch";
import { PromotionGroupHints } from "./promotion_group_hints";

patch(ProductScreen, {
    components: { ...ProductScreen.components, PromotionGroupHints },
});
