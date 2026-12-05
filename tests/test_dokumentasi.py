"""Dokumentasi giat: jenis dan ukuran berkas, pratinjau foto, cakupan akses, dan jendela unggah petugas.

Tes tidak bergantung pada data demo; foto dibuat sendiri dan video berupa kepala berkas saja.
"""
import base64
import io
from datetime import timedelta
from unittest.mock import patch

from PIL import Image

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, TransactionCase, new_test_user, tagged

from odoo.addons.peta_taktikal.models import dokumentasi as modul_dokumentasi


def foto_jpeg(lebar=1200, tinggi=900):
    keluaran = io.BytesIO()
    Image.new('RGB', (lebar, tinggi), (40, 80, 120)).save(keluaran, format='JPEG')
    return keluaran.getvalue()


def b64(data):
    return base64.b64encode(data)


VIDEO_MP4 = b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 64
VIDEO_MOV = b'\x00\x00\x00\x14ftypqt  ' + b'\x00' * 64
VIDEO_WEBM = b'\x1a\x45\xdf\xa3' + b'\x00' * 64
FOTO_HEIC = b'\x00\x00\x00\x18ftypheic' + b'\x00' * 64


@tagged('post_install', '-at_install', 'peta_taktikal')
class TestDokumentasi(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Satwil = cls.env['taktikal.satwil']
        polda = Satwil.create({'name': 'Polda Uji Dok', 'tingkat': 'POLDA'})
        cls.polres_a = Satwil.create({'name': 'Polres Dok A', 'tingkat': 'POLRES', 'parent_id': polda.id})
        cls.polres_b = Satwil.create({'name': 'Polres Dok B', 'tingkat': 'POLRES', 'parent_id': polda.id})
        grup = 'base.group_user,peta_taktikal.%s'
        cls.admin_a = new_test_user(cls.env, login='uji.dok.admin.a', groups=grup % 'group_admin_satwil',
                                    taktikal_satwil_id=cls.polres_a.id)
        cls.admin_b = new_test_user(cls.env, login='uji.dok.admin.b', groups=grup % 'group_admin_satwil',
                                    taktikal_satwil_id=cls.polres_b.id)
        cls.pimpinan_a = new_test_user(cls.env, login='uji.dok.pimpinan.a', groups=grup % 'group_pimpinan',
                                       taktikal_satwil_id=cls.polres_a.id)
        cls.petugas_a = new_test_user(cls.env, login='uji.dok.petugas.a', groups=grup % 'group_petugas',
                                      taktikal_satwil_id=cls.polres_a.id)
        cls.giat_a = cls._giat('Giat Dok A', cls.polres_a)
        cls.giat_b = cls._giat('Giat Dok B', cls.polres_b)
        cls.pos_a = cls.env['taktikal.pos'].create({'giat_id': cls.giat_a.id, 'name': 'Pos Dok A',
                                                    'latitude': -7.78, 'longitude': 110.37})

    @classmethod
    def _giat(cls, name, satwil, mulai_jam=-1, state='siap'):
        mulai = fields.Datetime.now() + timedelta(hours=mulai_jam)
        giat = cls.env['taktikal.giat'].create({'name': name, 'satwil_id': satwil.id, 'waktu_mulai': mulai,
                                                'waktu_selesai': mulai + timedelta(hours=4)})
        giat.sudo().write({'state': state})
        return giat

    def _dok(self, berkas, giat=None, user=None, **lain):
        Dok = self.env['taktikal.dokumentasi'].with_user(user) if user else self.env['taktikal.dokumentasi']
        return Dok.create(dict({'giat_id': (giat or self.giat_a).id, 'berkas': b64(berkas)}, **lain))

    def test_foto_dan_video(self):
        foto = self._dok(foto_jpeg(), pos_id=self.pos_a.id, catatan='Situasi pintu utama.', user=self.admin_a)
        self.assertEqual((foto.jenis, foto.mimetype, foto.sumber), ('foto', 'image/jpeg', 'admin'))
        self.assertEqual(foto.diunggah_oleh_id, self.admin_a)
        self.assertGreater(foto.ukuran_byte, 0)
        # Pratinjau diperkecil dari foto asli
        pratinjau = Image.open(io.BytesIO(base64.b64decode(foto.pratinjau)))
        self.assertLessEqual(max(pratinjau.size), 512)
        for data, mimetype in ((VIDEO_MP4, 'video/mp4'), (VIDEO_MOV, 'video/quicktime'), (VIDEO_WEBM, 'video/webm')):
            video = self._dok(data)
            self.assertEqual((video.jenis, video.mimetype), ('video', mimetype))
            self.assertFalse(video.pratinjau)
        # Mengganti berkas memperbarui jenisnya
        foto.berkas = b64(VIDEO_MP4)
        self.assertEqual((foto.jenis, foto.pratinjau), ('video', False))
        self.assertEqual(self.giat_a.jumlah_dokumentasi, 4)

    def test_pratinjau_sebelum_disimpan(self):
        # Jenis dan pratinjau sudah terisi begitu berkas dipilih, sebelum record disimpan
        with Form(self.env['taktikal.dokumentasi']) as isian:
            isian.giat_id = self.giat_a
            isian.berkas = b64(foto_jpeg()).decode()
            self.assertEqual((isian.jenis, isian.mimetype), ('foto', 'image/jpeg'))
            self.assertTrue(isian.pratinjau)
            isian.berkas = b64(VIDEO_MP4).decode()
            self.assertEqual((isian.jenis, isian.pratinjau), ('video', False))
        # Berkas yang tidak didukung langsung dikosongkan
        with Form(self.env['taktikal.dokumentasi']) as isian:
            isian.giat_id = self.giat_a
            isian.berkas = b64(FOTO_HEIC).decode()
            self.assertFalse(isian.berkas)
            self.assertFalse(isian.jenis)
            isian.berkas = b64(foto_jpeg()).decode()

    def test_berkas_ditolak(self):
        for data in (b'%PDF-1.7 bukan foto', b'teks biasa', FOTO_HEIC):
            with self.assertRaisesRegex(UserError, 'harus berupa foto'):
                self._dok(data)
        with self.assertRaisesRegex(UserError, 'Ukuran foto maksimal 5 MB'):
            self._dok(b'\xff\xd8\xff' + b'\x00' * (5 * 1024 * 1024))
        with patch.object(modul_dokumentasi, 'VIDEO_MAKS_BYTE', 1024), \
                self.assertRaisesRegex(UserError, 'Ukuran video maksimal 50 MB'):
            self._dok(VIDEO_MP4 + b'\x00' * 2048)
        with self.assertRaises(UserError):
            self._dok(VIDEO_MP4).berkas = False
        # Pos harus milik giat yang sama
        pos_b = self.env['taktikal.pos'].create({'giat_id': self.giat_b.id, 'name': 'Pos B',
                                                 'latitude': -7.78, 'longitude': 110.37})
        with self.assertRaises(ValidationError):
            self._dok(foto_jpeg(), pos_id=pos_b.id)

    def test_cakupan_akses(self):
        dok_a = self._dok(foto_jpeg())
        dok_b = self._dok(foto_jpeg(), giat=self.giat_b)
        semua = [('id', 'in', (dok_a | dok_b).ids)]
        Dok = self.env['taktikal.dokumentasi']
        for user in (self.admin_a, self.pimpinan_a, self.petugas_a):
            self.assertEqual(Dok.with_user(user).search(semua), dok_a)
        # Admin melengkapi dokumentasi kapan saja, termasuk giat yang sudah selesai
        selesai = self._giat('Giat Selesai', self.polres_a, mulai_jam=-48)
        self._dok(VIDEO_MP4, giat=selesai, user=self.admin_a).with_user(self.admin_a).catatan = 'Dilengkapi admin.'
        with self.assertRaises(AccessError):
            self._dok(foto_jpeg(), giat=self.giat_b, user=self.admin_a)
        with self.assertRaises(AccessError):
            dok_a.with_user(self.admin_b).unlink()
        # Pimpinan dan petugas hanya membaca di backend; petugas mengunggah lewat aplikasi ponsel
        for user in (self.pimpinan_a, self.petugas_a):
            with self.assertRaises(AccessError):
                self._dok(foto_jpeg(), user=user)
            with self.assertRaises(AccessError):
                dok_a.with_user(user).catatan = 'Ubah'
        dok_a.with_user(self.admin_a).unlink()

    def test_jendela_unggah_petugas(self):
        Dok = self.env['taktikal.dokumentasi']
        now = fields.Datetime.now()
        giat = self.giat_a  # mulai 1 jam lalu, selesai 3 jam lagi
        self.assertTrue(Dok._jendela_unggah(giat, now)[0])
        self.assertTrue(Dok._jendela_unggah(giat, giat.waktu_mulai - timedelta(minutes=29))[0])
        self.assertFalse(Dok._jendela_unggah(giat, giat.waktu_mulai - timedelta(minutes=31))[0])
        self.assertTrue(Dok._jendela_unggah(giat, giat.waktu_selesai + timedelta(hours=23))[0])
        tutup, pesan = Dok._jendela_unggah(giat, giat.waktu_selesai + timedelta(hours=25))
        self.assertFalse(tutup)
        self.assertIn('24 jam', pesan)
        self.assertFalse(Dok._jendela_unggah(self._giat('Masih Draf', self.polres_a, state='draft'), now)[0])
