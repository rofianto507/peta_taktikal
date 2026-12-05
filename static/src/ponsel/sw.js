/* Service worker aplikasi ponsel Peta Taktikal. Disajikan controller di /taktikal/sw.js
 * dengan __VERSI__ diganti penanda versi berkas aplikasi.
 *
 * - Hanya kerangka tampilan yang disimpan di cache. Data (/taktikal/api/) tidak pernah disimpan
 *   dan kiriman (POST) tidak pernah disentuh: aplikasi hanya bekerja saat online.
 * - Database ini dipakai bersama modul lain: hanya cache berawalan "taktikal-" yang dihapus.
 */
'use strict';

var AWALAN = 'taktikal-';
var CACHE = AWALAN + 'v' + __VERSI__;
// Halaman /taktikal tidak disimpan di sini (bisa jadi halaman login); disimpan saat berhasil dibuka
var KERANGKA = [
    '/peta_taktikal/static/src/ponsel/app.css?v=' + __VERSI__,
    '/peta_taktikal/static/src/ponsel/app.js?v=' + __VERSI__,
    '/peta_taktikal/static/lib/leaflet/leaflet.css?v=' + __VERSI__,
    '/peta_taktikal/static/lib/leaflet/leaflet.js?v=' + __VERSI__,
    '/peta_taktikal/static/src/ponsel/ikon/ikon-192.png',
];

self.addEventListener('install', function (ev) {
    ev.waitUntil(caches.open(CACHE).then(function (c) {
        return c.addAll(KERANGKA.map(function (u) { return new Request(u, { credentials: 'same-origin' }); }));
    }).then(function () { return self.skipWaiting(); }));
});

self.addEventListener('activate', function (ev) {
    ev.waitUntil(caches.keys().then(function (nama) {
        return Promise.all(nama.filter(function (n) {
            return n.indexOf(AWALAN) === 0 && n !== CACHE;
        }).map(function (n) { return caches.delete(n); }));
    }).then(function () { return self.clients.claim(); }));
});

self.addEventListener('fetch', function (ev) {
    var req = ev.request;
    var url = new URL(req.url);
    // Foto dan video dokumentasi (/web/) langsung dari server, tidak lewat cache
    if (req.method !== 'GET' || url.origin !== self.location.origin || url.pathname.indexOf('/taktikal/api/') === 0
            || url.pathname.indexOf('/web/') === 0) {
        return;
    }
    // Halaman: utamakan jaringan (sesi login diperiksa server); cache hanya bila tidak ada sinyal
    if (req.mode === 'navigate') {
        if (url.pathname !== '/taktikal') {
            return;
        }
        ev.respondWith(fetch(req).then(function (res) {
            if (res.ok && !res.redirected) {
                var salinan = res.clone();
                caches.open(CACHE).then(function (c) { c.put('/taktikal', salinan); });
            }
            return res;
        }).catch(function () {
            return caches.match('/taktikal');
        }));
        return;
    }
    // Aset kerangka: dari cache bila ada (nama berkas sudah memuat versi)
    ev.respondWith(caches.match(req).then(function (ada) {
        return ada || fetch(req);
    }));
});
