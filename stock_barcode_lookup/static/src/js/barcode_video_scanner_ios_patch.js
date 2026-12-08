/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { isIOS } from "@web/core/browser/feature_detection";
import { BarcodeVideoScanner } from "@web/core/barcode/barcode_video_scanner";

/**
 * Parche temporal para iPhone con iOS 27.
 *
 * Desde iOS 27, WebKit no dibuja un MediaStream en un <video> clonado de un
 * <template> (asi renderiza Owl): la camara se enciende pero el recuadro queda
 * en blanco. Bug WebKit 320979 / 323213.
 *
 * Odoo lo corrigio en la rama 18.0 con el commit 6f48224475 ("[FIX] web: show
 * barcode scanner camera preview on iOS 27"), que reimporta el <video> al
 * documento principal dentro de onMounted. Ese hook no se puede parchear desde
 * afuera, asi que se hace lo mismo en isVideoReady, que corre inmediatamente
 * despues y antes de que el detector lea la imagen.
 *
 * Afecta a todo lo que use el escaner estandar: el boton Escanear de este
 * modulo, la camara del campo codigo de barras (product_barcode_camera) y el
 * escaner del PIN del POS (pos_special_approval_omax).
 *
 * BORRAR cuando el servidor tenga Odoo 18.0 con ese commit.
 */
patch(BarcodeVideoScanner.prototype, {
    async isVideoReady() {
        const ref = this.videoPreviewRef;
        // Un ref de Owl expone "el" como getter; si ya es un valor plano, el
        // video fue reemplazado (por el fix oficial o por este parche) y no hay
        // nada que hacer.
        const isOwlRef = !!Object.getOwnPropertyDescriptor(ref, "el")?.get;
        if (isIOS() && isOwlRef && ref.el) {
            const videoEl = document.importNode(ref.el);
            ref.el.replaceWith(videoEl);
            this.videoPreviewRef = { el: videoEl };
            this.videoPreviewRef.el.srcObject = this.stream;
        }
        return super.isVideoReady(...arguments);
    },
});
