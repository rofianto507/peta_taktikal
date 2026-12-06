"""Jalur data aplikasi ponsel (/taktikal/api). Aturan bisnis ada di models/ponsel.py.

- Rute kirim memakai type='http' agar token CSRF diperiksa Odoo (rute JSON Odoo tidak memeriksanya).
- Kegagalan di tengah penyimpanan dibatalkan seluruhnya lewat savepoint.
- Pesan AccessError bawaan Odoo bisa memuat rincian teknis, jadi tidak diteruskan ke ponsel.
"""
import json
import os

from psycopg2 import IntegrityError

from odoo import http
from odoo.exceptions import AccessError, MissingError, UserError
from odoo.http import request
from odoo.tools import mute_logger

from odoo.addons.peta_taktikal.models.dokumentasi import VIDEO_MAKS_BYTE

ISIAN_MAKS = 64 * 1024


def baca_isian(data):
    """Isian JSON (objek) dari formulir kiriman ponsel."""
    if not isinstance(data, str) or len(data) > ISIAN_MAKS:
        raise UserError('Isian tidak terbaca.')
    try:
        nilai = json.loads(data)
    except ValueError:
        raise UserError('Isian tidak terbaca.') from None
    if not isinstance(nilai, dict):
        raise UserError('Isian tidak terbaca.')
    return nilai


def jawab(data=None, status=200, galat=None):
    isi = {'ok': True, 'data': data} if galat is None else {'ok': False, 'galat': galat}
    return request.make_json_response(isi, status=status, headers=[('Cache-Control', 'no-store')])


def jalankan(fungsi):
    try:
        with mute_logger('odoo.sql_db'), request.env.cr.savepoint():
            hasil = fungsi(request.env['taktikal.ponsel'])
            request.env.flush_all()
        return jawab(hasil)
    except AccessError:
        return jawab(status=403, galat='Data tidak ditemukan atau Anda tidak berwenang.')
    except MissingError:
        return jawab(status=404, galat='Data tidak ditemukan.')
    except IntegrityError:
        return jawab(status=409, galat='Data tidak memenuhi ketentuan atau sudah pernah dikirim. Muat ulang.')
    except UserError as galat:
        return jawab(status=400, galat=str(galat))


FOLDER_PONSEL = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'src', 'ponsel')
IKON = '/peta_taktikal/static/src/ponsel/ikon/'


def versi_aset():
    """Penanda versi berkas aplikasi agar ponsel tidak memakai salinan lama dari cache."""
    return str(max(int(os.path.getmtime(os.path.join(FOLDER_PONSEL, nama)))
                   for nama in ('app.js', 'app.css', 'sw.js')))


class Ponsel(http.Controller):

    @http.route('/taktikal', type='http', auth='user', methods=['GET'])
    def halaman(self):
        return request.render('peta_taktikal.ponsel_halaman', {'versi': versi_aset()},
                              headers=[('Cache-Control', 'no-store')])

    # ── PWA: manifest dan service worker (tanpa data; boleh diambil tanpa login) ──
    @http.route('/taktikal/manifest.webmanifest', type='http', auth='public', methods=['GET'])
    def manifest(self):
        isi = {
            'name': 'Peta Taktikal', 'short_name': 'Taktikal',
            'description': 'Check-in kehadiran personel di pos pengamanan',
            'id': '/taktikal', 'start_url': '/taktikal', 'scope': '/taktikal',
            'display': 'standalone', 'orientation': 'portrait',
            'background_color': '#f2f4f7', 'theme_color': '#1c3f6e', 'lang': 'id',
            'icons': [
                {'src': IKON + 'ikon-192.png', 'sizes': '192x192', 'type': 'image/png'},
                {'src': IKON + 'ikon-512.png', 'sizes': '512x512', 'type': 'image/png'},
            ],
        }
        return request.make_response(json.dumps(isi), headers=[
            ('Content-Type', 'application/manifest+json'), ('Cache-Control', 'no-cache')])

    @http.route('/taktikal/sw.js', type='http', auth='public', methods=['GET'])
    def service_worker(self):
        with open(os.path.join(FOLDER_PONSEL, 'sw.js'), encoding='utf-8') as berkas:
            isi = berkas.read().replace('__VERSI__', json.dumps(versi_aset()))
        return request.make_response(isi, headers=[
            ('Content-Type', 'text/javascript; charset=utf-8'),
            # Berkas ada di /taktikal/ tetapi halamannya /taktikal (tanpa garis miring)
            ('Service-Worker-Allowed', '/taktikal'),
            ('Cache-Control', 'no-cache')])

    @http.route('/taktikal/api/awal', type='http', auth='user', methods=['GET'])
    def awal(self):
        def isi(api):
            return dict(api.awal(), csrf=request.csrf_token())
        return jalankan(isi)

    @http.route('/taktikal/api/giat/<int:giat_id>/pos', type='http', auth='user', methods=['GET'])
    def daftar_pos(self, giat_id, lat=None, lng=None, **_lain):
        return jalankan(lambda api: api.daftar_pos(giat_id, lat, lng))

    @http.route('/taktikal/api/pos/<int:pos_id>', type='http', auth='user', methods=['GET'])
    def detail_pos(self, pos_id):
        return jalankan(lambda api: api.detail_pos(pos_id))

    @http.route('/taktikal/api/pos/<int:pos_id>/lokasi', type='http', auth='user', methods=['GET'])
    def lokasi_sekitar(self, pos_id):
        return jalankan(lambda api: api.lokasi_sekitar(pos_id))

    @http.route('/taktikal/api/pos/<int:pos_id>/cari', type='http', auth='user', methods=['GET'])
    def cari_personel(self, pos_id, q='', **_lain):
        return jalankan(lambda api: api.cari_personel(pos_id, q))

    @http.route('/taktikal/api/pos/<int:pos_id>/checkin', type='http', auth='user', methods=['POST'])
    def checkin(self, pos_id, data=None, kunci=None, **_lain):
        berkas = request.httprequest.files.get('foto')

        def isi(api):
            nilai = baca_isian(data)
            # Dibaca sedikit melebihi batas agar foto yang terlalu besar tetap terdeteksi
            foto = berkas.read(5 * 1024 * 1024 + 1) if berkas else None
            return api.checkin(
                pos_id, kunci,
                latitude=nilai.get('latitude'), longitude=nilai.get('longitude'),
                akurasi=nilai.get('akurasi'), hadir_ids=nilai.get('hadir_ids'),
                tambahan_ids=nilai.get('tambahan_ids'), foto=foto, catatan=nilai.get('catatan'))
        return jalankan(isi)

    # ── Dokumentasi giat ──────────────────────────────────────────────────
    @http.route('/taktikal/api/giat/<int:giat_id>/dokumentasi', type='http', auth='user', methods=['GET'])
    def daftar_dokumentasi(self, giat_id):
        return jalankan(lambda api: api.daftar_dokumentasi(giat_id))

    @http.route('/taktikal/api/giat/<int:giat_id>/dokumentasi', type='http', auth='user', methods=['POST'])
    def unggah_dokumentasi(self, giat_id, data=None, kunci=None, **_lain):
        berkas = request.httprequest.files.get('berkas')

        def isi(api):
            nilai = baca_isian(data)
            # Dibaca sedikit melebihi batas video agar berkas yang terlalu besar tetap terdeteksi
            isi_berkas = berkas.read(VIDEO_MAKS_BYTE + 1) if berkas else None
            return api.unggah_dokumentasi(
                giat_id, kunci, berkas=isi_berkas, nama_berkas=berkas.filename if berkas else None,
                pos_id=nilai.get('pos_id'), catatan=nilai.get('catatan'),
                latitude=nilai.get('latitude'), longitude=nilai.get('longitude'))
        return jalankan(isi)

    @http.route('/taktikal/api/dokumentasi/<int:dok_id>/hapus', type='http', auth='user', methods=['POST'])
    def hapus_dokumentasi(self, dok_id, **_lain):
        return jalankan(lambda api: api.hapus_dokumentasi(dok_id))
