"""Rute dan area pengamanan giat: validasi koordinat, kunci rencana (sama dengan pos), dan cakupan akses.

Tes tidak bergantung pada data demo.
"""
import json
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

RUTE = json.dumps([[-7.78, 110.37], [-7.79, 110.38]])
AREA = json.dumps([[-7.78, 110.37], [-7.79, 110.38], [-7.80, 110.37]])


@tagged('post_install', '-at_install', 'peta_taktikal')
class TestBentuk(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Satwil = cls.env['taktikal.satwil']
        polda = Satwil.create({'name': 'Polda Uji Bentuk', 'tingkat': 'POLDA'})
        cls.polres_a = Satwil.create({'name': 'Polres Bentuk A', 'tingkat': 'POLRES', 'parent_id': polda.id})
        cls.polres_b = Satwil.create({'name': 'Polres Bentuk B', 'tingkat': 'POLRES', 'parent_id': polda.id})
        grup = 'base.group_user,peta_taktikal.%s'
        cls.admin_a = new_test_user(cls.env, login='uji.b.admin.a', groups=grup % 'group_admin_satwil',
                                    taktikal_satwil_id=cls.polres_a.id)
        cls.pimpinan_a = new_test_user(cls.env, login='uji.b.pimpinan.a', groups=grup % 'group_pimpinan',
                                       taktikal_satwil_id=cls.polres_a.id)
        cls.petugas_b = new_test_user(cls.env, login='uji.b.petugas.b', groups=grup % 'group_petugas',
                                      taktikal_satwil_id=cls.polres_b.id)
        mulai = fields.Datetime.now() + timedelta(days=1)
        Giat = cls.env['taktikal.giat']
        cls.giat_a = Giat.create({'name': 'Giat Bentuk A', 'satwil_id': cls.polres_a.id,
                                  'waktu_mulai': mulai, 'waktu_selesai': mulai + timedelta(hours=4)})
        cls.giat_b = Giat.create({'name': 'Giat Bentuk B', 'satwil_id': cls.polres_b.id,
                                  'waktu_mulai': mulai, 'waktu_selesai': mulai + timedelta(hours=4)})
        cls.env['taktikal.pos'].create({'giat_id': cls.giat_a.id, 'name': 'Pos A',
                                        'latitude': -7.78, 'longitude': 110.37})

    def _bentuk(self, giat, jenis='rute', koordinat=RUTE, user=None):
        Bentuk = self.env['taktikal.bentuk'].with_user(user) if user else self.env['taktikal.bentuk']
        return Bentuk.create({'giat_id': giat.id, 'name': '%s uji' % jenis, 'jenis': jenis, 'koordinat': koordinat})

    def test_validasi_koordinat(self):
        rute = self._bentuk(self.giat_a)
        area = self._bentuk(self.giat_a, 'area', AREA)
        self.assertEqual(len(rute._titik()), 2)
        self.assertEqual(len(area._titik()), 3)
        # Warna bawaan tersimpan sesuai jenis; warna pilihan sendiri dipertahankan
        self.assertEqual((rute.warna, area.warna), ('#e8590c', '#c92a2a'))
        sendiri = self.env['taktikal.bentuk'].create({'giat_id': self.giat_a.id, 'name': 'Biru', 'jenis': 'area',
                                                      'warna': '#1971c2', 'koordinat': AREA})
        self.assertEqual(sendiri.warna, '#1971c2')
        # Boleh dibuat dulu lalu digambar kemudian
        self.assertEqual(self._bentuk(self.giat_a, koordinat=False)._titik(), [])
        salah = ['bukan json', '{"a": 1}', '[[1, 2, 3], [1, 2]]', '[["a", 1], [1, 2]]',
                 '[[100, 110], [1, 2]]', '[[true, 1], [1, 2]]']
        for nilai in salah:
            with self.assertRaisesRegex(ValidationError, 'tidak valid'), self.cr.savepoint():
                rute.koordinat = nilai
        with self.assertRaisesRegex(ValidationError, 'minimal'), self.cr.savepoint():
            rute.koordinat = json.dumps([[-7.78, 110.37]])
        with self.assertRaisesRegex(ValidationError, 'minimal'), self.cr.savepoint():
            area.koordinat = RUTE
        with self.assertRaisesRegex(ValidationError, 'minimal'), self.cr.savepoint():
            rute.jenis = 'area'

    def test_panjang_dan_luas(self):
        rute = self._bentuk(self.giat_a)
        area = self._bentuk(self.giat_a, 'area', AREA)
        # Nilai acuan: hitungan manual pada lintang -7,79 (selisih 0,01 derajat ≈ 1.112 m)
        self.assertAlmostEqual(rute.panjang_m, 1565.3, delta=1)
        self.assertEqual(rute.luas_m2, 0)
        self.assertEqual(rute.ukuran, '1,57 km')
        self.assertAlmostEqual(area.luas_m2, 1225024, delta=1500)
        self.assertAlmostEqual(area.panjang_m, 5354.5, delta=1)
        self.assertEqual(area.ukuran, '122,50 ha · keliling 5,35 km')
        # Ikut berubah saat garis digambar ulang
        rute.koordinat = json.dumps([[-7.78, 110.37], [-7.781, 110.37]])
        self.assertEqual(rute.ukuran, '111 m')
        self.assertFalse(self._bentuk(self.giat_a, koordinat=False).ukuran)

    def test_kunci_sama_dengan_pos(self):
        giat = self.giat_a.with_user(self.admin_a)
        rute = self._bentuk(self.giat_a, user=self.admin_a)
        kosong = self._bentuk(self.giat_a, koordinat=False, user=self.admin_a)
        with self.assertRaisesRegex(UserError, 'belum digambar'):
            giat.action_siapkan()
        kosong.unlink()
        giat.action_siapkan()

        # Saat Siap: garis boleh diubah dan dicatat; selain itu terkunci
        rute.koordinat = AREA
        self.assertEqual(len(rute._titik()), 3)
        self.assertTrue(any('Rute/area diubah' in (body or '') for body in self.giat_a.message_ids.mapped('body')))
        for vals in ({'name': 'Ubah'}, {'jenis': 'area'}, {'koordinat': RUTE, 'name': 'Ubah'}):
            with self.assertRaisesRegex(UserError, 'Kembalikan ke Draf'):
                rute.write(vals)
        with self.assertRaisesRegex(UserError, 'Kembalikan ke Draf'):
            self._bentuk(self.giat_a, user=self.admin_a)
        with self.assertRaisesRegex(UserError, 'Kembalikan ke Draf'):
            rute.unlink()

        # Sejak check-in dibuka (30 menit sebelum mulai) garis ikut terkunci
        giat.sudo().write({'waktu_mulai': fields.Datetime.now() + timedelta(minutes=20)})
        with self.assertRaisesRegex(UserError, 'Kembalikan ke Draf'):
            rute.koordinat = RUTE

        giat.sudo().write({'waktu_mulai': fields.Datetime.now() + timedelta(days=1)})
        giat.action_draft()
        rute.write({'name': 'Rute Baru', 'koordinat': RUTE})
        rute.unlink()

    def test_cakupan_akses(self):
        rute_a = self._bentuk(self.giat_a)
        rute_b = self._bentuk(self.giat_b)
        semua = [('id', 'in', (rute_a | rute_b).ids)]
        Bentuk = self.env['taktikal.bentuk']
        self.assertEqual(Bentuk.with_user(self.admin_a).search(semua), rute_a)
        self.assertEqual(Bentuk.with_user(self.pimpinan_a).search(semua), rute_a)
        self.assertEqual(Bentuk.with_user(self.petugas_b).search(semua), rute_b)
        with self.assertRaises(AccessError):
            self._bentuk(self.giat_b, user=self.admin_a)
        with self.assertRaises(AccessError):
            rute_a.with_user(self.pimpinan_a).koordinat = AREA
        with self.assertRaises(AccessError):
            rute_b.with_user(self.petugas_b).unlink()
