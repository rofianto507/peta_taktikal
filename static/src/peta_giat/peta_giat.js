/** @odoo-module **/
// Widget peta giat di form giat: semua pos giat beserta lingkaran radius check-in.
// Titik pos bisa digeser selama giat belum berlangsung (field titik_bisa_digeser):
// - Draf: posisi diubah di form, tersimpan bersama giat saat Simpan;
// - Siap/terjadwal: daftar pos terkunci, jadi posisi langsung disimpan ke pos.
// Leaflet hanya dimuat bila belum ada: global L milik modul lain tidak boleh tertimpa.

import { Component, onMounted, onWillStart, onWillUnmount, useEffect, useRef } from "@odoo/owl";
import { loadCSS, loadJS } from "@web/core/assets";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { escape } from "@web/core/utils/strings";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";

const LEAFLET_JS = "/peta_taktikal/static/lib/leaflet/leaflet.js";
const LEAFLET_CSS = "/peta_taktikal/static/lib/leaflet/leaflet.css";
const UBIN = "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png";
const ATRIBUSI = '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>';
const BATAS_DIY = [[-8.21, 110.0], [-7.54, 110.85]];
const WARNA = "#1c3f6e";

export class TaktikalPetaGiat extends Component {
    static template = "peta_taktikal.PetaGiat";
    static props = { ...standardWidgetProps };

    setup() {
        this.petaRef = useRef("peta");
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.peta = null;
        this.lapisan = new Map(); // id record pos -> { pin, lingkaran }
        this.kunciPaskan = null;

        onWillStart(async () => {
            if (!window.L) {
                await loadCSS(LEAFLET_CSS);
                await loadJS(LEAFLET_JS);
            }
        });
        onMounted(() => this.buatPeta());
        useEffect(() => this.perbarui(), () => [this.versi, this.bisaDigeser]);
        onWillUnmount(() => {
            this.pengamat?.disconnect();
            if (this.peta) {
                this.peta.remove();
                this.peta = null;
            }
        });
    }

    get posRecords() {
        return this.props.record.data.pos_ids?.records || [];
    }

    get daftarPos() {
        return this.posRecords
            .filter((r) => r.data.latitude && r.data.longitude)
            .map((r) => ({
                id: r.id,
                record: r,
                nama: r.data.name || "",
                titik: [r.data.latitude, r.data.longitude],
                radius: r.data.radius_m > 0 ? r.data.radius_m : 0,
            }));
    }

    get bisaDigeser() {
        return Boolean(this.props.record.data.titik_bisa_digeser) && !this.props.readonly;
    }

    // Dibaca template agar komponen digambar ulang saat data pos berubah
    get versi() {
        return this.daftarPos.map((p) => [p.id, p.nama, p.titik, p.radius].join(":")).join("|");
    }

    buatPeta() {
        const L = window.L;
        this.peta = L.map(this.petaRef.el, {
            scrollWheelZoom: false, attributionControl: false, center: [-7.8754, 110.4262], zoom: 10,
        });
        L.control.attribution({ prefix: false }).addAttribution(ATRIBUSI).addTo(this.peta);
        L.tileLayer(UBIN, { maxZoom: 19 }).addTo(this.peta);
        L.control.scale({ imperial: false }).addTo(this.peta);
        // Tab notebook bisa tersembunyi saat dipasang: ukur ulang dan paskan saat tampil
        this.pengamat = new ResizeObserver(() => {
            if (!this.peta || !this.petaRef.el.clientHeight) {
                return;
            }
            this.peta.invalidateSize();
            if (this.kunciPaskan === null) {
                this.perbarui();
            }
        });
        this.pengamat.observe(this.petaRef.el);
        this.perbarui();
    }

    perbarui() {
        if (!this.peta || !this.petaRef.el.clientHeight) {
            return;
        }
        const L = window.L;
        const daftar = this.daftarPos;
        const adaId = new Set(daftar.map((p) => p.id));
        for (const [id, lapis] of this.lapisan) {
            if (!adaId.has(id)) {
                lapis.pin.remove();
                lapis.lingkaran.remove();
                this.lapisan.delete(id);
            }
        }
        for (const pos of daftar) {
            let lapis = this.lapisan.get(pos.id);
            if (!lapis) {
                lapis = {
                    lingkaran: L.circle(pos.titik, {
                        radius: pos.radius, color: WARNA, weight: 2, fillColor: WARNA, fillOpacity: 0.12,
                        interactive: false,
                    }).addTo(this.peta),
                    pin: L.marker(pos.titik, {
                        icon: L.divIcon({ className: "taktikal-pin", iconSize: [18, 18], iconAnchor: [9, 9] }),
                        keyboard: false,
                    }).addTo(this.peta),
                };
                lapis.pin.on("drag", () => lapis.lingkaran.setLatLng(lapis.pin.getLatLng()));
                lapis.pin.on("dragend", () => this.geser(pos.id, lapis.pin.getLatLng()));
                this.lapisan.set(pos.id, lapis);
            } else {
                lapis.pin.setLatLng(pos.titik);
                lapis.lingkaran.setLatLng(pos.titik);
                lapis.lingkaran.setRadius(pos.radius);
            }
            lapis.pin.unbindTooltip().bindTooltip(escape(pos.nama), { direction: "top", offset: [0, -10] });
            lapis.pin.dragging[this.bisaDigeser ? "enable" : "disable"]();
        }
        // Paskan saat pertama tampil atau saat pos ditambah/dihapus, bukan saat titik digeser
        const kunci = daftar.map((p) => p.id).join(",");
        if (kunci !== this.kunciPaskan) {
            this.kunciPaskan = kunci;
            this.paskan();
        }
    }

    paskan() {
        const L = window.L;
        const lingkaran = [...this.lapisan.values()].map((l) => l.lingkaran);
        if (!lingkaran.length) {
            this.peta.fitBounds(BATAS_DIY);
            return;
        }
        const batas = L.latLngBounds([]);
        lingkaran.forEach((l) => batas.extend(l.getBounds()));
        this.peta.fitBounds(batas, { padding: [30, 30], maxZoom: 17 });
    }

    async geser(id, latlng) {
        const pos = this.daftarPos.find((p) => p.id === id);
        if (!pos || !this.bisaDigeser) {
            this.perbarui();
            return;
        }
        const titik = latlng.wrap();
        const nilai = { latitude: Number(titik.lat.toFixed(6)), longitude: Number(titik.lng.toFixed(6)) };
        const record = this.props.record;
        if (record.data.state === "draft") {
            await pos.record.update(nilai);
            return;
        }
        try {
            // Perubahan lain di form disimpan dulu agar tidak hilang saat data dimuat ulang
            if (!(await record.save())) {
                throw new Error("Simpan perubahan giat terlebih dahulu.");
            }
            await this.orm.write("taktikal.pos", [pos.record.resId], nilai);
            await record.load();
            this.notification.add("Titik " + pos.nama + " disimpan.", { type: "success" });
        } catch (galat) {
            const pesan = galat?.data?.message || galat?.message || "Titik pos gagal disimpan.";
            this.notification.add(pesan, { type: "danger" });
            const lapis = this.lapisan.get(id);
            lapis?.pin.setLatLng(pos.titik);
            lapis?.lingkaran.setLatLng(pos.titik);
        }
    }
}

registry.category("view_widgets").add("taktikal_peta_giat", {
    component: TaktikalPetaGiat,
    fieldDependencies: [
        { name: "titik_bisa_digeser", type: "boolean" },
        { name: "state", type: "selection" },
    ],
});
