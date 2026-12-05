/** @odoo-module **/
// Peta dasar bersama untuk peta dashboard dan form giat. Daftarnya disusun server
// (models/pengaturan.py, mengikuti kunci API di Pengaturan > Peta Taktikal).
// Atribusi melekat pada tiap ubin sehingga ikut berganti saat peta dasar diganti.

const OSM = '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>';
// Cadangan bila daftar dari server tidak tersedia
export const PETA_CADANGAN = [
    { nama: "Jalan", url: "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", opsi: { maxZoom: 19, attribution: OSM } },
];
// Pilihan terakhir disimpan di browser; dipakai bersama dashboard, form giat, dan aplikasi ponsel
const KUNCI = "peta_taktikal.peta_dasar";

/**
 * Pasang peta dasar pilihan terakhir pada peta dan kembalikan {nama: layer} untuk L.control.layers.
 * Peta harus dibuat dengan attributionControl: false; kontrol atribusi dipasang di sini.
 */
export function pasangPetaDasar(L, peta, daftar) {
    daftar = daftar && daftar.length ? daftar : PETA_CADANGAN;
    L.control.attribution({ prefix: false }).addTo(peta);
    const layer = {};
    for (const d of daftar) {
        layer[d.nama] = L.tileLayer(d.url, d.opsi);
    }
    let terakhir = null;
    try {
        terakhir = window.localStorage.getItem(KUNCI);
    } catch {
        // Penyimpanan browser bisa diblokir; pakai peta dasar pertama
    }
    (layer[terakhir] || layer[daftar[0].nama]).addTo(peta);
    peta.on("baselayerchange", (ev) => {
        try {
            window.localStorage.setItem(KUNCI, ev.name);
        } catch {
            // Abaikan: pilihan hanya berlaku sampai halaman ditutup
        }
    });
    return layer;
}
