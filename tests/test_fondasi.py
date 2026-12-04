"""Tahap A: satwil berjenjang, satker, master personel, peran, dan cakupan akses per satwil.

Tes tidak bergantung pada data demo; satwil dan personel dibuat sendiri.
"""
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install', 'peta_taktikal')
class TestFondasi(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Satwil = cls.env['taktikal.satwil']
        cls.polda = Satwil.create({'name': 'Polda Uji', 'tingkat': 'POLDA'})
        cls.polres_a = Satwil.create({'name': 'Polres Uji A', 'tingkat': 'POLRES', 'parent_id': cls.polda.id})
        cls.polres_b = Satwil.create({'name': 'Polres Uji B', 'tingkat': 'POLRES', 'parent_id': cls.polda.id})
        cls.polsek_a1 = Satwil.create({'name': 'Polsek Uji A1', 'tingkat': 'POLSEK', 'parent_id': cls.polres_a.id})
        cls.polsek_b1 = Satwil.create({'name': 'Polsek Uji B1', 'tingkat': 'POLSEK', 'parent_id': cls.polres_b.id})

        Satker = cls.env['taktikal.satker']
        cls.satker_polres = Satker.create({'name': 'Sat Uji', 'tingkat': 'POLRES'})
        cls.satker_polsek = Satker.create({'name': 'Unit Uji', 'tingkat': 'POLSEK'})

        Personel = cls.env['taktikal.personel']
        cls.p_polda = Personel.create({'nrp': '10000001', 'name': 'Uji Polda', 'satwil_id': cls.polda.id})
        cls.p_a = Personel.create({'nrp': '10000002', 'name': 'Uji Polres A', 'satwil_id': cls.polres_a.id})
        cls.p_a1 = Personel.create({'nrp': '10000003', 'name': 'Uji Polsek A1', 'satwil_id': cls.polsek_a1.id})
        cls.p_b1 = Personel.create({'nrp': '10000004', 'name': 'Uji Polsek B1', 'satwil_id': cls.polsek_b1.id})
        cls.semua = cls.p_polda | cls.p_a | cls.p_a1 | cls.p_b1

    def _user(self, login, peran, satwil=None):
        return new_test_user(self.env, login=login, groups='base.group_user,peta_taktikal.%s' % peran,
                             taktikal_satwil_id=satwil.id if satwil else False)

    def _terlihat(self, user):
        return self.env['taktikal.personel'].with_user(user).search([('id', 'in', self.semua.ids)])

    # ── Satwil dan satker ──────────────────────────────────────────────────
    def test_jenjang_satwil(self):
        Satwil = self.env['taktikal.satwil']
        with self.assertRaises(ValidationError):
            Satwil.create({'name': 'Polres Tanpa Atasan', 'tingkat': 'POLRES'})
        with self.assertRaises(ValidationError):
            Satwil.create({'name': 'Polsek Langsung Polda', 'tingkat': 'POLSEK', 'parent_id': self.polda.id})
        with self.assertRaises(ValidationError):
            Satwil.create({'name': 'Polda Berinduk', 'tingkat': 'POLDA', 'parent_id': self.polda.id})
        self.assertEqual(self.polsek_a1.complete_name, 'Polda Uji / Polres Uji A / Polsek Uji A1')
        # Mengubah tingkat atasan tidak boleh membuat jenjang jajarannya tidak sah
        # (Polres A sah sebagai Polsek di bawah Polres B, tetapi Polsek A1 jadi berada di bawah Polsek)
        with self.assertRaisesRegex(ValidationError, 'Polsek Uji A1'):
            self.polres_a.write({'tingkat': 'POLSEK', 'parent_id': self.polres_b.id})

    def test_jumlah_personel_termasuk_jajaran(self):
        self.assertEqual(self.polda.jumlah_personel, 4)
        self.assertEqual(self.polres_a.jumlah_personel, 2)
        self.assertEqual(self.polsek_b1.jumlah_personel, 1)

    def test_data_satwil_diy_lengkap(self):
        Satwil = self.env['taktikal.satwil'].with_context(active_test=False)
        polda = self.env.ref('peta_taktikal.satwil_polda_diy')
        self.assertEqual(Satwil.search_count([('id', 'child_of', polda.id), ('tingkat', '=', 'POLRES')]), 5)
        self.assertEqual(Satwil.search_count([('id', 'child_of', polda.id), ('tingkat', '=', 'POLSEK')]), 78)

    # ── Personel ───────────────────────────────────────────────────────────
    def test_nrp_unik_dan_angka(self):
        Personel = self.env['taktikal.personel']
        with self.assertRaises(ValidationError):
            Personel.create({'nrp': '12AB', 'name': 'Salah', 'satwil_id': self.polda.id})
        p = Personel.create({'nrp': ' 1000 0099 ', 'name': '  Rapi  ', 'satwil_id': self.polda.id})
        self.assertEqual((p.nrp, p.name), ('10000099', 'Rapi'))
        with self.assertRaises(Exception), self.cr.savepoint():
            Personel.create({'nrp': '10000099', 'name': 'Ganda', 'satwil_id': self.polda.id})

    def test_satker_sesuai_tingkat(self):
        with self.assertRaisesRegex(ValidationError, 'bukan satker tingkat Polsek'):
            self.p_a1.satker_id = self.satker_polres
        self.p_a1.satker_id = self.satker_polsek
        self.p_a.satker_id = self.satker_polres
        self.assertEqual(self.p_a1.display_name, 'Uji Polsek A1 (10000003)')

    # ── Peran ──────────────────────────────────────────────────────────────
    def test_peran_tunggal_dan_wajib_satwil(self):
        with self.assertRaises(ValidationError):
            self._user('uji.tanpa.satwil', 'group_admin_satwil')
        with self.assertRaises(ValidationError):
            new_test_user(self.env, login='uji.dua.peran', taktikal_satwil_id=self.polda.id,
                          groups='base.group_user,peta_taktikal.group_petugas,peta_taktikal.group_pimpinan')
        # Peran ganda lewat sisi grup juga ditolak
        user = self._user('uji.lewat.grup', 'group_petugas', self.polda)
        with self.assertRaises(ValidationError):
            self.env.ref('peta_taktikal.group_pimpinan').user_ids = [(4, user.id)]

    # ── Cakupan akses ──────────────────────────────────────────────────────
    def test_petugas_dan_pimpinan_lihat_jajarannya(self):
        for peran in ('group_petugas', 'group_pimpinan'):
            polres = self._user('uji.%s.a' % peran, peran, self.polres_a)
            self.assertEqual(self._terlihat(polres), self.p_a | self.p_a1, peran)
            polsek = self._user('uji.%s.b1' % peran, peran, self.polsek_b1)
            self.assertEqual(self._terlihat(polsek), self.p_b1, peran)
            polda = self._user('uji.%s.polda' % peran, peran, self.polda)
            self.assertEqual(self._terlihat(polda), self.semua, peran)
            with self.assertRaises(AccessError):
                self.p_a1.with_user(polres).name = 'Ubah'

    def test_admin_satwil_baca_semua_kelola_jajarannya(self):
        admin_a = self._user('uji.admin.a', 'group_admin_satwil', self.polres_a)
        self.assertEqual(self._terlihat(admin_a), self.semua)
        Personel = self.env['taktikal.personel'].with_user(admin_a)
        baru = Personel.create({'nrp': '10000010', 'name': 'Baru A1', 'satwil_id': self.polsek_a1.id})
        baru.jabatan = 'Banit'
        self.assertEqual(Personel.default_get(['satwil_id'])['satwil_id'], self.polres_a.id)
        with self.assertRaises(AccessError):
            Personel.create({'nrp': '10000011', 'name': 'Di luar', 'satwil_id': self.polsek_b1.id})
        with self.assertRaises(AccessError):
            self.p_b1.with_user(admin_a).jabatan = 'Ubah'
        # Tidak boleh memindahkan personel ke luar cakupannya
        with self.assertRaises(AccessError):
            self.p_a1.with_user(admin_a).satwil_id = self.polres_b
        with self.assertRaises(AccessError):
            baru.unlink()

    def test_admin_polda_kelola_semua(self):
        admin = self._user('uji.admin.polda', 'group_admin_satwil', self.polda)
        self.p_b1.with_user(admin).jabatan = 'Banit Samapta'
        self.p_b1.with_user(admin).satwil_id = self.polsek_a1
        self.assertEqual(self.p_b1.satwil_id, self.polsek_a1)

    def test_ganti_satwil_akun_langsung_berlaku(self):
        user = self._user('uji.pindah', 'group_petugas', self.polsek_a1)
        self.assertEqual(self._terlihat(user), self.p_a1)
        user.taktikal_satwil_id = self.polsek_b1
        self.assertEqual(self._terlihat(user), self.p_b1)

    def test_referensi_hanya_dikelola_administrator(self):
        admin_satwil = self._user('uji.admin.ref', 'group_admin_satwil', self.polda)
        self.assertTrue(self.polsek_a1.with_user(admin_satwil).name)
        with self.assertRaises(AccessError):
            self.polsek_a1.with_user(admin_satwil).name = 'Ubah'
        with self.assertRaises(AccessError):
            self.satker_polsek.with_user(admin_satwil).name = 'Ubah'
        admin = self._user('uji.admin.sistem', 'group_admin')
        self.polsek_a1.with_user(admin).alamat = 'Jl. Uji'
        self.assertEqual(self._terlihat(admin), self.semua)
