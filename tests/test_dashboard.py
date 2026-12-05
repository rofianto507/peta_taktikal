"""Tahap D: data dashboard pemantauan (angka, status pos, cakupan, dan filter).

Tes tidak bergantung pada data demo.
"""
import base64
import io
from datetime import date, datetime, timedelta

from PIL import Image

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install', 'peta_taktikal')
class TestDashboard(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Satwil = cls.env['taktikal.satwil']
        cls.polda = Satwil.create({'name': 'Polda Uji', 'tingkat': 'POLDA'})
        cls.polres_a = Satwil.create({'name': 'Polres Uji A', 'tingkat': 'POLRES', 'parent_id': cls.polda.id})
        cls.polres_b = Satwil.create({'name': 'Polres Uji B', 'tingkat': 'POLRES', 'parent_id': cls.polda.id})
        cls.polsek_a1 = Satwil.create({'name': 'Polsek Uji A1', 'tingkat': 'POLSEK', 'parent_id': cls.polres_a.id})

        Personel = cls.env['taktikal.personel']
        cls.p1, cls.p2, cls.p3 = (Personel.create({'nrp': '4000000%d' % i, 'name': 'Uji %d' % i,
                                                   'satwil_id': cls.polres_a.id}) for i in (1, 2, 3))
        cls.p_bko = Personel.create({'nrp': '40000009', 'name': 'Uji BKO', 'pangkat': 'Bripda',
                                     'satwil_id': cls.polres_b.id})

        def user(login, peran, satwil=None):
            return new_test_user(cls.env, login=login, groups='base.group_user,peta_taktikal.%s' % peran,
                                 taktikal_satwil_id=satwil.id if satwil else False)
        cls.pimpinan_a = user('uji.d.pimpinan.a', 'group_pimpinan', cls.polres_a)
        cls.admin_a1 = user('uji.d.admin.a1', 'group_admin_satwil', cls.polsek_a1)
        cls.petugas_a = user('uji.d.petugas.a', 'group_petugas', cls.polres_a)
        cls.admin = user('uji.d.admin', 'group_admin')

        # Giat Polres A berlangsung: pos lengkap (2/2, ada check-in) dan pos belum check-in (0/1)
        cls.giat_a = cls._giat('Giat A', cls.polres_a, mulai_jam=-1, pos=[('Pos Lengkap', cls.p1 | cls.p2),
                                                                           ('Pos Belum', cls.p3)])
        cls.pos_lengkap, cls.pos_belum = cls.giat_a.pos_ids
        cls.pos_lengkap.anggota_ids.write({'hadir': True, 'waktu_hadir': fields.Datetime.now()})
        cls._checkin(cls.pos_lengkap)
        # Giat Polsek A1 berlangsung: ada check-in tetapi personel BKO belum hadir (sebagian)
        cls.giat_a1 = cls._giat('Giat A1', cls.polsek_a1, mulai_jam=-1, pos=[('Pos BKO', cls.p_bko)])
        cls._checkin(cls.giat_a1.pos_ids)
        # Giat lain yang tidak boleh ikut terhitung pada filter tertentu
        cls.giat_b = cls._giat('Giat B', cls.polres_b, mulai_jam=-1, pos=[('Pos B', cls.p1)])
        cls.giat_lalu = cls._giat('Giat Lalu', cls.polres_a, mulai_jam=-72, pos=[('Pos Lalu', cls.p1)])
        cls._giat('Giat Draf', cls.polres_a, mulai_jam=-1, pos=[('Pos Draf', cls.p2)], state='draft')

    @classmethod
    def _giat(cls, name, satwil, mulai_jam, pos, state='siap'):
        mulai = fields.Datetime.now() + timedelta(hours=mulai_jam)
        giat = cls.env['taktikal.giat'].create({
            'name': name, 'satwil_id': satwil.id, 'waktu_mulai': mulai, 'waktu_selesai': mulai + timedelta(hours=4),
            'pos_ids': [(0, 0, {'name': nama, 'latitude': -7.78, 'longitude': 110.37,
                                'personel_ids': [(6, 0, personel.ids)]}) for nama, personel in pos]})
        giat.sudo().write({'state': state})
        return giat

    @classmethod
    def _checkin(cls, pos):
        cls.env['taktikal.checkin'].create({'pos_id': pos.id, 'user_id': cls.env.uid,
                                            'waktu': fields.Datetime.now()})

    def data(self, user, **filter):
        return self.env['taktikal.dashboard'].with_user(user).data(**filter)

    def test_hanya_pimpinan_dan_admin(self):
        Dashboard = self.env['taktikal.dashboard'].with_user(self.petugas_a)
        with self.assertRaises(AccessError):
            Dashboard.pilihan()
        with self.assertRaises(AccessError):
            Dashboard.data()

    def test_angka_dan_status_pos(self):
        d = self.data(self.pimpinan_a)
        self.assertEqual({g['id'] for g in d['giat']}, {self.giat_a.id, self.giat_a1.id})
        self.assertEqual(d['kartu'], {'giat': 2, 'pos': 3, 'personel': 4, 'hadir': 2, 'persen': 50.0})
        pos = {p['nama']: p for p in d['pos']}
        self.assertEqual(pos['Pos Lengkap']['status'], 'lengkap')
        self.assertEqual(pos['Pos Belum']['status'], 'belum')
        self.assertEqual(pos['Pos BKO']['status'], 'sebagian')
        self.assertTrue(pos['Pos Lengkap']['checkin_terakhir'])
        # Nama personel BKO yang belum hadir tetap tampil walaupun di luar cakupan baca pimpinan
        self.assertEqual(pos['Pos BKO']['belum_hadir'], [{'nama': 'Bripda Uji BKO', 'nrp': '40000009'}])
        self.assertEqual(pos['Pos Lengkap']['belum_hadir'], [])
        rekap = {r['satwil']: r for r in d['rekap']}
        self.assertEqual((rekap['Polda Uji / Polres Uji A']['personel'], rekap['Polda Uji / Polres Uji A']['persen']),
                         (3, 66.7))
        self.assertEqual(rekap['Polda Uji / Polres Uji A / Polsek Uji A1']['hadir'], 0)

    def test_rute_dan_area(self):
        Bentuk = self.env['taktikal.bentuk'].sudo()
        rute = Bentuk.create({'giat_id': self.giat_a.id, 'name': 'Rute A', 'jenis': 'rute',
                              'koordinat': '[[-7.78, 110.37], [-7.79, 110.38]]'})
        Bentuk.create({'giat_id': self.giat_a.id, 'name': 'Belum Digambar', 'jenis': 'area'})
        Bentuk.create({'giat_id': self.giat_b.id, 'name': 'Rute B', 'jenis': 'rute',
                       'koordinat': '[[-7.78, 110.37], [-7.79, 110.38]]'})
        # Hanya giat dalam cakupan, dan hanya yang sudah digambar
        self.assertEqual(self.data(self.pimpinan_a)['bentuk'], [{
            'id': rute.id, 'giat_id': self.giat_a.id, 'nama': 'Rute A', 'jenis': 'rute', 'warna': '#e8590c',
            'keterangan': '', 'titik': [[-7.78, 110.37], [-7.79, 110.38]], 'panjang': '1,57 km', 'luas': ''}])
        self.assertEqual(self.data(self.pimpinan_a, giat_id=self.giat_a1.id)['bentuk'], [])

    def test_dokumentasi(self):
        Dok = self.env['taktikal.dokumentasi']
        video = b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 64
        berkas = io.BytesIO()
        Image.new('RGB', (4, 4), 'navy').save(berkas, 'PNG')
        foto = berkas.getvalue()
        dok_pos = Dok.create({'giat_id': self.giat_a.id, 'pos_id': self.pos_lengkap.id,
                              'berkas': base64.b64encode(foto), 'catatan': 'Pintu utama'})
        dok_giat = Dok.create({'giat_id': self.giat_a.id, 'berkas': base64.b64encode(video)})
        Dok.create({'giat_id': self.giat_b.id, 'berkas': base64.b64encode(video)})
        d = self.data(self.pimpinan_a)
        self.assertEqual({g['id']: g['dokumentasi'] for g in d['giat']}, {self.giat_a.id: 2, self.giat_a1.id: 0})
        pos = {p['nama']: p['dokumentasi'] for p in d['pos']}
        self.assertEqual((pos['Pos Lengkap'], pos['Pos Belum']), (1, 0))
        # Popup pos hanya memuat dokumentasi yang terikat ke pos
        self.assertEqual([x['id'] for x in d['dokumentasi_pos']], [dok_pos.id])
        satu = d['dokumentasi_pos'][0]
        self.assertEqual((satu['jenis'], satu['pos'], satu['catatan'], satu['sumber']),
                         ('foto', 'Pos Lengkap', 'Pintu utama', 'admin'))
        self.assertIn('/web/image/taktikal.dokumentasi/%d/pratinjau' % dok_pos.id, satu['pratinjau'])

        # Panel dokumentasi berhalaman, terbaru dulu
        Dashboard = self.env['taktikal.dashboard'].with_user(self.pimpinan_a)
        hal1 = Dashboard.dokumentasi(self.giat_a.id, halaman=1, per_halaman=1)
        self.assertEqual((hal1['total'], hal1['halaman'], hal1['jumlah_halaman']), (2, 1, 2))
        hal2 = Dashboard.dokumentasi(self.giat_a.id, halaman=9, per_halaman=1)
        self.assertEqual(hal2['halaman'], 2)
        self.assertEqual({hal1['data'][0]['id'], hal2['data'][0]['id']}, {dok_pos.id, dok_giat.id})
        self.assertFalse(next(x for x in hal1['data'] + hal2['data'] if x['id'] == dok_giat.id)['pratinjau'])
        kosong = Dashboard.dokumentasi(self.giat_a1.id)
        self.assertEqual((kosong['total'], kosong['jumlah_halaman'], kosong['data']), (0, 1, []))
        # Giat di luar cakupan dan akun selain pimpinan/admin ditolak
        with self.assertRaises(AccessError):
            Dashboard.dokumentasi(self.giat_b.id)
        with self.assertRaises(AccessError):
            self.env['taktikal.dashboard'].with_user(self.petugas_a).dokumentasi(self.giat_a.id)

    def test_tren_checkin(self):
        tren = self.data(self.pimpinan_a)['tren']
        self.assertEqual(tren['satuan'], 'jam')
        self.assertEqual(len(tren['label']), len(tren['checkin']))
        # Dua check-in (Giat A dan Giat A1) dan dua personel hadir (Pos Lengkap)
        self.assertEqual((sum(tren['checkin']), sum(tren['hadir'])), (2, 2))
        # Rincian per giat: Giat A punya satu check-in dan dua personel hadir, Giat A1 satu check-in
        rinci_a, rinci_a1 = tren['per_giat'][str(self.giat_a.id)], tren['per_giat'][str(self.giat_a1.id)]
        self.assertEqual((sum(rinci_a['checkin']), sum(rinci_a['hadir'])), (1, 2))
        self.assertEqual((sum(rinci_a1['checkin']), sum(rinci_a1['hadir'])), (1, 0))
        # Bulan ini: satu batang per hari, dari tanggal 1 sampai akhir bulan
        Dashboard = self.env['taktikal.dashboard']
        awal, akhir = Dashboard._tanggal_periode('bulan_ini', fields.Datetime.now())
        tren_bulan = self.data(self.pimpinan_a, periode='bulan_ini')['tren']
        self.assertEqual((tren_bulan['satuan'], len(tren_bulan['label'])), ('hari', (akhir - awal).days + 1))
        self.assertEqual(sum(tren_bulan['checkin']), 2)

    def test_tanggal_minggu_dan_bulan_ini(self):
        """Minggu ini Senin-Minggu dan bulan ini satu bulan penuh, dihitung menurut tanggal WIB."""
        Dashboard = self.env['taktikal.dashboard']
        kamis = datetime(2026, 12, 3, 5, 0)  # Kamis 3 Des 2026, 12.00 WIB
        self.assertEqual(Dashboard._tanggal_periode('minggu_ini', kamis), (date(2026, 11, 30), date(2026, 12, 6)))
        self.assertEqual(Dashboard._tanggal_periode('bulan_ini', kamis), (date(2026, 12, 1), date(2026, 12, 31)))
        # Minggu 6 Des 20.00 UTC sudah Senin 7 Des di WIB: minggu berikutnya
        self.assertEqual(Dashboard._tanggal_periode('minggu_ini', datetime(2026, 12, 6, 20, 0)),
                         (date(2026, 12, 7), date(2026, 12, 13)))
        self.assertEqual(Dashboard._tanggal_periode('bulan_ini', datetime(2027, 2, 10)),
                         (date(2027, 2, 1), date(2027, 2, 28)))
        # Label pilihan memuat tanggalnya
        periode = dict(Dashboard.with_user(self.pimpinan_a).pilihan()['periode'])
        self.assertTrue(periode['minggu_ini'].startswith('Minggu ini ('))

    def test_cakupan_dan_filter_satwil(self):
        pilihan = {s['id'] for s in self.env['taktikal.dashboard'].with_user(self.pimpinan_a).pilihan()['satwil']}
        # Satwil akun sendiri tidak diulang: sudah diwakili pilihan teratas (seluruh cakupan)
        self.assertEqual(pilihan, {self.polsek_a1.id})
        self.assertEqual(self.env['taktikal.dashboard'].with_user(self.admin_a1).pilihan()['satwil'], [])
        # Label cakupan akun pada pilihan satwil teratas
        def cakupan(user):
            return self.env['taktikal.dashboard'].with_user(user).pilihan()['cakupan']
        self.assertEqual(cakupan(self.pimpinan_a), 'Polres Uji A dan jajaran')
        self.assertEqual(cakupan(self.admin_a1), 'Polsek Uji A1')
        self.assertEqual(cakupan(self.admin), 'Semua satwil')
        d = self.data(self.pimpinan_a, satwil_id=self.polsek_a1.id)
        self.assertEqual([g['id'] for g in d['giat']], [self.giat_a1.id])
        with self.assertRaises(AccessError):
            self.data(self.pimpinan_a, satwil_id=self.polres_b.id)
        # Admin Polsek hanya melihat satwilnya
        self.assertEqual([g['id'] for g in self.data(self.admin_a1)['giat']], [self.giat_a1.id])
        # Administrator melihat semua
        semua = {g['id'] for g in self.data(self.admin)['giat']}
        self.assertTrue({self.giat_a.id, self.giat_a1.id, self.giat_b.id} <= semua)

    def test_filter_periode_dan_giat(self):
        def giat(periode):
            return {g['id'] for g in self.data(self.pimpinan_a, periode=periode)['giat']}
        self.assertNotIn(self.giat_lalu.id, giat('berlangsung'))
        self.assertNotIn(self.giat_lalu.id, giat('hari_ini'))
        with self.assertRaises(AccessError):
            self.data(self.pimpinan_a, periode='setahun')

        # Rentang tanggal (WIB): giat lalu (3 hari lalu) masuk bila rentangnya mencakup harinya
        hari_ini = fields.Date.context_today(self.env['taktikal.giat'].with_context(tz='Asia/Jakarta'))
        def rentang(dari, sampai):
            return {g['id'] for g in self.data(self.pimpinan_a, periode='rentang', dari=str(dari),
                                                sampai=str(sampai))['giat']}
        self.assertIn(self.giat_lalu.id, rentang(hari_ini - timedelta(days=5), hari_ini))
        self.assertNotIn(self.giat_lalu.id, rentang(hari_ini, hari_ini))
        tren = self.data(self.pimpinan_a, periode='rentang', dari=str(hari_ini - timedelta(days=9)),
                         sampai=str(hari_ini))['tren']
        self.assertEqual((tren['satuan'], len(tren['label'])), ('hari', 10))
        with self.assertRaises(UserError):
            rentang(hari_ini, hari_ini - timedelta(days=1))
        with self.assertRaises(UserError):
            rentang(hari_ini - timedelta(days=100), hari_ini)
        with self.assertRaises(UserError):
            rentang('bukan-tanggal', hari_ini)

        d = self.data(self.pimpinan_a, giat_id=self.giat_a1.id)
        self.assertEqual(d['kartu']['giat'], 1)
        self.assertEqual([p['nama'] for p in d['pos']], ['Pos BKO'])
        # Pilihan giat tetap berisi semua giat pada filter periode dan satwil
        self.assertEqual({g['id'] for g in d['pilihan_giat']}, {self.giat_a.id, self.giat_a1.id})
