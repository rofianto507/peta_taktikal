/** @odoo-module **/
// Lapisan "Lokasi Penting" bersama untuk peta form giat dan dashboard.
// Titik diambil per area peta yang terlihat, dikelompokkan (cluster) saat berdekatan, dan bisa disaring per kategori.
// Leaflet.markercluster hanya dimuat bila belum ada. Jangan menyarangkan template string: pemadat aset Odoo merusaknya.

import { loadCSS, loadJS } from "@web/core/assets";

const CLUSTER_JS = "/peta_taktikal/static/lib/markercluster/leaflet.markercluster.js";
const CLUSTER_CSS = "/peta_taktikal/static/lib/markercluster/MarkerCluster.css";
const CLUSTER_CSS_BAWAAN = "/peta_taktikal/static/lib/markercluster/MarkerCluster.Default.css";
const JEDA_MS = 350;
const POLA_WARNA = /^#[0-9a-fA-F]{6}$/;
const POLA_IKON = /^fa-[a-z-]+$/;
const BATAS_TEMBOLOK = 4000;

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
     *   aktifAwal: lapisan menyala saat peta dibuka
     *   jadikanPos(lokasi): bila diberikan, popup memuat tombol "Jadikan pos"
     */
    constructor({ L, peta, orm, aktifAwal = false, jadikanPos = null }) {
        this.L = L;
        this.peta = peta;
        this.orm = orm;
        this.aktif = aktifAwal;
        this.jadikanPos = jadikanPos;
        this.tembolok = new Map(); // id -> { data, marker }
        this.kategori = [];
        this.disembunyikan = new Set(); // id kategori yang dimatikan
        this.kelompok = null;
        this.pewaktu = null;
        this.hancur = false;
        this.nomorAmbil = 0;
    }

    async mulai() {
        const L = this.L;
        if (!L.MarkerClusterGroup) {
            await loadCSS(CLUSTER_CSS);
            await loadCSS(CLUSTER_CSS_BAWAAN);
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
        });
        this.pasangKontrol();
        this.pengikut = () => this.jadwalkanAmbil();
        this.peta.on("moveend", this.pengikut);
        this.terapkanAktif();
    }

    hentikan() {
        this.hancur = true;
        clearTimeout(this.pewaktu);
        if (this.pengikut) {
            this.peta.off("moveend", this.pengikut);
        }
        this.kontrol?.remove();
        this.kelompok?.remove();
    }

    // ── Kontrol: satu kotak dengan saklar lapisan dan daftar kategori ──────
    pasangKontrol() {
        const L = this.L;
        const lapisan = this;
        const Kontrol = L.Control.extend({
            options: { position: "topright" },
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
        const saklar = elemen("label", "taktikal-lokasi-saklar");
        const centang = elemen("input");
        centang.type = "checkbox";
        centang.checked = this.aktif;
        centang.addEventListener("change", () => {
            this.aktif = centang.checked;
            daftar.style.display = this.aktif ? "" : "none";
            this.terapkanAktif();
        });
        saklar.append(centang, elemen("span", "", "Lokasi Penting"));
        const daftar = elemen("div", "taktikal-lokasi-daftar");
        daftar.style.display = this.aktif ? "" : "none";
        for (const kat of this.kategori) {
            const baris = elemen("label", "taktikal-lokasi-baris");
            const cek = elemen("input");
            cek.type = "checkbox";
            cek.checked = true;
            cek.addEventListener("change", () => {
                if (cek.checked) {
                    this.disembunyikan.delete(kat.id);
                } else {
                    this.disembunyikan.add(kat.id);
                }
                this.sinkronkan();
            });
            const tanda = elemen("span", "taktikal-lokasi-tanda");
            if (POLA_WARNA.test(kat.warna || "")) {
                tanda.style.background = kat.warna;
            }
            const ikon = elemen("i", "fa " + (POLA_IKON.test(kat.ikon || "") ? kat.ikon : "fa-map-marker"));
            tanda.append(ikon);
            baris.append(cek, tanda, elemen("span", "", kat.nama));
            daftar.append(baris);
        }
        kotak.append(saklar, daftar);
    }

    terapkanAktif() {
        if (!this.kelompok) {
            return;
        }
        if (this.aktif) {
            this.kelompok.addTo(this.peta);
            this.ambil();
        } else {
            this.kelompok.remove();
        }
    }

    // ── Data ─────────────────────────────────────────────────────────────
    jadwalkanAmbil() {
        if (!this.aktif || this.hancur) {
            return;
        }
        clearTimeout(this.pewaktu);
        this.pewaktu = setTimeout(() => this.ambil(), JEDA_MS);
    }

    async ambil() {
        if (!this.aktif || this.hancur) {
            return;
        }
        const area = this.peta.getBounds();
        const nomor = ++this.nomorAmbil;
        let data;
        try {
            data = await this.orm.call("taktikal.lokasi", "lokasi_peta", [
                [area.getSouth(), area.getWest(), area.getNorth(), area.getEast()],
            ]);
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
            if (!this.disembunyikan.has(lokasi.kategori_id)) {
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
            if (!this.disembunyikan.has(data.kategori_id)) {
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
                className: "taktikal-penanda",
                html: '<span style="background:' + warna + '"><i class="fa ' + ikon + '"></i></span>',
                iconSize: [30, 30],
                iconAnchor: [15, 15],
                popupAnchor: [0, -15],
            }),
            title: lokasi.nama,
            keyboard: false,
        });
        marker.bindPopup(() => this.isiPopup(lokasi, warna, ikon), { minWidth: 230, maxWidth: 270 });
        return marker;
    }

    isiPopup(lokasi, warna, ikon) {
        const isi = elemen("div", "taktikal-lokasi-popup");
        const kepala = elemen("div", "taktikal-lokasi-kepala");
        const tanda = elemen("span", "taktikal-lokasi-tanda");
        tanda.style.background = warna;
        tanda.append(elemen("i", "fa " + ikon));
        const judul = elemen("div", "");
        judul.append(elemen("strong", "", lokasi.nama), elemen("div", "text-muted", lokasi.kategori));
        kepala.append(tanda, judul);
        isi.append(kepala);
        const foto = elemen("img", "taktikal-lokasi-foto");
        foto.src = "/web/image/taktikal.lokasi/" + lokasi.id + "/foto/270x150?unique=" + encodeURIComponent(lokasi.ubah);
        foto.alt = "";
        foto.addEventListener("error", () => foto.remove());
        isi.append(foto);
        const baris = (label, nilai) => {
            if (nilai) {
                const el = elemen("div", "taktikal-lokasi-isi");
                el.append(elemen("span", "text-muted", label + ": "), document.createTextNode(nilai));
                isi.append(el);
            }
        };
        baris("Alamat", lokasi.alamat);
        baris("Wilayah", lokasi.wilayah);
        const kontak = [lokasi.kontak_nama, lokasi.kontak_telepon].filter(Boolean).join(" · ");
        baris("Kontak", kontak);
        baris("Satwil", lokasi.satwil);
        baris("Catatan", lokasi.keterangan);
        if (this.jadikanPos) {
            const tombol = elemen("button", "btn btn-sm btn-primary taktikal-lokasi-tombol", "Jadikan pos");
            tombol.type = "button";
            tombol.addEventListener("click", () => {
                this.peta.closePopup();
                this.jadikanPos(lokasi);
            });
            isi.append(tombol);
        }
        return isi;
    }
}
