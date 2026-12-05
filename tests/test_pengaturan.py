"""Pengaturan Peta: kunci API penyedia peta dasar di halaman Pengaturan Odoo (hanya Administrator sistem).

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
        cls.admin_taktikal = new_test_user(cls.env, login='uji.peta.admin', groups=grup % 'group_admin')
        cls.pimpinan = new_test_user(cls.env, login='uji.peta.pimpinan', groups=grup % 'group_pimpinan',
                                     taktikal_satwil_id=satwil.id)
        Param = cls.env['ir.config_parameter'].sudo()
        for param in ('kunci_maptiler', 'kunci_esri', 'kunci_thunderforest', 'kunci_carto'):
            Param.set_param('peta_taktikal.' + param, False)

    def simpan(self, **nilai):
        self.env['res.config.settings'].create(nilai).execute()

    def peta_dasar(self):
        return {d['nama']: d for d in self.env['taktikal.dashboard'].with_user(self.pimpinan).pilihan()['peta_dasar']}

    def test_hanya_administrator_sistem(self):
        with self.assertRaises(AccessError):
            self.env['res.config.settings'].with_user(self.admin_taktikal).create({}).execute()

    def test_daftar_untuk_peta_form_giat(self):
        PetaDasar = self.env['taktikal.pengaturan']
        self.assertEqual(PetaDasar.with_user(self.pimpinan).daftar_peta_dasar()[0]['nama'], 'Jalan')
        bukan_pengguna = new_test_user(self.env, login='uji.peta.luar', groups='base.group_user')
        with self.assertRaises(AccessError):
            PetaDasar.with_user(bukan_pengguna).daftar_peta_dasar()

    def test_peta_dasar_mengikuti_kunci(self):
        tanpa_kunci = list(self.peta_dasar())
        self.assertEqual(tanpa_kunci, ['Jalan', 'Satelit', 'Topografi'])

        self.simpan(taktikal_kunci_maptiler=' kunci-uji-mt ', taktikal_kunci_esri='kunci-uji-esri',
                    taktikal_kunci_thunderforest='kunci-uji-tf', taktikal_kunci_carto='kunci-uji-carto')
        daftar = self.peta_dasar()
        for nama in ('CARTO Terang', 'CARTO Voyager', 'MapTiler Satelit + Label', 'Thunderforest Transportasi'):
            self.assertIn(nama, daftar)
        # Spasi di tepi kunci dibuang
        self.assertTrue(daftar['MapTiler Jalan']['url'].endswith('?key=kunci-uji-mt'))
        self.assertTrue(daftar['CARTO Gelap']['url'].endswith('?key=kunci-uji-carto'))
        self.assertTrue(daftar['Satelit']['url'].endswith('?token=kunci-uji-esri'))

        # Kunci dikosongkan: penyedianya hilang lagi
        self.simpan(taktikal_kunci_maptiler=False, taktikal_kunci_esri=False, taktikal_kunci_thunderforest=False,
                    taktikal_kunci_carto=False)
        self.assertEqual(list(self.peta_dasar()), tanpa_kunci)
