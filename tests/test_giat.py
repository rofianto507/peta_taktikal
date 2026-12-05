"""Tahap B: giat, pos, anggota, alur status, kunci rencana, dan cakupan akses per satwil.

Tes tidak bergantung pada data demo; satwil, personel, dan akun dibuat sendiri.
"""
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install', 'peta_taktikal')
class TestGiat(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Satwil = cls.env['taktikal.satwil']
        cls.polda = Satwil.create({'name': 'Polda Uji', 'tingkat': 'POLDA'})
        cls.polres_a = Satwil.create({'name': 'Polres Uji A', 'tingkat': 'POLRES', 'parent_id': cls.polda.id})
        cls.polres_b = Satwil.create({'name': 'Polres Uji B', 'tingkat': 'POLRES', 'parent_id': cls.polda.id})
        cls.polsek_a1 = Satwil.create({'name': 'Polsek Uji A1', 'tingkat': 'POLSEK', 'parent_id': cls.polres_a.id})
        cls.polsek_b1 = Satwil.create({'name': 'Polsek Uji B1', 'tingkat': 'POLSEK', 'parent_id': cls.polres_b.id})

        Personel = cls.env['taktikal.personel']
        cls.p_a = Personel.create({'nrp': '20000001', 'name': 'Uji Polres A', 'satwil_id': cls.polres_a.id})
        cls.p_a1 = Personel.create({'nrp': '20000002', 'name': 'Uji Polsek A1', 'satwil_id': cls.polsek_a1.id})
        cls.p_b1 = Personel.create({'nrp': '20000003', 'name': 'Uji Polsek B1', 'satwil_id': cls.polsek_b1.id})

        cls.admin_a = cls._user('uji.g.admin.a', 'group_admin_satwil', cls.polres_a)
        cls.pimpinan_a = cls._user('uji.g.pimpinan.a', 'group_pimpinan', cls.polres_a)
        cls.petugas_a1 = cls._user('uji.g.petugas.a1', 'group_petugas', cls.polsek_a1)
        cls.admin = cls._user('uji.g.admin', 'group_admin')

        cls.giat_a = cls._giat('Giat Polres A', cls.polres_a)
        cls.giat_a1 = cls._giat('Giat Polsek A1', cls.polsek_a1)
        cls.giat_b1 = cls._giat('Giat Polsek B1', cls.polsek_b1)
        cls.semua = cls.giat_a | cls.giat_a1 | cls.giat_b1

    @classmethod
    def _user(cls, login, peran, satwil=None):
        return new_test_user(cls.env, login=login, groups='base.group_user,peta_taktikal.%s' % peran,
                             taktikal_satwil_id=satwil.id if satwil else False)

    @classmethod
    def _giat(cls, name, satwil, mulai_jam=24, durasi_jam=4, env=None):
        mulai = fields.Datetime.now() + timedelta(hours=mulai_jam)
        return (env or cls.env)['taktikal.giat'].create({
            'name': name, 'satwil_id': satwil.id,
            'waktu_mulai': mulai, 'waktu_selesai': mulai + timedelta(hours=durasi_jam)})

    def _pos(self, giat, name='Pos Uji', titik=True, user=None):
        Pos = self.env['taktikal.pos'].with_user(user) if user else self.env['taktikal.pos']
        vals = {'giat_id': giat.id, 'name': name}
        if titik:
            vals.update(latitude=-7.78, longitude=110.37)
        return Pos.create(vals)

    def _terlihat(self, model, user, domain):
        return self.env[model].with_user(user).search(domain)

    # ── Kode dan bawaan ───────────────────────────────────────────────────
    def test_kode_dan_satwil_bawaan(self):
        Giat = self.env['taktikal.giat'].with_user(self.admin_a)
        mulai = fields.Datetime.now() + timedelta(days=1)
        g1 = Giat.create({'name': 'Kode 1', 'waktu_mulai': mulai, 'waktu_selesai': mulai + timedelta(hours=1)})
        g2 = Giat.create({'name': 'Kode 2', 'waktu_mulai': mulai, 'waktu_selesai': mulai + timedelta(hours=1)})
        self.assertEqual(g1.satwil_id, self.polres_a)
        self.assertRegex(g1.code, r'^GIAT/\d{4}/\d{4}$')
        self.assertNotEqual(g1.code, g2.code)
        self.assertEqual(g1.state, 'draft')
        with self.assertRaises(ValidationError):
            Giat.create({'name': 'Terbalik', 'waktu_mulai': mulai, 'waktu_selesai': mulai - timedelta(hours=1)})

    # ── Cakupan akses ────────────────────────────────────────────────────
    def test_cakupan_baca(self):
        dalam = [('id', 'in', self.semua.ids)]
        self.assertEqual(self._terlihat('taktikal.giat', self.admin_a, dalam), self.giat_a | self.giat_a1)
        self.assertEqual(self._terlihat('taktikal.giat', self.pimpinan_a, dalam), self.giat_a | self.giat_a1)
        self.assertEqual(self._terlihat('taktikal.giat', self.petugas_a1, dalam), self.giat_a1)
        self.assertEqual(self._terlihat('taktikal.giat', self.admin, dalam), self.semua)
        # Pos dan anggota mengikuti satwil penyelenggara giat
        pos_a1, pos_b1 = self._pos(self.giat_a1), self._pos(self.giat_b1)
        pos_a1.personel_ids = self.p_a1
        pos_b1.personel_ids = self.p_b1
        self.assertEqual(self._terlihat('taktikal.pos', self.petugas_a1, [('id', 'in', (pos_a1 | pos_b1).ids)]),
                         pos_a1)
        self.assertEqual(self._terlihat('taktikal.anggota', self.petugas_a1, [('giat_id', 'in', self.semua.ids)]),
                         pos_a1.anggota_ids)

    def test_cakupan_kelola(self):
        Giat = self.env['taktikal.giat'].with_user(self.admin_a)
        mulai = fields.Datetime.now() + timedelta(days=1)
        with self.assertRaises(AccessError):
            Giat.create({'name': 'Di luar', 'satwil_id': self.polsek_b1.id,
                         'waktu_mulai': mulai, 'waktu_selesai': mulai + timedelta(hours=1)})
        self.giat_a1.with_user(self.admin_a).lokasi = 'Stadion'
        with self.assertRaises(AccessError):
            self.giat_b1.with_user(self.admin_a).lokasi = 'Ubah'
        # Tidak boleh memindahkan giat ke luar cakupan
        with self.assertRaises(AccessError):
            self.giat_a.with_user(self.admin_a).satwil_id = self.polres_b
        with self.assertRaises(AccessError):
            self.giat_a.with_user(self.pimpinan_a).lokasi = 'Ubah'
        with self.assertRaises(AccessError):
            self._pos(self.giat_b1, user=self.admin_a)
        with self.assertRaises(AccessError):
            self._pos(self.giat_a1, user=self.petugas_a1)
        # Giat tidak bisa dihapus oleh siapa pun; diarsipkan
        for user in (self.admin_a, self.admin):
            with self.assertRaises(AccessError):
                self.giat_a.with_user(user).unlink()
        self.giat_a.with_user(self.admin_a).active = False
        self.assertFalse(self.giat_a.active)

    def test_personel_bko_dan_satu_pos_per_giat(self):
        pos1 = self._pos(self.giat_a, 'Pos 1', user=self.admin_a)
        pos2 = self._pos(self.giat_a, 'Pos 2', user=self.admin_a)
        # Admin satwil boleh menugaskan personel dari satwil lain (BKO)
        pos1.with_user(self.admin_a).personel_ids = self.p_a | self.p_b1
        self.assertEqual(pos1.anggota_ids.personel_id, self.p_a | self.p_b1)
        self.assertEqual(self.giat_a.jumlah_personel, 2)
        # Pimpinan tetap bisa melihat nama personel BKO di giatnya
        data = pos1.anggota_ids.with_user(self.pimpinan_a).read(['personel_id', 'nrp', 'personel_satwil_id'])
        self.assertIn('20000003', [d['nrp'] for d in data])
        with self.assertRaises(Exception), self.cr.savepoint():
            pos2.with_user(self.admin_a).personel_ids = self.p_b1
        # Di giat lain, personel yang sama boleh ditugaskan lagi
        self._pos(self.giat_a1, user=self.admin_a).with_user(self.admin_a).personel_ids = self.p_b1
        # Melepas personel menghapus baris anggotanya
        pos1.with_user(self.admin_a).personel_ids = self.p_a
        self.assertEqual(pos1.anggota_ids.personel_id, self.p_a)

    def test_radius_dan_titik(self):
        pos = self._pos(self.giat_a)
        for radius in (5, 6000):
            with self.assertRaises(ValidationError):
                pos.radius_m = radius
        with self.assertRaises(ValidationError):
            pos.latitude = 120

    # ── Alur status dan kunci rencana ─────────────────────────────────────
    def test_alur_status(self):
        giat = self.giat_a.with_user(self.admin_a)
        with self.assertRaisesRegex(UserError, 'minimal satu pos'):
            giat.action_siapkan()
        pos = self._pos(self.giat_a, titik=False, user=self.admin_a)
        with self.assertRaisesRegex(UserError, 'titik lokasi'):
            giat.action_siapkan()
        pos.write({'latitude': -7.78, 'longitude': 110.37})
        pos.personel_ids = self.p_a
        with self.assertRaises(AccessError):
            self.giat_a.with_user(self.pimpinan_a).action_siapkan()
        with self.assertRaisesRegex(UserError, 'lewat tombol'):
            giat.write({'state': 'siap'})
        giat.action_siapkan()
        self.assertEqual((giat.state, giat.tahap), ('siap', 'terjadwal'))

        # Rencana terkunci selama Siap
        with self.assertRaisesRegex(UserError, 'Kembalikan ke Draf'):
            giat.name = 'Ubah'
        with self.assertRaisesRegex(UserError, 'Kembalikan ke Draf'):
            self._pos(self.giat_a, 'Pos Baru', user=self.admin_a)
        with self.assertRaisesRegex(UserError, 'Kembalikan ke Draf'):
            pos.radius_m = 200
        with self.assertRaisesRegex(UserError, 'Kembalikan ke Draf'):
            pos.personel_ids = self.p_a | self.p_a1
        with self.assertRaisesRegex(UserError, 'Kembalikan ke Draf'):
            pos.unlink()
        # Arsip tetap boleh
        giat.active = False
        giat.active = True

        giat.action_draft()
        giat.name = 'Sudah Diubah'
        pos.unlink()
        self.assertFalse(giat.pos_ids)

        giat.action_batal()
        self.assertEqual(giat.tahap, 'batal')
        with self.assertRaises(UserError):
            giat.action_draft()
        with self.assertRaises(UserError):
            giat.action_siapkan()

    def test_geser_titik_pos(self):
        """Titik pos boleh digeser saat Draf dan saat Siap sebelum check-in dibuka; rencana lain tetap terkunci."""
        pos = self._pos(self.giat_a, user=self.admin_a)
        giat = self.giat_a.with_user(self.admin_a)
        self.assertTrue(giat.titik_bisa_digeser)
        pos.write({'latitude': -7.79, 'longitude': 110.38})
        giat.action_siapkan()
        self.assertTrue(giat.titik_bisa_digeser)
        pos.write({'latitude': -7.80, 'longitude': 110.39})
        self.assertEqual((pos.latitude, pos.longitude), (-7.80, 110.39))
        self.assertTrue(any('Titik pos digeser' in (body or '') for body in self.giat_a.message_ids.mapped('body')))
        with self.assertRaisesRegex(UserError, 'Kembalikan ke Draf'):
            pos.write({'latitude': -7.81, 'radius_m': 200})

        # Tidak bisa digeser lagi sejak check-in dibuka (30 menit sebelum mulai)
        giat.sudo().write({'waktu_mulai': fields.Datetime.now() + timedelta(minutes=20)})
        self.assertFalse(giat._titik_bisa_digeser())
        with self.assertRaisesRegex(UserError, 'Kembalikan ke Draf'):
            pos.latitude = -7.82
        # Giat berlangsung dan giat diarsipkan juga terkunci
        giat.sudo().write({'waktu_mulai': fields.Datetime.now() - timedelta(hours=1)})
        self.assertEqual(giat.tahap, 'berlangsung')
        self.assertFalse(giat.titik_bisa_digeser)
        giat.sudo().write({'waktu_mulai': fields.Datetime.now() + timedelta(days=1), 'active': False})
        self.assertFalse(giat.titik_bisa_digeser)
        with self.assertRaisesRegex(UserError, 'Kembalikan ke Draf'):
            pos.latitude = -7.82

    def test_tahap_dari_waktu(self):
        lalu = self._giat('Lalu', self.polres_a, mulai_jam=-10)
        kini = self._giat('Kini', self.polres_a, mulai_jam=-1)
        nanti = self._giat('Nanti', self.polres_a, mulai_jam=5)
        siap = lalu | kini | nanti
        siap.sudo().write({'state': 'siap'})
        self.assertEqual(siap.mapped('tahap'), ['selesai', 'berlangsung', 'terjadwal'])
        Giat = self.env['taktikal.giat']
        dalam = [('id', 'in', (siap | self.giat_a).ids)]
        self.assertEqual(Giat.search(dalam + [('tahap', '=', 'berlangsung')]), kini)
        self.assertEqual(Giat.search(dalam + [('tahap', 'in', ['selesai', 'terjadwal'])]), lalu | nanti)
        self.assertEqual(Giat.search(dalam + [('tahap', '=', 'draf')]), self.giat_a)

    # ── Tampilan form ─────────────────────────────────────────────────────
    def test_isi_lewat_form(self):
        mulai = fields.Datetime.now() + timedelta(days=2)
        with Form(self.env['taktikal.giat'].with_user(self.admin_a)) as f:
            f.name = 'Giat Lewat Form'
            f.waktu_mulai = mulai
            f.waktu_selesai = mulai + timedelta(hours=3)
            with f.pos_ids.new() as pos:
                pos.name = 'Pos Utara'
                pos.latitude, pos.longitude, pos.radius_m = -7.78, 110.37, 150
                pos.personel_ids.add(self.p_a)
                pos.personel_ids.add(self.p_b1)
        giat = f.record
        self.assertEqual(giat.satwil_id, self.polres_a)
        self.assertEqual(giat.pos_ids.anggota_ids.personel_id, self.p_a | self.p_b1)
        with Form(giat.with_user(self.admin_a)) as f:
            with f.pos_ids.edit(0) as pos:
                pos.personel_ids.remove(self.p_b1.id)
        self.assertEqual(giat.pos_ids.anggota_ids.personel_id, self.p_a)
        giat.with_user(self.admin_a).action_siapkan()
        self.assertEqual(giat.state, 'siap')

    # ── Kehadiran hanya lewat aplikasi ponsel ─────────────────────────────
    def test_kehadiran_tidak_diisi_dari_backend(self):
        pos = self._pos(self.giat_a, user=self.admin_a)
        pos.personel_ids = self.p_a
        anggota = pos.anggota_ids.with_user(self.admin_a)
        with self.assertRaisesRegex(UserError, 'aplikasi ponsel'):
            anggota.hadir = True
        with self.assertRaisesRegex(UserError, 'aplikasi ponsel'):
            self.env['taktikal.anggota'].with_user(self.admin_a).create(
                {'pos_id': pos.id, 'personel_id': self.p_a1.id, 'sumber': 'tambahan'})
        # Server (sudo) mencatat kehadiran; personel yang hadir tidak bisa dilepas
        anggota.sudo().write({'hadir': True, 'waktu_hadir': fields.Datetime.now()})
        self.assertEqual(self.giat_a.jumlah_hadir, 1)
        with self.assertRaisesRegex(UserError, 'tercatat hadir'):
            anggota.unlink()
