"""Wilayah administrasi: kabupaten/kota, kecamatan, desa/kelurahan, dan hubungannya ke satwil.

Tes tidak bergantung pada data demo; wilayah dan satwil dibuat sendiri, kecuali pemeriksaan data wilayah DIY
yang dimuat sebagai data modul (bukan demo).
"""
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

BATAS = '{"type": "Polygon", "coordinates": [[[110.37, -7.78], [110.38, -7.78], [110.38, -7.79], [110.37, -7.78]]]}'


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

    def test_data_wilayah_diy(self):
        kab = self.env.ref('peta_taktikal.kab_34_04', raise_if_not_found=False)
        if not kab:
            self.skipTest('Data wilayah DIY sudah dihapus admin')
        self.assertEqual(kab.satwil_id, self.env.ref('peta_taktikal.satwil_polresta_sleman'))
        kec = self.env.ref('peta_taktikal.kec_34_01_01')
        self.assertEqual((kec.name, kec.satwil_id.name), ('Temon', 'Polsek Temon'))
        self.assertTrue(kec.ada_batas)
