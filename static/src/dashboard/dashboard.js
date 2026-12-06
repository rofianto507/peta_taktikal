/** @odoo-module **/
// Dashboard pemantauan Peta Taktikal: filter, kartu angka, peta pos, rekap per satwil, dan daftar giat.
// Semua angka dan cakupan ditentukan server (models/dashboard.py).
// Leaflet hanya dimuat bila belum ada: global L milik modul lain tidak boleh tertimpa.
// Jangan menyarangkan template string: pemadat aset Odoo merusaknya.

import { Component, onMounted, onWillStart, onWillUnmount, useRef, useState } from "@odoo/owl";
import { loadCSS, loadJS } from "@web/core/assets";
import { useFileViewer } from "@web/core/file_viewer/file_viewer_hook";
import { deserializeDateTime, formatDateTime } from "@web/core/l10n/dates";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { escape } from "@web/core/utils/strings";
import { standardActionServiceProps } from "@web/webclient/actions/action_service";
import { GRAFIK, LABEL_STATUS, WARNA_STATUS } from "./dashboard_grafik";
import { buatLayerBentuk } from "@peta_taktikal/peta_giat/peta_giat";
import { LapisanLokasi } from "@peta_taktikal/lokasi_lapisan";
import { pasangPetaDasar } from "@peta_taktikal/peta_dasar";

const LEAFLET_JS = "/peta_taktikal/static/lib/leaflet/leaflet.js";
const LEAFLET_CSS = "/peta_taktikal/static/lib/leaflet/leaflet.css";
const ECHARTS_JS = "/peta_taktikal/static/lib/echarts/echarts.min.js";
const PUSAT_DIY = [-7.8754, 110.4262];
// Warna rute/area berasal dari isian pengguna: hanya kode heksa yang dipakai di atribut style
const WARNA_HEKS = /^#[0-9a-f]{6}$/i;

/** Warna teks yang terbaca di atas latar warna heksa: gelap untuk latar terang, putih untuk latar gelap. */
function warnaTeks(heks) {
    if (!WARNA_HEKS.test(heks || "")) {
        return "#fff";
    }
    const n = parseInt(heks.slice(1), 16);
    const terang = 0.299 * (n >> 16) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255);
    return terang > 165 ? "#1d2b39" : "#fff";
}
// Batas wilayah DIY: tampilan awal bila tidak ada pos
const BATAS_DIY = [[-8.21, 110.0], [-7.54, 110.85]];
const SEGAR_MS = 60000;
// Penanda markas per tingkat; markas atasan lebih besar dan berada di atas
const GAYA_MARKAS = {
    POLDA: { label: "Polda", warna: "#0b2545", ukuran: 34, urutan: 300 },
    POLRES: { label: "Polres", warna: "#1c4f8a", ukuran: 28, urutan: 200 },
    POLSEK: { label: "Polsek", warna: "#3a7bbf", ukuran: 22, urutan: 100 },
};
// Lapisan batas wilayah: urutan sama dengan urutan di kontrol layer
const GAYA_BATAS = {
    kabupaten: { label: "Batas Kabupaten/Kota", awalan: "", warna: "#5f3dc4", tebal: 2.5, putus: null },
    kecamatan: { label: "Batas Kecamatan", awalan: "Kec. ", warna: "#7048e8", tebal: 1.5, putus: "6 4" },
    desa: { label: "Batas Desa/Kelurahan", awalan: "", warna: "#9775fa", tebal: 1, putus: "2 3" },
};
const DOK_PER_HALAMAN = 20;
// Mode tampilan panel dokumentasi terakhir diingat browser
const KUNCI_MODE_DOK = "peta_taktikal.mode_dokumentasi";

function modeDokTersimpan() {
    try {
        return window.localStorage.getItem(KUNCI_MODE_DOK) === "tabel" ? "tabel" : "kanban";
    } catch {
        return "kanban";
    }
}

export class TaktikalDashboard extends Component {
    static template = "peta_taktikal.Dashboard";
    static props = { ...standardActionServiceProps };

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.penampil = useFileViewer();
        this.petaRef = useRef("peta");
        this.akarRef = useRef("akar");
        this.peta = null;
        this.lapisan = null;
        this.warna = WARNA_STATUS;
        this.labelStatus = LABEL_STATUS;
        this.daftarGrafik = GRAFIK;
        this.grafik = new Map();
        this.grafikTerisi = new Set();
        this.state = useState({
            pilihan: null,
            data: null,
            memuat: true,
            gagal: "",
            periode: "berlangsung",
            satwil_id: 0,
            giat_id: 0,
            // Isian awal rentang tanggal: 7 hari terakhir
            tanggal_dari: luxon.DateTime.local().minus({ days: 6 }).toISODate(),
            tanggal_sampai: luxon.DateTime.local().toISODate(),
            // Giat yang posnya ditampilkan di peta
            giat_aktif: 0,
            // Panel dokumentasi giat aktif: satu halaman data dan mode tampilan (kanban/tabel)
            dok: { giat_id: 0, halaman: 1, jumlah_halaman: 1, per_halaman: DOK_PER_HALAMAN, total: 0, data: [],
                   memuat: false, gagal: "", mode: modeDokTersimpan() },
        });

        onWillStart(async () => {
            if (!window.L) {
                await loadCSS(LEAFLET_CSS);
                await loadJS(LEAFLET_JS);
            }
            // ECharts juga dipakai modul lain: dimuat hanya bila belum ada
            if (!window.echarts) {
                await loadJS(ECHARTS_JS);
            }
            this.state.pilihan = await this.orm.call("taktikal.dashboard", "pilihan", []);
        });
        onMounted(() => {
            this.buatPeta();
            this.buatGrafik();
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
            this.lapisanLokasi?.hentikan();
            if (this.peta) {
                this.peta.remove();
                this.peta = null;
            }
            this.bongkarGrafik();
        });
    }

    // ── Kartu KPI: judul, angka, rincian (struktur sama dengan dashboard Jogja Guyub) ──
    hitungStatus(pos) {
        const status = { belum: 0, sebagian: 0, lengkap: 0 };
        for (const p of pos) {
            status[p.status] += 1;
        }
        return status;
    }

    get posAktif() {
        return this.state.data ? this.state.data.pos.filter((p) => p.giat_id === this.state.giat_aktif) : [];
    }

    get bentukAktif() {
        return this.state.data ? (this.state.data.bentuk || []).filter((b) => b.giat_id === this.state.giat_aktif) : [];
    }

    // ── Dokumentasi giat aktif (berhalaman, diambil terpisah dari data dashboard) ──
    get dokumentasiAktif() {
        return this.state.dok.data;
    }

    // Foto kecil terbaru per pos untuk popup peta
    dokumentasiPos(posId) {
        return this.state.data ? (this.state.data.dokumentasi_pos || []).filter((d) => d.pos_id === posId) : [];
    }

    // Halaman pertama bila giat aktif berganti; bila tidak, halaman yang sedang dilihat dimuat ulang
    async muatDokumentasi(halaman = this.state.dok.halaman) {
        const giatId = this.state.giat_aktif;
        const nomor = (this.urutanDok = (this.urutanDok || 0) + 1);
        if (!giatId) {
            Object.assign(this.state.dok, { giat_id: 0, halaman: 1, jumlah_halaman: 1, total: 0, data: [] });
            return;
        }
        if (giatId !== this.state.dok.giat_id) {
            halaman = 1;
        }
        this.state.dok.memuat = true;
        try {
            const hasil = await this.orm.call("taktikal.dashboard", "dokumentasi", [giatId], {
                halaman, per_halaman: DOK_PER_HALAMAN,
            });
            if (nomor === this.urutanDok) {
                Object.assign(this.state.dok, hasil, { giat_id: giatId, gagal: "" });
            }
        } catch (galat) {
            if (nomor === this.urutanDok) {
                this.state.dok.gagal = (galat.data && galat.data.message) || "Dokumentasi gagal dimuat.";
            }
        } finally {
            if (nomor === this.urutanDok) {
                this.state.dok.memuat = false;
            }
        }
    }

    gantiHalamanDok(langkah) {
        const tujuan = this.state.dok.halaman + langkah;
        if (tujuan >= 1 && tujuan <= this.state.dok.jumlah_halaman) {
            this.muatDokumentasi(tujuan);
        }
    }

    gantiModeDok(mode) {
        this.state.dok.mode = mode;
        try {
            window.localStorage.setItem(KUNCI_MODE_DOK, mode);
        } catch {
            // Penyimpanan browser diblokir: pilihan hanya berlaku sampai halaman ditutup
        }
    }

    // "Menampilkan 1–20 dari 1.418 data"
    get rentangDok() {
        const d = this.state.dok;
        const awal = (d.halaman - 1) * d.per_halaman + 1;
        return { awal, akhir: awal + d.data.length - 1, total: d.total.toLocaleString("id-ID") };
    }

    labelSumber(d) {
        return d.sumber === "ponsel" ? "Ponsel" : "Admin";
    }

    jadwalDok(d) {
        return d.waktu ? deserializeDateTime(d.waktu).setLocale("id").toFormat("d LLL HH.mm") : "";
    }

    // Keterangan satu dokumentasi untuk judul penampil: pos, waktu, pengunggah, catatan
    keteranganDok(d) {
        return [d.pos, this.jadwalDok(d), d.pengunggah, d.catatan].filter(Boolean).join(" · ");
    }

    // Penampil foto/video bawaan Odoo, bisa digeser ke dokumentasi lain dari giat yang sama
    bukaDokumentasi(dokId, daftar = this.dokumentasiAktif) {
        const berkas = daftar.map((d) => ({
            id: d.id,
            name: this.keteranganDok(d) || (d.jenis === "video" ? "Video" : "Foto"),
            isImage: d.jenis === "foto",
            isVideo: d.jenis === "video",
            isViewable: true,
            mimetype: d.mimetype,
            defaultSource: d.url,
            downloadUrl: d.unduh,
        }));
        const pilihan = berkas.find((b) => b.id === dokId);
        if (pilihan) {
            this.penampil.open(pilihan, berkas);
        }
    }

    get statusGiatAktif() {
        return this.hitungStatus(this.posAktif);
    }

    get giatAktif() {
        return this.state.data ? this.state.data.giat.find((g) => g.id === this.state.giat_aktif) : null;
    }

    // Kartu giat di samping peta: data giat ditambah jumlah pos per status
    get kartuGiat() {
        const d = this.state.data;
        return d.giat.map((g) => ({ ...g, status: this.hitungStatus(d.pos.filter((p) => p.giat_id === g.id)) }));
    }

    // Keterangan filter pada daftar giat yang kosong
    get labelPeriode() {
        if (this.state.periode === "rentang") {
            const tgl = (t) => luxon.DateTime.fromISO(t).setLocale("id").toFormat("d LLL yyyy");
            return tgl(this.state.tanggal_dari) + " – " + tgl(this.state.tanggal_sampai);
        }
        const p = (this.state.pilihan?.periode || []).find((x) => x[0] === this.state.periode);
        return p ? p[1] : "";
    }

    get labelSatwil() {
        const p = this.state.pilihan;
        const satwil = this.state.satwil_id && (p?.satwil || []).find((s) => s.id === this.state.satwil_id);
        return satwil ? satwil.nama : p?.cakupan || "Semua satwil";
    }

    aktifkanGiat(giatId) {
        if (giatId === this.state.giat_aktif) {
            return;
        }
        this.state.giat_aktif = giatId;
        this.gambarPeta(true);
        this.gambarGrafik();
        this.muatDokumentasi(1);
    }

    // Data grafik untuk giat aktif saja: tren giat itu dan pos-posnya
    get dataGrafik() {
        const tren = this.state.data.tren;
        const rinci = tren.per_giat[String(this.state.giat_aktif)] || { checkin: [], hadir: [] };
        return {
            tren: { satuan: tren.satuan, label: tren.label, checkin: rinci.checkin, hadir: rinci.hadir },
            pos: this.posAktif,
        };
    }

    // Tabel personel belum hadir pada giat aktif, berurutan per pos
    get belumHadirAktif() {
        const baris = [];
        for (const p of this.posAktif) {
            for (const a of p.belum_hadir) {
                baris.push({ kunci: p.id + "-" + a.nrp, nama: a.nama, nrp: a.nrp, pos: p.nama });
            }
        }
        return baris;
    }

    // Giat aktif tetap bila masih ada; bila tidak, pilih giat berlangsung pertama atau giat pertama
    pastikanGiatAktif(data) {
        if (data.giat.some((g) => g.id === this.state.giat_aktif)) {
            return false;
        }
        const pilihan = data.giat.find((g) => g.tahap_kode === "berlangsung") || data.giat[0];
        this.state.giat_aktif = pilihan ? pilihan.id : 0;
        return true;
    }

    get kartu() {
        const d = this.state.data;
        const k = d.kartu;
        const status = this.hitungStatus(d.pos);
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
            const rentang = this.state.periode === "rentang";
            const data = await this.orm.call("taktikal.dashboard", "data", [], {
                periode: this.state.periode,
                satwil_id: Number(this.state.satwil_id) || false,
                giat_id: Number(this.state.giat_id) || false,
                dari: rentang ? this.state.tanggal_dari : false,
                sampai: rentang ? this.state.tanggal_sampai : false,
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
            // Peta dipaskan ulang bila giat aktif berganti karena giat sebelumnya tidak lagi termasuk filter
            const gantiAktif = this.pastikanGiatAktif(data);
            this.gambarPeta(paskan || gantiAktif);
            this.gambarGrafik();
            this.muatDokumentasi();
        } catch (galat) {
            if (nomor === this.urutan) {
                this.state.gagal = (galat.data && galat.data.message) || "Data dashboard gagal dimuat.";
                this.petaRef.el.classList.add("taktikal-siap");
            }
        } finally {
            if (nomor === this.urutan) {
                this.state.memuat = false;
            }
        }
    }

    ubahFilter(nama, nilai) {
        // Nilai dari <select> berupa teks; id satwil dan giat diubah ke angka (0 = semua)
        const teks = nama === "periode" || nama.startsWith("tanggal_");
        this.state[nama] = teks ? nilai : parseInt(nilai, 10) || 0;
        if (nama !== "giat_id") {
            this.state.giat_id = 0;
        }
        // Rentang tanggal baru dimuat setelah kedua tanggal terisi dan urutannya benar
        const s = this.state;
        if (s.periode === "rentang" && !(s.tanggal_dari && s.tanggal_sampai && s.tanggal_dari <= s.tanggal_sampai)) {
            return;
        }
        this.muat(true);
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

    cetakGiat(giatId) {
        this.action.doAction("peta_taktikal.action_laporan_giat", {
            additionalContext: { active_id: giatId, active_ids: [giatId], active_model: "taktikal.giat" },
        });
    }

    waktu(utc) {
        return utc ? formatDateTime(deserializeDateTime(utc)) : "";
    }

    // Jadwal ringkas: "5 Des 09.30 – 14.30", atau dengan tanggal di kedua sisi bila beda hari
    jadwal(g) {
        const mulai = deserializeDateTime(g.mulai);
        const selesai = deserializeDateTime(g.selesai);
        const tanggal = (t) => t.toFormat("d LLL");
        const jam = (t) => t.toFormat("HH.mm");
        if (mulai.hasSame(selesai, "day")) {
            return tanggal(mulai) + " " + jam(mulai) + " – " + jam(selesai);
        }
        return tanggal(mulai) + " " + jam(mulai) + " – " + tanggal(selesai) + " " + jam(selesai);
    }

    // ── Grafik ───────────────────────────────────────────────────────────
    buatGrafik() {
        // Grafik mengikuti ukuran wadahnya; wadah memakai contain: size agar tidak membesar sendiri
        this.pengamatGrafik = new ResizeObserver((daftar) => {
            for (const satu of daftar) {
                const grafik = this.grafik.get(satu.target.dataset.grafik);
                if (grafik) {
                    grafik.resize();
                }
            }
        });
        for (const el of this.akarRef.el.querySelectorAll("[data-grafik]")) {
            this.grafik.set(el.dataset.grafik, window.echarts.init(el));
            this.pengamatGrafik.observe(el);
        }
    }

    gambarGrafik() {
        for (const satu of this.daftarGrafik) {
            const grafik = this.grafik.get(satu.kode);
            if (!grafik) {
                continue;
            }
            const data = this.dataGrafik;
            if (satu.kosong(data)) {
                grafik.clear();
                this.grafikTerisi.delete(satu.kode);
            } else {
                grafik.setOption(satu.opsi(data), this.grafikTerisi.has(satu.kode)
                    ? { replaceMerge: ["series"] } : { notMerge: true });
                this.grafikTerisi.add(satu.kode);
            }
        }
    }

    bongkarGrafik() {
        if (this.pengamatGrafik) {
            this.pengamatGrafik.disconnect();
        }
        for (const grafik of this.grafik.values()) {
            grafik.dispose();
        }
        this.grafik.clear();
        this.grafikTerisi.clear();
    }

    grafikKosong(satu) {
        return Boolean(this.state.data) && satu.kosong(this.dataGrafik);
    }

    judulGrafik(satu) {
        return this.state.data ? satu.judul(this.dataGrafik) : "";
    }

    // ── Peta ─────────────────────────────────────────────────────────────
    buatPeta() {
        const L = window.L;
        this.peta = L.map(this.petaRef.el, { scrollWheelZoom: false, attributionControl: false });
        const petaDasar = pasangPetaDasar(L, this.peta, this.state.pilihan?.peta_dasar);
        this.peta.setView(PUSAT_DIY, 10);
        L.control.scale({ imperial: false, position: "bottomleft" }).addTo(this.peta);
        // Rute/area di pane sendiri di bawah pane pos (overlayPane, z-index 400), agar pos tidak
        // tertutup walaupun layer rute/area dinyalakan ulang lewat kontrol layer
        this.peta.createPane("taktikalBentuk").style.zIndex = 350;
        // Batas wilayah paling bawah, di bawah rute/area dan pos
        this.peta.createPane("taktikalBatas").style.zIndex = 300;
        // Satu kelompok per jenis agar bisa ditampilkan/disembunyikan lewat kontrol layer;
        // kelompok tidak dibuat ulang sehingga pilihan tetap bertahan saat data diperbarui
        this.lapisan = {
            pos: L.layerGroup().addTo(this.peta),
            rute: L.layerGroup().addTo(this.peta),
            area: L.layerGroup().addTo(this.peta),
        };
        // Batas wilayah mati di awal; datanya baru diambil saat lapisan pertama kali dinyalakan
        this.lapisanBatas = {};
        const daftarBatas = {};
        for (const [tingkat, gaya] of Object.entries(GAYA_BATAS)) {
            this.lapisanBatas[tingkat] = L.layerGroup();
            daftarBatas[gaya.label] = this.lapisanBatas[tingkat];
        }
        // Markas satwil: data tetap, diambil sekali saat dashboard dibuka
        this.lapisanMarkas = L.layerGroup().addTo(this.peta);
        this.muatMarkas();
        L.control.layers(petaDasar, {
            "Titik Pos": this.lapisan.pos,
            "Rute": this.lapisan.rute,
            "Area": this.lapisan.area,
            "Markas Satwil": this.lapisanMarkas,
            ...daftarBatas,
        }, { position: "topright", collapsed: false }).addTo(this.peta);
        // Lokasi penting: mati di awal, diambil per area saat dinyalakan
        this.lapisanLokasi = new LapisanLokasi({
            L, peta: this.peta, orm: this.orm, posisi: "bottomleft", bukaDetail: (lokasi) => this.bukaLokasi(lokasi.id),
        });
        this.lapisanLokasi.mulai();
        this.peta.on("overlayadd", (ev) => {
            const tingkat = Object.keys(this.lapisanBatas).find((t) => this.lapisanBatas[t] === ev.layer);
            if (tingkat) {
                this.muatBatas(tingkat);
            }
        });
        this.pengamat = new ResizeObserver(() => {
            if (this.peta) {
                this.peta.invalidateSize();
            }
        });
        this.pengamat.observe(this.petaRef.el);
    }

    async muatMarkas() {
        let data;
        try {
            data = await this.orm.call("taktikal.dashboard", "markas", []);
        } catch {
            this.notification.add("Markas satwil gagal dimuat.", { type: "danger" });
            return;
        }
        if (!this.peta) {
            return;
        }
        const L = window.L;
        for (const m of data) {
            const gaya = GAYA_MARKAS[m.tingkat] || GAYA_MARKAS.POLSEK;
            const ikon = L.divIcon({
                className: "taktikal-markas",
                html: '<span style="--taktikal-warna: ' + gaya.warna + "; --taktikal-ukuran: " + gaya.ukuran
                    + 'px"><i class="fa fa-shield"></i></span>',
                iconSize: [gaya.ukuran, gaya.ukuran],
                iconAnchor: [gaya.ukuran / 2, gaya.ukuran / 2],
                popupAnchor: [0, -gaya.ukuran / 2],
            });
            L.marker([m.latitude, m.longitude], { icon: ikon, title: m.nama, zIndexOffset: gaya.urutan })
                .bindPopup(this.isiPopupMarkas(m, gaya), {
                    className: "taktikal-popup-bungkus", minWidth: 290, maxWidth: 290,
                })
                .on("popupopen", (ev) => {
                    const tombol = ev.popup.getElement()?.querySelector("[data-buka-satwil]");
                    if (tombol) {
                        tombol.onclick = () => this.bukaSatwil(m.id);
                    }
                })
                .addTo(this.lapisanMarkas);
        }
    }

    bukaLokasi(lokasiId) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "taktikal.lokasi",
            res_id: lokasiId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    bukaSatwil(satwilId) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "taktikal.satwil",
            res_id: satwilId,
            views: [[false, "form"]],
            target: "current",
        });
    }

    // Isi popup markas: identitas, pimpinan, kontak, dan angka personel/giat (termasuk jajaran)
    isiPopupMarkas(m, gaya) {
        const baris = [
            '<div class="taktikal-popup" style="--taktikal-warna: ' + gaya.warna + '">',
            '<div class="taktikal-popup-kepala taktikal-markas-kepala">',
        ];
        if (m.foto) {
            baris.push('<img class="taktikal-markas-foto" src="' + escape(m.foto) + '" alt=""/>');
        }
        baris.push(
            "<div>",
            '<span class="taktikal-popup-status"><i></i>' + escape(gaya.label) + "</span>",
            '<div class="taktikal-popup-judul">' + escape(m.nama) + "</div>",
            m.alamat ? '<div class="taktikal-popup-tugas">' + escape(m.alamat) + "</div>" : "",
            "</div>",
            "</div>",
            '<div class="taktikal-popup-isi">',
            '<div class="taktikal-popup-angka">',
            "<div><b>" + m.personel + "</b><small>Personel</small></div>",
            "<div><b>" + m.giat + "</b><small>Giat</small></div>",
            "<div><b>" + m.giat_berlangsung + "</b><small>Berlangsung</small></div>",
            "</div>"
        );
        for (const p of [m.kepala, m.wakil]) {
            baris.push('<div class="taktikal-popup-baris"><i class="fa fa-user"></i>' + escape(p.sebutan)
                + " <b>" + (p.nama ? escape(p.nama) : "–") + "</b></div>");
        }
        if (m.telepon) {
            baris.push('<div class="taktikal-popup-baris"><i class="fa fa-phone"></i>Telepon <b>'
                + escape(m.telepon) + "</b></div>");
        }
        if (m.hotline) {
            baris.push('<div class="taktikal-popup-baris"><i class="fa fa-whatsapp"></i>Hotline <b>'
                + escape(m.hotline) + "</b></div>");
        }
        baris.push(
            "</div>",
            '<div class="taktikal-popup-kaki"><span></span>',
            '<button type="button" data-buka-satwil="1">Buka profil <i class="fa fa-angle-right"></i></button></div>',
            "</div>"
        );
        return baris.join("");
    }

    /** Isi lapisan batas wilayah satu tingkat; hanya sekali, data tidak berubah selama dashboard dibuka. */
    async muatBatas(tingkat) {
        const kelompok = this.lapisanBatas[tingkat];
        if (kelompok.sudahDimuat || kelompok.sedangDimuat) {
            return;
        }
        kelompok.sedangDimuat = true;
        let data;
        try {
            data = await this.orm.call("taktikal.dashboard", "batas_wilayah", [tingkat]);
        } catch {
            kelompok.sedangDimuat = false;
            this.notification.add("Batas wilayah gagal dimuat.", { type: "danger" });
            return;
        }
        kelompok.sedangDimuat = false;
        if (!this.peta) {
            return;
        }
        kelompok.sudahDimuat = true;
        const L = window.L;
        const gaya = GAYA_BATAS[tingkat];
        const dasar = { pane: "taktikalBatas", color: gaya.warna, weight: gaya.tebal, dashArray: gaya.putus,
                        fillColor: gaya.warna, fillOpacity: 0.03 };
        for (const w of data) {
            const bentuk = L.geoJSON(w.geometri, { style: dasar, pane: "taktikalBatas" });
            const label = "<strong>" + escape(gaya.awalan + w.nama) + "</strong>" +
                (w.induk ? "<br/><small>" + escape(w.induk) + "</small>" : "");
            bentuk.bindTooltip(label, { sticky: true, className: "taktikal-batas-label" });
            bentuk.on("mouseover", () => bentuk.setStyle({ weight: gaya.tebal + 1.5, fillOpacity: 0.12 }));
            bentuk.on("mouseout", () => bentuk.setStyle({ weight: gaya.tebal, fillOpacity: 0.03 }));
            bentuk.addTo(kelompok);
        }
    }

    // Isi popup pos: kepala berwarna status, angka kehadiran, check-in terakhir, personel belum hadir.
    // Semua teks dari data di-escape karena popup Leaflet berupa HTML.
    isiPopup(p) {
        const warna = WARNA_STATUS[p.status];
        const persen = p.anggota ? Math.round((100 * p.hadir) / p.anggota) : 0;
        const baris = [
            '<div class="taktikal-popup" style="--taktikal-warna: ' + warna + '">',
            '<div class="taktikal-popup-kepala">',
            '<span class="taktikal-popup-status"><i></i>' + escape(LABEL_STATUS[p.status]) + "</span>",
            '<div class="taktikal-popup-judul">' + escape(p.nama) + "</div>",
        ];
        if (p.tugas) {
            baris.push('<div class="taktikal-popup-tugas">' + escape(p.tugas) + "</div>");
        }
        baris.push(
            "</div>",
            '<div class="taktikal-popup-isi">',
            '<div class="taktikal-popup-angka">',
            "<div><b>" + p.hadir + "</b><small>Hadir</small></div>",
            "<div><b>" + p.anggota + "</b><small>Personel</small></div>",
            "<div><b>" + persen + "%</b><small>Kehadiran</small></div>",
            "</div>",
            '<div class="taktikal-popup-batang"><i style="width: ' + persen + '%"></i></div>'
        );
        if (p.checkin_terakhir) {
            const waktu = deserializeDateTime(p.checkin_terakhir).setLocale("id");
            baris.push('<div class="taktikal-popup-baris"><i class="fa fa-clock-o"></i>Check-in terakhir <b>'
                + escape(waktu.toFormat("HH.mm")) + "</b><span>" + escape(waktu.toRelative() || "") + "</span></div>");
        } else {
            baris.push('<div class="taktikal-popup-baris"><i class="fa fa-clock-o"></i>Belum ada check-in</div>');
        }
        baris.push('<div class="taktikal-popup-baris"><i class="fa fa-bullseye"></i>Radius check-in <b>'
            + p.radius_m + " m</b></div>");
        if (p.dokumentasi) {
            // Beberapa dokumentasi terbaru pos ini; diklik untuk dibuka di penampil
            const dok = this.dokumentasiPos(p.id).slice(0, 4);
            baris.push('<div class="taktikal-popup-label">Dokumentasi <span>' + p.dokumentasi + "</span></div>",
                '<div class="taktikal-popup-dok">');
            for (const d of dok) {
                baris.push('<button type="button" data-dok="' + d.id + '" title="' + escape(this.keteranganDok(d)) + '">'
                    + (d.jenis === "foto" ? '<img src="' + escape(d.pratinjau) + '" alt="" loading="lazy"/>'
                        : '<i class="fa fa-play-circle"></i>') + "</button>");
            }
            baris.push("</div>");
        }
        if (p.belum_hadir.length) {
            baris.push('<div class="taktikal-popup-label">Belum hadir <span>' + p.belum_hadir.length + "</span></div>",
                '<ul class="taktikal-popup-personel">');
            for (const a of p.belum_hadir) {
                const inisial = a.nama.split(" ").filter(Boolean).slice(-2).map((k) => k[0]).join("").toUpperCase();
                baris.push("<li><span class=\"taktikal-popup-inisial\">" + escape(inisial) + "</span><div><b>"
                    + escape(a.nama) + "</b><small>NRP " + escape(a.nrp) + "</small></div></li>");
            }
            baris.push("</ul>");
        } else if (p.anggota) {
            baris.push('<div class="taktikal-popup-lengkap"><i class="fa fa-check-circle"></i>Semua personel sudah hadir</div>');
        }
        baris.push(
            "</div>",
            '<div class="taktikal-popup-kaki"><span>' + escape(p.giat) + "</span>",
            '<button type="button" data-buka-giat="1">Buka giat <i class="fa fa-angle-right"></i></button></div>',
            "</div>"
        );
        return baris.join("");
    }

    // Isi popup rute/area: kepala berwarna sesuai rute/area, ukuran hasil hitungan server
    isiPopupBentuk(b) {
        const warna = WARNA_HEKS.test(b.warna || "") ? b.warna : "#12355b";
        const giat = this.state.data.giat.find((g) => g.id === b.giat_id);
        const angka = b.jenis === "area"
            ? [[b.luas, "Luas"], [b.panjang, "Keliling"], [b.titik.length, "Titik"]]
            : [[b.panjang, "Panjang"], [b.titik.length, "Titik"]];
        const baris = [
            '<div class="taktikal-popup" style="--taktikal-warna: ' + warna + "; --taktikal-teks: " + warnaTeks(warna) + '">',
            '<div class="taktikal-popup-kepala">',
            '<span class="taktikal-popup-status"><i></i>' + (b.jenis === "area" ? "Area Pengamanan" : "Rute") + "</span>",
            '<div class="taktikal-popup-judul">' + escape(b.nama) + "</div>",
            "</div>",
            '<div class="taktikal-popup-isi">',
            '<div class="taktikal-popup-angka" style="grid-template-columns: repeat(' + angka.length + ', 1fr)">',
            ...angka.map(([nilai, label]) => "<div><b>" + escape(String(nilai)) + "</b><small>" + label + "</small></div>"),
            "</div>",
        ];
        if (b.keterangan) {
            baris.push('<div class="taktikal-popup-catatan">' + escape(b.keterangan) + "</div>");
        }
        baris.push(
            "</div>",
            '<div class="taktikal-popup-kaki"><span>' + escape(giat ? giat.nama : "") + "</span>",
            '<button type="button" data-buka-giat="1">Buka giat <i class="fa fa-angle-right"></i></button></div>',
            "</div>"
        );
        return baris.join("");
    }

    gambarPeta(paskan) {
        if (!this.peta) {
            return;
        }
        const L = window.L;
        // Popup yang sedang dibaca dibuka lagi setelah pembaruan otomatis
        const popupTerbuka = this.popupPos;
        Object.values(this.lapisan).forEach((kelompok) => kelompok.clearLayers());
        this.popupPos = null;
        const batas = [];
        let bukaLagi = null;
        // Rute dan area giat aktif digambar lebih dulu agar pos tetap di atasnya
        for (const b of this.bentukAktif) {
            const terang = warnaTeks(b.warna) !== "#fff";
            const layer = buatLayerBentuk(L, b, { pmIgnore: true, pane: "taktikalBentuk" })
                .bindPopup(this.isiPopupBentuk(b), {
                    className: "taktikal-popup-bungkus" + (terang ? " taktikal-popup-terang" : ""),
                    minWidth: 290, maxWidth: 290,
                })
                .on("popupopen", (ev) => {
                    const tombol = ev.popup.getElement()?.querySelector("[data-buka-giat]");
                    if (tombol) {
                        tombol.onclick = () => this.bukaGiat(b.giat_id);
                    }
                })
                .addTo(this.lapisan[b.jenis === "area" ? "area" : "rute"]);
            const kotak = layer.getBounds();
            batas.push(kotak.getSouthWest(), kotak.getNorthEast());
        }
        // Hanya pos milik giat yang sedang dipilih di daftar giat
        for (const p of this.posAktif) {
            if (!p.latitude && !p.longitude) {
                continue;
            }
            const warna = WARNA_STATUS[p.status];
            const titik = [p.latitude, p.longitude];
            L.circle(titik, { radius: p.radius_m, color: warna, weight: 2, fillOpacity: 0.15, interactive: false })
                .addTo(this.lapisan.pos);
            // Titik tetap terlihat walaupun peta diperkecil sampai lingkaran radius tidak tampak
            const penanda = L.circleMarker(titik, { radius: 8, color: "#fff", weight: 2, fillColor: warna, fillOpacity: 1 })
                .bindTooltip(escape(p.nama) + " · " + p.hadir + "/" + p.anggota, { direction: "top", offset: [0, -8] })
                .bindPopup(this.isiPopup(p), { className: "taktikal-popup-bungkus", minWidth: 290, maxWidth: 290 })
                .on("popupopen", (ev) => {
                    this.popupPos = p.id;
                    const elemen = ev.popup.getElement();
                    const tombol = elemen?.querySelector("[data-buka-giat]");
                    if (tombol) {
                        tombol.onclick = () => this.bukaGiat(p.giat_id);
                    }
                    for (const dok of elemen?.querySelectorAll("[data-dok]") || []) {
                        dok.onclick = () => this.bukaDokumentasi(Number(dok.dataset.dok), this.dokumentasiPos(p.id));
                    }
                })
                .on("popupclose", () => { if (this.popupPos === p.id) { this.popupPos = null; } })
                .addTo(this.lapisan.pos);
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
                this.peta.fitBounds(BATAS_DIY);
            }
        }
        // Lokasi penting dibatasi pada jarak dari pos, rute, dan area giat yang dipilih
        if (this.lapisanLokasi) {
            const acuan = this.posAktif.filter((p) => p.latitude && p.longitude).map((p) => [p.latitude, p.longitude]);
            for (const b of this.bentukAktif) {
                acuan.push(...(b.titik || []));
            }
            this.lapisanLokasi.aturSekitar(acuan);
        }
        // Peta ditampilkan setelah posisinya tepat, agar tidak terlihat melompat
        this.petaRef.el.classList.add("taktikal-siap");
    }
}

registry.category("actions").add("taktikal_dashboard", TaktikalDashboard);
