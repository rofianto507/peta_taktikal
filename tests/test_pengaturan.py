"""Pengaturan Peta: kunci API penyedia peta dasar, hanya untuk Administrator Peta Taktikal.

Kunci yang dipakai di sini kunci palsu untuk uji.
"""
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install', 'peta_taktikal')
class TestPengaturan(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        satwil = cls.env['taktikal.satwil'].create({'name': 'Polda Uji Peta', 'tingkat': 'POLDA'})
        grup = 'base.group_user,peta_taktikal.%s'
        cls.admin = new_test_user(cls.env, login='uji.peta.admin', groups=grup % 'group_admin')
        cls.admin_satwil = new_test_user(cls.env, login='uji.peta.admin.satwil', groups=grup % 'group_admin_satwil',
                                         taktikal_satwil_id=satwil.id)
        cls.pimpinan = new_test_user(cls.env, login='uji.peta.pimpinan', groups=grup % 'group_pimpinan',
                                     taktikal_satwil_id=satwil.id)
        Param = cls.env['ir.config_parameter'].sudo()
        for param in ('kunci_maptiler', 'kunci_esri', 'kunci_thunderforest', 'carto_aktif'):
            Param.set_param('peta_taktikal.' + param, False)

    def nama_peta(self, user=None):
        Dashboard = self.env['taktikal.dashboard'].with_user(user or self.pimpinan)
        return [d['nama'] for d in Dashboard.pilihan()['peta_dasar']]

    def test_hanya_administrator(self):
        for user in (self.admin_satwil, self.pimpinan):
            with self.assertRaises(AccessError):
                self.env['taktikal.pengaturan'].with_user(user).create({}).action_simpan()

    def test_peta_dasar_mengikuti_kunci(self):
        tanpa_kunci = self.nama_peta()
        self.assertEqual(tanpa_kunci, ['Jalan', 'CARTO Terang', 'CARTO Gelap', 'CARTO Voyager', 'Satelit', 'Topografi'])

        Pengaturan = self.env['taktikal.pengaturan'].with_user(self.admin)
        Pengaturan.create({'kunci_maptiler': ' kunci-uji-mt ', 'kunci_esri': 'kunci-uji-esri',
                           'kunci_thunderforest': 'kunci-uji-tf', 'carto_aktif': False}).action_simpan()
        # Nilai tersimpan dibaca lagi saat formulir dibuka; spasi di tepi kunci dibuang
        nilai = Pengaturan.default_get(['kunci_maptiler', 'carto_aktif'])
        self.assertEqual(nilai, {'kunci_maptiler': 'kunci-uji-mt', 'carto_aktif': False})

        daftar = {d['nama']: d for d in self.env['taktikal.dashboard'].with_user(self.pimpinan).pilihan()['peta_dasar']}
        self.assertNotIn('CARTO Terang', daftar)
        self.assertIn('MapTiler Satelit + Label', daftar)
        self.assertIn('Thunderforest Transportasi', daftar)
        self.assertTrue(daftar['MapTiler Jalan']['url'].endswith('?key=kunci-uji-mt'))
        self.assertTrue(daftar['Satelit']['url'].endswith('?token=kunci-uji-esri'))

        # Kunci dikosongkan: penyedianya hilang lagi
        Pengaturan.create({'kunci_maptiler': False, 'kunci_esri': '', 'kunci_thunderforest': False,
                           'carto_aktif': True}).action_simpan()
        self.assertEqual(self.nama_peta(), tanpa_kunci)
