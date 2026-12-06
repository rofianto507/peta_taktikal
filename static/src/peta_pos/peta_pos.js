/** @odoo-module **/
// Widget peta pos: titik dipilih dengan klik peta atau menggeser pin; lingkaran = radius check-in.
// Dipasang pada field latitude; longitude dan radius_m dibaca dari record yang sama.
// Leaflet hanya dimuat bila belum ada: global L milik modul lain tidak boleh tertimpa.
// Jangan menyarangkan template string: pemadat aset Odoo merusaknya.

import { Component, onMounted, onWillStart, onWillUnmount, useEffect, useRef } from "@odoo/owl";
import { loadCSS, loadJS } from "@web/core/assets";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { pusatkanIkon } from "@peta_taktikal/lokasi_lapisan";

const LEAFLET_JS = "/peta_taktikal/static/lib/leaflet/leaflet.js";
const LEAFLET_CSS = "/peta_taktikal/static/lib/leaflet/leaflet.css";
// Peta dasar diambil browser dari server OpenStreetMap (perlu internet)
const UBIN = "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png";
const ATRIBUSI = '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>';
const PUSAT_DIY = [-7.8754, 110.4262];
const WARNA = "#1c3f6e";
const POLA_WARNA = /^#[0-9a-fA-F]{6}$/;
const POLA_IKON = /^fa-[a-z-]+$/;

export class TaktikalPetaPos extends Component {
    static template = "peta_taktikal.PetaPos";
    static props = { ...standardFieldProps };

    setup() {
        this.petaRef = useRef("peta");
        this.peta = null;
        this.pin = null;
        this.lingkaran = null;
        this.sudahDipaskan = false;

        onWillStart(async () => {
            if (!window.L) {
                await loadCSS(LEAFLET_CSS);
                await loadJS(LEAFLET_JS);
            }
        });
        onMounted(() => this.buatPeta());
        useEffect(
            () => this.perbarui(),
            () => [this.data.latitude, this.data.longitude, this.data.radius_m, this.data.ikon, this.data.warna, this.props.readonly]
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

    get data() {
        return this.props.record.data;
    }

    get adaTitik() {
        return Boolean(this.data.latitude && this.data.longitude);
    }

    // Penanda berikon bila record punya field ikon dan warna (mis. lokasi penting); selain itu titik biasa
    get ikonPenanda() {
        const L = window.L;
        const { ikon, warna } = this.data;
        if (POLA_IKON.test(ikon || "") && POLA_WARNA.test(warna || "")) {
            return L.divIcon({
                className: "taktikal-penanda",
                html: '<span style="background:' + warna + '"><i class="fa ' + ikon + '"></i></span>',
                iconSize: [30, 30],
                iconAnchor: [15, 15],
            });
        }
        return L.divIcon({ className: "taktikal-pin", iconSize: [18, 18], iconAnchor: [9, 9] });
    }

    pusatkanPin() {
        const ikon = this.pin?.getElement()?.querySelector("i");
        if (ikon) {
            pusatkanIkon(ikon, 14);
        }
    }

    buatPeta() {
        const L = window.L;
        this.peta = L.map(this.petaRef.el, { scrollWheelZoom: false, attributionControl: false });
        L.control.attribution({ prefix: false }).addAttribution(ATRIBUSI).addTo(this.peta);
        L.tileLayer(UBIN, { maxZoom: 19 }).addTo(this.peta);
        this.peta.setView(PUSAT_DIY, 10);
        this.peta.on("click", (ev) => this.pilihTitik(ev.latlng));
        // Wadah bisa berubah ukuran (dialog dibuka, tab berpindah): peta harus diukur ulang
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
    }

    paskan() {
        if (this.lingkaran) {
            this.peta.fitBounds(this.lingkaran.getBounds(), { padding: [30, 30], maxZoom: 17 });
        } else {
            this.peta.setView(PUSAT_DIY, 10);
        }
    }

    perbarui() {
        if (!this.peta) {
            return;
        }
        const L = window.L;
        if (!this.adaTitik) {
            if (this.pin) {
                this.pin.remove();
                this.lingkaran.remove();
                this.pin = this.lingkaran = null;
            }
            return;
        }
        const titik = [this.data.latitude, this.data.longitude];
        const radius = this.data.radius_m > 0 ? this.data.radius_m : 0;
        const pinBaru = !this.pin;
        if (pinBaru) {
            this.lingkaran = L.circle(titik, {
                radius, color: WARNA, weight: 2, fillColor: WARNA, fillOpacity: 0.12, interactive: false,
            }).addTo(this.peta);
            this.pin = L.marker(titik, {
                icon: this.ikonPenanda,
                keyboard: false,
            }).addTo(this.peta);
            this.pusatkanPin();
            this.pin.on("dragend", () => this.pilihTitik(this.pin.getLatLng()));
        } else {
            this.pin.setLatLng(titik);
            this.pin.setIcon(this.ikonPenanda);
            this.pusatkanPin();
            this.lingkaran.setLatLng(titik);
            this.lingkaran.setRadius(radius);
        }
        this.pin.dragging[this.props.readonly ? "disable" : "enable"]();
        // Titik pertama dipilih dari tampilan seluruh DIY: perbesar agar lingkaran radius terlihat
        const terlaluJauh = pinBaru && this.peta.getZoom() < 15;
        if (this.sudahDipaskan && (terlaluJauh || !this.peta.getBounds().contains(this.lingkaran.getBounds()))) {
            this.paskan();
        }
    }

    pilihTitik(latlng) {
        if (this.props.readonly) {
            return;
        }
        const titik = latlng.wrap();
        this.props.record.update({
            latitude: Number(titik.lat.toFixed(6)),
            longitude: Number(titik.lng.toFixed(6)),
        });
    }
}

// Titik tanpa radius, mis. markas satwil
registry.category("fields").add("taktikal_peta_titik", {
    component: TaktikalPetaPos,
    displayName: "Peta Titik",
    supportedTypes: ["float"],
    fieldDependencies: [{ name: "longitude", type: "float" }],
});

registry.category("fields").add("taktikal_peta_pos", {
    component: TaktikalPetaPos,
    displayName: "Peta Pos",
    supportedTypes: ["float"],
    fieldDependencies: [
        { name: "longitude", type: "float" },
        { name: "radius_m", type: "integer" },
    ],
});
