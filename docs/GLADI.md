# Gladi Alur Peta Taktikal

Checklist untuk mencoba alur lengkap, dari penyusunan giat sampai pemantauan, pada database yang memakai data demo.

## Persiapan

1. Upgrade modul (`-u peta_taktikal`). Cerita demo dibuat bila belum ada. Data yang sudah ada tidak dihapus.
2. Atur kata sandi akun demo di **Pengaturan > Pengguna**. Akun demo dibuat tanpa kata sandi.
3. Untuk mencoba beberapa peran sekaligus, buka tiap peran di jendela penyamaran atau profil browser yang berbeda.

Cerita demo yang tersedia setelah upgrade:

| Giat | Satwil | Tahap |
|---|---|---|
| Pengamanan Laga Sepak Bola Stadion Maguwoharjo | Polresta Sleman | Berlangsung: satu pos lengkap, satu sebagian, satu belum check-in |
| Pengamanan Kunjungan Tamu VIP di Malioboro | Polda DIY | Selesai kemarin |
| Pengamanan Kegiatan Kampus di Caturtunggal | Polsek Depok | Terjadwal besok |
| Rencana Pengamanan Malam Tahun Baru | Polsek Depok | Draf |

## 1. Admin satwil: menyusun giat (`taktikal.admin.depok`)

- [ ] Buka **Peta Taktikal > Giat**, lalu buka giat Draf "Malam Tahun Baru".
- [ ] Tambah pos baru, klik peta untuk menentukan titik, lalu atur radius.
- [ ] Tugaskan personel ke pos.
- [ ] Tekan **Siapkan**. Status berubah menjadi Siap dan rencana terkunci.
- [ ] Formulir giat dan pos terkunci: field tidak bisa diedit, dan pos tidak bisa ditambah atau dihapus.
- [ ] Tekan **Kembalikan ke Draf**. Rencana bisa diubah lagi.

## 2. Petugas lapangan: check-in (`taktikal.petugas.sleman`, di ponsel)

- [ ] Buka `/taktikal`. Hanya giat Polresta Sleman yang tampil, tanpa giat Polsek di bawahnya.
- [ ] Pilih giat Maguwoharjo, lalu pilih **Pos Simpang Jalan Raya Tajem**.
- [ ] Tandai personel yang hadir. Cari dan tambahkan personel tambahan bila ada.
- [ ] Ambil foto. Tombol kirim aktif hanya bila ada lokasi GPS dan foto.
- [ ] Kirim di dalam radius pos. Check-in tercatat.
- [ ] Kirim dari luar radius. Harus ditolak.

## 3. Pimpinan: pemantauan (`taktikal.pimpinan.polda`)

- [ ] Buka **Peta Taktikal > Dashboard**.
- [ ] Penanda pos berwarna hijau (lengkap), oranye (sebagian), atau abu-abu (belum check-in).
- [ ] Klik penanda. Popup menampilkan check-in terakhir dan personel yang belum hadir.
- [ ] Setelah check-in pada langkah 2, Pos Simpang Tajem berubah warna paling lambat 60 detik kemudian.
- [ ] Ganti periode ke **Minggu ini** atau **Bulan ini**. Giat Malioboro (kemarin) dan giat terjadwal besok ikut tampil bila masih dalam minggu atau bulan yang sama.
- [ ] Ganti periode ke **Rentang tanggal**, lalu pilih tanggal dari dan sampai.
- [ ] Filter per satwil dan per giat.

## 4. Hak akses

- [ ] `taktikal.petugas.depok` tidak melihat giat Polresta Sleman.
- [ ] `taktikal.admin.sleman` melihat giat Polresta Sleman dan Polsek di bawahnya, tetapi tidak melihat giat Polda.
- [ ] Petugas tidak memiliki menu Dashboard.
