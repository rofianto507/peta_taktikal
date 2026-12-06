/** @odoo-module **/
// Widget peta giat di form giat: pos (titik dan lingkaran radius) serta rute dan area pengamanan.
// Aturan ubah mengikuti server (field titik_bisa_digeser):
// - Draf: titik pos digeser di form dan tersimpan saat Simpan; rute/area bisa digambar, diubah, dihapus.
// - Siap, sebelum check-in dibuka: titik pos dan garis rute/area masih bisa diubah, langsung disimpan.
// Rute/area selalu langsung disimpan ke server; form disimpan dulu agar perubahan lain tidak hilang.
// Leaflet dan Geoman hanya dimuat bila belum ada: global L milik modul lain tidak boleh tertimpa.

import { Component, onMounted, onWillStart, onWillUnmount, useEffect, useRef } from "@odoo/owl";
import { loadCSS, loadJS } from "@web/core/assets";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { escape } from "@web/core/utils/strings";
import { standardWidgetProps } from "@web/views/widgets/standard_widget_props";
import { pasangPetaDasar } from "@peta_taktikal/peta_dasar";
import { LapisanLokasi } from "@peta_taktikal/lokasi_lapisan";

const LEAFLET_JS = "/peta_taktikal/static/lib/leaflet/leaflet.js";
const LEAFLET_CSS = "/peta_taktikal/static/lib/leaflet/leaflet.css";
const GEOMAN_JS = "/peta_taktikal/static/lib/geoman/leaflet-geoman.min.js";
const GEOMAN_CSS = "/peta_taktikal/static/lib/geoman/leaflet-geoman.css";
const BATAS_DIY = [[-8.21, 110.0], [-7.54, 110.85]];
const WARNA = "#1c3f6e";
export const WARNA_BENTUK = { rute: "#e8590c", area: "#c92a2a" };
export const LABEL_BENTUK = { rute: "Rute", area: "Area" };

/** Daftar titik [[lat, lng], ...] dari teks JSON koordinat; daftar kosong bila tidak valid. */
export function bacaKoordinat(teks) {
    try {
        const titik = JSON.parse(teks || "[]");
        return Array.isArray(titik) ? titik : [];
    } catch {
        return [];
    }
}

/** Layer Leaflet untuk satu rute (garis) atau area (poligon); titik dari bentuk.titik atau bentuk.koordinat. */
export function buatLayerBentuk(L, bentuk, opsi = {}) {
    const warna = bentuk.warna || WARNA_BENTUK[bentuk.jenis] || WARNA_BENTUK.rute;
    const titik = bentuk.titik || bacaKoordinat(bentuk.koordinat);
    const layer = bentuk.jenis === "area"
        ? L.polygon(titik, { color: warna, weight: 2, fillColor: warna, fillOpacity: 0.15, ...opsi })
        : L.polyline(titik, { color: warna, weight: 4, opacity: 0.85, ...opsi });
    layer.bindTooltip(escape((LABEL_BENTUK[bentuk.jenis] || "") + ": " + (bentuk.nama || "")), { sticky: true });
    return layer;
}

export class TaktikalPetaGiat extends Component {
    static template = "peta_taktikal.PetaGiat";
    static props = { ...standardWidgetProps };

    setup() {
        this.petaRef = useRef("peta");
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.action = useService("action");
        this.peta = null;
        this.lapisanPos = new Map(); // kunci pos -> { pin, lingkaran }
        this.lapisanBentuk = new Map(); // id rute/area -> { layer, gambar }
        this.kunciPaskan = null;
        this.kunciKontrol = null;

        onWillStart(async () => {
            if (!window.L) {
                await loadCSS(LEAFLET_CSS);
                await loadJS(LEAFLET_JS);
            }
            if (!window.L.PM) {
                await loadCSS(GEOMAN_CSS);
                await loadJS(GEOMAN_JS);
            }
            try {
                this.petaDasar = await this.orm.call("taktikal.pengaturan", "daftar_peta_dasar", []);
            } catch {
                // Peta tetap tampil dengan peta dasar cadangan
                this.petaDasar = null;
            }
        });
        onMounted(() => this.buatPeta());
        useEffect(() => this.perbarui(), () => [this.versi, this.bisaDigeser, this.draf]);
        onWillUnmount(() => {
            this.pengamat?.disconnect();
            this.lapisanLokasi?.hentikan();
            if (this.peta) {
                this.peta.remove();
                this.peta = null;
            }
        });
    }

    // ── Data dari form ────────────────────────────────────────────────────
    // Kunci pakai id database agar layer tidak dibuat ulang saat form dimuat ulang
    kunci(record) {
        return record.resId || record.id;
    }

    get posRecords() {
        return this.props.record.data.pos_ids?.records || [];
    }

    get bentukRecords() {
        return this.props.record.data.bentuk_ids?.records || [];
    }

    get daftarPos() {
        return this.posRecords
            .filter((r) => r.data.latitude && r.data.longitude)
            .map((r) => ({
                id: this.kunci(r),
                record: r,
                nama: r.data.name || "",
                titik: [r.data.latitude, r.data.longitude],
                radius: r.data.radius_m > 0 ? r.data.radius_m : 0,
            }));
    }

    get daftarBentuk() {
        return this.bentukRecords
            .filter((r) => r.resId && bacaKoordinat(r.data.koordinat).length)
            .map((r) => ({
                id: r.resId,
                nama: r.data.name || "",
                jenis: r.data.jenis,
                warna: r.data.warna || "",
                koordinat: r.data.koordinat,
            }));
    }

    get bisaDigeser() {
        return Boolean(this.props.record.data.titik_bisa_digeser) && !this.props.readonly;
    }

    // Rute/area hanya bisa ditambah dan dihapus saat Draf
    get draf() {
        return this.props.record.data.state === "draft" && !this.props.readonly;
    }

    // Dibaca template agar komponen digambar ulang saat data pos atau rute/area berubah
    get versi() {
        const pos = this.daftarPos.map((p) => [p.id, p.nama, p.titik, p.radius].join(":"));
        const bentuk = this.daftarBentuk.map((b) => [b.id, b.nama, b.jenis, b.warna, b.koordinat].join(":"));
        return pos.concat(bentuk).join("|");
    }

    // ── Peta ──────────────────────────────────────────────────────────────
    buatPeta() {
        const L = window.L;
        this.peta = L.map(this.petaRef.el, {
            scrollWheelZoom: false, attributionControl: false, center: [-7.8754, 110.4262], zoom: 10,
        });
        const petaDasar = pasangPetaDasar(L, this.peta, this.petaDasar);
        L.control.layers(petaDasar, null, { position: "topright" }).addTo(this.peta);
        L.control.scale({ imperial: false }).addTo(this.peta);
        // Lokasi penting membantu menentukan pos; tombol "Jadikan pos" diatur di perbarui()
        this.lapisanLokasi = new LapisanLokasi({
            L, peta: this.peta, orm: this.orm, bukaDetail: (lokasi) => this.bukaLokasi(lokasi.id),
        });
        this.lapisanLokasi.mulai();
        this.peta.pm.setLang("id");
        this.peta.on("pm:create", (ev) => this.tambahBentuk(ev));
        this.peta.on("pm:remove", (ev) => this.hapusBentuk(ev.layer));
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
        this.perbaruiPos();
        this.perbaruiBentuk();
        this.aturKontrol();
        if (this.lapisanLokasi) {
            this.lapisanLokasi.jadikanPos = this.draf ? (lokasi) => this.jadikanPos(lokasi) : null;
            // Lokasi penting dibatasi pada jarak dari pos, rute, dan area giat ini
            const titik = this.daftarPos.map((p) => p.titik);
            for (const b of this.daftarBentuk) {
                titik.push(...bacaKoordinat(b.koordinat));
            }
            this.lapisanLokasi.aturSekitar(titik);
        }
        // Paskan saat pertama tampil atau saat pos ditambah/dihapus, bukan saat sesuatu digeser
        const kunci = this.daftarPos.map((p) => p.id).join(",");
        if (kunci !== this.kunciPaskan) {
            this.kunciPaskan = kunci;
            this.paskan();
        }
    }

    perbaruiPos() {
        const L = window.L;
        const daftar = this.daftarPos;
        const ada = new Set(daftar.map((p) => p.id));
        for (const [id, lapis] of this.lapisanPos) {
            if (!ada.has(id)) {
                lapis.pin.remove();
                lapis.lingkaran.remove();
                this.lapisanPos.delete(id);
            }
        }
        for (const pos of daftar) {
            let lapis = this.lapisanPos.get(pos.id);
            if (!lapis) {
                // pmIgnore: pos tidak ikut alat gambar Geoman; titiknya digeser lewat pin sendiri
                lapis = {
                    lingkaran: L.circle(pos.titik, {
                        radius: pos.radius, color: WARNA, weight: 2, fillColor: WARNA, fillOpacity: 0.12,
                        interactive: false, pmIgnore: true,
                    }).addTo(this.peta),
                    pin: L.marker(pos.titik, {
                        icon: L.divIcon({ className: "taktikal-pin", iconSize: [18, 18], iconAnchor: [9, 9] }),
                        keyboard: false, pmIgnore: true,
                    }).addTo(this.peta),
                };
                const id = pos.id;
                lapis.pin.on("drag", () => lapis.lingkaran.setLatLng(lapis.pin.getLatLng()));
                lapis.pin.on("dragend", () => this.geserPos(id, lapis.pin.getLatLng()));
                this.lapisanPos.set(id, lapis);
            } else {
                lapis.pin.setLatLng(pos.titik);
                lapis.lingkaran.setLatLng(pos.titik);
                lapis.lingkaran.setRadius(pos.radius);
            }
            lapis.pin.unbindTooltip().bindTooltip(escape(pos.nama), { direction: "top", offset: [0, -10] });
            lapis.pin.dragging[this.bisaDigeser ? "enable" : "disable"]();
        }
    }

    perbaruiBentuk() {
        const L = window.L;
        const daftar = this.daftarBentuk;
        const ada = new Set(daftar.map((b) => b.id));
        for (const [id, lapis] of this.lapisanBentuk) {
            if (!ada.has(id)) {
                lapis.layer.remove();
                this.lapisanBentuk.delete(id);
            }
        }
        for (const bentuk of daftar) {
            const gambar = [bentuk.nama, bentuk.jenis, bentuk.warna, bentuk.koordinat].join("|");
            const lama = this.lapisanBentuk.get(bentuk.id);
            if (lama && lama.gambar === gambar) {
                continue;
            }
            lama?.layer.remove();
            const layer = buatLayerBentuk(L, bentuk);
            layer.taktikalBentukId = bentuk.id;
            layer.on("pm:edit", () => this.ubahBentuk(bentuk.id, layer));
            layer.addTo(this.peta);
            this.lapisanBentuk.set(bentuk.id, { layer, gambar });
        }
    }

    // Toolbar Geoman: gambar dan hapus hanya saat Draf; ubah garis selama titik bisa digeser
    aturKontrol() {
        const kunci = [this.draf, this.bisaDigeser].join();
        if (kunci === this.kunciKontrol) {
            return;
        }
        this.kunciKontrol = kunci;
        const pm = this.peta.pm;
        if (pm.globalEditModeEnabled()) {
            pm.disableGlobalEditMode();
        }
        if (pm.globalRemovalModeEnabled()) {
            pm.disableGlobalRemovalMode();
        }
        pm.disableDraw();
        if (pm.controlsVisible()) {
            pm.removeControls();
        }
        if (!this.bisaDigeser) {
            return;
        }
        pm.addControls({
            position: "topleft",
            drawMarker: false, drawCircleMarker: false, drawCircle: false, drawRectangle: false, drawText: false,
            cutPolygon: false, rotateMode: false, dragMode: false,
            drawPolyline: this.draf, drawPolygon: this.draf, removalMode: this.draf, editMode: true,
        });
    }

    paskan() {
        const L = window.L;
        const batas = L.latLngBounds([]);
        this.lapisanPos.forEach((l) => batas.extend(l.lingkaran.getBounds()));
        this.lapisanBentuk.forEach((l) => batas.extend(l.layer.getBounds()));
        if (batas.isValid()) {
            this.peta.fitBounds(batas, { padding: [30, 30], maxZoom: 17 });
        } else {
            this.peta.fitBounds(BATAS_DIY);
        }
    }

    // Semua layer digambar ulang dari data form, mis. setelah penyimpanan gagal
    gambarUlang() {
        this.lapisanPos.forEach((l) => {
            l.pin.remove();
            l.lingkaran.remove();
        });
        this.lapisanBentuk.forEach((l) => l.layer.remove());
        this.lapisanPos.clear();
        this.lapisanBentuk.clear();
        this.perbarui();
    }

    // ── Simpan ────────────────────────────────────────────────────────────
    /** Simpan form, jalankan perubahan ke server, lalu muat ulang form. */
    async jalankan(aksi, pesanBerhasil) {
        const record = this.props.record;
        try {
            if (!(await record.save())) {
                throw new Error("Lengkapi dan simpan data giat terlebih dahulu.");
            }
            await aksi();
            await record.load();
            if (pesanBerhasil) {
                this.notification.add(pesanBerhasil, { type: "success" });
            }
        } catch (galat) {
            const pesan = galat?.data?.message || galat?.message || "Perubahan peta gagal disimpan.";
            this.notification.add(pesan, { type: "danger" });
            this.gambarUlang();
        }
    }

    titikLayer(layer) {
        let titik = layer.getLatLngs();
        // Poligon berisi cincin; yang dipakai cincin luar
        while (Array.isArray(titik[0])) {
            titik = titik[0];
        }
        return titik.map((p) => [Number(p.lat.toFixed(6)), Number(p.lng.toFixed(6))]);
    }

    async geserPos(id, latlng) {
        const pos = this.daftarPos.find((p) => p.id === id);
        if (!pos || !this.bisaDigeser) {
            this.gambarUlang();
            return;
        }
        const titik = latlng.wrap();
        const nilai = { latitude: Number(titik.lat.toFixed(6)), longitude: Number(titik.lng.toFixed(6)) };
        if (this.props.record.data.state === "draft") {
            await pos.record.update(nilai);
            return;
        }
        await this.jalankan(
            () => this.orm.write("taktikal.pos", [pos.record.resId], nilai),
            "Titik " + pos.nama + " disimpan."
        );
    }

    // Detail lokasi penting dibuka di dialog agar form giat yang sedang disusun tidak tertinggal
    bukaLokasi(id) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "taktikal.lokasi",
            res_id: id,
            views: [[false, "form"]],
            target: "new",
        });
    }

    // Lokasi penting dijadikan pos giat; titik dan nama disalin, radius memakai bawaan pos
    async jadikanPos(lokasi) {
        if (!this.draf) {
            return;
        }
        await this.jalankan(() => this.orm.create("taktikal.pos", [{
            giat_id: this.props.record.resId,
            name: lokasi.nama,
            latitude: lokasi.latitude,
            longitude: lokasi.longitude,
        }]), "Pos " + lokasi.nama + " ditambahkan.");
    }

    async tambahBentuk(ev) {
        const jenis = ev.shape === "Polygon" ? "area" : "rute";
        const koordinat = JSON.stringify(this.titikLayer(ev.layer));
        ev.layer.remove();
        await this.jalankan(async () => {
            // Rute/area yang sudah ditambahkan di tab tetapi belum digambar diisi lebih dulu
            const kosong = this.bentukRecords.find((r) => r.resId && r.data.jenis === jenis && !r.data.koordinat);
            if (kosong) {
                await this.orm.write("taktikal.bentuk", [kosong.resId], { koordinat });
                return;
            }
            const nomor = this.bentukRecords.filter((r) => r.data.jenis === jenis).length + 1;
            await this.orm.create("taktikal.bentuk", [{
                giat_id: this.props.record.resId, jenis, koordinat, name: LABEL_BENTUK[jenis] + " " + nomor,
            }]);
        }, LABEL_BENTUK[jenis] + " ditambahkan.");
    }

    async ubahBentuk(id, layer) {
        const lapis = this.lapisanBentuk.get(id);
        if (!lapis || !this.bisaDigeser) {
            this.gambarUlang();
            return;
        }
        const koordinat = JSON.stringify(this.titikLayer(layer));
        // Layer sudah berada di posisi baru: jangan dibuat ulang saat form dimuat ulang
        const bentuk = this.daftarBentuk.find((b) => b.id === id);
        if (bentuk) {
            lapis.gambar = [bentuk.nama, bentuk.jenis, bentuk.warna, koordinat].join("|");
        }
        await this.jalankan(() => this.orm.write("taktikal.bentuk", [id], { koordinat }), "Rute/area disimpan.");
    }

    async hapusBentuk(layer) {
        const id = layer.taktikalBentukId;
        if (!id) {
            return;
        }
        this.lapisanBentuk.delete(id);
        await this.jalankan(() => this.orm.unlink("taktikal.bentuk", [id]), "Rute/area dihapus.");
    }
}

registry.category("view_widgets").add("taktikal_peta_giat", {
    component: TaktikalPetaGiat,
    fieldDependencies: [
        { name: "titik_bisa_digeser", type: "boolean" },
        { name: "state", type: "selection" },
    ],
});
