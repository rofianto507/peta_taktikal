/** @odoo-module **/
// Lapisan "Lokasi Penting" bersama untuk peta form giat dan dashboard.
// Titik diambil per area peta yang terlihat, dikelompokkan (cluster) saat berdekatan, dan bisa disaring per kategori.
// Leaflet.markercluster hanya dimuat bila belum ada. Jangan menyarangkan template string: pemadat aset Odoo merusaknya.

import { loadCSS, loadJS } from "@web/core/assets";

const CLUSTER_JS = "/peta_taktikal/static/lib/markercluster/leaflet.markercluster.js";
const CLUSTER_CSS = "/peta_taktikal/static/lib/markercluster/MarkerCluster.css";
const JEDA_MS = 350;
const POLA_WARNA = /^#[0-9a-fA-F]{6}$/;
const POLA_IKON = /^fa-[a-z-]+$/;
const BATAS_TEMBOLOK = 4000;
// Kategori yang dicentang diingat di browser, seperti pilihan peta dasar; awalnya tidak ada yang dicentang
const KUNCI_KATEGORI = "peta_taktikal.lokasi_kategori_tampil";
// Jarak dari giat (meter); 0 = semua lokasi di area peta. Pilihan terakhir diingat di browser.
const KUNCI_JARAK = "peta_taktikal.lokasi_jarak";
const PILIHAN_JARAK = [[500, "500 m"], [1000, "1 km"], [2000, "2 km"], [5000, "5 km"], [0, "Semua"]];
const JARAK_AWAL = 1000;
const BATAS_TITIK_ACUAN = 300;

function bacaJarak() {
    try {
        const nilai = Number(window.localStorage.getItem(KUNCI_JARAK));
        if (window.localStorage.getItem(KUNCI_JARAK) !== null && PILIHAN_JARAK.some((p) => p[0] === nilai)) {
            return nilai;
        }
    } catch {
        // Penyimpanan browser bisa diblokir; pakai jarak awal
    }
    return JARAK_AWAL;
}

function bacaTampil() {
    try {
        const daftar = JSON.parse(window.localStorage.getItem(KUNCI_KATEGORI) || "[]");
        return new Set(Array.isArray(daftar) ? daftar.filter(Number.isInteger) : []);
    } catch {
        return new Set();
    }
}

const GESER = new Map(); // "kelas|ukuran" -> [dx, dy] dalam px
const KARAKTER = new Map(); // kelas ikon -> karakter glyph

function karakterIkon(kelas) {
    if (!KARAKTER.has(kelas)) {
        const probe = document.createElement("i");
        probe.className = "fa " + kelas;
        probe.style.cssText = "position:absolute;visibility:hidden";
        document.body.append(probe);
        KARAKTER.set(kelas, getComputedStyle(probe, "::before").content.replace(/["']/g, ""));
        probe.remove();
    }
    return KARAKTER.get(kelas);
}

// Selisih antara pusat kotak ikon (line-height 1) dan pusat bagian glyph yang tergambar
function hitungGeser(kelas, ukuran) {
    const kunci = kelas + "|" + ukuran;
    if (GESER.has(kunci)) {
        return GESER.get(kunci);
    }
    let hasil = [0, 0];
    const karakter = karakterIkon(kelas);
    if (karakter && karakter !== "none") {
        const skala = 8;
        const px = ukuran * skala;
        const kanvas = document.createElement("canvas");
        kanvas.width = kanvas.height = Math.ceil(px * 3);
        const ctx = kanvas.getContext("2d", { willReadFrequently: true });
        ctx.font = px + "px FontAwesome";
        ctx.textBaseline = "alphabetic";
        ctx.fillText(karakter, px, px * 2);
        const m = ctx.measureText(karakter);
        const data = ctx.getImageData(0, 0, kanvas.width, kanvas.height).data;
        let x1 = kanvas.width, x2 = -1, y1 = kanvas.height, y2 = -1;
        for (let y = 0; y < kanvas.height; y++) {
            for (let x = 0; x < kanvas.width; x++) {
                if (data[(y * kanvas.width + x) * 4 + 3] > 40) {
                    x1 = Math.min(x1, x);
                    x2 = Math.max(x2, x);
                    y1 = Math.min(y1, y);
                    y2 = Math.max(y2, y);
                }
            }
        }
        if (x2 >= 0 && m.fontBoundingBoxAscent) {
            const naik = m.fontBoundingBoxAscent / skala;
            const turun = m.fontBoundingBoxDescent / skala;
            const garisDasar = (ukuran - (naik + turun)) / 2 + naik; // dari tepi atas kotak ikon
            const inkX = ((x1 + x2 + 1) / 2 - px) / skala;
            const inkY = garisDasar + ((y1 + y2 + 1) / 2 - px * 2) / skala;
            hasil = [m.width / skala / 2 - inkX, ukuran / 2 - inkY];
        }
    }
    GESER.set(kunci, hasil);
    return hasil;
}

/**
 * Geser ikon Font Awesome (elemen i, line-height 1, diposisikan mutlak di tengah lingkaran) sehingga
 * bagian glyph yang tergambar tepat di tengah; bentuk glyph tiap ikon berbeda-beda.
 */
export function pusatkanIkon(ikon, ukuran) {
    const kelas = [...ikon.classList].find((k) => k.startsWith("fa-"));
    if (!kelas) {
        return;
    }
    document.fonts.load(ukuran + "px FontAwesome").then(() => {
        const [dx, dy] = hitungGeser(kelas, ukuran);
        ikon.style.transform = "translate(calc(-50% + " + dx.toFixed(2) + "px), calc(-50% + " + dy.toFixed(2) + "px))";
    });
}

function elemen(tag, kelas, teks) {
    const el = document.createElement(tag);
    if (kelas) {
        el.className = kelas;
    }
    if (teks !== undefined) {
        el.textContent = teks;
    }
    return el;
}

export class LapisanLokasi {
    /**
     * @param {object} opsi
     *   L, peta, orm: Leaflet, peta, dan layanan orm
     *   posisi: sudut peta untuk panel kategori (bawaan kanan bawah)
     *   bukaDetail(lokasi): bila diberikan, popup memuat tombol "Buka detail"
     *   jadikanPos(lokasi): bila diberikan, popup memuat tombol "Jadikan pos"
     */
    constructor({ L, peta, orm, posisi = "bottomright", jadikanPos = null, bukaDetail = null }) {
        this.bukaDetail = bukaDetail;
        this.posisi = posisi;
        this.L = L;
        this.peta = peta;
        this.orm = orm;
        this.jadikanPos = jadikanPos;
        this.tembolok = new Map(); // id -> { data, marker }
        this.kategori = [];
        this.terpilih = bacaTampil(); // id kategori yang dicentang
        this.jarak = bacaJarak();
        this.titikSekitar = []; // titik acuan giat: pos, rute, dan area
        this.kunciSekitar = "";
        this.kelompok = null;
        this.pewaktu = null;
        this.hancur = false;
        this.nomorAmbil = 0;
    }

    async mulai() {
        const L = this.L;
        if (!L.MarkerClusterGroup) {
            await loadCSS(CLUSTER_CSS);
            await loadJS(CLUSTER_JS);
        }
        try {
            this.kategori = await this.orm.call("taktikal.lokasi.kategori", "kategori_peta", []);
        } catch {
            this.kategori = [];
        }
        if (this.hancur) {
            return;
        }
        this.kelompok = L.markerClusterGroup({
            maxClusterRadius: 45,
            showCoverageOnHover: false,
            spiderfyOnMaxZoom: true,
            iconCreateFunction: (gugus) => {
                // Satu warna tema dengan angka putih; ukuran mengikuti jumlah titik
                const jumlah = gugus.getChildCount();
                const ukuran = jumlah < 10 ? 32 : jumlah < 50 ? 38 : 44;
                return L.divIcon({
                    className: "taktikal-gugus",
                    html: "<span>" + jumlah + "</span>",
                    iconSize: [ukuran, ukuran],
                });
            },
        });
        this.pasangKontrol();
        this.pasangKontrolJarak();
        this.pengikut = () => this.jadwalkanAmbil();
        this.peta.on("moveend", this.pengikut);
        this.terapkan();
    }

    hentikan() {
        this.hancur = true;
        clearTimeout(this.pewaktu);
        if (this.pengikut) {
            this.peta.off("moveend", this.pengikut);
        }
        this.kontrol?.remove();
        this.kontrolJarak?.remove();
        this.kelompok?.remove();
    }

    // ── Kontrol: panel di kanan bawah, terbuka di awal, bisa dilipat lewat judulnya ──
    pasangKontrol() {
        const L = this.L;
        const lapisan = this;
        const Kontrol = L.Control.extend({
            options: { position: lapisan.posisi },
            onAdd() {
                const kotak = elemen("div", "taktikal-lokasi-kontrol leaflet-bar");
                L.DomEvent.disableClickPropagation(kotak);
                L.DomEvent.disableScrollPropagation(kotak);
                lapisan.bangunKontrol(kotak);
                return kotak;
            },
        });
        this.kontrol = new Kontrol().addTo(this.peta);
    }

    bangunKontrol(kotak) {
        const judul = elemen("div", "taktikal-lokasi-judul");
        judul.append(elemen("i", "fa fa-map-marker"), elemen("span", "", "Lokasi Penting"),
            elemen("i", "fa fa-chevron-up taktikal-lokasi-panah"));
        const daftar = elemen("div", "taktikal-lokasi-daftar");
        judul.addEventListener("click", () => kotak.classList.toggle("terlipat"));
        for (const kat of this.kategori) {
            const baris = elemen("label", "taktikal-lokasi-baris");
            const cek = elemen("input");
            cek.type = "checkbox";
            cek.checked = this.terpilih.has(kat.id);
            cek.addEventListener("change", () => {
                if (cek.checked) {
                    this.terpilih.add(kat.id);
                } else {
                    this.terpilih.delete(kat.id);
                }
                this.simpanTampil();
                this.perbaruiKontrolJarak();
                this.terapkan();
            });
            const tanda = elemen("span", "taktikal-lokasi-tanda");
            if (POLA_WARNA.test(kat.warna || "")) {
                tanda.style.background = kat.warna;
            }
            const ikonKat = elemen("i", "fa " + (POLA_IKON.test(kat.ikon || "") ? kat.ikon : "fa-map-marker"));
            tanda.append(ikonKat);
            pusatkanIkon(ikonKat, 11);
            baris.append(cek, tanda, elemen("span", "", kat.nama));
            daftar.append(baris);
        }
        kotak.append(judul, daftar);
    }

    // ── Jarak dari giat: baris tombol di tengah atas peta ──────────────────
    pasangKontrolJarak() {
        const L = this.L;
        const lapisan = this;
        // Leaflet hanya punya empat sudut; tambahkan sudut tengah atas
        const sudut = L.DomUtil.create("div", "leaflet-top taktikal-tengah-atas", this.peta._controlContainer);
        this.peta._controlCorners.tengahatas = sudut;
        this.sudutJarak = sudut;
        const Kontrol = L.Control.extend({
            options: { position: "tengahatas" },
            onAdd() {
                const kotak = elemen("div", "taktikal-lokasi-jarak leaflet-bar");
                L.DomEvent.disableClickPropagation(kotak);
                kotak.append(elemen("span", "taktikal-lokasi-jarak-judul", "Jarak"));
                lapisan.tombolJarak = new Map();
                for (const [nilai, label] of PILIHAN_JARAK) {
                    const tombol = elemen("button", "taktikal-lokasi-jarak-pilihan", label);
                    tombol.type = "button";
                    tombol.addEventListener("click", () => lapisan.ubahJarak(nilai));
                    lapisan.tombolJarak.set(nilai, tombol);
                    kotak.append(tombol);
                }
                lapisan.kotakJarak = kotak;
                return kotak;
            },
        });
        this.kontrolJarak = new Kontrol().addTo(this.peta);
        this.perbaruiKontrolJarak();
    }

    // Tampil hanya bila ada kategori dicentang dan giat punya titik acuan
    perbaruiKontrolJarak() {
        if (!this.kotakJarak) {
            return;
        }
        this.kotakJarak.style.display = this.terpilih.size && this.titikSekitar.length ? "" : "none";
        for (const [nilai, tombol] of this.tombolJarak) {
            tombol.classList.toggle("aktif", nilai === this.jarak);
        }
    }

    ubahJarak(nilai) {
        this.jarak = nilai;
        try {
            window.localStorage.setItem(KUNCI_JARAK, String(nilai));
        } catch {
            // Abaikan: pilihan hanya berlaku sampai halaman ditutup
        }
        this.perbaruiKontrolJarak();
        this.segarkan();
    }

    /** Titik acuan giat ([[lat, lng], ...]) dari pos, rute, dan area; kosong bila tidak ada giat. */
    aturSekitar(titik) {
        const langkah = Math.max(1, Math.ceil(titik.length / BATAS_TITIK_ACUAN));
        const ringkas = titik.filter((_, i) => i % langkah === 0);
        const kunci = JSON.stringify(ringkas);
        if (kunci === this.kunciSekitar) {
            return;
        }
        this.kunciSekitar = kunci;
        this.titikSekitar = ringkas;
        this.perbaruiKontrolJarak();
        this.segarkan();
    }

    get modeSekitar() {
        return this.jarak > 0 && this.titikSekitar.length > 0;
    }

    // Isi lapisan dibuat ulang dari server, mis. setelah jarak atau titik acuan berubah
    segarkan() {
        if (!this.kelompok) {
            return;
        }
        this.kelompok.clearLayers();
        this.tembolok.clear();
        if (this.terpilih.size) {
            this.ambil();
        }
    }

    simpanTampil() {
        try {
            window.localStorage.setItem(KUNCI_KATEGORI, JSON.stringify([...this.terpilih]));
        } catch {
            // Abaikan: pilihan hanya berlaku sampai halaman ditutup
        }
    }

    // Lapisan hanya ada di peta bila ada kategori yang dicentang
    terapkan() {
        if (!this.kelompok) {
            return;
        }
        if (this.terpilih.size) {
            this.kelompok.addTo(this.peta);
            this.sinkronkan();
            this.ambil();
        } else {
            this.kelompok.remove();
        }
    }

    // ── Data ─────────────────────────────────────────────────────────────
    jadwalkanAmbil() {
        // Dalam mode sekitar giat, isi tidak bergantung pada area peta yang terlihat
        if (this.hancur || !this.kelompok || !this.terpilih.size || this.modeSekitar) {
            return;
        }
        clearTimeout(this.pewaktu);
        this.pewaktu = setTimeout(() => this.ambil(), JEDA_MS);
    }

    async ambil() {
        if (!this.terpilih.size || this.hancur) {
            return;
        }
        const area = this.peta.getBounds();
        const nomor = ++this.nomorAmbil;
        let data;
        try {
            data = this.modeSekitar
                ? await this.orm.call("taktikal.lokasi", "lokasi_peta", [null],
                    { sekitar: { titik: this.titikSekitar, jarak_m: this.jarak } })
                : await this.orm.call("taktikal.lokasi", "lokasi_peta",
                    [[area.getSouth(), area.getWest(), area.getNorth(), area.getEast()]]);
        } catch {
            return;
        }
        // Abaikan jawaban lama bila peta sudah bergeser lagi
        if (this.hancur || nomor !== this.nomorAmbil) {
            return;
        }
        if (this.tembolok.size > BATAS_TEMBOLOK) {
            this.kelompok.clearLayers();
            this.tembolok.clear();
        }
        const baru = [];
        for (const lokasi of data) {
            const ada = this.tembolok.get(lokasi.id);
            if (ada && ada.data.ubah === lokasi.ubah) {
                continue;
            }
            if (ada) {
                this.kelompok.removeLayer(ada.marker);
            }
            const entri = { data: lokasi, marker: this.buatMarker(lokasi) };
            this.tembolok.set(lokasi.id, entri);
            if (this.terpilih.has(lokasi.kategori_id)) {
                baru.push(entri.marker);
            }
        }
        if (baru.length) {
            this.kelompok.addLayers(baru);
        }
    }

    // Tampilkan hanya kategori yang dicentang
    sinkronkan() {
        this.kelompok.clearLayers();
        const tampil = [];
        for (const { data, marker } of this.tembolok.values()) {
            if (this.terpilih.has(data.kategori_id)) {
                tampil.push(marker);
            }
        }
        this.kelompok.addLayers(tampil);
    }

    buatMarker(lokasi) {
        const L = this.L;
        const warna = POLA_WARNA.test(lokasi.warna || "") ? lokasi.warna : "#1c4f8a";
        const ikon = POLA_IKON.test(lokasi.ikon || "") ? lokasi.ikon : "fa-map-marker";
        const marker = L.marker([lokasi.latitude, lokasi.longitude], {
            icon: L.divIcon({
                className: "taktikal-penanda taktikal-penanda-kecil",
                html: '<span style="background:' + warna + '"><i class="fa ' + ikon + '"></i></span>',
                iconSize: [22, 22],
                iconAnchor: [11, 11],
                popupAnchor: [0, -11],
            }),
            title: lokasi.nama,
            keyboard: false,
        });
        marker.on("add", () => {
            const i = marker.getElement()?.querySelector("i");
            if (i) {
                pusatkanIkon(i, 11);
            }
        });
        marker.bindPopup(() => this.isiPopup(lokasi, warna, ikon), {
            className: "taktikal-popup-bungkus taktikal-popup-terang", minWidth: 290, maxWidth: 290,
        });
        return marker;
    }

    isiPopup(lokasi, warna, ikon) {
        const isi = elemen("div", "taktikal-lokasi-popup");
        const badan = elemen("div", "taktikal-lokasi-badan");
        isi.append(badan);
        const kepala = elemen("div", "taktikal-lokasi-kepala");
        const tanda = elemen("span", "taktikal-lokasi-tanda");
        tanda.style.background = warna;
        const ikonPopup = elemen("i", "fa " + ikon);
        tanda.append(ikonPopup);
        pusatkanIkon(ikonPopup, 14);
        const judul = elemen("div", "taktikal-lokasi-judul-popup");
        const kategori = elemen("span", "taktikal-lokasi-kategori", lokasi.kategori);
        kategori.style.color = warna;
        judul.append(elemen("strong", "", lokasi.nama), kategori);
        kepala.append(tanda, judul);
        badan.append(kepala);
        // Foto hanya bila ada; tanpa foto tidak ada gambar pengganti
        if (lokasi.foto) {
            const foto = elemen("img", "taktikal-lokasi-foto");
            foto.src = "/web/image/taktikal.lokasi/" + lokasi.id + "/foto/300x160?unique=" + encodeURIComponent(lokasi.ubah);
            foto.alt = "";
            foto.addEventListener("error", () => foto.remove());
            badan.append(foto);
        }
        const rincian = elemen("div", "taktikal-lokasi-rincian");
        const baris = (label, nilai) => {
            if (nilai) {
                const isiBaris = elemen("span", "", nilai);
                rincian.append(elemen("span", "taktikal-lokasi-label", label), isiBaris);
                return isiBaris;
            }
            return null;
        };
        baris("Alamat", lokasi.alamat);
        baris("Wilayah", lokasi.wilayah);
        baris("Kontak", lokasi.kontak_nama);
        const telepon = baris("Telepon", lokasi.kontak_telepon);
        const nomor = (lokasi.kontak_telepon || "").replace(/[^0-9+]/g, "");
        if (telepon && nomor) {
            const tautan = elemen("a", "", lokasi.kontak_telepon);
            tautan.href = "tel:" + nomor;
            telepon.textContent = "";
            telepon.append(tautan);
        }
        baris("Satwil", lokasi.satwil);
        if (rincian.children.length) {
            badan.append(rincian);
        }
        if (lokasi.keterangan) {
            badan.append(elemen("div", "taktikal-lokasi-catatan", lokasi.keterangan));
        }
        const aksi = elemen("div", "taktikal-lokasi-aksi");
        if (this.bukaDetail) {
            const tombol = elemen("button", "taktikal-lokasi-tombol", "Buka detail ");
            tombol.append(elemen("i", "fa fa-angle-right"));
            tombol.type = "button";
            tombol.addEventListener("click", () => this.bukaDetail(lokasi));
            aksi.append(tombol);
        }
        if (this.jadikanPos) {
            const tombol = elemen("button", "taktikal-lokasi-tombol", "Jadikan pos ");
            tombol.append(elemen("i", "fa fa-plus"));
            tombol.type = "button";
            tombol.addEventListener("click", () => {
                this.peta.closePopup();
                this.jadikanPos(lokasi);
            });
            aksi.append(tombol);
        }
        if (aksi.children.length) {
            isi.append(aksi);
        }
        return isi;
    }
}
