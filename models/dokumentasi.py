"""Dokumentasi giat: foto atau video beserta catatan, untuk melengkapi laporan pengamanan.

Satu record berisi satu berkas. Diunggah petugas lewat aplikasi ponsel (selama jendela unggah) atau
ditambahkan admin dari form giat kapan saja. Jenis berkas dibaca dari isinya (magic byte), bukan dari
nama atau ekstensi berkas.
"""
import base64
import binascii
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError
from odoo.tools.image import image_process

from .giat import BUKA_SEBELUM

FOTO_MAKS_BYTE = 5 * 1024 * 1024
VIDEO_MAKS_BYTE = 50 * 1024 * 1024
# Petugas boleh mengunggah sejak check-in dibuka sampai 24 jam setelah giat selesai
UNGGAH_SESUDAH = timedelta(hours=24)
CATATAN_MAKS = 1000

JENIS = [('foto', 'Foto'), ('video', 'Video')]
SUMBER = [('ponsel', 'Aplikasi Ponsel'), ('admin', 'Admin')]


def kenali_berkas(data):
    """(jenis, mimetype) dari magic byte, atau (None, None) bila bukan foto/video yang didukung."""
    if data.startswith(b'\xff\xd8\xff'):
        return 'foto', 'image/jpeg'
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'foto', 'image/png'
    if data.startswith(b'RIFF') and data[8:12] == b'WEBP':
        return 'foto', 'image/webp'
    if data[4:8] == b'ftyp':
        merek = data[8:12]
        if merek == b'qt  ':
            return 'video', 'video/quicktime'
        if merek.startswith(b'3g'):
            return 'video', 'video/3gpp'
        if merek in (b'heic', b'heix', b'mif1', b'msf1', b'avif'):
            return None, None
        return 'video', 'video/mp4'
    if data.startswith(b'\x1a\x45\xdf\xa3'):
        return 'video', 'video/webm'
    return None, None


class Dokumentasi(models.Model):
    _name = 'taktikal.dokumentasi'
    _description = 'Dokumentasi Giat'
    _order = 'waktu desc, id desc'

    giat_id = fields.Many2one('taktikal.giat', string='Giat', required=True, ondelete='cascade', index=True)
    pos_id = fields.Many2one('taktikal.pos', string='Pos', ondelete='set null',
                             domain="[('giat_id', '=', giat_id)]")
    berkas = fields.Binary('Berkas', attachment=True, required=True)
    nama_berkas = fields.Char('Nama Berkas')
    jenis = fields.Selection(JENIS, string='Jenis', readonly=True)
    mimetype = fields.Char('Tipe Berkas', readonly=True)
    ukuran_byte = fields.Integer('Ukuran (byte)', readonly=True)
    pratinjau = fields.Image('Pratinjau', attachment=True, readonly=True)
    catatan = fields.Text('Catatan')
    waktu = fields.Datetime('Waktu', required=True, default=fields.Datetime.now)
    diunggah_oleh_id = fields.Many2one('res.users', string='Diunggah oleh', readonly=True,
                                       default=lambda self: self.env.user, ondelete='restrict')
    sumber = fields.Selection(SUMBER, string='Sumber', required=True, default='admin', readonly=True)
    latitude = fields.Float('Latitude', digits=(10, 6), readonly=True)
    longitude = fields.Float('Longitude', digits=(10, 6), readonly=True)
    # Kunci kiriman dari ponsel: kirim ulang setelah sinyal putus tidak membuat dokumentasi ganda
    kunci = fields.Char('Kunci Kiriman', readonly=True, copy=False)

    _kunci_unik = models.Constraint('unique(diunggah_oleh_id, kunci)', 'Kiriman ini sudah tercatat.')

    @api.constrains('pos_id', 'giat_id')
    def _check_pos(self):
        for rec in self:
            if rec.pos_id and rec.pos_id.giat_id != rec.giat_id:
                raise ValidationError('Pos dokumentasi harus termasuk giat yang sama.')

    @api.model
    def _olah_berkas(self, vals):
        """Periksa berkas lalu lengkapi jenis, tipe, ukuran, dan pratinjau di vals."""
        if not vals.get('berkas'):
            return vals
        try:
            data = base64.b64decode(vals['berkas'], validate=True)
        except (binascii.Error, ValueError, TypeError):
            raise UserError('Berkas dokumentasi tidak dapat dibaca.')
        jenis, mimetype = kenali_berkas(data)
        if not jenis:
            raise UserError('Dokumentasi harus berupa foto (JPEG, PNG, WebP) atau video (MP4, MOV, 3GP, WebM).')
        if jenis == 'foto' and len(data) > FOTO_MAKS_BYTE:
            raise UserError('Ukuran foto maksimal 5 MB.')
        if jenis == 'video' and len(data) > VIDEO_MAKS_BYTE:
            raise UserError('Ukuran video maksimal 50 MB.')
        pratinjau = False
        if jenis == 'foto':
            pratinjau = base64.b64encode(image_process(data, size=(512, 512)))
        return dict(vals, jenis=jenis, mimetype=mimetype, ukuran_byte=len(data), pratinjau=pratinjau)

    @api.onchange('berkas')
    def _onchange_berkas(self):
        """Jenis dan pratinjau langsung tampil sebelum disimpan (galeri tab Dokumentasi di form giat).
        Nilai ini hanya untuk tampilan; saat disimpan semuanya dihitung ulang di create/write."""
        for rec in self:
            if not rec.berkas:
                rec.update({'jenis': False, 'mimetype': False, 'ukuran_byte': 0, 'pratinjau': False})
                continue
            try:
                hasil = self._olah_berkas({'berkas': rec.berkas})
            except UserError as galat:
                rec.update({'berkas': False, 'nama_berkas': False, 'jenis': False, 'mimetype': False,
                            'ukuran_byte': 0, 'pratinjau': False})
                return {'warning': {'title': 'Berkas ditolak', 'message': str(galat)}}
            rec.update({k: hasil[k] for k in ('jenis', 'mimetype', 'ukuran_byte', 'pratinjau')})

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([self._olah_berkas(vals) for vals in vals_list])

    def write(self, vals):
        if 'berkas' in vals:
            if not vals['berkas']:
                raise UserError('Berkas dokumentasi wajib diisi.')
            vals = self._olah_berkas(vals)
        return super().write(vals)

    # ── Aturan untuk petugas (aplikasi ponsel) ───────────────────────────
    @api.model
    def _jendela_unggah(self, giat, now=None):
        """(boleh, pesan) unggah dokumentasi oleh petugas untuk giat ini."""
        now = now or fields.Datetime.now()
        if giat.state != 'siap' or not giat.active:
            return False, 'Giat tidak aktif.'
        if now < giat.waktu_mulai - BUKA_SEBELUM:
            return False, 'Dokumentasi dapat diunggah mulai 30 menit sebelum giat dimulai.'
        if now > giat.waktu_selesai + UNGGAH_SESUDAH:
            return False, 'Batas unggah dokumentasi 24 jam setelah giat selesai sudah lewat.'
        return True, ''
