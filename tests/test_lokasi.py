"""Lokasi penting: kategori, kode otomatis, wilayah dari titik, validasi, dan hak akses per satwil.

Tes tidak bergantung pada data demo; satwil, wilayah, dan lokasi dibuat sendiri. Kategori awal berasal dari data
modul (bukan demo).
"""
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


def kotak(barat, selatan, timur, utara):
    return ('{"type": "Polygon", "coordinates": [[[%s, %s], [%s, %s], [%s, %s], [%s, %s], [%s, %s]]]}'
            % (barat, selatan, timur, selatan, timur, utara, barat, utara, barat, selatan))


@tagged('post_install', '-at_install', 'peta_taktikal')
class TestLokasi(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Satwil = cls.env['taktikal.satwil']
        polda = Satwil.create({'name': 'Polda Uji Lokasi', 'tingkat': 'POLDA'})
        cls.polres_a = Satwil.create({'name': 'Polres Lokasi A', 'tingkat': 'POLRES', 'parent_id': polda.id})
        cls.polres_b = Satwil.create({'name': 'Polres Lokasi B', 'tingkat': 'POLRES', 'parent_id': polda.id})
        cls.polsek_a1 = Satwil.create({'name': 'Polsek Lokasi A1', 'tingkat': 'POLSEK', 'parent_id': cls.polres_a.id})
        cls.kategori = cls.env['taktikal.lokasi.kategori'].create({'name': 'Kategori Uji', 'ikon': 'fa-flag',
                                                                    'warna': '#2f9e44'})
        # Wilayah uji di koordinat yang jauh dari data DIY
        cls.kab = cls.env['taktikal.kabupaten'].create({'kode': '9921', 'name': 'Kab Lokasi', 'tipe': 'KABUPATEN',
                                                        'geometri': kotak(130, -3, 131, -2)})
        cls.kec = cls.env['taktikal.kecamatan'].create({'kode': '992101', 'name': 'Kec Lokasi',
                                                        'kabupaten_id': cls.kab.id,
                                                        'geometri': kotak(130, -3, 130.5, -2)})
        cls.desa = cls.env['taktikal.desa'].create({'kode': '9921012001', 'name': 'Desa Lokasi',
                                                    'kecamatan_id': cls.kec.id,
                                                    'geometri': kotak(130, -3, 130.2, -2.5)})
        grup = 'base.group_user,peta_taktikal.%s'
        cls.admin_polres = new_test_user(cls.env, login='uji.lok.admin.polres', groups=grup % 'group_admin_satwil',
                                         taktikal_satwil_id=cls.polres_a.id)
        cls.admin_polsek = new_test_user(cls.env, login='uji.lok.admin.polsek', groups=grup % 'group_admin_satwil',
                                         taktikal_satwil_id=cls.polsek_a1.id)
        cls.admin_polres_b = new_test_user(cls.env, login='uji.lok.admin.polres.b', groups=grup % 'group_admin_satwil',
                                           taktikal_satwil_id=cls.polres_b.id)
        cls.petugas = new_test_user(cls.env, login='uji.lok.petugas', groups=grup % 'group_petugas',
                                    taktikal_satwil_id=cls.polsek_a1.id)
        cls.administrator = new_test_user(cls.env, login='uji.lok.administrator', groups=grup % 'group_admin')

    def _lokasi(self, nama, satwil, user=None, **nilai):
        Lokasi = self.env['taktikal.lokasi']
        if user:
            Lokasi = Lokasi.with_user(user)
        return Lokasi.create({'name': nama, 'kategori_id': self.kategori.id, 'satwil_id': satwil.id,
                              'latitude': -2.7, 'longitude': 130.1, **nilai})

    def test_kategori_awal(self):
        nama = set(self.env['taktikal.lokasi.kategori'].search([]).mapped('name'))
        for kategori in ('Rumah Sakit', 'Kampus / Perguruan Tinggi', 'Sekolah',
                         'Pasar / Pusat Belanja', 'Objek Wisata', 'Bandara / Stasiun / Terminal',
                         'Kantor Pemerintahan', 'Tokoh Agama', 'Tokoh Masyarakat'):
            self.assertIn(kategori, nama)

    def test_kode_wilayah_dan_validasi(self):
        lokasi = self._lokasi('Lokasi Uji', self.polres_a)
        self.assertRegex(lokasi.kode, r'^LP/\d{4}/\d{4}$')
        self.assertEqual((lokasi.desa_id, lokasi.kecamatan_id, lokasi.kabupaten_id), (self.desa, self.kec, self.kab))
        self.assertEqual(lokasi._wilayah_ringkas(), 'Desa Lokasi, Kec. Kec Lokasi, Kab Lokasi')
        # Titik digeser keluar desa tetapi masih di kecamatan
        lokasi.write({'latitude': -2.2, 'longitude': 130.4})
        self.assertEqual((lokasi.desa_id.id, lokasi.kecamatan_id), (False, self.kec))
        # Titik di luar semua wilayah
        lokasi.write({'latitude': 10, 'longitude': 10})
        self.assertFalse(lokasi.kabupaten_id)
        with self.assertRaises(ValidationError):
            lokasi.write({'latitude': 0, 'longitude': 0})
        with self.assertRaises(ValidationError):
            lokasi.latitude = 95
        with self.assertRaises(ValidationError):
            self.kategori.warna = 'merah"><script>'
        # Nonaktif tidak muncul di pencarian biasa
        lokasi.active = False
        self.assertNotIn(lokasi, self.env['taktikal.lokasi'].search([]))

    def test_semua_pengguna_melihat_semua(self):
        milik_b = self._lokasi('Milik B', self.polres_b)
        for user in (self.petugas, self.admin_polsek, self.admin_polres):
            self.assertEqual(milik_b.with_user(user).name, 'Milik B')
            self.assertIn(milik_b, self.env['taktikal.lokasi'].with_user(user).search([]))

    def test_hak_kelola(self):
        # Admin satwil mengelola satwilnya sendiri dan jajarannya
        sendiri = self._lokasi('Milik Polres A', self.polres_a, user=self.admin_polres)
        jajaran = self._lokasi('Milik Polsek A1', self.polsek_a1, user=self.admin_polres)
        jajaran.with_user(self.admin_polres).write({'name': 'Milik Polsek A1 (ubah)'})
        # Admin Polsek mengelola miliknya, tetapi tidak milik atasan
        milik_polsek = self._lokasi('Milik Polsek A1 lagi', self.polsek_a1, user=self.admin_polsek)
        milik_polsek.with_user(self.admin_polsek).unlink()
        with self.assertRaises(AccessError):
            sendiri.with_user(self.admin_polsek).write({'name': 'Diubah'})
        with self.assertRaises(AccessError):
            self._lokasi('Atas Nama Polres', self.polres_a, user=self.admin_polsek)
        # Satwil sejajar tidak boleh mengubah
        with self.assertRaises(AccessError):
            sendiri.with_user(self.admin_polres_b).write({'name': 'Diubah'})
        with self.assertRaises(AccessError):
            self._lokasi('Salah Satwil', self.polres_a, user=self.admin_polres_b)
        # Petugas hanya melihat
        with self.assertRaises(AccessError):
            sendiri.with_user(self.petugas).write({'name': 'Diubah'})
        with self.assertRaises(AccessError):
            self._lokasi('Petugas', self.polsek_a1, user=self.petugas)
        # Administrator mengelola semua
        sendiri.with_user(self.administrator).write({'name': 'Diubah Administrator'})
        self.assertEqual(sendiri.name, 'Diubah Administrator')

    def test_kategori_dikelola_administrator(self):
        with self.assertRaises(AccessError):
            self.kategori.with_user(self.admin_polres).write({'name': 'Diubah'})
        self.kategori.with_user(self.administrator).write({'name': 'Kategori Uji Baru'})
        self.assertEqual(self.kategori.with_user(self.petugas).name, 'Kategori Uji Baru')
        self._lokasi('Lokasi', self.polres_a)
        self.assertEqual(self.kategori.jumlah_lokasi, 1)
        self.assertEqual(self.kategori.action_lihat_lokasi()['domain'], [('kategori_id', '=', self.kategori.id)])

    def test_lokasi_peta_per_area(self):
        Lokasi = self.env['taktikal.lokasi'].with_user(self.petugas)
        dalam = self._lokasi('Dalam Area', self.polres_a, latitude=-2.7, longitude=130.1)
        luar = self._lokasi('Luar Area', self.polres_a, latitude=-2.2, longitude=130.9)
        nonaktif = self._lokasi('Nonaktif', self.polres_a, latitude=-2.71, longitude=130.11)
        nonaktif.active = False
        hasil = Lokasi.lokasi_peta([-2.8, 130.0, -2.6, 130.2])
        self.assertEqual([h['id'] for h in hasil], [dalam.id])
        self.assertEqual(hasil[0]['kategori'], 'Kategori Uji')
        self.assertFalse(hasil[0]['foto'])
        self.assertEqual((hasil[0]['ikon'], hasil[0]['warna']), ('fa-flag', '#2f9e44'))
        self.assertEqual(hasil[0]['wilayah'], 'Desa Lokasi, Kec. Kec Lokasi, Kab Lokasi')
        self.assertIn(luar.id, [h['id'] for h in Lokasi.lokasi_peta([-3, 130, -2, 131])])
        self.assertEqual(len(Lokasi.lokasi_peta([-3, 130, -2, 131], limit=1)), 1)
        with self.assertRaises(ValidationError):
            Lokasi.lokasi_peta(['a', 1, 2, 3])
        self.assertIn(self.kategori.id, [k['id'] for k in
                                         self.env['taktikal.lokasi.kategori'].with_user(self.petugas).kategori_peta()])

    def test_lokasi_peta_sekitar_giat(self):
        Lokasi = self.env['taktikal.lokasi'].with_user(self.petugas)
        # 0,001 derajat lintang = sekitar 111 m
        dekat = self._lokasi('Dekat', self.polres_a, latitude=-2.7005, longitude=130.1)
        sedang = self._lokasi('Sedang', self.polres_a, latitude=-2.702, longitude=130.1)
        jauh = self._lokasi('Jauh', self.polres_a, latitude=-2.75, longitude=130.1)
        acuan = [[-2.7, 130.1]]

        def cari(jarak, titik=acuan):
            return {h['id'] for h in Lokasi.lokasi_peta(None, sekitar={'titik': titik, 'jarak_m': jarak})}
        self.assertEqual(cari(100), {dekat.id})
        self.assertEqual(cari(500), {dekat.id, sedang.id})
        self.assertEqual(cari(10000), {dekat.id, sedang.id, jauh.id})
        # Titik acuan lain (mis. titik di rute) juga dihitung
        self.assertEqual(cari(100, acuan + [[-2.75, 130.1]]), {dekat.id, jauh.id})
        self.assertEqual(cari(500, []), set())
        with self.assertRaises(ValidationError):
            Lokasi.lokasi_peta(None, sekitar={'titik': [['a', 'b']], 'jarak_m': 100})
