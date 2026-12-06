/* Aplikasi ponsel Peta Taktikal (/taktikal): giat aktif -> pos terdekat -> check-in.
 *
 * - Semua aturan diperiksa ulang di server; pemeriksaan di sini hanya untuk kenyamanan.
 * - Data dinamis selalu ditulis lewat textContent (fungsi el), tidak pernah lewat innerHTML.
 * - Tidak memakai template string: pemadat aset Odoo merusak template string bersarang.
 * - Pengalihan hanya ke path internal.
 */
(function () {
    'use strict';

    var ZONA = 'Asia/Jakarta';
    var CARI_MIN = 3;
    var FOTO_SISI_MAKS = 1600;
    // Sama dengan batas di server (models/dokumentasi.py)
    var VIDEO_MAKS_BYTE = 50 * 1024 * 1024;
    var DOK_PER_KIRIM = 10;
    var OSM = '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>';
    // Cadangan bila server tidak mengirim daftar peta dasar
    var PETA_CADANGAN = [{ nama: 'Jalan', url: 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
                           opsi: { maxZoom: 19, attribution: OSM } }];
    // Sama dengan peta_dasar.js di backend: pilihan terakhir diingat browser
    var KUNCI_PETA_DASAR = 'peta_taktikal.peta_dasar';

    // Peta dasar dari server (mengikuti kunci API di Pengaturan) beserta tombol pilihannya
    function pasangPetaDasar(L, peta, daftar) {
        daftar = daftar && daftar.length ? daftar : PETA_CADANGAN;
        L.control.attribution({ prefix: false }).addTo(peta);
        var layer = {};
        daftar.forEach(function (d) { layer[d.nama] = L.tileLayer(d.url, d.opsi); });
        var terakhir = null;
        try { terakhir = window.localStorage.getItem(KUNCI_PETA_DASAR); } catch (e) { /* diblokir browser */ }
        (layer[terakhir] || layer[daftar[0].nama]).addTo(peta);
        peta.on('baselayerchange', function (ev) {
            try { window.localStorage.setItem(KUNCI_PETA_DASAR, ev.name); } catch (e) { /* diblokir browser */ }
        });
        if (daftar.length > 1) {
            L.control.layers(layer, null, { position: 'topright' }).addTo(peta);
        }
    }
    var WARNA_POS = '#1c3f6e';
    var WARNA_SAYA = '#d9480f';

    var akar = document.getElementById('taktikal-app');
    var keadaan = { awal: null, csrf: '', posisi: null, galatGps: '', pengamatGps: null, pendengarGps: [] };
    var urutanLayar = 0;
    var bersihkanLayar = null;
    // Muncul bila browser menawarkan pemasangan ke layar utama
    var tombolPasang = el('button', {
        class: 'taktikal-tombol taktikal-tombol-garis', type: 'button', hidden: true,
        onclick: function () {
            if (!keadaan.pasang) {
                return;
            }
            keadaan.pasang.prompt();
            keadaan.pasang.userChoice.then(function () {
                keadaan.pasang = null;
                tombolPasang.hidden = true;
            });
        },
    }, 'Pasang aplikasi di layar utama');

    // ── Alat bantu ─────────────────────────────────────────────────────
    function el(tag, atribut, anak) {
        var e = document.createElement(tag);
        Object.keys(atribut || {}).forEach(function (k) {
            var v = atribut[k];
            if (v === null || v === undefined || v === false) {
                return;
            }
            if (k === 'class') {
                e.className = v;
            } else if (k.indexOf('on') === 0) {
                e.addEventListener(k.slice(2), v);
            } else if (v === true) {
                e.setAttribute(k, '');
            } else {
                e.setAttribute(k, String(v));
            }
        });
        // Anak boleh berupa array bertingkat (mis. daftar kartu di tengah anak lain)
        [anak].flat(Infinity).forEach(function (a) {
            if (a === null || a === undefined || a === false) {
                return;
            }
            e.appendChild(a instanceof Node ? a : document.createTextNode(String(a)));
        });
        return e;
    }

    function tampilkan(isi) {
        akar.replaceChildren(isi);
        window.scrollTo(0, 0);
    }

    function waktu(utc, pola) {
        if (!utc) {
            return '';
        }
        var d = new Date(utc.replace(' ', 'T') + 'Z');
        var opsi = pola === 'jam'
            ? { hour: '2-digit', minute: '2-digit', timeZone: ZONA }
            : { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', timeZone: ZONA };
        return d.toLocaleString('id-ID', opsi);
    }

    function jarakTeks(m) {
        if (m === null || m === undefined) {
            return '';
        }
        return m >= 1000 ? (m / 1000).toFixed(1).replace('.', ',') + ' km' : Math.round(m) + ' m';
    }

    function jarakMeter(lat1, lng1, lat2, lng2) {
        var r = 6371000, rad = Math.PI / 180;
        var p1 = lat1 * rad, p2 = lat2 * rad, dp = (lat2 - lat1) * rad, dl = (lng2 - lng1) * rad;
        var a = Math.pow(Math.sin(dp / 2), 2) + Math.cos(p1) * Math.cos(p2) * Math.pow(Math.sin(dl / 2), 2);
        return 2 * r * Math.asin(Math.sqrt(a));
    }

    function kunciBaru() {
        var b = new Uint8Array(16);
        window.crypto.getRandomValues(b);
        return Array.prototype.map.call(b, function (x) { return ('0' + x.toString(16)).slice(-2); }).join('');
    }

    function keLogin() {
        window.location.href = '/web/login?redirect=' + encodeURIComponent('/taktikal');
    }

    // ── Server ─────────────────────────────────────────────────────────
    function Galat(pesan, status) {
        this.message = pesan;
        this.status = status || 0;
    }

    function ambil(url, opsi) {
        var setelan = Object.assign({ credentials: 'same-origin', headers: { Accept: 'application/json' } }, opsi || {});
        return fetch(url, setelan).catch(function () {
            throw new Galat('Tidak ada koneksi. Periksa sinyal lalu coba lagi.');
        }).then(function (res) {
            var jenis = res.headers.get('content-type') || '';
            if (jenis.indexOf('application/json') === -1) {
                // Diarahkan ke halaman login (sesi habis) atau token keamanan kedaluwarsa
                if (res.redirected || res.status === 200) {
                    keLogin();
                    throw new Galat('Sesi berakhir. Silakan login lagi.', 401);
                }
                throw new Galat('Sesi kedaluwarsa. Muat ulang halaman lalu coba lagi.', res.status);
            }
            return res.json().then(function (isi) {
                if (!isi.ok) {
                    throw new Galat(isi.galat || 'Terjadi kesalahan.', res.status);
                }
                return isi.data;
            });
        });
    }

    // ── GPS ────────────────────────────────────────────────────────────
    function mulaiGps() {
        if (keadaan.pengamatGps !== null) {
            return;
        }
        if (!navigator.geolocation) {
            keadaan.galatGps = 'Perangkat ini tidak mendukung GPS.';
            return;
        }
        keadaan.pengamatGps = navigator.geolocation.watchPosition(function (p) {
            keadaan.posisi = { lat: p.coords.latitude, lng: p.coords.longitude, akurasi: p.coords.accuracy };
            keadaan.galatGps = '';
            kabariGps();
        }, function (e) {
            keadaan.galatGps = e.code === 1
                ? 'Izin lokasi ditolak. Izinkan lokasi untuk situs ini di pengaturan browser.'
                : 'Lokasi belum didapat. Pastikan GPS aktif.';
            kabariGps();
        }, { enableHighAccuracy: true, maximumAge: 10000, timeout: 30000 });
    }

    function kabariGps() {
        keadaan.pendengarGps.forEach(function (f) { f(); });
    }

    function dengarGps(f) {
        keadaan.pendengarGps.push(f);
        return function () {
            keadaan.pendengarGps = keadaan.pendengarGps.filter(function (g) { return g !== f; });
        };
    }

    function teksGps() {
        if (keadaan.galatGps) {
            return keadaan.galatGps;
        }
        if (!keadaan.posisi) {
            return 'Mencari lokasi...';
        }
        return 'Akurasi GPS ±' + Math.round(keadaan.posisi.akurasi) + ' m';
    }

    // ── Kerangka layar ─────────────────────────────────────────────────
    function kepala(judul, kembali) {
        var p = keadaan.awal ? keadaan.awal.pengguna : null;
        return el('header', { class: 'taktikal-kepala' }, [
            kembali ? el('button', { class: 'taktikal-kembali', type: 'button', 'aria-label': 'Kembali', onclick: kembali }, '‹') : null,
            el('div', { class: 'taktikal-judul' }, [
                el('div', { class: 'taktikal-judul-utama' }, judul),
                p ? el('div', { class: 'taktikal-judul-sub' }, p.nama + ' · ' + p.satwil) : null,
            ]),
        ]);
    }

    function layarPesan(judul, pesan, tombol) {
        tampilkan(el('div', { class: 'taktikal-layar' }, [
            kepala('Peta Taktikal'),
            el('main', { class: 'taktikal-isi' }, el('div', { class: 'taktikal-kosong' }, [
                el('div', { class: 'taktikal-kosong-judul' }, judul),
                el('p', {}, pesan),
                tombol || null,
            ])),
        ]));
    }

    function layarMemuat(judul, kembali) {
        tampilkan(el('div', { class: 'taktikal-layar' }, [
            kepala(judul, kembali),
            el('main', { class: 'taktikal-isi' }, el('div', { class: 'taktikal-memuat' }, 'Memuat...')),
        ]));
    }

    function tampilkanGalat(galat, ulangi) {
        // 403 sebelum data awal termuat berarti akun ini bukan Petugas Lapangan
        if (galat.status === 403 && !keadaan.awal) {
            layarPesan('Tidak berwenang', 'Aplikasi ini hanya untuk akun Petugas Lapangan.',
                el('a', { class: 'taktikal-tombol', href: '/web/session/logout?redirect=/taktikal' }, 'Ganti akun'));
            return;
        }
        layarPesan('Gagal memuat', galat.message,
            el('button', { class: 'taktikal-tombol', type: 'button', onclick: ulangi }, 'Coba lagi'));
    }

    function lencana(teks, jenis) {
        return el('span', { class: 'taktikal-lencana taktikal-lencana-' + jenis }, teks);
    }

    // ── Layar 1: giat aktif ────────────────────────────────────────────
    function layarGiat() {
        var nomor = ++urutanLayar;
        layarMemuat('Giat Aktif');
        ambil('/taktikal/api/awal').then(function (data) {
            if (nomor !== urutanLayar) {
                return;
            }
            keadaan.awal = data;
            keadaan.csrf = data.csrf;
            var daftar = data.giat.map(function (g) {
                // Giat yang sudah selesai langsung ke dokumentasi (check-in sudah ditutup)
                var tujuan = g.sudah_selesai ? '#/giat/' + g.id + '/dokumentasi' : '#/giat/' + g.id;
                var status = g.bisa_checkin ? lencana('Check-in dibuka', 'hijau')
                    : (g.sudah_selesai ? lencana('Selesai', 'abu') : lencana('Dibuka ' + waktu(g.buka), 'abu'));
                return el('a', { class: 'taktikal-kartu', href: tujuan }, [
                    el('div', { class: 'taktikal-kartu-atas' }, [
                        el('span', { class: 'taktikal-kode' }, g.kode),
                        status,
                    ]),
                    el('div', { class: 'taktikal-kartu-judul' }, g.nama),
                    el('div', { class: 'taktikal-kartu-sub' }, [g.jenis, g.lokasi].filter(Boolean).join(' · ')),
                    el('div', { class: 'taktikal-kartu-sub' }, waktu(g.mulai) + ' – ' + waktu(g.selesai, 'jam')),
                    el('div', { class: 'taktikal-kartu-angka' },
                        g.jumlah_pos + ' pos · ' + g.jumlah_hadir + '/' + g.jumlah_personel + ' hadir · '
                        + g.jumlah_dokumentasi + ' dokumentasi'),
                ]);
            });
            tampilkan(el('div', { class: 'taktikal-layar' }, [
                kepala('Giat Aktif'),
                el('main', { class: 'taktikal-isi' }, [
                    daftar.length ? daftar : el('div', { class: 'taktikal-kosong' }, [
                        el('div', { class: 'taktikal-kosong-judul' }, 'Belum ada giat'),
                        el('p', {}, 'Tidak ada giat pengamanan satwil Anda yang aktif saat ini.'),
                    ]),
                    el('button', { class: 'taktikal-tombol taktikal-tombol-garis', type: 'button', onclick: layarGiat }, 'Muat ulang'),
                    tombolPasang,
                    el('a', { class: 'taktikal-keluar', href: '/web/session/logout?redirect=/taktikal' }, 'Keluar'),
                ]),
            ]));
        }).catch(function (galat) {
            if (nomor === urutanLayar) {
                tampilkanGalat(galat, layarGiat);
            }
        });
    }

    // ── Layar 2: pos terdekat ──────────────────────────────────────────
    function layarPos(giatId) {
        var nomor = ++urutanLayar;
        var kembali = function () { window.location.hash = '#/'; };
        mulaiGps();
        layarMemuat('Pilih Pos', kembali);
        var url = '/taktikal/api/giat/' + giatId + '/pos';
        if (keadaan.posisi) {
            url += '?lat=' + keadaan.posisi.lat + '&lng=' + keadaan.posisi.lng;
        }
        ambil(url).then(function (data) {
            if (nomor !== urutanLayar) {
                return;
            }
            var wadah = el('div', { class: 'taktikal-daftar' });
            var statusGps = el('div', { class: 'taktikal-gps' });

            function gambar() {
                var saya = keadaan.posisi;
                var pos = data.pos.map(function (p) {
                    var jarak = saya ? jarakMeter(saya.lat, saya.lng, p.latitude, p.longitude) : null;
                    return { p: p, jarak: jarak };
                });
                if (saya) {
                    pos.sort(function (a, b) { return a.jarak - b.jarak; });
                }
                statusGps.textContent = teksGps();
                wadah.replaceChildren.apply(wadah, pos.map(function (x) {
                    var p = x.p;
                    var dalam = x.jarak !== null && x.jarak <= p.radius_m;
                    return el('a', { class: 'taktikal-kartu', href: '#/pos/' + p.id }, [
                        el('div', { class: 'taktikal-kartu-atas' }, [
                            el('span', { class: 'taktikal-kartu-judul' }, p.nama),
                            x.jarak === null ? null
                                : lencana(jarakTeks(x.jarak), dalam ? 'hijau' : 'oranye'),
                        ]),
                        p.tugas ? el('div', { class: 'taktikal-kartu-sub' }, p.tugas) : null,
                        p.wilayah ? el('div', { class: 'taktikal-kartu-sub' }, p.wilayah) : null,
                        el('div', { class: 'taktikal-kartu-angka' }, [
                            p.jumlah_hadir + '/' + p.jumlah_anggota + ' hadir · radius ' + p.radius_m + ' m',
                            x.jarak === null ? null : (dalam ? ' · di dalam radius' : ' · di luar radius'),
                        ]),
                    ]);
                }));
            }

            var g = data.giat;
            tampilkan(el('div', { class: 'taktikal-layar' }, [
                kepala('Pilih Pos', kembali),
                el('main', { class: 'taktikal-isi' }, [
                    el('div', { class: 'taktikal-ringkas' }, [
                        el('div', { class: 'taktikal-kartu-judul' }, g.nama),
                        el('div', { class: 'taktikal-kartu-sub' }, waktu(g.mulai) + ' – ' + waktu(g.selesai, 'jam')),
                        g.bisa_checkin ? null : el('div', { class: 'taktikal-peringatan' }, g.pesan),
                    ]),
                    el('a', { class: 'taktikal-tombol taktikal-tombol-garis', href: '#/giat/' + g.id + '/dokumentasi' },
                        'Dokumentasi giat (' + g.jumlah_dokumentasi + ')'),
                    statusGps,
                    wadah,
                ]),
            ]));
            gambar();
            bersihkanLayar = dengarGps(gambar);
        }).catch(function (galat) {
            if (nomor === urutanLayar) {
                tampilkanGalat(galat, function () { layarPos(giatId); });
            }
        });
    }

    // ── Layar 3: check-in ──────────────────────────────────────────────
    function kecilkanFoto(berkas) {
        return new Promise(function (berhasil, gagal) {
            var url = URL.createObjectURL(berkas);
            var gambar = new Image();
            gambar.onload = function () {
                var skala = Math.min(1, FOTO_SISI_MAKS / Math.max(gambar.width, gambar.height));
                var kanvas = document.createElement('canvas');
                kanvas.width = Math.round(gambar.width * skala);
                kanvas.height = Math.round(gambar.height * skala);
                kanvas.getContext('2d').drawImage(gambar, 0, 0, kanvas.width, kanvas.height);
                URL.revokeObjectURL(url);
                kanvas.toBlob(function (blob) {
                    if (blob) {
                        berhasil(blob);
                    } else {
                        gagal(new Error('Foto tidak terbaca.'));
                    }
                }, 'image/jpeg', 0.85);
            };
            gambar.onerror = function () {
                URL.revokeObjectURL(url);
                gagal(new Error('Foto tidak terbaca. Pilih foto lain.'));
            };
            gambar.src = url;
        });
    }

    function layarCheckin(posId) {
        var nomor = ++urutanLayar;
        var kembaliKe = '#/';
        var kembali = function () { window.location.hash = kembaliKe; };
        mulaiGps();
        layarMemuat('Check-in', kembali);
        var awal = keadaan.awal ? Promise.resolve(keadaan.awal) : ambil('/taktikal/api/awal').then(function (d) {
            keadaan.awal = d;
            keadaan.csrf = d.csrf;
            return d;
        });
        var akurasiMaks = null;
        awal.then(function (dataAwal) {
            akurasiMaks = dataAwal.akurasi_maks_m;
            return ambil('/taktikal/api/pos/' + posId);
        }).then(function (pos) {
            if (nomor !== urutanLayar) {
                return;
            }
            kembaliKe = '#/giat/' + pos.giat.id;
            bangunCheckin(pos, akurasiMaks, kembali);
        }).catch(function (galat) {
            if (nomor === urutanLayar) {
                tampilkanGalat(galat, function () { layarCheckin(posId); });
            }
        });
    }

    function bangunCheckin(pos, akurasiMaks, kembali) {
        var cek = {
            kunci: kunciBaru(),
            hadir: new Set(pos.anggota.filter(function (a) { return a.hadir; }).map(function (a) { return a.id; })),
            tambahan: new Map(),
            foto: null,
            urlFoto: null,
            mengirim: false,
        };

        // Status: waktu, posisi, akurasi
        var baris = {
            waktu: el('div', { class: 'taktikal-status-baris' }),
            posisi: el('div', { class: 'taktikal-status-baris' }),
            akurasi: el('div', { class: 'taktikal-status-baris' }),
        };
        var petaEl = el('div', { class: 'taktikal-peta' });
        var daftarAnggota = el('div', { class: 'taktikal-anggota' });
        var jumlahHadir = el('span', { class: 'taktikal-jumlah' });
        var kotakCari = el('input', { class: 'taktikal-masukan', type: 'search', placeholder: 'Cari nama atau NRP (min. 3 huruf)', autocomplete: 'off' });
        var hasilCari = el('div', { class: 'taktikal-hasil-cari' });
        var pratinjau = el('div', { class: 'taktikal-pratinjau' });
        var masukanFoto = el('input', { type: 'file', accept: 'image/*', capture: 'environment', class: 'taktikal-sembunyi' });
        var catatan = el('textarea', { class: 'taktikal-masukan', rows: 2, maxlength: 500, placeholder: 'Catatan (opsional)' });
        var pesanKirim = el('div', { class: 'taktikal-pesan-kirim', role: 'status' });
        var tombolKirim = el('button', { class: 'taktikal-tombol taktikal-tombol-utama', type: 'button' }, 'Kirim Check-in');

        function setBaris(e, baik, teks) {
            e.className = 'taktikal-status-baris ' + (baik ? 'taktikal-baik' : 'taktikal-kurang');
            e.textContent = (baik ? '✓ ' : '✗ ') + teks;
        }

        function keadaanPosisi() {
            var saya = keadaan.posisi;
            if (!saya) {
                return { siap: false, jarak: null };
            }
            var jarak = jarakMeter(saya.lat, saya.lng, pos.latitude, pos.longitude);
            return { siap: jarak <= pos.radius_m && saya.akurasi <= akurasiMaks, jarak: jarak, saya: saya };
        }

        function perbaruiStatus() {
            var k = keadaanPosisi();
            setBaris(baris.waktu, pos.giat.bisa_checkin,
                pos.giat.bisa_checkin ? 'Waktu check-in sesuai jadwal' : pos.giat.pesan);
            if (!k.saya) {
                setBaris(baris.posisi, false, teksGps());
                setBaris(baris.akurasi, false, 'Akurasi GPS belum diketahui');
            } else {
                setBaris(baris.posisi, k.jarak <= pos.radius_m,
                    jarakTeks(k.jarak) + ' dari pos (radius ' + pos.radius_m + ' m)');
                setBaris(baris.akurasi, k.saya.akurasi <= akurasiMaks,
                    'Akurasi GPS ±' + Math.round(k.saya.akurasi) + ' m (maks. ' + akurasiMaks + ' m)');
            }
            var kurang = [];
            if (!pos.giat.bisa_checkin) {
                kurang.push('waktu');
            }
            if (!k.siap) {
                kurang.push('posisi');
            }
            if (!cek.foto) {
                kurang.push('foto');
            }
            tombolKirim.disabled = cek.mengirim || kurang.length > 0;
            tombolKirim.textContent = cek.mengirim ? 'Mengirim...'
                : (kurang.indexOf('foto') !== -1 && kurang.length === 1 ? 'Lampirkan foto dulu' : 'Kirim Check-in');
            perbaruiPeta(k.saya);
        }

        // Peta kecil: lingkaran pos dan posisi saya
        var peta = null, titikSaya = null, lingkaranAkurasi = null;
        function buatPeta() {
            if (!window.L) {
                petaEl.textContent = 'Peta tidak dapat dimuat.';
                return;
            }
            var L = window.L;
            var pusat = L.latLng(pos.latitude, pos.longitude);
            // Peta perlu titik awal sejak dibuat: tanpa itu Leaflet menunda pemasangan layer
            peta = L.map(petaEl, { attributionControl: false, scrollWheelZoom: false, center: pusat, zoom: 17 });
            pasangPetaDasar(L, peta, pos.peta_dasar);
            // Rute dan area pengamanan giat, di bawah lingkaran pos
            (pos.bentuk || []).forEach(function (b) {
                var gaya = b.jenis === 'area'
                    ? { color: b.warna, weight: 2, fillColor: b.warna, fillOpacity: 0.12 }
                    : { color: b.warna, weight: 4, opacity: 0.85 };
                var layer = b.jenis === 'area' ? L.polygon(b.titik, gaya) : L.polyline(b.titik, gaya);
                // Nama di baris pertama; panjang rute, atau luas dan keliling area, di baris kedua
                var ukuran = b.jenis === 'area' ? b.luas + ' · keliling ' + b.panjang : b.panjang;
                var label = el('span', { class: 'taktikal-label-bentuk' }, [
                    el('b', {}, (b.jenis === 'area' ? 'Area: ' : 'Rute: ') + b.nama),
                    el('small', {}, ukuran),
                ]);
                layer.bindTooltip(label, { sticky: true }).addTo(peta);
            });
            L.circle(pusat, {
                radius: pos.radius_m, color: WARNA_POS, weight: 2, fillOpacity: 0.12, interactive: false,
            }).addTo(peta);
            L.circleMarker(pusat, {
                radius: 5, color: WARNA_POS, fillColor: WARNA_POS, fillOpacity: 1, interactive: false,
            }).addTo(peta);
            peta.fitBounds(pusat.toBounds(pos.radius_m * 2), { padding: [20, 20] });
            pasangTombolLokasi(L);
            if (window.ResizeObserver) {
                var pengamat = new ResizeObserver(function () { if (peta) { peta.invalidateSize(); } });
                pengamat.observe(petaEl);
                var lepasPeta = function () { pengamat.disconnect(); };
                bersihkan.push(lepasPeta);
            }
        }
        // Lokasi penting di sekitar pos: tombol di peta, mati di awal, data diambil saat pertama dinyalakan
        var lapisanLokasi = null, lokasiTermuat = false;
        var POLA_WARNA_LOKASI = /^#[0-9a-fA-F]{6}$/, POLA_IKON_LOKASI = /^fa-[a-z-]+$/;
        function popupLokasi(lk) {
            var rincian = [];
            if (lk.alamat) { rincian.push(el('div', {}, lk.alamat)); }
            var kontak = [lk.kontak_nama, lk.kontak_telepon].filter(Boolean).join(' · ');
            var nomor = (lk.kontak_telepon || '').replace(/[^0-9+]/g, '');
            if (kontak) {
                rincian.push(el('div', {}, nomor
                    ? [lk.kontak_nama ? lk.kontak_nama + ' · ' : '', el('a', { href: 'tel:' + nomor }, lk.kontak_telepon)]
                    : kontak));
            }
            return el('div', { class: 'taktikal-popup-lokasi' }, [
                el('b', {}, lk.nama),
                el('small', {}, lk.kategori + ' · ' + jarakTeks(lk.jarak_m) + ' dari pos'),
                rincian,
            ]);
        }
        function isiLokasi(daftar) {
            var L = window.L;
            daftar.forEach(function (lk) {
                var warna = POLA_WARNA_LOKASI.test(lk.warna || '') ? lk.warna : '#1c4f8a';
                var ikon = POLA_IKON_LOKASI.test(lk.ikon || '') ? lk.ikon : 'fa-map-marker';
                L.marker([lk.latitude, lk.longitude], {
                    icon: L.divIcon({
                        className: 'taktikal-penanda',
                        html: el('span', { style: 'background:' + warna }, el('i', { class: 'fa ' + ikon })).outerHTML,
                        iconSize: [26, 26], iconAnchor: [13, 13], popupAnchor: [0, -13],
                    }),
                    keyboard: false,
                }).bindPopup(function () { return popupLokasi(lk); }, { minWidth: 180, maxWidth: 240 })
                    .addTo(lapisanLokasi);
            });
        }
        function pasangTombolLokasi(L) {
            lapisanLokasi = L.layerGroup();
            var Kontrol = L.Control.extend({
                options: { position: 'bottomleft' },
                onAdd: function () {
                    var tombol = el('button', { class: 'taktikal-tombol-lokasi', type: 'button', 'aria-pressed': 'false' }, [
                        el('i', { class: 'fa fa-map-marker' }), ' Lokasi Penting',
                    ]);
                    L.DomEvent.disableClickPropagation(tombol);
                    tombol.addEventListener('click', function () {
                        var nyala = !peta.hasLayer(lapisanLokasi);
                        tombol.classList.toggle('aktif', nyala);
                        tombol.setAttribute('aria-pressed', String(nyala));
                        if (!nyala) {
                            lapisanLokasi.remove();
                            return;
                        }
                        lapisanLokasi.addTo(peta);
                        if (!lokasiTermuat) {
                            lokasiTermuat = true;
                            ambil('/taktikal/api/pos/' + pos.id + '/lokasi').then(function (daftar) {
                                if (peta) { isiLokasi(daftar); }
                            }).catch(function () { lokasiTermuat = false; });
                        }
                    });
                    return tombol;
                },
            });
            new Kontrol().addTo(peta);
        }
        function perbaruiPeta(saya) {
            if (!peta || !saya) {
                return;
            }
            var L = window.L;
            var titik = [saya.lat, saya.lng];
            if (!titikSaya) {
                lingkaranAkurasi = L.circle(titik, {
                    radius: saya.akurasi, color: WARNA_SAYA, weight: 1, fillOpacity: 0.08, interactive: false,
                }).addTo(peta);
                titikSaya = L.circleMarker(titik, {
                    radius: 7, color: '#fff', weight: 2, fillColor: WARNA_SAYA, fillOpacity: 1, interactive: false,
                }).addTo(peta);
                peta.fitBounds(L.latLngBounds([titik, [pos.latitude, pos.longitude]]).pad(0.3), { maxZoom: 18 });
            } else {
                titikSaya.setLatLng(titik);
                lingkaranAkurasi.setLatLng(titik);
                lingkaranAkurasi.setRadius(saya.akurasi);
            }
        }

        // Daftar centang anggota
        function hitungHadir() {
            jumlahHadir.textContent = (cek.hadir.size + cek.tambahan.size) + '/' + (pos.anggota.length + cek.tambahan.size) + ' hadir';
        }
        function barisAnggota(a, tambahan) {
            var kotak = el('input', {
                type: 'checkbox', checked: tambahan || cek.hadir.has(a.id), disabled: tambahan,
                onchange: function (ev) {
                    if (ev.target.checked) {
                        cek.hadir.add(a.id);
                    } else {
                        cek.hadir.delete(a.id);
                    }
                    hitungHadir();
                },
            });
            return el('label', { class: 'taktikal-anggota-baris' }, [
                kotak,
                el('span', { class: 'taktikal-anggota-teks' }, [
                    el('span', { class: 'taktikal-anggota-nama' }, [a.pangkat, a.nama].filter(Boolean).join(' ')),
                    el('span', { class: 'taktikal-anggota-sub' }, [a.nrp, a.jabatan, a.satwil].filter(Boolean).join(' · ')),
                ]),
                tambahan ? el('button', {
                    class: 'taktikal-hapus', type: 'button', 'aria-label': 'Batalkan tambahan',
                    onclick: function (ev) {
                        ev.preventDefault();
                        cek.tambahan.delete(a.id);
                        gambarAnggota();
                    },
                }, '×') : (a.sumber === 'tambahan' ? lencana('tambahan', 'abu') : null),
            ]);
        }
        function gambarAnggota() {
            var isi = pos.anggota.map(function (a) { return barisAnggota(a, false); });
            cek.tambahan.forEach(function (p) { isi.push(barisAnggota(p, true)); });
            daftarAnggota.replaceChildren.apply(daftarAnggota, isi.length ? isi
                : [el('div', { class: 'taktikal-kartu-sub' }, 'Belum ada anggota di pos ini.')]);
            hitungHadir();
        }
        function centangSemua() {
            pos.anggota.forEach(function (a) { cek.hadir.add(a.id); });
            gambarAnggota();
        }

        // Tambah anggota dari master personel
        var jedaCari = null, urutanCari = 0;
        kotakCari.addEventListener('input', function () {
            clearTimeout(jedaCari);
            var kata = kotakCari.value.trim();
            if (kata.length < CARI_MIN) {
                hasilCari.replaceChildren();
                return;
            }
            jedaCari = setTimeout(function () {
                var nomor = ++urutanCari;
                ambil('/taktikal/api/pos/' + pos.id + '/cari?q=' + encodeURIComponent(kata)).then(function (daftar) {
                    if (nomor !== urutanCari) {
                        return;
                    }
                    var isi = daftar.map(function (p) {
                        var dipilih = cek.tambahan.has(p.id);
                        return el('div', { class: 'taktikal-hasil-baris' }, [
                            el('span', { class: 'taktikal-anggota-teks' }, [
                                el('span', { class: 'taktikal-anggota-nama' }, [p.pangkat, p.nama].filter(Boolean).join(' ')),
                                el('span', { class: 'taktikal-anggota-sub' }, [p.nrp, p.satwil].filter(Boolean).join(' · ')),
                            ]),
                            p.sudah_ditugaskan ? lencana('sudah ditugaskan', 'abu')
                                : el('button', {
                                    class: 'taktikal-tombol-kecil', type: 'button', disabled: dipilih,
                                    onclick: function () {
                                        cek.tambahan.set(p.id, p);
                                        kotakCari.value = '';
                                        hasilCari.replaceChildren();
                                        gambarAnggota();
                                    },
                                }, dipilih ? 'Ditambahkan' : 'Tambah'),
                        ]);
                    });
                    hasilCari.replaceChildren.apply(hasilCari, isi.length ? isi
                        : [el('div', { class: 'taktikal-kartu-sub' }, 'Tidak ditemukan.')]);
                }).catch(function (galat) {
                    if (nomor === urutanCari) {
                        hasilCari.replaceChildren(el('div', { class: 'taktikal-peringatan' }, galat.message));
                    }
                });
            }, 400);
        });

        // Foto wajib
        masukanFoto.addEventListener('change', function () {
            var berkas = masukanFoto.files && masukanFoto.files[0];
            masukanFoto.value = '';
            if (!berkas) {
                return;
            }
            pratinjau.replaceChildren(el('div', { class: 'taktikal-kartu-sub' }, 'Menyiapkan foto...'));
            kecilkanFoto(berkas).then(function (blob) {
                if (cek.urlFoto) {
                    URL.revokeObjectURL(cek.urlFoto);
                }
                cek.foto = blob;
                cek.urlFoto = URL.createObjectURL(blob);
                pratinjau.replaceChildren(el('img', { src: cek.urlFoto, alt: 'Foto check-in' }));
                perbaruiStatus();
            }).catch(function (galat) {
                pratinjau.replaceChildren(el('div', { class: 'taktikal-peringatan' }, galat.message));
            });
        });

        // Kirim
        tombolKirim.addEventListener('click', function () {
            var k = keadaanPosisi();
            if (tombolKirim.disabled || !k.saya) {
                return;
            }
            cek.mengirim = true;
            pesanKirim.className = 'taktikal-pesan-kirim';
            pesanKirim.textContent = '';
            perbaruiStatus();
            var isian = new FormData();
            isian.append('csrf_token', keadaan.csrf);
            isian.append('kunci', cek.kunci);
            isian.append('data', JSON.stringify({
                latitude: k.saya.lat, longitude: k.saya.lng, akurasi: k.saya.akurasi,
                hadir_ids: Array.from(cek.hadir), tambahan_ids: Array.from(cek.tambahan.keys()),
                catatan: catatan.value,
            }));
            isian.append('foto', cek.foto, 'foto.jpg');
            ambil('/taktikal/api/pos/' + pos.id + '/checkin', { method: 'POST', body: isian }).then(function (h) {
                // Kunci habis dipakai; kiriman berikutnya adalah check-in baru
                cek.kunci = kunciBaru();
                cek.mengirim = false;
                tampilkan(el('div', { class: 'taktikal-layar' }, [
                    kepala('Check-in', kembali),
                    el('main', { class: 'taktikal-isi' }, el('div', { class: 'taktikal-kosong' }, [
                        el('div', { class: 'taktikal-sukses' }, '✓'),
                        el('div', { class: 'taktikal-kosong-judul' }, 'Check-in tercatat'),
                        el('p', {}, pos.nama + ': ' + h.jumlah_hadir + ' dari ' + h.jumlah_anggota + ' personel hadir, pukul ' + waktu(h.waktu, 'jam') + '.'),
                        el('button', { class: 'taktikal-tombol', type: 'button', onclick: kembali }, 'Kembali ke daftar pos'),
                    ])),
                ]));
            }).catch(function (galat) {
                // Kunci dipertahankan: kirim ulang setelah sinyal putus tidak membuat data ganda
                cek.mengirim = false;
                pesanKirim.className = 'taktikal-pesan-kirim taktikal-peringatan';
                pesanKirim.textContent = galat.message;
                perbaruiStatus();
            });
        });

        var bersihkan = [];
        tampilkan(el('div', { class: 'taktikal-layar' }, [
            kepala('Check-in', kembali),
            el('main', { class: 'taktikal-isi' }, [
                el('div', { class: 'taktikal-ringkas' }, [
                    el('div', { class: 'taktikal-kartu-judul' }, pos.nama),
                    el('div', { class: 'taktikal-kartu-sub' }, pos.giat.nama),
                    pos.tugas ? el('div', { class: 'taktikal-kartu-sub' }, 'Tugas: ' + pos.tugas) : null,
                    pos.wilayah ? el('div', { class: 'taktikal-kartu-sub' }, pos.wilayah) : null,
                ]),
                petaEl,
                el('div', { class: 'taktikal-status' }, [baris.waktu, baris.posisi, baris.akurasi]),
                el('section', { class: 'taktikal-bagian' }, [
                    el('div', { class: 'taktikal-bagian-kepala' }, [
                        el('h2', {}, 'Anggota'), jumlahHadir,
                        el('button', { class: 'taktikal-tombol-kecil', type: 'button', onclick: centangSemua }, 'Centang semua'),
                    ]),
                    daftarAnggota,
                ]),
                el('section', { class: 'taktikal-bagian' }, [
                    el('h2', {}, 'Tambah anggota'),
                    kotakCari,
                    hasilCari,
                ]),
                el('section', { class: 'taktikal-bagian' }, [
                    el('h2', {}, 'Foto dokumentasi'),
                    pratinjau,
                    el('button', { class: 'taktikal-tombol taktikal-tombol-garis', type: 'button', onclick: function () { masukanFoto.click(); } }, 'Ambil foto'),
                    masukanFoto,
                ]),
                el('section', { class: 'taktikal-bagian' }, [el('h2', {}, 'Catatan'), catatan]),
                pesanKirim,
                tombolKirim,
            ]),
        ]));
        buatPeta();
        gambarAnggota();
        perbaruiStatus();
        bersihkan.push(dengarGps(perbaruiStatus));
        bersihkanLayar = function () {
            bersihkan.forEach(function (f) { f(); });
            if (peta) {
                peta.remove();
                peta = null;
                lapisanLokasi = null;
            }
            if (cek.urlFoto) {
                URL.revokeObjectURL(cek.urlFoto);
            }
        };
    }

    // ── Layar 4: dokumentasi giat ──────────────────────────────────────
    function ukuranTeks(byte) {
        return byte >= 1024 * 1024 ? (byte / 1024 / 1024).toFixed(1).replace('.', ',') + ' MB'
            : Math.max(1, Math.round(byte / 1024)) + ' KB';
    }

    function layarDokumentasi(giatId) {
        var nomor = ++urutanLayar;
        var kembaliKe = '#/';
        var kembali = function () { window.location.hash = kembaliKe; };
        mulaiGps();
        layarMemuat('Dokumentasi', kembali);
        var awal = keadaan.awal ? Promise.resolve(keadaan.awal) : ambil('/taktikal/api/awal').then(function (d) {
            keadaan.awal = d;
            keadaan.csrf = d.csrf;
            return d;
        });
        awal.then(function () {
            return ambil('/taktikal/api/giat/' + giatId + '/dokumentasi');
        }).then(function (data) {
            if (nomor !== urutanLayar) {
                return;
            }
            if (!data.giat.sudah_selesai) {
                kembaliKe = '#/giat/' + giatId;
            }
            bangunDokumentasi(data, kembali, nomor);
        }).catch(function (galat) {
            if (nomor === urutanLayar) {
                tampilkanGalat(galat, function () { layarDokumentasi(giatId); });
            }
        });
    }

    function bangunDokumentasi(data, kembali, nomor) {
        var g = data.giat;
        // Antrean berkas yang dipilih tetapi belum terkirim
        var antrean = [];
        var mengirim = false;
        var urlSementara = [];

        var wadahAntrean = el('div', { class: 'taktikal-dok-antrean' });
        var wadahDaftar = el('div', { class: 'taktikal-dok-daftar' });
        var jumlahDok = el('span', { class: 'taktikal-jumlah' });
        var pesanPilih = el('div', { class: 'taktikal-pesan-kirim', role: 'status' });
        var pesanKirim = el('div', { class: 'taktikal-pesan-kirim', role: 'status' });
        var pilihPos = el('select', { class: 'taktikal-masukan' }, [el('option', { value: '' }, 'Tanpa pos')].concat(
            data.pos.map(function (p) { return el('option', { value: p.id }, p.nama); })));
        var catatan = el('textarea', { class: 'taktikal-masukan', rows: 3, maxlength: 1000,
            placeholder: 'Keterangan atau catatan (opsional)' });
        var tombolKirim = el('button', { class: 'taktikal-tombol taktikal-tombol-utama', type: 'button' });

        function masukan(accept, capture, banyak) {
            var m = el('input', { type: 'file', accept: accept, capture: capture, multiple: banyak, class: 'taktikal-sembunyi' });
            m.addEventListener('change', function () {
                var berkas = Array.prototype.slice.call(m.files || []);
                m.value = '';
                tambahBerkas(berkas);
            });
            return m;
        }
        var masukanFoto = masukan('image/*', 'environment', false);
        var masukanVideo = masukan('video/*', 'environment', false);
        var masukanGaleri = masukan('image/*,video/*', null, true);

        function urlBaru(blob) {
            var url = URL.createObjectURL(blob);
            urlSementara.push(url);
            return url;
        }

        // Foto diperkecil di ponsel (hemat kuota); video dikirim apa adanya
        function tambahBerkas(daftar) {
            pesanPilih.className = 'taktikal-pesan-kirim';
            pesanPilih.textContent = '';
            var ditolak = [];
            var sisa = DOK_PER_KIRIM - antrean.length;
            if (daftar.length > sisa) {
                ditolak.push('Maksimal ' + DOK_PER_KIRIM + ' berkas sekali unggah.');
                daftar = daftar.slice(0, Math.max(0, sisa));
            }
            var tugas = daftar.map(function (b) {
                var jenis = (b.type || '').split('/')[0];
                if (jenis === 'video') {
                    if (b.size > VIDEO_MAKS_BYTE) {
                        ditolak.push(b.name + ': ukuran video maksimal 50 MB (' + ukuranTeks(b.size) + ').');
                        return null;
                    }
                    return Promise.resolve({ blob: b, nama: b.name || 'video', jenis: 'video' });
                }
                if (jenis === 'image') {
                    return kecilkanFoto(b).then(function (blob) {
                        return { blob: blob, nama: (b.name || 'foto').replace(/\.[^.]*$/, '') + '.jpg', jenis: 'foto' };
                    }).catch(function () {
                        ditolak.push((b.name || 'Foto') + ': foto tidak terbaca.');
                        return null;
                    });
                }
                ditolak.push((b.name || 'Berkas') + ': hanya foto atau video.');
                return null;
            });
            if (tugas.length) {
                pesanPilih.textContent = 'Menyiapkan berkas...';
            }
            Promise.all(tugas).then(function (hasil) {
                hasil.forEach(function (h) {
                    if (h) {
                        h.kunci = kunciBaru();
                        h.url = urlBaru(h.blob);
                        h.galat = '';
                        antrean.push(h);
                    }
                });
                pesanPilih.className = 'taktikal-pesan-kirim' + (ditolak.length ? ' taktikal-peringatan' : '');
                pesanPilih.textContent = ditolak.join(' ');
                gambarAntrean();
            });
        }

        function gambarAntrean() {
            wadahAntrean.replaceChildren.apply(wadahAntrean, antrean.map(function (h) {
                var media = h.jenis === 'foto'
                    ? el('img', { src: h.url, alt: h.nama })
                    : el('video', { src: h.url, muted: true, preload: 'metadata', playsinline: true });
                return el('div', { class: 'taktikal-dok-antre' + (h.galat ? ' taktikal-dok-antre-galat' : '') }, [
                    media,
                    h.jenis === 'video' ? el('span', { class: 'taktikal-dok-tanda' }, '▶') : null,
                    el('span', { class: 'taktikal-dok-ukuran' }, ukuranTeks(h.blob.size)),
                    h.status ? el('span', { class: 'taktikal-dok-status' }, h.status) : null,
                    mengirim ? null : el('button', {
                        class: 'taktikal-dok-buang', type: 'button', 'aria-label': 'Batalkan berkas ini',
                        onclick: function () {
                            antrean = antrean.filter(function (x) { return x !== h; });
                            gambarAntrean();
                        },
                    }, '×'),
                ]);
            }));
            perbaruiTombol();
        }

        function perbaruiTombol() {
            tombolKirim.disabled = mengirim || !antrean.length || !g.bisa_unggah;
            tombolKirim.textContent = mengirim ? 'Mengunggah...'
                : (antrean.length ? 'Unggah ' + antrean.length + ' berkas' : 'Pilih foto atau video dulu');
        }

        // Berkas dikirim satu per satu; yang gagal tetap di antrean dengan kuncinya untuk dikirim ulang
        function kirimSemua() {
            if (tombolKirim.disabled) {
                return;
            }
            mengirim = true;
            pesanKirim.className = 'taktikal-pesan-kirim';
            pesanKirim.textContent = '';
            var gagal = [];
            var urutan = antrean.slice();
            var i = 0;
            function berikutnya() {
                if (nomor !== urutanLayar) {
                    return Promise.resolve();
                }
                if (i >= urutan.length) {
                    return Promise.resolve();
                }
                var h = urutan[i++];
                h.status = 'Mengunggah ' + i + '/' + urutan.length;
                h.galat = '';
                gambarAntrean();
                var saya = keadaan.posisi;
                var isian = new FormData();
                isian.append('csrf_token', keadaan.csrf);
                isian.append('kunci', h.kunci);
                isian.append('data', JSON.stringify({
                    pos_id: pilihPos.value ? Number(pilihPos.value) : null,
                    catatan: catatan.value,
                    latitude: saya ? saya.lat : null, longitude: saya ? saya.lng : null,
                }));
                isian.append('berkas', h.blob, h.nama);
                return ambil('/taktikal/api/giat/' + g.id + '/dokumentasi', { method: 'POST', body: isian }).then(function (dok) {
                    antrean = antrean.filter(function (x) { return x !== h; });
                    data.dokumentasi.unshift(dok);
                    gambarDaftar();
                }).catch(function (galat) {
                    h.status = 'Gagal';
                    h.galat = galat.message;
                    gagal.push(h.nama + ': ' + galat.message);
                }).then(berikutnya);
            }
            gambarAntrean();
            berikutnya().then(function () {
                if (nomor !== urutanLayar) {
                    return;
                }
                mengirim = false;
                antrean.forEach(function (h) { h.status = h.galat ? 'Gagal' : ''; });
                if (gagal.length) {
                    pesanKirim.className = 'taktikal-pesan-kirim taktikal-peringatan';
                    pesanKirim.textContent = gagal.join(' ');
                } else {
                    pesanKirim.className = 'taktikal-pesan-kirim taktikal-baik';
                    pesanKirim.textContent = '✓ Dokumentasi terunggah.';
                    catatan.value = '';
                }
                gambarAntrean();
            });
        }
        tombolKirim.addEventListener('click', kirimSemua);

        function hapus(d, tombol) {
            if (!window.confirm('Hapus dokumentasi ini?')) {
                return;
            }
            tombol.disabled = true;
            var isian = new FormData();
            isian.append('csrf_token', keadaan.csrf);
            ambil('/taktikal/api/dokumentasi/' + d.id + '/hapus', { method: 'POST', body: isian }).then(function () {
                data.dokumentasi = data.dokumentasi.filter(function (x) { return x.id !== d.id; });
                gambarDaftar();
            }).catch(function (galat) {
                tombol.disabled = false;
                window.alert(galat.message);
            });
        }

        function gambarDaftar() {
            jumlahDok.textContent = data.dokumentasi.length + ' berkas';
            var isi = data.dokumentasi.map(function (d) {
                var media = d.jenis === 'foto'
                    ? el('a', { href: d.url, target: '_blank', rel: 'noopener' },
                        el('img', { src: d.pratinjau, alt: d.catatan || 'Foto dokumentasi', loading: 'lazy' }))
                    : el('video', { src: d.url, controls: true, preload: 'metadata', playsinline: true });
                var tombolHapus = null;
                if (d.bisa_hapus) {
                    tombolHapus = el('button', { class: 'taktikal-tombol-kecil', type: 'button' }, 'Hapus');
                    tombolHapus.addEventListener('click', function () { hapus(d, tombolHapus); });
                }
                return el('div', { class: 'taktikal-dok-kartu' }, [
                    el('div', { class: 'taktikal-dok-media' }, media),
                    el('div', { class: 'taktikal-dok-teks' }, [
                        d.catatan ? el('div', { class: 'taktikal-dok-catatan' }, d.catatan) : null,
                        el('div', { class: 'taktikal-anggota-sub' },
                            [waktu(d.waktu), d.pengunggah, d.pos].filter(Boolean).join(' · ')),
                        tombolHapus,
                    ]),
                ]);
            });
            wadahDaftar.replaceChildren.apply(wadahDaftar, isi.length ? isi
                : [el('div', { class: 'taktikal-kartu-sub' }, 'Belum ada dokumentasi untuk giat ini.')]);
        }

        var bagianUnggah = g.bisa_unggah ? el('section', { class: 'taktikal-bagian' }, [
            el('h2', {}, 'Unggah dokumentasi'),
            el('div', { class: 'taktikal-dok-pilih' }, [
                el('button', { class: 'taktikal-tombol taktikal-tombol-garis', type: 'button', onclick: function () { masukanFoto.click(); } }, 'Ambil foto'),
                el('button', { class: 'taktikal-tombol taktikal-tombol-garis', type: 'button', onclick: function () { masukanVideo.click(); } }, 'Rekam video'),
                el('button', { class: 'taktikal-tombol taktikal-tombol-garis', type: 'button', onclick: function () { masukanGaleri.click(); } }, 'Galeri'),
            ]),
            masukanFoto, masukanVideo, masukanGaleri,
            pesanPilih,
            wadahAntrean,
            el('label', { class: 'taktikal-label' }, 'Pos'),
            pilihPos,
            el('label', { class: 'taktikal-label' }, 'Catatan'),
            catatan,
            pesanKirim,
            tombolKirim,
        ]) : el('div', { class: 'taktikal-peringatan' }, g.pesan_unggah);

        tampilkan(el('div', { class: 'taktikal-layar' }, [
            kepala('Dokumentasi', kembali),
            el('main', { class: 'taktikal-isi' }, [
                el('div', { class: 'taktikal-ringkas' }, [
                    el('div', { class: 'taktikal-kartu-judul' }, g.nama),
                    el('div', { class: 'taktikal-kartu-sub' }, waktu(g.mulai) + ' – ' + waktu(g.selesai, 'jam')),
                ]),
                bagianUnggah,
                el('section', { class: 'taktikal-bagian' }, [
                    el('div', { class: 'taktikal-bagian-kepala' }, [el('h2', {}, 'Dokumentasi giat'), jumlahDok]),
                    wadahDaftar,
                ]),
            ]),
        ]));
        gambarAntrean();
        gambarDaftar();
        bersihkanLayar = function () {
            urlSementara.forEach(function (u) { URL.revokeObjectURL(u); });
        };
    }

    // ── Rute ───────────────────────────────────────────────────────────
    function rute() {
        if (bersihkanLayar) {
            bersihkanLayar();
            bersihkanLayar = null;
        }
        var h = window.location.hash, m;
        if ((m = h.match(/^#\/pos\/(\d+)$/))) {
            layarCheckin(Number(m[1]));
        } else if ((m = h.match(/^#\/giat\/(\d+)\/dokumentasi$/))) {
            layarDokumentasi(Number(m[1]));
        } else if ((m = h.match(/^#\/giat\/(\d+)$/))) {
            layarPos(Number(m[1]));
        } else {
            layarGiat();
        }
    }

    // ── PWA ────────────────────────────────────────────────────────────
    if ('serviceWorker' in navigator) {
        navigator.serviceWorker.register('/taktikal/sw.js', { scope: '/taktikal' }).catch(function () {
            // Tanpa service worker aplikasi tetap berjalan; hanya tidak bisa dipasang
        });
    }
    window.addEventListener('beforeinstallprompt', function (ev) {
        ev.preventDefault();
        keadaan.pasang = ev;
        tombolPasang.hidden = false;
    });
    window.addEventListener('appinstalled', function () {
        keadaan.pasang = null;
        tombolPasang.hidden = true;
    });

    window.addEventListener('hashchange', rute);
    rute();
})();
