/** @odoo-module **/
// Widget peta batas wilayah: menampilkan GeoJSON pada field geometri (hanya tampilan).
// Leaflet hanya dimuat bila belum ada: global L milik modul lain tidak boleh tertimpa.

import { Component, onMounted, onWillStart, onWillUnmount, useEffect, useRef } from "@odoo/owl";
import { loadCSS, loadJS } from "@web/core/assets";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { pasangPetaDasar } from "@peta_taktikal/peta_dasar";

const LEAFLET_JS = "/peta_taktikal/static/lib/leaflet/leaflet.js";
const LEAFLET_CSS = "/peta_taktikal/static/lib/leaflet/leaflet.css";
const PUSAT_DIY = [-7.8754, 110.4262];
const WARNA = "#1c3f6e";

export class TaktikalPetaWilayah extends Component {
    static template = "peta_taktikal.PetaWilayah";
    static props = { ...standardFieldProps };

    setup() {
        this.orm = useService("orm");
        this.petaRef = useRef("peta");
        this.peta = null;
        this.lapisan = null;
        this.sudahDipaskan = false;

        onWillStart(async () => {
            const muat = window.L ? Promise.resolve() : loadCSS(LEAFLET_CSS).then(() => loadJS(LEAFLET_JS));
            const [, daftar] = await Promise.all([
                muat,
                this.orm.call("taktikal.pengaturan", "daftar_peta_dasar", []).catch(() => []),
            ]);
            this.petaDasar = daftar;
        });
        onMounted(() => this.buatPeta());
        useEffect(
            () => this.perbarui(),
            () => [this.props.record.data[this.props.name]]
        );
        onWillUnmount(() => {
            if (this.pengamat) {
                this.pengamat.disconnect();
            }
            if (this.peta) {
                this.peta.remove();
                this.peta = null;
            }
        });
    }

    get geojson() {
        const teks = this.props.record.data[this.props.name];
        if (!teks) {
            return null;
        }
        try {
            return JSON.parse(teks);
        } catch {
            return null;
        }
    }

    buatPeta() {
        const L = window.L;
        this.peta = L.map(this.petaRef.el, { scrollWheelZoom: false, attributionControl: false });
        const petaDasar = pasangPetaDasar(L, this.peta, this.petaDasar);
        if (Object.keys(petaDasar).length > 1) {
            L.control.layers(petaDasar, {}, { position: "topright" }).addTo(this.peta);
        }
        this.peta.setView(PUSAT_DIY, 9);
        // Wadah bisa berubah ukuran (tab berpindah): peta harus diukur ulang
        this.pengamat = new ResizeObserver(() => {
            if (!this.peta || !this.petaRef.el.clientHeight) {
                return;
            }
            this.peta.invalidateSize();
            if (!this.sudahDipaskan) {
                this.sudahDipaskan = true;
                this.paskan();
            }
        });
        this.pengamat.observe(this.petaRef.el);
        this.perbarui();
    }

    paskan() {
        if (this.lapisan && this.lapisan.getBounds().isValid()) {
            this.peta.fitBounds(this.lapisan.getBounds(), { padding: [20, 20] });
        }
    }

    perbarui() {
        if (!this.peta) {
            return;
        }
        if (this.lapisan) {
            this.lapisan.remove();
            this.lapisan = null;
        }
        const data = this.geojson;
        if (!data) {
            return;
        }
        this.lapisan = window.L.geoJSON(data, {
            style: { color: WARNA, weight: 2, fillColor: WARNA, fillOpacity: 0.12 },
            interactive: false,
        }).addTo(this.peta);
        if (this.sudahDipaskan) {
            this.paskan();
        }
    }
}

registry.category("fields").add("taktikal_peta_wilayah", {
    component: TaktikalPetaWilayah,
    displayName: "Peta Batas Wilayah",
    supportedTypes: ["text"],
});
