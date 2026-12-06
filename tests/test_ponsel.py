"""Tahap C: API aplikasi ponsel, riwayat check-in, dan cakupan petugas (satwil sendiri, tanpa jajaran).

Tes tidak bergantung pada data demo.
"""
import base64
import io
import json
import re
from datetime import timedelta

from PIL import Image

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import HttpCase, TransactionCase, new_test_user, tagged

TITIK_POS = (-7.780000, 110.370000)
DEKAT = (-7.780300, 110.370000)       # ±33 m dari pos
JAUH = (-7.790000, 110.370000)        # ±1,1 km dari pos


def foto_png():
    berkas = io.BytesIO()
    Image.new('RGB', (4, 4), 'navy').save(berkas, 'PNG')
    return berkas.getvalue()


class DasarPonsel:

    @classmethod
    def siapkan(cls, env):
        Satwil = env['taktikal.satwil']
        cls.polda = Satwil.create({'name': 'Polda Uji', 'tingkat': 'POLDA'})
        cls.polres_a = Satwil.create({'name': 'Polres Uji A', 'tingkat': 'POLRES', 'parent_id': cls.polda.id})
        cls.polres_b = Satwil.create({'name': 'Polres Uji B', 'tingkat': 'POLRES', 'parent_id': cls.polda.id})
        cls.polsek_a1 = Satwil.create({'name': 'Polsek Uji A1', 'tingkat': 'POLSEK', 'parent_id': cls.polres_a.id})

        Personel = env['taktikal.personel']
        cls.p_a = Personel.create({'nrp': '30000001', 'name': 'Uji Satu', 'satwil_id': cls.polres_a.id})
        cls.p_a2 = Personel.create({'nrp': '30000002', 'name': 'Uji Dua', 'satwil_id': cls.polres_a.id})
        cls.p_b = Personel.create({'nrp': '30000003', 'name': 'Uji Tiga BKO', 'satwil_id': cls.polres_b.id})

        def user(login, peran, satwil):
            return new_test_user(env, login=login, groups='base.group_user,peta_taktikal.%s' % peran,
                                 taktikal_satwil_id=satwil.id)
        cls.petugas_a = user('uji.p.petugas.a', 'group_petugas', cls.polres_a)
        cls.petugas_a1 = user('uji.p.petugas.a1', 'group_petugas', cls.polsek_a1)
        cls.pimpinan_a = user('uji.p.pimpinan.a', 'group_pimpinan', cls.polres_a)
        cls.admin_a = user('uji.p.admin.a', 'group_admin_satwil', cls.polres_a)

        cls.giat_a = cls._giat(env, 'Giat Berlangsung A', cls.polres_a, mulai_jam=-1)
        cls.pos_a = cls.giat_a.pos_ids[0]
        cls.pos_a.personel_ids = cls.p_a | cls.p_a2
        cls.giat_a1 = cls._giat(env, 'Giat Polsek A1', cls.polsek_a1, mulai_jam=-1)

    @classmethod
    def _giat(cls, env, name, satwil, mulai_jam, state='siap'):
        mulai = fields.Datetime.now() + timedelta(hours=mulai_jam)
        giat = env['taktikal.giat'].create({
            'name': name, 'satwil_id': satwil.id, 'waktu_mulai': mulai, 'waktu_selesai': mulai + timedelta(hours=4),
            'pos_ids': [(0, 0, {'name': 'Pos %s' % name, 'latitude': TITIK_POS[0], 'longitude': TITIK_POS[1],
                                'radius_m': 100})]})
        giat.sudo().write({'state': state})
        return giat


@tagged('post_install', '-at_install', 'peta_taktikal')
class TestPonsel(DasarPonsel, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.siapkan(cls.env)

    def api(self, user):
        return self.env['taktikal.ponsel'].with_user(user)

    def kirim(self, user=None, kunci='kunci-uji-0001', posisi=DEKAT, akurasi=15, foto=None, **lain):
        nilai = dict(latitude=posisi[0], longitude=posisi[1], akurasi=akurasi,
                     hadir_ids=[], tambahan_ids=[], foto=foto_png() if foto is None else foto)
        nilai.update(lain)
        return self.api(user or self.petugas_a).checkin(self.pos_a.id, kunci, **nilai)

    # ── Akun dan cakupan ─────────────────────────────────────────────────
    def test_hanya_petugas(self):
        for user in (self.pimpinan_a, self.admin_a):
            with self.assertRaises(AccessError):
                self.api(user).awal()

    def test_giat_satwil_sendiri_tanpa_jajaran(self):
        nanti = self._giat(self.env, 'Giat Dua Jam Lagi', self.polres_a, mulai_jam=2)
        self._giat(self.env, 'Giat Besok Lusa', self.polres_a, mulai_jam=48)
        self._giat(self.env, 'Giat Masih Draf', self.polres_a, mulai_jam=-1, state='draft')
        daftar = {g['id']: g for g in self.api(self.petugas_a).awal()['giat']}
        # Giat Polsek di bawah Polres A tidak tampil untuk petugas Polres A
        self.assertEqual(set(daftar), {self.giat_a.id, nanti.id})
        self.assertTrue(daftar[self.giat_a.id]['bisa_checkin'])
        self.assertFalse(daftar[nanti.id]['bisa_checkin'])
        self.assertEqual([g['id'] for g in self.api(self.petugas_a1).awal()['giat']], [self.giat_a1.id])
        with self.assertRaises(AccessError):
            self.api(self.petugas_a).daftar_pos(self.giat_a1.id)
        with self.assertRaises(AccessError):
            self.api(self.petugas_a1).detail_pos(self.pos_a.id)
        # Backend: petugas juga hanya melihat giat satwilnya sendiri; pimpinan tetap melihat jajaran
        semua = [('id', 'in', (self.giat_a | self.giat_a1).ids)]
        self.assertEqual(self.env['taktikal.giat'].with_user(self.petugas_a).search(semua), self.giat_a)
        self.assertEqual(self.env['taktikal.giat'].with_user(self.pimpinan_a).search(semua),
                         self.giat_a | self.giat_a1)

    def test_lokasi_sekitar_pos(self):
        kategori = self.env['taktikal.lokasi.kategori'].create({'name': 'Kategori Uji Ponsel', 'ikon': 'fa-flag',
                                                                 'warna': '#2f9e44'})
        Lokasi = self.env['taktikal.lokasi']

        def buat(nama, geser_lintang):
            return Lokasi.create({'name': nama, 'kategori_id': kategori.id, 'satwil_id': self.polres_a.id,
                                  'latitude': self.pos_a.latitude + geser_lintang, 'longitude': self.pos_a.longitude,
                                  'alamat': 'Jl. Uji', 'kontak_telepon': '0274 555 0000'})
        dekat = buat('Dekat Pos', 0.001)             # ±111 m
        sedang = buat('Sedang Dari Pos', 0.005)      # ±555 m
        buat('Jauh Dari Pos', 0.05)                  # ±5,5 km
        nonaktif = buat('Nonaktif', 0.002)
        nonaktif.active = False
        hasil = self.api(self.petugas_a).lokasi_sekitar(self.pos_a.id)
        self.assertEqual([h['id'] for h in hasil], [dekat.id, sedang.id])
        self.assertLess(hasil[0]['jarak_m'], hasil[1]['jarak_m'])
        self.assertEqual((hasil[0]['kategori'], hasil[0]['ikon'], hasil[0]['warna']),
                         ('Kategori Uji Ponsel', 'fa-flag', '#2f9e44'))
        # Pos milik satwil lain tidak bisa dibuka
        with self.assertRaises(AccessError):
            self.api(self.petugas_a1).lokasi_sekitar(self.pos_a.id)
        with self.assertRaises(AccessError):
            self.api(self.pimpinan_a).lokasi_sekitar(self.pos_a.id)

    def test_rute_dan_area_di_detail_pos(self):
        area = self.env['taktikal.bentuk'].sudo().create({
            'giat_id': self.giat_a.id, 'name': 'Area Uji', 'jenis': 'area',
            'koordinat': '[[-7.78, 110.37], [-7.79, 110.38], [-7.80, 110.37]]'})
        detail = self.api(self.petugas_a).detail_pos(self.pos_a.id)
        self.assertEqual([(b['id'], b['jenis'], len(b['titik'])) for b in detail['bentuk']], [(area.id, 'area', 3)])
        # Peta dasar sama dengan dashboard dan form giat
        self.assertEqual(detail['peta_dasar'], self.env['taktikal.pengaturan']._daftar_peta_dasar())

    def test_pos_terdekat_di_atas(self):
        jauh = self.env['taktikal.pos'].create({'giat_id': self.giat_a.id, 'name': 'Pos Jauh', 'sequence': 1,
                                                'latitude': JAUH[0], 'longitude': JAUH[1]})
        hasil = self.api(self.petugas_a).daftar_pos(self.giat_a.id, *DEKAT)['pos']
        self.assertEqual([p['id'] for p in hasil], [self.pos_a.id, jauh.id])
        self.assertTrue(hasil[0]['dalam_radius'])
        self.assertFalse(hasil[1]['dalam_radius'])
        self.assertAlmostEqual(hasil[0]['jarak_m'], 33, delta=2)
        # Tanpa posisi GPS: urutan rencana
        tanpa = self.api(self.petugas_a).daftar_pos(self.giat_a.id)['pos']
        self.assertEqual([p['id'] for p in tanpa], [jauh.id, self.pos_a.id])

    def test_cari_personel(self):
        api = self.api(self.petugas_a)
        self.assertEqual(api.cari_personel(self.pos_a.id, 'Uj'), [])
        hasil = {p['nrp']: p for p in api.cari_personel(self.pos_a.id, 'Uji')}
        self.assertTrue(hasil['30000001']['sudah_ditugaskan'])
        self.assertFalse(hasil['30000003']['sudah_ditugaskan'])
        self.assertEqual(set(hasil['30000003']), {'id', 'nama', 'nrp', 'pangkat', 'jabatan', 'satwil',
                                                  'sudah_ditugaskan'})

    # ── Check-in ─────────────────────────────────────────────────────────
    def test_checkin_berhasil_dan_kirim_ulang(self):
        a1, a2 = self.pos_a.anggota_ids
        hasil = self.kirim(hadir_ids=[a1.id], tambahan_ids=[self.p_b.id], catatan='  Aman  ')
        self.assertEqual((hasil['jumlah_hadir'], hasil['jumlah_anggota']), (2, 3))
        self.assertTrue(a1.hadir)
        self.assertFalse(a2.hadir)
        tambahan = self.pos_a.anggota_ids.filtered(lambda a: a.personel_id == self.p_b)
        self.assertEqual((tambahan.sumber, tambahan.hadir, tambahan.dicatat_oleh_id),
                         ('tambahan', True, self.petugas_a))
        log = self.env['taktikal.checkin'].browse(hasil['checkin_id'])
        self.assertEqual((log.user_id, log.jumlah_tambahan, log.catatan), (self.petugas_a, 1, 'Aman'))
        self.assertTrue(log.foto)
        self.assertAlmostEqual(log.jarak_m, 33, delta=2)

        # Kiriman ulang dengan kunci yang sama: hasil sama, tidak ada check-in baru
        ulang = self.kirim(hadir_ids=[a1.id], tambahan_ids=[self.p_b.id])
        self.assertEqual(ulang['checkin_id'], log.id)
        self.assertEqual(len(self.giat_a.checkin_ids), 1)
        # Kiriman beruntun dengan kunci baru ditahan sebentar
        with self.assertRaisesRegex(UserError, 'Tunggu'):
            self.kirim(kunci='kunci-uji-0002')

        # Setelah ada check-in: tidak bisa kembali ke Draf
        with self.assertRaisesRegex(UserError, 'sudah memiliki check-in'):
            self.giat_a.with_user(self.admin_a).action_draft()

    def test_centang_mewakili_keadaan_terkini(self):
        a1, a2 = self.pos_a.anggota_ids
        a1.sudo().write({'hadir': True, 'waktu_hadir': fields.Datetime.now()})
        self.kirim(hadir_ids=[a2.id])
        self.assertEqual((a1.hadir, a2.hadir), (False, True))
        self.assertFalse(a1.waktu_hadir)

    def test_checkin_ditolak(self):
        a1 = self.pos_a.anggota_ids[0]
        kasus = [
            (dict(posisi=JAUH), 'radius'),
            (dict(akurasi=150), 'Akurasi GPS'),
            (dict(akurasi=None), 'Akurasi GPS'),
            (dict(posisi=(None, None)), 'Lokasi GPS'),
            (dict(foto=b''), 'Foto wajib'),
            (dict(foto=b'bukan gambar sama sekali'), 'JPEG, PNG, atau WebP'),
            (dict(foto=b'\xff\xd8\xff' + b'0' * (5 * 1024 * 1024)), 'maksimal 5 MB'),
            (dict(kunci='pendek'), 'Kunci kiriman'),
            (dict(hadir_ids=[a1.id, 999999]), 'bukan bagian'),
            (dict(tambahan_ids=[self.p_a2.id]), 'sudah ditugaskan'),
            (dict(tambahan_ids=[999999]), 'tidak ditemukan'),
        ]
        for nilai, pesan in kasus:
            with self.subTest(pesan=pesan), self.assertRaisesRegex(UserError, pesan):
                self.kirim(**nilai)
        self.assertFalse(self.giat_a.checkin_ids)
        self.assertFalse(self.pos_a.anggota_ids.filtered('hadir'))

    def test_jendela_checkin(self):
        nanti = self._giat(self.env, 'Giat Dua Jam Lagi', self.polres_a, mulai_jam=2)
        pos = nanti.pos_ids
        with self.assertRaisesRegex(UserError, '30 menit sebelum'):
            self.api(self.petugas_a).checkin(pos.id, 'kunci-uji-0003', latitude=DEKAT[0], longitude=DEKAT[1],
                                             akurasi=10, foto=foto_png())
        # 20 menit sebelum mulai sudah boleh
        mulai = fields.Datetime.now() + timedelta(minutes=20)
        nanti.sudo().write({'waktu_mulai': mulai, 'waktu_selesai': mulai + timedelta(hours=1)})
        self.api(self.petugas_a).checkin(pos.id, 'kunci-uji-0004', latitude=DEKAT[0], longitude=DEKAT[1],
                                         akurasi=10, foto=foto_png())
        self.assertEqual(len(nanti.checkin_ids), 1)

    def test_riwayat_tidak_bisa_diubah(self):
        log = self.env['taktikal.checkin'].browse(self.kirim()['checkin_id'])
        for user in (self.petugas_a, self.admin_a):
            self.assertTrue(log.with_user(user).catatan is not None)
            with self.assertRaises(AccessError):
                log.with_user(user).catatan = 'Ubah'
            with self.assertRaises(AccessError):
                log.with_user(user).unlink()
            with self.assertRaises(AccessError):
                self.env['taktikal.checkin'].with_user(user).create(
                    {'pos_id': self.pos_a.id, 'user_id': user.id, 'waktu': fields.Datetime.now()})
        # Petugas satwil lain tidak bisa melihat riwayat ini
        self.assertFalse(self.env['taktikal.checkin'].with_user(self.petugas_a1).search([('id', '=', log.id)]))


@tagged('post_install', '-at_install', 'peta_taktikal')
class TestPonselDokumentasi(DasarPonsel, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.siapkan(cls.env)
        cls.petugas_a_lain = new_test_user(cls.env, login='uji.p.petugas.a.lain',
                                           groups='base.group_user,peta_taktikal.group_petugas',
                                           taktikal_satwil_id=cls.polres_a.id)

    def api(self, user=None):
        return self.env['taktikal.ponsel'].with_user(user or self.petugas_a)

    def unggah(self, user=None, giat=None, kunci='kunci-dok-0001', berkas=None, **lain):
        return self.api(user).unggah_dokumentasi((giat or self.giat_a).id, kunci,
                                                 berkas=foto_png() if berkas is None else berkas, **lain)

    def test_unggah_dan_kirim_ulang(self):
        hasil = self.unggah(pos_id=self.pos_a.id, catatan='  Situasi aman  ', latitude=DEKAT[0],
                            longitude=DEKAT[1], nama_berkas='pintu.png')
        dok = self.env['taktikal.dokumentasi'].browse(hasil['id'])
        self.assertEqual((dok.sumber, dok.diunggah_oleh_id, dok.pos_id, dok.jenis, dok.catatan),
                         ('ponsel', self.petugas_a, self.pos_a, 'foto', 'Situasi aman'))
        self.assertAlmostEqual(dok.latitude, DEKAT[0], places=5)
        self.assertTrue(hasil['milik_saya'] and hasil['bisa_hapus'])
        self.assertIn('/web/image/taktikal.dokumentasi/%d/pratinjau' % dok.id, hasil['pratinjau'])
        # Kirim ulang dengan kunci yang sama tidak membuat dokumentasi ganda
        self.assertEqual(self.unggah()['id'], dok.id)
        video = self.unggah(kunci='kunci-dok-0002', berkas=b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 64)
        self.assertEqual((video['jenis'], video['pratinjau']), ('video', ''))
        self.assertEqual(self.giat_a.jumlah_dokumentasi, 2)

        # Rekan satu satwil melihat semuanya, tetapi tidak bisa menghapus unggahan orang lain
        daftar = self.api(self.petugas_a_lain).daftar_dokumentasi(self.giat_a.id)
        self.assertEqual({d['id'] for d in daftar['dokumentasi']}, {dok.id, video['id']})
        self.assertFalse(any(d['bisa_hapus'] for d in daftar['dokumentasi']))
        self.assertEqual([p['id'] for p in daftar['pos']], [self.pos_a.id])
        with self.assertRaisesRegex(UserError, 'unggahan Anda sendiri'):
            self.api(self.petugas_a_lain).hapus_dokumentasi(dok.id)
        self.api().hapus_dokumentasi(dok.id)
        self.assertFalse(dok.exists())

    def test_unggah_ditolak(self):
        kasus = [
            (dict(berkas=b''), 'Pilih foto atau video'),
            (dict(berkas=b'bukan gambar sama sekali'), 'harus berupa foto'),
            (dict(kunci='pendek'), 'Kunci kiriman'),
            (dict(pos_id=999999), 'Pos tidak termasuk'),
        ]
        for nilai, pesan in kasus:
            with self.subTest(pesan=pesan), self.assertRaisesRegex(UserError, pesan):
                self.unggah(**nilai)
        # Satwil lain dan akun selain petugas
        with self.assertRaises(AccessError):
            self.unggah(user=self.petugas_a1)
        with self.assertRaises(AccessError):
            self.unggah(user=self.admin_a)
        self.assertFalse(self.giat_a.dokumentasi_ids)

    def test_jendela_unggah(self):
        # Selesai 2 jam lalu: masih tampil untuk dokumentasi, check-in sudah ditutup
        baru_selesai = self._giat(self.env, 'Giat Baru Selesai', self.polres_a, mulai_jam=-6)
        lama_selesai = self._giat(self.env, 'Giat Lama Selesai', self.polres_a, mulai_jam=-30)
        daftar = {g['id']: g for g in self.api().awal()['giat']}
        self.assertEqual(set(daftar), {self.giat_a.id, baru_selesai.id})
        g = daftar[baru_selesai.id]
        self.assertEqual((g['sudah_selesai'], g['bisa_checkin'], g['bisa_unggah']), (True, False, True))
        self.unggah(giat=baru_selesai)
        with self.assertRaisesRegex(UserError, 'Giat sudah selesai'):
            self.api().checkin(baru_selesai.pos_ids.id, 'kunci-uji-0009', latitude=DEKAT[0], longitude=DEKAT[1],
                               akurasi=10, foto=foto_png())
        # Lewat 24 jam setelah selesai: tidak bisa unggah maupun menghapus
        lama = self.env['taktikal.dokumentasi'].create({
            'giat_id': lama_selesai.id, 'berkas': base64.b64encode(foto_png()), 'sumber': 'ponsel',
            'diunggah_oleh_id': self.petugas_a.id})
        with self.assertRaises(AccessError):
            self.unggah(giat=lama_selesai, kunci='kunci-dok-0003')
        with self.assertRaises(AccessError):
            self.api().hapus_dokumentasi(lama.id)
        self.assertTrue(lama.exists())
        # Giat yang belum dibuka (lebih dari 30 menit lagi)
        nanti = self._giat(self.env, 'Giat Dua Jam Lagi', self.polres_a, mulai_jam=2)
        with self.assertRaisesRegex(UserError, '30 menit sebelum'):
            self.unggah(giat=nanti, kunci='kunci-dok-0004')


@tagged('post_install', '-at_install', 'peta_taktikal')
class TestPonselHttp(DasarPonsel, HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.siapkan(cls.env)

    def test_halaman_ponsel(self):
        # Belum login: diarahkan ke halaman login lalu kembali ke /taktikal
        anonim = self.url_open('/taktikal', allow_redirects=False)
        self.assertIn(anonim.status_code, (302, 303))
        self.assertIn('/web/login', anonim.headers['Location'])
        self.authenticate(self.petugas_a.login, self.petugas_a.login)
        halaman = self.url_open('/taktikal')
        self.assertEqual(halaman.status_code, 200)
        self.assertTrue(halaman.text.lstrip().startswith('<!DOCTYPE html>'))
        self.assertIn('/peta_taktikal/static/src/ponsel/app.js?v=', halaman.text)
        self.assertIn('no-store', halaman.headers['Cache-Control'])
        for aset in ('/peta_taktikal/static/src/ponsel/app.js', '/peta_taktikal/static/src/ponsel/app.css',
                     '/peta_taktikal/static/lib/leaflet/leaflet.js'):
            self.assertEqual(self.url_open(aset).status_code, 200, aset)

    def test_pwa(self):
        # Manifest dan service worker diambil browser tanpa cookie login
        manifest = self.url_open('/taktikal/manifest.webmanifest')
        self.assertEqual(manifest.status_code, 200)
        self.assertIn('application/manifest+json', manifest.headers['Content-Type'])
        isi = manifest.json()
        self.assertEqual((isi['start_url'], isi['scope'], isi['display']), ('/taktikal', '/taktikal', 'standalone'))
        for ikon in isi['icons']:
            self.assertEqual(self.url_open(ikon['src']).status_code, 200, ikon['src'])

        sw = self.url_open('/taktikal/sw.js')
        self.assertEqual(sw.status_code, 200)
        self.assertEqual(sw.headers['Service-Worker-Allowed'], '/taktikal')
        self.assertIn('javascript', sw.headers['Content-Type'])
        self.assertNotIn('__VERSI__', sw.text)
        self.assertIn("var AWALAN = 'taktikal-';", sw.text)
        # Aset kerangka yang disimpan service worker memang tersedia
        for jalur in re.findall(r"'(/peta_taktikal/[^']+)'", sw.text):
            self.assertEqual(self.url_open(jalur).status_code, 200, jalur)

        self.authenticate(self.petugas_a.login, self.petugas_a.login)
        self.assertIn('href="/taktikal/manifest.webmanifest"', self.url_open('/taktikal').text)

    def test_alur_lewat_rute(self):
        self.authenticate(self.petugas_a.login, self.petugas_a.login)
        awal = self.url_open('/taktikal/api/awal').json()
        self.assertTrue(awal['ok'])
        self.assertEqual([g['id'] for g in awal['data']['giat']], [self.giat_a.id])

        rute = '/taktikal/api/pos/%d/checkin' % self.pos_a.id
        isian = {'data': json.dumps({'latitude': DEKAT[0], 'longitude': DEKAT[1], 'akurasi': 12,
                                     'hadir_ids': self.pos_a.anggota_ids.ids}),
                 'kunci': 'kunci-http-0001'}
        # Tanpa token CSRF ditolak
        tolak = self.url_open(rute, data=isian, files={'foto': ('foto.png', foto_png(), 'image/png')})
        self.assertEqual(tolak.status_code, 400)
        self.assertFalse(self.giat_a.checkin_ids)

        isian['csrf_token'] = awal['data']['csrf']
        hasil = self.url_open(rute, data=isian, files={'foto': ('foto.png', foto_png(), 'image/png')}).json()
        self.assertTrue(hasil['ok'], hasil)
        self.assertEqual(hasil['data']['jumlah_hadir'], 2)

        # Galat bisnis dikembalikan sebagai pesan yang bisa dibaca, bukan halaman galat
        isian['kunci'] = 'kunci-http-0002'
        gagal = self.url_open(rute, data=isian)
        self.assertEqual(gagal.status_code, 400)
        self.assertIn('Tunggu', gagal.json()['galat'])

        # Dokumentasi: unggah, lihat berkasnya, lalu hapus
        rute_dok = '/taktikal/api/giat/%d/dokumentasi' % self.giat_a.id
        dok = self.url_open(rute_dok, data={'csrf_token': awal['data']['csrf'], 'kunci': 'kunci-http-dok1',
                                            'data': json.dumps({'catatan': 'Pintu utama'})},
                            files={'berkas': ('pintu.png', foto_png(), 'image/png')}).json()
        self.assertTrue(dok['ok'], dok)
        self.assertEqual(self.url_open(dok['data']['url']).status_code, 200)
        daftar = self.url_open(rute_dok).json()['data']['dokumentasi']
        self.assertEqual([d['id'] for d in daftar], [dok['data']['id']])
        hapus = self.url_open('/taktikal/api/dokumentasi/%d/hapus' % dok['data']['id'],
                              data={'csrf_token': awal['data']['csrf']}).json()
        self.assertTrue(hapus['ok'], hapus)
        self.assertFalse(self.giat_a.dokumentasi_ids)

        # Akun yang bukan petugas ditolak
        self.authenticate(self.pimpinan_a.login, self.pimpinan_a.login)
        self.assertEqual(self.url_open('/taktikal/api/awal').status_code, 403)
