"""Profil satwil: pimpinan beserta riwayatnya, markas, dan ringkasan giat.

Tes tidak bergantung pada data demo; satwil, personel, dan giat dibuat sendiri.
"""
from datetime import date, timedelta

from odoo import fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged


@tagged('post_install', '-at_install', 'peta_taktikal')
class TestProfilSatwil(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Satwil = cls.env['taktikal.satwil']
        cls.polda = Satwil.create({'name': 'Polda Uji Profil', 'tingkat': 'POLDA'})
        cls.polresta = Satwil.create({'name': 'Polresta Uji Profil', 'tingkat': 'POLRES', 'parent_id': cls.polda.id})
        cls.polsek = Satwil.create({'name': 'Polsek Uji Profil', 'tingkat': 'POLSEK', 'parent_id': cls.polresta.id})
        Personel = cls.env['taktikal.personel']
        cls.p1 = Personel.create({'nrp': '60000001', 'name': 'Profil Satu', 'pangkat': 'Kombes Pol',
                                  'satwil_id': cls.polresta.id})
        cls.p2 = Personel.create({'nrp': '60000002', 'name': 'Profil Dua', 'pangkat': 'Kombes Pol',
                                  'satwil_id': cls.polresta.id})
        cls.p3 = Personel.create({'nrp': '60000003', 'name': 'Profil Tiga', 'pangkat': 'AKBP',
                                  'satwil_id': cls.polresta.id})
        cls.Pimpinan = cls.env['taktikal.satwil.pimpinan']

    def test_sebutan(self):
        self.assertEqual((self.polresta.sebutan_kepala, self.polresta.sebutan_wakil), ('Kapolresta', 'Wakapolresta'))
        self.assertEqual(self.polsek.sebutan_kepala, 'Kapolsek')
        self.assertEqual(self.polda.sebutan_kepala, 'Kapolda')

    def test_pergantian_pimpinan(self):
        hari_ini = fields.Date.context_today(self.Pimpinan)
        lama = self.Pimpinan.create({'satwil_id': self.polresta.id, 'jabatan': 'kepala', 'personel_id': self.p1.id,
                                     'tanggal_mulai': hari_ini - timedelta(days=400)})
        self.Pimpinan.create({'satwil_id': self.polresta.id, 'jabatan': 'wakil', 'personel_id': self.p3.id,
                              'tanggal_mulai': hari_ini - timedelta(days=100)})
        self.assertEqual((self.polresta.kepala_id, self.polresta.wakil_id), (self.p1, self.p3))
        # Kepala baru: masa jabatan pendahulu otomatis diakhiri sehari sebelumnya
        baru = self.Pimpinan.create({'satwil_id': self.polresta.id, 'jabatan': 'kepala', 'personel_id': self.p2.id,
                                     'tanggal_mulai': hari_ini - timedelta(days=10)})
        self.assertEqual(lama.tanggal_selesai, hari_ini - timedelta(days=11))
        self.assertFalse(lama.menjabat)
        self.assertTrue(baru.menjabat)
        self.polresta.invalidate_recordset()
        self.assertEqual(self.polresta.kepala_id, self.p2)
        self.assertEqual(baru.sebutan, 'Kapolresta')
        # Masa jabatan yang bertabrakan ditolak
        with self.assertRaises(ValidationError):
            self.Pimpinan.create({'satwil_id': self.polresta.id, 'jabatan': 'kepala', 'personel_id': self.p3.id,
                                  'tanggal_mulai': hari_ini - timedelta(days=300),
                                  'tanggal_selesai': hari_ini - timedelta(days=200)})
        with self.assertRaises(ValidationError):
            baru.tanggal_selesai = baru.tanggal_mulai - timedelta(days=1)

    def test_markas(self):
        self.polresta.write({'latitude': -7.78, 'longitude': 110.37})
        with self.assertRaises(ValidationError):
            self.polresta.latitude = 120

    def test_ringkasan_giat(self):
        now = fields.Datetime.now()
        Giat = self.env['taktikal.giat']

        def giat(nama, satwil, mulai, siap=True):
            g = Giat.create({'name': nama, 'satwil_id': satwil.id, 'waktu_mulai': mulai,
                             'waktu_selesai': mulai + timedelta(hours=2),
                             'pos_ids': [(0, 0, {'name': 'Pos', 'latitude': -7.78, 'longitude': 110.37,
                                                 'personel_ids': [(6, 0, (self.p1 | self.p2).ids)]})]})
            if siap:
                g.sudo().write({'state': 'siap'})
            return g
        giat('Draf', self.polresta, now + timedelta(days=2), siap=False)
        giat('Terjadwal', self.polsek, now + timedelta(days=2))
        selesai = giat('Selesai', self.polsek, now - timedelta(days=2))
        selesai.pos_ids.anggota_ids[0].sudo().hadir = True
        self.assertEqual((self.polresta.giat_draf, self.polresta.giat_terjadwal, self.polresta.giat_selesai,
                          self.polresta.giat_total), (1, 1, 1, 3))
        self.assertEqual(self.polresta.kehadiran_rata, 50.0)
        # Polsek hanya menghitung giatnya sendiri
        self.assertEqual(self.polsek.giat_total, 2)
        aksi = self.polresta.with_context(tahap_giat='selesai').action_lihat_giat()
        self.assertEqual(Giat.search(aksi['domain']), selesai)

    def test_markas_dashboard(self):
        self.polresta.write({'latitude': -7.78, 'longitude': 110.37, 'telepon': '0274-1234'})
        self.polsek.write({'latitude': -7.76, 'longitude': 110.39})
        self.Pimpinan.create({'satwil_id': self.polresta.id, 'personel_id': self.p1.id, 'tanggal_mulai': date.today()})
        mulai = fields.Datetime.now() + timedelta(days=1)
        self.env['taktikal.giat'].create({'name': 'Giat Markas', 'satwil_id': self.polsek.id, 'waktu_mulai': mulai,
                                          'waktu_selesai': mulai + timedelta(hours=1)})
        pimpinan_polres = new_test_user(self.env, login='uji.profil.pimpinan', taktikal_satwil_id=self.polresta.id,
                                        groups='base.group_user,peta_taktikal.group_pimpinan')
        markas = {m['id']: m for m in self.env['taktikal.dashboard'].with_user(pimpinan_polres).markas()}
        # Polda di luar cakupan akun; satwil tanpa titik tidak dikirim
        self.assertEqual(set(markas), {self.polresta.id, self.polsek.id})
        m = markas[self.polresta.id]
        self.assertEqual(m['kepala'], {'sebutan': 'Kapolresta', 'nama': 'Kombes Pol Profil Satu'})
        self.assertEqual(m['wakil']['nama'], '')
        self.assertEqual((m['telepon'], m['personel'], m['giat'], m['foto']), ('0274-1234', 3, 1, ''))
        self.assertEqual(markas[self.polsek.id]['giat'], 1)
        petugas = new_test_user(self.env, login='uji.profil.petugas2',
                                groups='base.group_user,peta_taktikal.group_petugas')
        with self.assertRaises(AccessError):
            self.env['taktikal.dashboard'].with_user(petugas).markas()

    def test_akses(self):
        petugas = new_test_user(self.env, login='uji.profil.petugas',
                                groups='base.group_user,peta_taktikal.group_petugas')
        with self.assertRaises(AccessError):
            self.Pimpinan.with_user(petugas).create({'satwil_id': self.polsek.id, 'personel_id': self.p1.id})
        admin = new_test_user(self.env, login='uji.profil.admin', groups='base.group_user,peta_taktikal.group_admin')
        self.Pimpinan.with_user(admin).create({'satwil_id': self.polsek.id, 'personel_id': self.p1.id,
                                               'tanggal_mulai': date.today()})
        self.assertEqual(self.polsek.with_user(admin).kepala_id, self.p1)
