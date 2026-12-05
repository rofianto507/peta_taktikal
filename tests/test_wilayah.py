"""Wilayah administrasi: kabupaten/kota, kecamatan, desa/kelurahan, dan hubungannya ke satwil.

Tes tidak bergantung pada data demo; wilayah dan satwil dibuat sendiri, kecuali pemeriksaan data wilayah DIY
yang dimuat sebagai data modul (bukan demo).
"""
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

from odoo.addons.peta_taktikal.models.wilayah import sederhanakan_garis, titik_dalam_poligon


def kotak(barat, selatan, timur, utara):
    return ('{"type": "Polygon", "coordinates": [[[%s, %s], [%s, %s], [%s, %s], [%s, %s], [%s, %s]]]}'
            % (barat, selatan, timur, selatan, timur, utara, barat, utara, barat, selatan))


BATAS ='{"type": "Polygon", "coordinates": [[[110.37, -7.78], [110.38, -7.78], [110.38, -7.79], [110.37, -7.78]]]}'


@tagged('post_install', '-at_install', 'peta_taktikal')
class TestWilayah(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Satwil = cls.env['taktikal.satwil']
        polda = Satwil.create({'name': 'Polda Uji Wil', 'tingkat': 'POLDA'})
        cls.polres = Satwil.create({'name': 'Polres Uji Wil', 'tingkat': 'POLRES', 'parent_id': polda.id})
        cls.polsek = Satwil.create({'name': 'Polsek Uji Wil', 'tingkat': 'POLSEK', 'parent_id': cls.polres.id})
        cls.kab = cls.env['taktikal.kabupaten'].create({
            'kode': '9901', 'name': 'Kab Uji', 'tipe': 'KABUPATEN', 'satwil_id': cls.polres.id, 'geometri': BATAS})
        cls.kec = cls.env['taktikal.kecamatan'].create({
            'kode': '990101', 'name': 'Kec Uji', 'kabupaten_id': cls.kab.id, 'satwil_id': cls.polsek.id})
        Desa = cls.env['taktikal.desa']
        cls.desa = Desa.create({'kode': '9901012001', 'name': 'Desa Uji', 'kecamatan_id': cls.kec.id})
        Desa.create({'kode': '9901011001', 'name': 'Kel Uji', 'tipe': 'KELURAHAN', 'kecamatan_id': cls.kec.id})

    def test_jenjang_dan_jumlah(self):
        self.assertEqual(self.desa.kabupaten_id, self.kab)
        self.assertEqual((self.kab.jumlah_kecamatan, self.kab.jumlah_desa, self.kec.jumlah_desa), (1, 2, 2))
        self.assertTrue(self.kab.ada_batas)
        self.assertFalse(self.kec.ada_batas)
        # Wilayah hukum terlihat dari satwil
        self.assertEqual(self.polres.kabupaten_ids, self.kab)
        self.assertEqual(self.polsek.kecamatan_ids, self.kec)
        # Pencarian lewat kode
        self.assertIn(self.kec, self.env['taktikal.kecamatan'].search([('display_name', 'ilike', '990101')]))

    def test_validasi(self):
        with self.assertRaises(ValidationError):
            self.kab.satwil_id = self.polsek
        with self.assertRaises(ValidationError):
            self.kec.satwil_id = self.polres
        with self.assertRaises(ValidationError):
            self.desa.geometri = 'bukan geojson'
        with self.assertRaises(ValidationError):
            self.desa.geometri = '{"type": "Point", "coordinates": [110.37, -7.78]}'
        self.desa.geometri = BATAS
        self.assertTrue(self.desa.ada_batas)

    def test_akses(self):
        petugas = new_test_user(self.env, login='uji.wil.petugas',
                                groups='base.group_user,peta_taktikal.group_petugas')
        self.assertEqual(self.kab.with_user(petugas).name, 'Kab Uji')
        with self.assertRaises(AccessError):
            self.kab.with_user(petugas).write({'name': 'Ubah'})
        admin = new_test_user(self.env, login='uji.wil.admin', groups='base.group_user,peta_taktikal.group_admin')
        self.kab.with_user(admin).write({'name': 'Kab Uji Baru'})
        with self.assertRaises(AccessError):
            self.desa.with_user(admin).unlink()

    def test_titik_dalam_poligon(self):
        # Persegi dengan lubang di tengah
        luar = [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]
        lubang = [[4, 4], [6, 4], [6, 6], [4, 6], [4, 4]]
        poligon = [[luar, lubang]]
        self.assertTrue(titik_dalam_poligon(poligon, 2, 2))
        self.assertFalse(titik_dalam_poligon(poligon, 5, 5))
        self.assertFalse(titik_dalam_poligon(poligon, 11, 5))

    def test_wilayah_pos_dan_giat(self):
        Kab = self.env['taktikal.kabupaten']
        kab2 = Kab.create({'kode': '9902', 'name': 'Kota Uji', 'tipe': 'KOTA', 'geometri': kotak(120, -10, 121, -9)})
        kec_a = self.env['taktikal.kecamatan'].create({'kode': '990201', 'name': 'Kec Barat', 'kabupaten_id': kab2.id,
                                                       'geometri': kotak(120, -10, 120.5, -9)})
        kec_b = self.env['taktikal.kecamatan'].create({'kode': '990202', 'name': 'Kec Timur', 'kabupaten_id': kab2.id,
                                                       'geometri': kotak(120.5, -10, 121, -9)})
        desa = self.env['taktikal.desa'].create({'kode': '9902012001', 'name': 'Desa Barat', 'kecamatan_id': kec_a.id,
                                                 'geometri': kotak(120, -10, 120.5, -9.5)})
        mulai = fields.Datetime.now() + timedelta(days=1)
        giat = self.env['taktikal.giat'].create({
            'name': 'Giat Wilayah Uji', 'satwil_id': self.polres.id,
            'waktu_mulai': mulai, 'waktu_selesai': mulai + timedelta(hours=2),
            'pos_ids': [(0, 0, {'name': 'Pos A', 'latitude': -9.8, 'longitude': 120.2}),
                        (0, 0, {'name': 'Pos B', 'latitude': -9.2, 'longitude': 120.8}),
                        (0, 0, {'name': 'Pos Luar', 'latitude': -5, 'longitude': 100})],
        })
        pos_a, pos_b, pos_luar = giat.pos_ids
        self.assertEqual((pos_a.desa_id, pos_a.kecamatan_id, pos_a.kabupaten_id), (desa, kec_a, kab2))
        self.assertEqual((pos_b.desa_id, pos_b.kecamatan_id), (self.env['taktikal.desa'], kec_b))
        self.assertFalse(pos_luar.kabupaten_id)
        self.assertEqual(pos_a._wilayah_ringkas(), 'Desa Barat, Kec. Kec Barat, Kota Uji')
        self.assertEqual(giat.kecamatan_ids, kec_a | kec_b)
        self.assertEqual(giat.wilayah, 'Kec. Kec Barat, Kec. Kec Timur (Kota Uji)')
        # Titik digeser: wilayah ikut berubah
        pos_b.write({'latitude': -9.7, 'longitude': 120.3})
        self.assertEqual(pos_b.desa_id, desa)
        self.assertEqual(giat.kecamatan_ids, kec_a)
        # Batas wilayah diubah: pencarian memakai batas terbaru
        kec_b.geometri = kotak(100, -6, 101, -4)
        pos_luar.write({'latitude': -5.1})
        self.assertEqual(pos_luar.kecamatan_id, kec_b)
        self.assertEqual(self.env['taktikal.giat'].search([('kecamatan_ids', '=', kec_b.id)]), giat)

    def test_sederhanakan_garis(self):
        # Titik segaris dan simpangan kecil dibuang, sudut dipertahankan
        garis = [[0, 0], [1, 0.00001], [2, 0], [2, 1], [2, 2]]
        self.assertEqual(sederhanakan_garis(garis, 0.001), [[0, 0], [2, 0], [2, 2]])
        self.assertEqual(sederhanakan_garis(garis, 0.000001), [[0, 0], [1, 0.00001], [2, 0], [2, 2]])

    def test_batas_wilayah_dashboard(self):
        Dashboard = self.env['taktikal.dashboard']
        pimpinan = new_test_user(self.env, login='uji.wil.pimpinan', taktikal_satwil_id=self.polres.id,
                                 groups='base.group_user,peta_taktikal.group_pimpinan')
        kab = {f['id']: f for f in Dashboard.with_user(pimpinan).batas_wilayah('kabupaten')}
        self.assertEqual(kab[self.kab.id]['nama'], 'Kab Uji')
        self.assertEqual(kab[self.kab.id]['geometri']['type'], 'MultiPolygon')
        # Kecamatan tanpa batas tidak dikirim; induknya ikut sebagai keterangan label
        self.kec.geometri = BATAS
        kec = {f['id']: f for f in Dashboard.with_user(pimpinan).batas_wilayah('kecamatan')}
        self.assertEqual(kec[self.kec.id]['induk'], 'Kab Uji')
        self.assertNotIn(self.desa.id, {f['id'] for f in Dashboard.with_user(pimpinan).batas_wilayah('desa')})
        with self.assertRaises(UserError):
            Dashboard.with_user(pimpinan).batas_wilayah('provinsi')
        petugas = new_test_user(self.env, login='uji.wil.petugas2', groups='base.group_user,peta_taktikal.group_petugas')
        with self.assertRaises(AccessError):
            Dashboard.with_user(petugas).batas_wilayah('kabupaten')

    def test_data_wilayah_diy(self):
        kab = self.env.ref('peta_taktikal.kab_34_04', raise_if_not_found=False)
        if not kab:
            self.skipTest('Data wilayah DIY sudah dihapus admin')
        self.assertEqual(kab.satwil_id, self.env.ref('peta_taktikal.satwil_polresta_sleman'))
        kec = self.env.ref('peta_taktikal.kec_34_01_01')
        self.assertEqual((kec.name, kec.satwil_id.name), ('Temon', 'Polsek Temon'))
        self.assertTrue(kec.ada_batas)
