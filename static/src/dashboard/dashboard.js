/** @odoo-module **/
// Dashboard pemantauan Peta Taktikal: filter, kartu angka, peta pos, rekap per satwil, dan daftar giat.
// Semua angka dan cakupan ditentukan server (models/dashboard.py).
// Leaflet hanya dimuat bila belum ada: global L milik modul lain tidak boleh tertimpa.
// Jangan menyarangkan template string: pemadat aset Odoo merusaknya.

import { Component, onMounted, onWillStart, onWillUnmount, useRef, useState } from "@odoo/owl";
import { loadCSS, loadJS } from "@web/core/assets";
import { deserializeDateTime, formatDateTime } from "@web/core/l10n/dates";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { escape } from "@web/core/utils/strings";
import { standardActionServiceProps } from "@web/webclient/actions/action_service";

const LEAFLET_JS = "/peta_taktikal/static/lib/leaflet/leaflet.js";
const LEAFLET_CSS = "/peta_taktikal/static/lib/leaflet/leaflet.css";
const UBIN = "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png";
const ATRIBUSI = '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>';
const PUSAT_DIY = [-7.8754, 110.4262];
const SEGAR_MS = 60000;
export const WARNA_STATUS = { belum: "#868e96", sebagian: "#e8590c", lengkap: "#2b8a3e" };
export const LABEL_STATUS = { belum: "Belum check-in", sebagian: "Sebagian hadir", lengkap: "Lengkap" };

export class TaktikalDashboard extends Component {
    static template = "peta_taktikal.Dashboard";
    static props = { ...standardActionServiceProps };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.petaRef = useRef("peta");
        this.peta = null;
        this.lapisan = null;
        this.warna = WARNA_STATUS;
        this.labelStatus = LABEL_STATUS;
        this.state = useState({
            pilihan: null,
            data: null,
            memuat: true,
            gagal: "",
            periode: "berlangsung",
            satwil_id: 0,
            giat_id: 0,
        });

        onWillStart(async () => {
            if (!window.L) {
                await loadCSS(LEAFLET_CSS);
                await loadJS(LEAFLET_JS);
            }
            this.state.pilihan = await this.orm.call("taktikal.dashboard", "pilihan", []);
        });
        onMounted(() => {
            this.buatPeta();
            this.muat(true);
            this.pewaktu = setInterval(() => {
                // Hanya saat memantau giat yang sedang berlangsung dan tab sedang dilihat
                if (this.state.periode === "berlangsung" && !document.hidden) {
                    this.muat(false);
                }
            }, SEGAR_MS);
        });
        onWillUnmount(() => {
            clearInterval(this.pewaktu);
            if (this.pengamat) {
                this.pengamat.disconnect();
            }
            if (this.peta) {
                this.peta.remove();
                this.peta = null;
            }
        });
    }

    // ── Kartu KPI: judul, angka, rincian (struktur sama dengan dashboard Jogja Guyub) ──
    get kartu() {
        const d = this.state.data;
        const k = d.kartu;
        const status = { belum: 0, sebagian: 0, lengkap: 0 };
        for (const p of d.pos) {
            status[p.status] += 1;
        }
        return [
            { kode: "giat", judul: "Giat", nilai: k.giat,
              rinci: k.giat ? "di " + d.rekap.length + " satwil" : "Tidak ada giat" },
            { kode: "pos", judul: "Pos", nilai: k.pos,
              rinci: status.lengkap + " lengkap · " + status.sebagian + " sebagian · " + status.belum + " belum" },
            { kode: "personel", judul: "Personel Ditugaskan", nilai: k.personel,
              rinci: (k.personel - k.hadir) + " belum hadir" },
            { kode: "kehadiran", judul: "Kehadiran", nilai: k.persen + "%",
              rinci: k.hadir + " dari " + k.personel + " personel hadir" },
        ];
    }

    // ── Data ─────────────────────────────────────────────────────────────
    async muat(paskan) {
        const nomor = (this.urutan = (this.urutan || 0) + 1);
        this.state.memuat = true;
        try {
            const data = await this.orm.call("taktikal.dashboard", "data", [], {
                periode: this.state.periode,
                satwil_id: Number(this.state.satwil_id) || false,
                giat_id: Number(this.state.giat_id) || false,
            });
            if (nomor !== this.urutan) {
                return;
            }
            this.state.data = data;
            this.state.gagal = "";
            // Giat yang dipilih tidak lagi termasuk filter: kembali ke semua giat
            if (this.state.giat_id && !data.pilihan_giat.some((g) => g.id === Number(this.state.giat_id))) {
                this.state.giat_id = 0;
            }
            this.gambarPeta(paskan);
        } catch (galat) {
            if (nomor === this.urutan) {
                this.state.gagal = (galat.data && galat.data.message) || "Data dashboard gagal dimuat.";
            }
        } finally {
            if (nomor === this.urutan) {
                this.state.memuat = false;
            }
        }
    }

    ubahFilter(nama, nilai) {
        // Nilai dari <select> berupa teks; id satwil dan giat diubah ke angka (0 = semua)
        this.state[nama] = nama === "periode" ? nilai : parseInt(nilai, 10) || 0;
        if (nama !== "giat_id") {
            this.state.giat_id = 0;
        }
        this.muat(true);
    }

    pilihSatwil(satwilId) {
        this.ubahFilter("satwil_id", satwilId);
    }

    bukaGiat(giatId) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "taktikal.giat",
            res_id: giatId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    waktu(utc) {
        return utc ? formatDateTime(deserializeDateTime(utc)) : "";
    }

    // ── Peta ─────────────────────────────────────────────────────────────
    buatPeta() {
        const L = window.L;
        this.peta = L.map(this.petaRef.el, { scrollWheelZoom: false, attributionControl: false });
        L.control.attribution({ prefix: false }).addAttribution(ATRIBUSI).addTo(this.peta);
        L.tileLayer(UBIN, { maxZoom: 19 }).addTo(this.peta);
        this.peta.setView(PUSAT_DIY, 10);
        this.lapisan = L.layerGroup().addTo(this.peta);
        this.pengamat = new ResizeObserver(() => {
            if (this.peta) {
                this.peta.invalidateSize();
            }
        });
        this.pengamat.observe(this.petaRef.el);
    }

    isiPopup(p) {
        const baris = [
            "<div class=\"taktikal-popup\">",
            "<div class=\"taktikal-popup-judul\">" + escape(p.nama) + "</div>",
            "<div class=\"taktikal-popup-sub\">" + escape(p.giat) + "</div>",
            "<div>" + escape(LABEL_STATUS[p.status]) + ": " + p.hadir + " dari " + p.anggota + " hadir</div>",
        ];
        if (p.checkin_terakhir) {
            baris.push("<div class=\"taktikal-popup-sub\">Check-in terakhir " + escape(this.waktu(p.checkin_terakhir)) + "</div>");
        }
        if (p.belum_hadir.length) {
            baris.push("<div class=\"taktikal-popup-label\">Belum hadir (" + p.belum_hadir.length + ")</div><ul>");
            for (const a of p.belum_hadir) {
                baris.push("<li>" + escape(a.nama) + " <span>" + escape(a.nrp) + "</span></li>");
            }
            baris.push("</ul>");
        }
        baris.push("</div>");
        return baris.join("");
    }

    gambarPeta(paskan) {
        if (!this.peta) {
            return;
        }
        const L = window.L;
        // Popup yang sedang dibaca dibuka lagi setelah pembaruan otomatis
        const popupTerbuka = this.popupPos;
        this.lapisan.clearLayers();
        this.popupPos = null;
        const batas = [];
        let bukaLagi = null;
        for (const p of this.state.data.pos) {
            if (!p.latitude && !p.longitude) {
                continue;
            }
            const warna = WARNA_STATUS[p.status];
            const titik = [p.latitude, p.longitude];
            L.circle(titik, { radius: p.radius_m, color: warna, weight: 2, fillOpacity: 0.15, interactive: false })
                .addTo(this.lapisan);
            // Titik tetap terlihat walaupun peta diperkecil sampai lingkaran radius tidak tampak
            const penanda = L.circleMarker(titik, { radius: 8, color: "#fff", weight: 2, fillColor: warna, fillOpacity: 1 })
                .bindPopup(this.isiPopup(p), { maxWidth: 280, maxHeight: 260 })
                .on("popupopen", () => { this.popupPos = p.id; })
                .on("popupclose", () => { if (this.popupPos === p.id) { this.popupPos = null; } })
                .addTo(this.lapisan);
            if (p.id === popupTerbuka && !paskan) {
                bukaLagi = penanda;
            }
            batas.push(titik);
        }
        if (bukaLagi) {
            bukaLagi.openPopup();
        }
        if (paskan) {
            if (batas.length) {
                this.peta.fitBounds(L.latLngBounds(batas).pad(0.2), { maxZoom: 16 });
            } else {
                this.peta.setView(PUSAT_DIY, 10);
            }
        }
    }
}

registry.category("actions").add("taktikal_dashboard", TaktikalDashboard);
