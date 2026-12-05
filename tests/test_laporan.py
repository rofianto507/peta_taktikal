"""Laporan PDF giat: isi laporan, gambar peta statis, peta dasar laporan, dan hak akses.

Tes tidak bergantung pada data demo dan tidak mengakses internet: pengambilan ubin peta diganti tiruan.
"""
import base64
import io
from datetime import timedelta
from unittest.mock import patch

from PIL import Image

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.peta_taktikal.models import peta_statis
from odoo.addons.peta_taktikal.models.pengaturan import PARAM_PETA_LAPORAN


def ubin_tiruan(url):
    return Image.new('RGB', (256, 256), (200, 220, 200))


@tagged('post_install', '-at_install', 'peta_taktikal')
class TestLaporan(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Satwil = cls.env['taktikal.satwil']
        polda = Satwil.create({'name': 'Polda Uji Lap', 'tingkat': 'POLDA'})
        cls.polres_a = Satwil.create({'name': 'Polres Lap A', 'tingkat': 'POLRES', 'parent_id': polda.id})
        cls.polres_b = Satwil.create({'name': 'Polres Lap B', 'tingkat': 'POLRES', 'parent_id': polda.id})
        Personel = cls.env['taktikal.personel']
        cls.p1 = Personel.create({'nrp': '50000001', 'name': 'Lap Satu', 'pangkat': 'Bripka',
                                  'jabatan': 'Banit', 'satwil_id': cls.polres_a.id})
        cls.p_bko = Personel.create({'nrp': '50000009', 'name': 'Lap BKO', 'pangkat': 'Bripda',
                                     'satwil_id': cls.polres_b.id})
        grup = 'base.group_user,peta_taktikal.%s'
        cls.admin_a = new_test_user(cls.env, login='uji.lap.admin.a', groups=grup % 'group_admin_satwil',
                                    taktikal_satwil_id=cls.polres_a.id)
        cls.admin_b = new_test_user(cls.env, login='uji.lap.admin.b', groups=grup % 'group_admin_satwil',
                                    taktikal_satwil_id=cls.polres_b.id)
        mulai = fields.Datetime.now() + timedelta(days=1)
        cls.giat = cls.env['taktikal.giat'].create({
            'name': 'Giat Laporan Uji', 'satwil_id': cls.polres_a.id, 'lokasi': 'Alun-alun',
            'waktu_mulai': mulai, 'waktu_selesai': mulai + timedelta(hours=4),
            'pos_ids': [(0, 0, {'name': 'Pos Utara', 'tugas': 'Penjagaan', 'latitude': -7.78, 'longitude': 110.37,
                                'radius_m': 80, 'personel_ids': [(6, 0, (cls.p1 | cls.p_bko).ids)]}),
                        (0, 0, {'name': 'Pos Selatan', 'latitude': -7.79, 'longitude': 110.37})],
            'bentuk_ids': [(0, 0, {'name': 'Rute Kirab', 'jenis': 'rute',
                                   'koordinat': '[[-7.78, 110.37], [-7.785, 110.372], [-7.79, 110.37]]'}),
                           (0, 0, {'name': 'Area Steril', 'jenis': 'area', 'warna': 'merah"><script>',
                                   'koordinat': '[[-7.781, 110.369], [-7.781, 110.371], [-7.783, 110.37]]'})],
        })

    def isi(self, user=None):
        Laporan = self.env['report.peta_taktikal.laporan_giat']
        if user:
            Laporan = Laporan.with_user(user)
        with patch.object(peta_statis, 'ambil_ubin', ubin_tiruan):
            return Laporan._get_report_values(self.giat.ids)['laporan'][self.giat.id]

    def test_isi_laporan(self):
        isi = self.isi(self.admin_a)
        self.assertEqual([(p['label'], p['nama'], p['jumlah_anggota']) for p in isi['pos']],
                         [('1', 'Pos Utara', 2), ('2', 'Pos Selatan', 0)])
        # Nama personel BKO dari satwil lain tetap tercetak
        self.assertEqual([a['nama'] for a in isi['pos'][0]['anggota']], ['Bripka Lap Satu', 'Bripda Lap BKO'])
        self.assertEqual([(b['label'], b['jenis_label']) for b in isi['bentuk']],
                         [('A', 'Rute'), ('B', 'Area Pengamanan')])
        # Warna yang bukan kode heksa diganti warna bawaan sebelum masuk atribut style
        self.assertEqual(isi['bentuk'][1]['warna'], '#c92a2a')
        self.assertIn(('Pos', 2), isi['rekap'])
        self.assertTrue(isi['peta'].startswith('data:image/jpeg;base64,'))
        self.assertEqual(isi['tahap_kode'], 'draf')

    def test_pelaksanaan_giat_selesai(self):
        # Giat yang belum selesai tidak memuat grafik dan dokumentasi
        self.assertFalse(self.isi()['pelaksanaan'])
        mulai = fields.Datetime.now() - timedelta(hours=6)
        self.giat.write({'waktu_mulai': mulai, 'waktu_selesai': mulai + timedelta(hours=3)})
        self.giat.sudo().write({'state': 'siap'})
        pos_utara, pos_selatan = self.giat.pos_ids
        anggota = pos_utara.anggota_ids[0]
        anggota.sudo().write({'hadir': True, 'waktu_hadir': mulai + timedelta(minutes=10)})
        self.env['taktikal.checkin'].create({'pos_id': pos_utara.id, 'user_id': self.env.uid,
                                             'waktu': mulai + timedelta(minutes=10), 'jumlah_hadir': 1,
                                             'jumlah_anggota': 2, 'jarak_m': 12.4, 'akurasi_m': 8,
                                             'catatan': 'Aman'})
        foto = io.BytesIO()
        Image.new('RGB', (800, 600), (40, 80, 120)).save(foto, 'WEBP')
        Dok = self.env['taktikal.dokumentasi']
        Dok.create({'giat_id': self.giat.id, 'pos_id': pos_utara.id, 'berkas': base64.b64encode(foto.getvalue()),
                    'catatan': 'Situasi pintu utara'})
        Dok.create({'giat_id': self.giat.id, 'berkas': base64.b64encode(b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 64)})

        lak = self.isi(self.admin_a)['pelaksanaan']
        self.assertEqual({k['kode']: k['jumlah'] for k in lak['komposisi']},
                         {'lengkap': 0, 'sebagian': 1, 'belum': 1})
        self.assertEqual([(k['nama'], k['hadir'], k['anggota'], k['persen']) for k in lak['kehadiran']],
                         [('Pos Utara', 1, 2, 50), ('Pos Selatan', 0, 0, 0)])
        self.assertEqual((lak['tren']['satuan'], lak['tren']['total_checkin'], lak['tren']['total_hadir']),
                         ('jam', 1, 1))
        self.assertEqual([(c['pos'], c['hadir'], c['jarak']) for c in lak['checkin']], [('Pos Utara', '1/2', '12 m')])
        # Foto WebP diubah ke JPEG agar bisa dicetak; video dicantumkan sebagai daftar
        self.assertEqual(len(lak['foto']), 1)
        self.assertTrue(lak['foto'][0]['gambar'].startswith('data:image/jpeg;base64,'))
        self.assertEqual(len(lak['video']), 1)
        with patch.object(peta_statis, 'ambil_ubin', ubin_tiruan):
            html = self.env['ir.actions.report']._render_qweb_html(
                'peta_taktikal.laporan_giat', self.giat.ids)[0].decode()
        for teks in ('Hasil Pelaksanaan', 'Kehadiran per Pos', 'Riwayat Check-in', 'Situasi pintu utara'):
            self.assertIn(teks, html)

    def test_html_laporan(self):
        with patch.object(peta_statis, 'ambil_ubin', ubin_tiruan):
            html = self.env['ir.actions.report'].with_user(self.admin_a)._render_qweb_html(
                'peta_taktikal.laporan_giat', self.giat.ids)[0].decode()
        for teks in ('LAPORAN GIAT PENGAMANAN', 'Giat Laporan Uji', 'Pos Utara', 'Bripda Lap BKO', 'Rute Kirab',
                     '50000001', 'data:image/jpeg;base64,'):
            self.assertIn(teks, html)
        self.assertNotIn('<script>', html)

    def test_akses(self):
        with self.assertRaises(AccessError):
            self.isi(self.admin_b)

    def test_gambar_peta(self):
        pos = [{'label': '1', 'lat': -7.78, 'lng': 110.37, 'radius_m': 100}]
        bentuk = [{'label': 'A', 'jenis': 'rute', 'warna': '#e8590c', 'titik': [[-7.78, 110.37], [-7.79, 110.38]]}]
        dasar = {'url': 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
                 'opsi': {'maxZoom': 19, 'attribution': '&copy; <a href="#">OpenStreetMap</a>'}}
        with patch.object(peta_statis, 'ambil_ubin', ubin_tiruan):
            data = peta_statis.gambar_peta(pos, bentuk, dasar)
        self.assertEqual(Image.open(io.BytesIO(data)).size, (peta_statis.LEBAR, peta_statis.TINGGI))
        # Ubin gagal semua: gambar tetap dibuat
        with patch.object(peta_statis, 'ambil_ubin', lambda url: None):
            self.assertTrue(peta_statis.gambar_peta(pos, bentuk, dasar))
        self.assertIsNone(peta_statis.gambar_peta([], [], dasar))
        # Titik berjauhan memakai zoom lebih kecil
        dekat = peta_statis.pilih_zoom([(-7.78, 110.37, 0), (-7.781, 110.371, 0)], 1600, 900, 18)
        jauh = peta_statis.pilih_zoom([(-7.78, 110.37, 0), (-7.95, 110.6, 0)], 1600, 900, 18)
        self.assertGreater(dekat, jauh)
        self.assertEqual(peta_statis.teks_atribusi(dasar['opsi']['attribution']), '© OpenStreetMap')
        self.assertEqual(peta_statis.url_ubin(dasar['url'], 3, 4, 5), 'https://a.tile.openstreetmap.org/3/4/5.png')

    def test_peta_dasar_laporan(self):
        Param = self.env['ir.config_parameter'].sudo()
        Pengaturan = self.env['taktikal.pengaturan']
        for kunci in ('peta_taktikal.kunci_maptiler', PARAM_PETA_LAPORAN):
            Param.set_param(kunci, False)
        self.assertEqual(Pengaturan._peta_dasar_laporan()['nama'], 'Jalan')
        Param.set_param(PARAM_PETA_LAPORAN, 'Satelit')
        self.assertEqual(Pengaturan._peta_dasar_laporan()['nama'], 'Satelit')
        # Penyedia berkunci tanpa kunci: kembali ke Jalan
        Param.set_param(PARAM_PETA_LAPORAN, 'MapTiler Jalan')
        self.assertEqual(Pengaturan._peta_dasar_laporan()['nama'], 'Jalan')
        Param.set_param('peta_taktikal.kunci_maptiler', 'kunci-palsu')
        self.assertEqual(Pengaturan._peta_dasar_laporan()['nama'], 'MapTiler Jalan')
