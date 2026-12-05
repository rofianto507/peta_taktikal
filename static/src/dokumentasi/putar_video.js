/** @odoo-module **/
// Pemutar video dokumentasi di form dokumentasi. Odoo tidak punya widget video untuk field biner,
// jadi video yang sudah tersimpan diputar langsung dari /web/content (hak baca record tetap diperiksa
// server). Video yang baru dipilih dan belum disimpan diputar dari isi berkas di browser.

import { Component, onWillUnmount } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { isBinarySize } from "@web/core/utils/binary";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";

export class TaktikalPutarVideo extends Component {
    static template = "peta_taktikal.PutarVideo";
    static props = { ...standardWidgetProps };

    setup() {
        this.lokal = { berkas: null, url: "" };
        onWillUnmount(() => this.lepasLokal());
    }

    lepasLokal() {
        if (this.lokal.url) {
            URL.revokeObjectURL(this.lokal.url);
        }
        this.lokal = { berkas: null, url: "" };
    }

    get sumber() {
        const data = this.props.record.data;
        if (data.jenis !== "video" || !data.berkas) {
            this.lepasLokal();
            return "";
        }
        if (isBinarySize(data.berkas)) {
            this.lepasLokal();
            // unique: video dimuat ulang bila berkasnya diganti
            return "/web/content/taktikal.dokumentasi/" + this.props.record.resId + "/berkas?unique=" + (data.ukuran_byte || 0);
        }
        // Berkas baru (base64) yang belum disimpan
        if (this.lokal.berkas !== data.berkas) {
            this.lepasLokal();
            const biner = atob(data.berkas);
            const bita = new Uint8Array(biner.length);
            for (let i = 0; i < biner.length; i++) {
                bita[i] = biner.charCodeAt(i);
            }
            this.lokal = {
                berkas: data.berkas,
                url: URL.createObjectURL(new Blob([bita], { type: data.mimetype || "video/mp4" })),
            };
        }
        return this.lokal.url;
    }
}

registry.category("view_widgets").add("taktikal_putar_video", {
    component: TaktikalPutarVideo,
    fieldDependencies: [
        { name: "berkas", type: "binary" },
        { name: "jenis", type: "selection" },
        { name: "mimetype", type: "char" },
        { name: "ukuran_byte", type: "integer" },
    ],
});
