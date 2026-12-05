/** @odoo-module **/
// Pemutar video dokumentasi di form dokumentasi. Odoo tidak punya widget video untuk field biner,
// jadi video diputar langsung dari /web/content (hak baca record tetap diperiksa server).

import { Component } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";

export class TaktikalPutarVideo extends Component {
    static template = "peta_taktikal.PutarVideo";
    static props = { ...standardWidgetProps };

    get sumber() {
        const record = this.props.record;
        if (!record.resId || record.data.jenis !== "video") {
            return "";
        }
        // unique: video dimuat ulang bila berkasnya diganti
        return "/web/content/taktikal.dokumentasi/" + record.resId + "/berkas?unique=" + (record.data.ukuran_byte || 0);
    }
}

registry.category("view_widgets").add("taktikal_putar_video", {
    component: TaktikalPutarVideo,
    fieldDependencies: [
        { name: "jenis", type: "selection" },
        { name: "ukuran_byte", type: "integer" },
    ],
});
